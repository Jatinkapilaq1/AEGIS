"""Conversation memory tests (contract §6): bounded prompt, deterministic compaction."""
import time

from aegis.conversation import memory
from aegis.web.driver import Session

MAX_RAW_TURNS = memory.MAX_RAW_TURNS
COMPACT_THRESHOLD = memory.COMPACT_THRESHOLD


def make_session():
    return Session("mem_sid", "http://example.test")


def test_digest_bounded_and_indexed():
    s = make_session()
    s.data["findings"] = [{"severity": "high", "name": f"F{i}", "matched_at": "u",
                           "info": "x"} for i in range(20)]
    d = memory.build_digest(s)
    assert len(d) <= memory.MAX_DIGEST_LINES
    assert d[0].startswith("[0]")


def test_last_raw_turns_bounded():
    s = make_session()
    for i in range(30):
        s._append({"kind": "user" if i % 2 == 0 else "chat", "text": f"m{i}",
                   "ts": time.time()})
    turns = memory.last_raw_turns(s, n=MAX_RAW_TURNS)
    assert len(turns) == MAX_RAW_TURNS
    assert turns[-1]["text"] == "m29"


def test_compaction_threshold_and_determinism():
    s = make_session()
    for i in range(COMPACT_THRESHOLD + 1):
        s._append({"kind": "user", "text": f"message number {i}", "ts": time.time()})
    assert memory.rolling_summary(s) is None
    ev = memory.compact(s)
    assert ev is not None
    assert ev["kind"] == "compacted"
    assert "compacted" in ev["text"]
    assert memory.rolling_summary(s) == ev["text"]
    # second compact does nothing (now below threshold)
    assert memory.compact(s) is None


def test_no_compaction_below_threshold():
    s = make_session()
    for i in range(MAX_RAW_TURNS):
        s._append({"kind": "user", "text": f"m{i}", "ts": time.time()})
    assert memory.compact(s) is None


def test_prompt_context_is_bounded():
    s = make_session()
    s.data["findings"] = [{"severity": "low", "name": "F", "matched_at": "u", "info": "i"}]
    for i in range(50):
        s._append({"kind": "user", "text": f"long message content {i}" * 5,
                   "ts": time.time()})
    ctx = memory.build_prompt_context(s, None, message="hi")
    assert ctx["tokens"] <= memory.MAX_PROMPT_TOKENS
    # summary carries the compacted content, not the raw transcript
    memory.compact(s)
    ctx2 = memory.build_prompt_context(s, None, message="hi")
    assert "compact" in (ctx2["summary"] or "")
    assert len(ctx2["turns"]) <= MAX_RAW_TURNS


def test_llm_metadata_is_not_a_message():
    s = make_session()
    s._append({"kind": "llm", "state": "started", "ts": time.time()})
    s._append({"kind": "user", "text": "hi", "ts": time.time()})
    s._append({"kind": "llm", "state": "completed", "ts": time.time()})
    turns = memory.last_raw_turns(s)
    assert [t["text"] for t in turns] == ["hi"]
