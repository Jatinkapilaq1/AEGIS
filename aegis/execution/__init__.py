"""Execution context + execution controller (Architectural Correction #1).

Replaces the single-purpose `Session.request_stop()` flag with a first-class execution
abstraction. Today only `cancellation` is exercised (CR2 R5 cooperative stop at a stage
boundary); the surrounding fields (deadline, priority, checkpoints, metadata, active_stage,
parent_execution) and the controller are the seams that pause/resume/retry/branching,
nested agents and background jobs will hang off later - without redesigning the driver.

Design notes
------------
* One :class:`ExecutionContext` per run of a session's pipeline. A session has at most one
  active execution; a new execution is created for a fresh run (e.g. a retry, once retries
  exist).
* Cancellation is cooperative: callers set the token via :meth:`ExecutionContext.cancel`,
  the pipeline polls it at named :meth:`~ExecutionContext.checkpoint` boundaries, and only
  at a checkpoint does the run abort (raising StopRequested in the driver, which keeps
  partial results). This preserves CR2 R5 semantics exactly.
* The controller is a registry (execution_id -> context, session_id -> latest execution)
  and the future home of pause/resume/retry, which today answer honestly (like CR2 R9
  pause) rather than pretending to work.
"""
import threading
import time
import uuid

# lifecycle states
PENDING, RUNNING = "pending", "running"
CANCEL_REQUESTED, CANCELED = "cancel_requested", "canceled"
DONE, ERROR = "done", "error"

EXECUTION_STATES = (PENDING, RUNNING, CANCEL_REQUESTED, CANCELED, DONE, ERROR)


class CancellationToken:
    """Thread-safe cooperative cancellation flag (not an exception)."""

    def __init__(self):
        self._event = threading.Event()

    def cancel(self):
        self._event.set()

    def clear(self):
        self._event.clear()

    def is_canceled(self):
        return self._event.is_set()


class ExecutionContext:
    """One run of a session's pipeline, with cooperative control and future seams.

    Attributes mirror the execution-plane vocabulary: execution_id, session_id,
    cancellation_token, deadline, priority, checkpoints, metadata, active_stage,
    parent_execution.
    """

    def __init__(self, session_id=None, execution_id=None, parent_execution=None):
        self.execution_id = execution_id or uuid.uuid4().hex[:12]
        self.session_id = session_id
        self.cancellation_token = CancellationToken()
        self.deadline = None            # float epoch, or None (no deadline)
        self.priority = 0               # higher = more important (future scheduling)
        self.checkpoints = {}           # name -> epoch when the checkpoint was passed
        self.metadata = {}              # free-form (cancel_reason, last_header, ...)
        self.active_stage = None        # current assessment stage (recon, scan, ...)
        self.parent_execution = parent_execution
        self.state = PENDING
        self.error = None
        self.created_at = time.time()
        self.started_at = None
        self.finished_at = None

    # ---- lifecycle ----
    def start(self):
        if self.state in (PENDING, CANCEL_REQUESTED):
            self.state = RUNNING
            self.started_at = time.time()

    def cancel(self, reason="cooperative stop requested"):
        """Request a cooperative stop. Honored at the next checkpoint."""
        self.cancellation_token.cancel()
        self.metadata["cancel_reason"] = reason
        if self.state in (PENDING, RUNNING):
            self.state = CANCEL_REQUESTED
        return True

    def mark_canceled(self):
        """Called when a checkpoint actually aborts the run (partials preserved).

        Consumes the request: the token is cleared so later activity on the same session
        (e.g. conversational turns) is not retroactively canceled; the execution's state
        records the historical outcome for reporting."""
        self.state = CANCELED
        self.metadata.setdefault("cancel_reason", "checkpoint stop")
        self.cancellation_token.clear()
        self.finished_at = time.time()

    def checkpoint(self, name):
        """Poll point for the pipeline. Records the checkpoint and reports whether the
        run has been asked to stop (R5 semantics: partials before this point survive)."""
        self.checkpoints[name] = time.time()
        return self.cancellation_token.is_canceled()

    def cancel_request_active(self):
        """Live check for the pipeline/worker: an un-consumed cooperative stop request."""
        return self.cancellation_token.is_canceled()

    def complete(self, status, error=None):
        if status not in (DONE, ERROR, CANCELED):
            raise ValueError(f"invalid terminal execution state: {status}")
        self.state = status
        if error is not None:
            self.error = str(error)
        self.finished_at = time.time()

    def is_canceled(self):
        """Historical report: did this execution end canceled (or is it being canceled)?"""
        return self.state in (CANCEL_REQUESTED, CANCELED) or \
            self.cancellation_token.is_canceled()

    def stage(self, name):
        self.active_stage = name
        self.metadata["last_stage"] = name

    # ---- persistence ----
    def to_dict(self):
        return {
            "execution_id": self.execution_id,
            "session_id": self.session_id,
            "state": self.state,
            "deadline": self.deadline,
            "priority": self.priority,
            "active_stage": self.active_stage,
            "metadata": dict(self.metadata),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "parent_execution_id": (self.parent_execution.execution_id
                                    if self.parent_execution else None),
        }

    @classmethod
    def from_dict(cls, payload, session_id=None):
        payload = payload or {}
        ctx = cls(session_id=session_id or payload.get("session_id"),
                  execution_id=payload.get("execution_id"))
        ctx.state = payload.get("state", PENDING)
        ctx.deadline = payload.get("deadline")
        ctx.priority = payload.get("priority", 0)
        ctx.active_stage = payload.get("active_stage")
        ctx.metadata = dict(payload.get("metadata") or {})
        ctx.created_at = payload.get("created_at", time.time())
        ctx.started_at = payload.get("started_at")
        ctx.finished_at = payload.get("finished_at")
        # A restored execution is history, never live: live states resolve to their
        # terminal equivalent, and no active cancel request survives a restart.
        if ctx.state in (RUNNING, PENDING):
            ctx.state = DONE
        elif ctx.state == CANCEL_REQUESTED:
            ctx.state = CANCELED
        return ctx


class ExecutionController:
    """Registry + control surface for executions (Architectural Correction #1).

    The driver, turn worker and intent handlers only ever talk cancellation through the
    controller or the context's token - never a bespoke per-session flag. Pause/resume/
    retry are declared but not wired (CR2 R9 discipline: say no honestly).
    """

    def __init__(self):
        self._executions = {}           # execution_id -> ExecutionContext
        self._session_latest = {}       # session_id -> execution_id
        self._lock = threading.Lock()

    def attach(self, session, parent=None):
        """Register a session's execution as the session's current/latest execution."""
        ctx = session.execution
        if ctx is None:
            ctx = session.execution = ExecutionContext(session_id=session.sid,
                                                       parent_execution=parent)
        with self._lock:
            self._executions[ctx.execution_id] = ctx
            self._session_latest[session.sid] = ctx.execution_id
        return ctx

    def get(self, execution_id):
        with self._lock:
            return self._executions.get(execution_id)

    def for_session(self, sid):
        with self._lock:
            eid = self._session_latest.get(sid)
        return self._executions.get(eid) if eid else None

    def executions(self):
        with self._lock:
            return list(self._executions.values())

    # ---- control surface (cooperative) ----
    def cancel(self, session, reason="cooperative stop requested"):
        """R5: request a stop on the session's execution, honored at the next checkpoint."""
        ctx = session.execution if session is not None else None
        if ctx is None:
            return False
        return ctx.cancel(reason=reason)

    def checkpoint(self, session, name):
        ctx = session.execution if session is not None else None
        return bool(ctx and ctx.checkpoint(name))

    def pause(self):
        return ("Pause isn't wired yet. I can stop the assessment at its next checkpoint "
                "(keeping partial results) or let it continue in the background.")

    def resume(self):
        return "Resume isn't wired yet. Re-run the assessment to continue."

    def retry(self, session=None):
        return ("Retry isn't wired yet. Start a fresh /scan to assess the target again "
                "(a new execution is created on the same session).")


EXECUTIONS = ExecutionController()
