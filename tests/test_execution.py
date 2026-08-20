"""ExecutionContext + controller tests (Architectural Correction #1).

Covers the replacement of Session.request_stop() with a cooperative execution context:
token lifecycle, checkpoint polling, R5 stop-at-boundary through the driver, controller
registry, honest pause/resume/retry, and persistence round-trips.
"""
import time

from aegis.execution import (ExecutionContext, ExecutionController, EXECUTIONS,
                             CancellationToken, PENDING, RUNNING, CANCEL_REQUESTED,
                             CANCELED, DONE, ERROR)
from aegis.web.driver import Session, StopRequested, Registry


def test_token_lifecycle():
    t = CancellationToken()
    assert t.is_canceled() is False
    t.cancel()
    assert t.is_canceled() is True
    t.clear()
    assert t.is_canceled() is False


def test_context_fields_and_lifecycle():
    ctx = ExecutionContext(session_id="s1")
    assert ctx.execution_id and ctx.session_id == "s1"
    assert ctx.state == PENDING
    ctx.deadline = time.time() + 60
    ctx.priority = 1
    ctx.stage("recon")
    assert ctx.active_stage == "recon"
    ctx.start()
    assert ctx.state == RUNNING
    assert ctx.cancel(reason="because") is True
    assert ctx.state == CANCEL_REQUESTED
    assert ctx.cancel_request_active() is True
    ctx.complete(CANCELED)
    assert ctx.state == CANCELED and ctx.finished_at


def test_checkpoint_records_and_reports_cancel():
    ctx = ExecutionContext(session_id="s1")
    ctx.checkpoint("header")
    assert "header" in ctx.checkpoints
    assert ctx.checkpoint("header") is False
    ctx.cancel()
    assert ctx.checkpoint("header") is True
    ctx.mark_canceled()
    # the request is consumed: live check goes quiet, historical state stays
    assert ctx.cancel_request_active() is False
    assert ctx.is_canceled() is True
    assert ctx.state == CANCELED


def test_complete_rejects_bad_status():
    ctx = ExecutionContext(session_id="s1")
    try:
        ctx.complete("sideways")
    except ValueError:
        return
    raise AssertionError("complete() accepted an invalid terminal state")


def test_r5_stop_at_header_boundary_preserves_partials():
    s = Session("exec_r5", "http://example.test")
    s._append({"kind": "header", "text": "Stage 1", "ts": time.time()})
    s._append({"kind": "info", "text": "partial kept", "ts": time.time()})
    s.execution.cancel(reason="stop now")
    try:
        s.emit("header", "Stage 2 - Live multi-engine scan")
        raise AssertionError("emit() should have raised StopRequested at the boundary")
    except StopRequested:
        pass
    assert s.data.get("interrupted") is True
    assert s.execution.state == CANCELED
    kinds = [ev.get("kind") for ev in s.events]
    assert "interrupted" in kinds
    # the header boundary and the partial line both survive
    assert any(ev.get("text") == "Stage 2 - Live multi-engine scan" for ev in s.events)
    assert any(ev.get("text") == "partial kept" for ev in s.events)
    # post-interruption activity is not retroactively canceled
    assert s.execution.cancel_request_active() is False


def test_controller_attach_and_lookup():
    ctl = ExecutionController()
    s = Session("exec_ctl", "http://example.test")
    ctx = ctl.attach(s)
    assert ctl.get(ctx.execution_id) is ctx
    assert ctl.for_session("exec_ctl") is ctx
    assert any(e is ctx for e in ctl.executions())


def test_controller_cancel_and_honest_futures():
    ctl = ExecutionController()
    s = Session("exec_ctl2", "http://example.test")
    ctl.attach(s)
    assert ctl.cancel(s) is True
    assert s.execution.cancel_request_active() is True
    assert "isn't wired" in ctl.pause()
    assert "isn't wired" in ctl.resume()
    assert "isn't wired" in ctl.retry(s)


def test_session_persist_roundtrip_execution():
    s = Session("exec_persist", "http://example.test")
    s.execution.cancel(reason="pre-shutdown")
    s.state = "done"
    s.data["interrupted"] = True
    payload = s.to_dict()
    assert "execution" in payload
    assert payload["execution"]["state"] == CANCEL_REQUESTED
    s2 = Session.from_dict(payload)
    assert s2.execution.session_id == "exec_persist"
    # a restored run is never live; the cancel request is preserved as history
    assert s2.execution.state == CANCELED
    assert s2.execution.is_canceled() is True
    assert s2.execution.cancel_request_active() is False


def test_legacy_stop_requested_migrates():
    payload = {"sid": "legacy1", "target": "http://old.test", "events": [], "data": {},
               "state": "done", "report": None, "error": None,
               "created_at": time.time(), "finished_at": None, "stop_requested": True}
    s = Session.from_dict(payload)
    assert s.execution.state == CANCELED
    payload2 = dict(payload, stop_requested=False)
    s2 = Session.from_dict(payload2)
    assert s2.execution.state == DONE


def test_stop_endpoint_uses_execution():
    reg = Registry()
    reg.sessions = {}
    sid, _ = reg.create("http://exec-api.test")
    s = reg.get(sid)
    s.execution.cancel(reason="stop requested via /stop")
    assert s.execution.cancel_request_active() is True
    assert s.execution.execution_id
    s.execution.cancellation_token.clear()
