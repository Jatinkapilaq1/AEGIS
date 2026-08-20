"""Interruption manager + thread state machine tests (contract §3/§7, rules R1-R9)."""
import time

from aegis.conversation.interrupt import (TurnQueue, InterruptManager, derive_thread_state,
                                          can_transition, has_open_gate)
from aegis.web.driver import Session


def test_thread_state_derivation_greeting():
    assert derive_thread_state(None) == "greeting"


def test_thread_state_derivation_asking_and_closed():
    s = Session("s1", "http://x.test")
    s._append({"kind": "prompt", "text": "q", "ts": time.time()})
    assert derive_thread_state(s) == "asking"
    s.post_answer("y")
    assert derive_thread_state(s) != "asking"

    s2 = Session("s2", "http://x.test")
    s2.data["closed"] = True
    assert derive_thread_state(s2) == "closed"


def test_thread_state_derivation_running_and_interrupted():
    s = Session("s1", "http://x.test")
    s.state = "running"
    assert derive_thread_state(s) == "running"
    s.data["interrupted"] = True
    assert derive_thread_state(s) == "interrupted"


def test_transition_table_legality():
    assert can_transition("greeting", "bound")
    assert can_transition("bound", "echoed")
    assert can_transition("echoed", "running")
    assert can_transition("running", "interrupted")
    assert can_transition("interrupted", "running")
    assert can_transition("complete", "echoed")
    assert can_transition("complete", "running")
    assert can_transition("complete", "closed")
    assert not can_transition("closed", "running")
    assert not can_transition("greeting", "complete")


def test_turn_queue_fifo_bounded():
    q = TurnQueue("s1", maxlen=3)
    assert q.push({"n": 1}) and q.push({"n": 2}) and q.push({"n": 3})
    assert q.push({"n": 4}) is False  # overflow
    assert q.pop()["n"] == 1
    assert q.pop()["n"] == 2
    assert q.size() == 1


def test_cancel_queued_marks_turns():
    m = InterruptManager()
    s = Session("s1", "http://x.test")
    m.enqueue(s, {"id": 1})
    m.enqueue(s, {"id": 2})
    drained = m.cancel_queued(s, reason="thread canceled")
    assert len(drained) == 2
    assert all(p["canceled"] for p in drained)
    assert m.queue_for("s1").size() == 0


def test_interruption_summary_honest():
    m = InterruptManager()
    s = Session("s1", "http://x.test")
    assert m.interruption_summary(s) is None
    s.data["interrupted"] = True
    s._append({"kind": "warn", "text": "Assessment interrupted at a checkpoint",
               "ts": time.time()})
    summary = m.interruption_summary(s)
    assert summary is not None
    assert "partial" in summary["preserved"]
    assert len(summary["events"]) == 1


def test_gate_wait_blocking():
    s = Session("s1", "http://x.test")
    s._append({"kind": "prompt", "text": "q", "ts": time.time()})
    assert has_open_gate(s) is True
    s.post_answer("a")
    assert has_open_gate(s) is False
