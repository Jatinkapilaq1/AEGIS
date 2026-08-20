"""Turn orchestration + response contract tests (contract §2/§4, R1-R9, §9 conformance)."""
import time

from aegis.conversation import TurnWorker
from aegis.conversation.response import ResponseBuilder
from aegis.web import bus
from aegis.web.driver import Session


def wait_for(predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def last_chat(session):
    for ev in reversed(session.events):
        if ev.get("kind") == "chat":
            return ev
    return None


def test_response_contract_offline_grounded():
    s = Session("c_sid", "http://example.test")
    s.data["findings"] = [{"severity": "high", "name": "SQLi", "matched_at": "/x",
                           "info": "detected"}]
    builder = ResponseBuilder()
    resp = builder.build(context=None, session=s, intent="explain")
    assert set(resp) >= {"layers", "artifacts", "hypothesis", "intent", "offline"}
    assert [l["level"] for l in resp["layers"]] == [
        "observation", "evidence", "reasoning", "conclusion", "recommendation"]
    # every layer carries refs; observation refs the session
    for layer in resp["layers"]:
        assert isinstance(layer["refs"], list)
    assert resp["offline"] is True          # hermetic: LLM unreachable
    assert resp["hypothesis"] is False      # grounded in a real session digest
    assert resp["intent"] == "explain"


def test_response_contract_hypothesis_without_session():
    builder = ResponseBuilder()
    resp = builder.build(context=None, session=None, intent="help", message="help",
                         handler_text="general help text")
    assert resp["hypothesis"] is True
    assert resp["layers"][0]["refs"] == []


def test_submit_appends_user_event_immediately():
    s = Session("c_sid2", "http://example.test")
    w = TurnWorker()
    before = len(s.events)
    w.submit(s, message="hello there", intent="status")
    assert s.events[before]["kind"] == "user"
    assert s.events[before]["text"] == "hello there"


def test_turn_produces_chat_and_llm_events():
    s = Session("c_sid3", "http://example.test")
    w = TurnWorker()
    w.submit(s, message="what is this", intent="explain")
    assert wait_for(lambda: any(ev.get("kind") == "chat" for ev in s.events))
    kinds = [ev.get("kind") for ev in s.events]
    assert "intent" in kinds
    assert kinds.count("llm") >= 2
    chat = last_chat(s)
    assert chat["intent"] == "explain"
    assert chat["hypothesis"] is True   # no findings/grounding -> honestly ungrounded
    assert chat["offline"] is True


def test_stop_before_answer_cancels_turn_r6():
    s = Session("c_sid4", "http://example.test")
    w = TurnWorker()
    s.execution.cancel(reason="test stop")
    w.submit(s, message="stop please", intent="status")
    assert wait_for(lambda: any(
        ev.get("kind") == "llm" and ev.get("state") == "error" for ev in s.events))
    assert any("canceled" in (ev.get("text") or "") for ev in s.events)


def test_bus_projects_conversation_kinds():
    s = Session("c_sid5", "http://example.test")
    w = TurnWorker()
    w.submit(s, message="scan http://example.test", intent="scan", slots={"target": "x"})
    assert wait_for(lambda: any(ev.get("kind") == "chat" for ev in s.events))
    envs, _ = bus.next(s, 0)
    types = [e["type"] for e in envs]
    assert "user.message" in types
    assert "intent.recognized" in types
    assert "llm.started" in types
    assert "llm.completed" in types
    assert "ai.response" in types
    intent_env = next(e for e in envs if e["type"] == "intent.recognized")
    assert intent_env["payload"]["intent"] == "scan"
    assert intent_env["payload"]["slots"] == {"target": "x"}
    chat_env = next(e for e in envs if e["type"] == "ai.response")
    assert "layers" in chat_env["payload"]
    # conformance §8.3: no emitted type is a reserved-not-emitted type
    assert all(t not in bus.REGISTERED_NOT_EMITTED for t in types)


def test_metrics_record_turns():
    n0 = bus.metrics.turns_started
    c0 = bus.metrics.turns_completed
    s = Session("c_sid6", "http://example.test")
    w = TurnWorker()
    w.submit(s, message="status", intent="status")
    assert wait_for(lambda: any(ev.get("kind") == "chat" for ev in s.events))
    assert bus.metrics.turns_started > n0
    assert bus.metrics.turns_completed > c0
    snap = bus.metrics.snapshot()
    assert "turns_started" in snap and "compactions" in snap
