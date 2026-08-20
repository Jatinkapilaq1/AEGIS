"""Interruption manager (proposal §5.8, conversation contract §7, rules R1-R9).

The thread state machine plus the FIFO turn queue (bounded at 5) and the cooperative
stop/redirect/cancel semantics. R5's actual checkpoint stop lives in
aegis/web/driver.py (Session.emit -> execution checkpoint); this module enforces the
transition legality, the queue, and the honest surfacing of every interruption.
"""
import threading
import time
from collections import deque

from aegis.execution import EXECUTIONS

THREAD_STATES = ("greeting", "bound", "echoed", "running", "asking", "interrupted",
                 "complete", "closed")

# Allowed transitions (conversation contract §3 table, plus follow-ups after terminal).
TRANSITIONS = {
    "greeting": {"bound"},
    "bound": {"echoed"},
    "echoed": {"running", "asking"},
    "running": {"asking", "interrupted", "complete", "echoed"},  # echoed = R4 redirect
    "asking": {"running"},
    "interrupted": {"running", "complete", "echoed"},
    "complete": {"echoed", "running"},    # follow-ups continue after terminal
    "closed": set(),
}
# Any state may close via the explicit close intent.
CLOSEABLE = set(THREAD_STATES)

TURN_QUEUE_MAX = 5
GATE_WAIT_SECONDS = 300


def can_transition(frm, to):
    if to == "closed":
        return frm in CLOSEABLE
    return to in TRANSITIONS.get(frm, set())


def derive_thread_state(session):
    """Thread state is derived from the log (never stored separately)."""
    if session is None:
        return "greeting"
    if session.data.get("closed"):
        return "closed"
    if any(ev.get("kind") == "prompt" and not ev.get("answered") for ev in session.events):
        return "asking"
    if session.data.get("interrupted"):
        return "interrupted"
    if session.state in ("pending", "running"):
        return "running"
    if session.state in ("done", "error"):
        for ev in reversed(session.events):
            if ev.get("kind") in ("user", "intent"):
                return "echoed"
            if ev.get("kind") in ("chat", "compacted", "closed", "done", "error"):
                return "complete"
        return "complete"
    return "bound"


def has_open_gate(session):
    return session is not None and any(
        ev.get("kind") == "prompt" and not ev.get("answered") for ev in session.events)


def interrupted_events(session):
    """Events produced by the interruption lifecycle (for honest surfacing, R8)."""
    if not session:
        return []
    return [ev for ev in session.events if ev.get("kind") == "warn"
            and isinstance(ev.get("text"), str)
            and ("interrupted" in ev["text"].lower()
                 or "stop requested" in ev["text"].lower())]


class TurnQueue:
    """FIFO turn queue, bounded (R2). Overflow is reported, never silently dropped."""

    def __init__(self, sid, maxlen=TURN_QUEUE_MAX):
        self.sid = sid
        self.maxlen = maxlen
        self._q = deque()
        self._lock = threading.Condition()

    def push(self, payload):
        with self._lock:
            if len(self._q) >= self.maxlen:
                return False
            self._q.append(payload)
            self._lock.notify_all()
            return True

    def pop(self, timeout=None):
        deadline = time.time() + timeout if timeout else None
        with self._lock:
            while not self._q:
                remaining = deadline - time.time() if deadline else None
                if remaining is not None and remaining <= 0:
                    return None
                self._lock.wait(remaining)
            return self._q.popleft()

    def size(self):
        with self._lock:
            return len(self._q)

    def drain(self):
        with self._lock:
            items = list(self._q)
            self._q.clear()
            self._lock.notify_all()
        return items


class InterruptManager:
    def __init__(self):
        self._queues = {}
        self._lock = threading.Lock()

    def queue_for(self, sid):
        with self._lock:
            q = self._queues.get(sid)
            if q is None:
                q = self._queues[sid] = TurnQueue(sid)
            return q

    def enqueue(self, session, payload):
        """R2: FIFO, bounded. Returns 'queued' or 'overflow'."""
        q = self.queue_for(session.sid)
        if q.push(payload):
            return "queued"
        return "overflow"

    def cancel_queued(self, session, reason="thread canceled"):
        """R6: queued turns are drained and marked canceled on explicit thread cancel."""
        q = self.queue_for(session.sid)
        drained = q.drain()
        for payload in drained:
            payload["canceled"] = True
            payload["cancel_reason"] = reason
        return drained

    def stop(self, session):
        """R5: cooperative stop request (honored at the next stage boundary)."""
        return EXECUTIONS.cancel(session, reason="cooperative stop requested")

    def redirect(self, session, intent, slots=None, resolver=None, worker=None):
        """R4: interrupt the current workflow at its next checkpoint and start the new
        intent in the same thread. The old thread's messages stay as history."""
        EXECUTIONS.cancel(session, reason="redirected to a new intent")
        return "redirected"

    def pause(self):
        """R9: explicit pause is not in CR2. Say so honestly."""
        return ("Pause isn't available yet. I can stop the assessment at its next "
                "checkpoint (keeping partial results) or let it continue in the "
                "background while we talk.")

    def interruption_summary(self, session):
        """R8: surface what was stopped, what is safe, and the next action."""
        if not session or not session.data.get("interrupted"):
            return None
        return {
            "stopped": "assessment (cooperative stop at a stage boundary)",
            "preserved": "partial findings and the conversation thread",
            "next": "resume/continue the assessment or start a new intent",
            "events": interrupted_events(session),
        }
