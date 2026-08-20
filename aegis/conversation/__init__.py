"""Turn orchestration (proposal §5.4, conversation contract §2/§7).

One worker per session consumes the FIFO turn queue; each turn appends `user`/`intent`
events, emits `llm.started`, builds an ai.response via the ResponseBuilder, appends it, and
emits `llm.completed`. R3 (gate blocks), R6 (stop cancels) and compaction are honored here.
The LLM call runs on the worker thread, so follow-up questions are parallel to a running
scan (R1) and turns among themselves are FIFO (R2).
"""
import threading
import time

from aegis.web import bus
from aegis.conversation import interrupt, memory
from aegis.conversation.response import ResponseBuilder
from aegis.commands.registry import get_intent
from aegis.observability import get_logger
from aegis.observability.trace import set_session_id, reset_session_id

_log = get_logger(__name__)


def _echo_text(intent_name, slots):
    parts = [f"{k}: {v}" for k, v in (slots or {}).items() if v]
    return f"/{intent_name}" + (" (" + ", ".join(parts) + ")" if parts else "")


class TurnWorker:
    def __init__(self, builder=None, manager=None, resolver=None, registry=None):
        self._builder = builder or ResponseBuilder()
        self._manager = manager or interrupt.InterruptManager()
        self._resolver = resolver
        self._registry = registry
        self._consumers = {}
        self._lock = threading.Lock()

    # ---- submit ----
    def submit(self, session, message=None, intent=None, slots=None,
               grounding=None, recommendations=None, artifacts=None, handler_text=None,
               finding_index=None, force_hypothesis=False, author="aegis"):
        """Queue a turn. Appends the user message immediately so every client sees it
        stream; the answer arrives via the bus when the worker processes the turn.

        CR4-B: `author` (participant contract §3) is set here, at the producer, and
        recorded on the `user`/`intent`/`chat` events the turn appends. Default `aegis`;
        never null; the bus projects it 1:1 and never synthesizes one."""
        author = author or "aegis"
        if message:
            session._append({"kind": "user", "text": message, "ts": time.time(),
                             "author": author})
        payload = {
            "message": message, "intent": intent, "slots": slots or {},
            "grounding": grounding or [], "recommendations": recommendations or [],
            "artifacts": artifacts or [], "handler_text": handler_text,
            "finding_index": finding_index,
            "force_hypothesis": bool(force_hypothesis),
            "author": author,
            "canceled": False,
        }
        result = self._manager.enqueue(session, payload)
        if result == "overflow":
            session.emit("warn", "Too many questions queued (max 5) - please wait for "
                                 "the current answers.")
            return False
        self._ensure_consumer(session)
        return True

    def _ensure_consumer(self, session):
        with self._lock:
            if session.sid in self._consumers:
                return
            t = threading.Thread(target=self._consume, args=(session,), daemon=True)
            self._consumers[session.sid] = t
            t.start()

    def _consume(self, session):
        q = self._manager.queue_for(session.sid)
        try:
            while True:
                turn = q.pop(timeout=5.0)
                if turn is None:
                    return
                self._process(session, turn)
        finally:
            with self._lock:
                self._consumers.pop(session.sid, None)

    # ---- one turn ----
    def _process(self, session, turn):
        """OBS-2: a new `threading.Thread` does not inherit contextvars, so the turn's
        session_id is set into the context for the lifetime of the turn (TurnWorker
        records always carry it)."""
        token = set_session_id(session.sid)
        try:
            self._handle_turn(session, turn)
        finally:
            reset_session_id(token)

    def _handle_turn(self, session, turn):
        if turn.get("canceled"):
            session.emit("warn", "turn canceled: " + turn.get("cancel_reason", ""))
            return
        # R3: a gate prompt always blocks; the turn waits behind it.
        if self._wait_for_gate(session):
            if session.execution.cancel_request_active():
                self._cancel(session, "a stop was requested for this session.")
                return
        # R6: never start an answer after a stop.
        if session.execution.cancel_request_active():
            self._cancel(session, "a stop was requested for this session.")
            return

        _log.info("turn.started", "turn started",
                  {"session_id": session.sid, "intent": turn.get("intent") or "",
                   "author": turn.get("author", "aegis")})
        if turn.get("intent"):
            meta = get_intent(turn["intent"]) or {}
            session._append({"kind": "intent", "name": turn["intent"],
                             "slots": turn.get("slots") or {},
                             "capability": meta.get("capability"),
                             "text": _echo_text(turn["intent"], turn.get("slots")),
                             "author": turn.get("author", "aegis"),
                             "ts": time.time()})
        session._append({"kind": "llm", "state": "started", "ts": time.time()})
        bus.metrics.record_turn_start(session.sid)
        started = time.time()
        try:
            context = None
            if self._resolver is not None:
                context = self._resolver.resolve(session_id=session.sid,
                                                 registry=self._registry,
                                                 finding_index=turn.get("finding_index"))
            response = self._builder.build(
                context=context, session=session, message=turn.get("message"),
                intent=turn.get("intent"), slots=turn.get("slots"),
                grounding=turn.get("grounding"),
                recommendations=turn.get("recommendations"),
                artifacts=turn.get("artifacts"), handler_text=turn.get("handler_text"),
                force_hypothesis=turn.get("force_hypothesis", False))
            if session.execution.cancel_request_active():
                session.emit("warn", "turn canceled: a stop was requested before the "
                                     "answer completed.")
                session._append({"kind": "llm", "state": "error", "error": "canceled",
                                 "ts": time.time()})
                bus.metrics.record_turn_error(session.sid)
                _log.warning("turn.error", "turn error",
                             {"session_id": session.sid, "error": "canceled"})
                return
            ev = dict(response)
            ev["kind"] = "chat"
            ev["ts"] = time.time()
            ev["author"] = turn.get("author", "aegis")
            session._append(ev)
            session._append({"kind": "llm", "state": "completed", "ts": time.time()})
            bus.metrics.record_turn(session.sid, time.time() - started)
            _log.info("turn.completed", "turn completed",
                      {"session_id": session.sid,
                       "duration_ms": round((time.time() - started) * 1000.0, 1)})
        except Exception as exc:
            session.emit("error", f"AI turn failed: {exc}")
            session._append({"kind": "llm", "state": "error", "error": str(exc),
                             "ts": time.time()})
            bus.metrics.record_turn_error(session.sid)
            _log.error("turn.error", "turn error",
                       {"session_id": session.sid, "error": str(exc)})
        finally:
            if memory.compact(session):
                bus.metrics.record_compaction()

    def _wait_for_gate(self, session):
        """R3: wait (bounded) while a prompt gate is open; the gate is never displaced."""
        deadline = time.time() + interrupt.GATE_WAIT_SECONDS
        while interrupt.has_open_gate(session) and time.time() < deadline:
            with session.cond:
                session.cond.wait(min(0.5, max(0.0, deadline - time.time())))
        return True

    def _cancel(self, session, reason):
        session.emit("warn", "turn canceled: " + reason)
        session._append({"kind": "llm", "state": "error", "error": "canceled",
                         "ts": time.time()})
        bus.metrics.record_turn_error(session.sid)
        _log.warning("turn.error", "turn error",
                     {"session_id": session.sid, "error": "canceled"})
