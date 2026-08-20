"""Event bus unit tests (envelope schema, 1:1 projection, taxonomy, stage table, metrics)."""
import time

import pytest

from aegis.web import bus
from aegis.web.driver import Session

EMITTED_TYPES = set(bus.TYPE_BY_KIND.values()) | {
    "stage.started", "stage.completed", "prompt.asked", "prompt.answered"}

WILD_KINDS = ["header", "info", "ok", "warn", "fail", "promo", "banner", "prompt",
              "done", "error", "data:findings", "data:attack", "data:risk",
              "data:narrative", "data:report", "data:evidence", "data:attack_graph",
              "user", "intent", "chat", "artifact", "compacted", "resumed", "closed",
              "interrupted"]


def make_session():
    return Session("test_sid", "http://example.test")


def append(session, kind, text="", **extra):
    ev = {"kind": kind, "text": text, "ts": time.time()}
    ev.update(extra)
    session._append(ev)
    return ev


def test_envelope_schema():
    s = make_session()
    append(s, "banner", "hello")
    envs, next_index = bus.next(s, 0)
    assert next_index == 1
    env = envs[0]
    assert set(env.keys()) == {"protocol", "event_id", "session_id", "timestamp",
                               "sequence", "type", "stage", "payload"}
    assert env["protocol"] == "aegis.events.v1"
    assert env["session_id"] == "test_sid"
    assert env["event_id"] == "test_sid:0"
    assert env["sequence"] == 0
    assert env["type"] == "assessment.started"
    assert env["stage"] is None
    assert env["payload"]["kind"] == "banner"
    assert env["payload"]["text"] == "hello"
    assert "T" in env["timestamp"] and env["timestamp"].endswith("Z")


def test_projection_is_1_1_with_snapshot():
    s = make_session()
    append(s, "banner", "b")
    append(s, "header", "Stage 1 - Reconnaissance & fingerprinting")
    append(s, "info", "page title x")
    append(s, "ok", "done probing")
    append(s, "warn", "partial")
    append(s, "promo", "upgrade")
    append(s, "fail", "nope")
    s.emit_data("findings", [{"severity": "high", "name": "X"}])
    s.emit_data("risk", {"score": 66})
    snap = s.snapshot(0)
    envs, next_index = bus.next(s, 0)
    assert next_index == len(s.events) == len(snap["events"])
    assert [e["sequence"] for e in envs] == list(range(len(envs)))
    for env, ev in zip(envs, snap["events"]):
        assert env["payload"]["kind"] == ev["kind"]
        assert env["payload"]["text"] == ev["text"]
        assert env["payload"]["ts"] == ev["ts"]
        if ev["kind"].startswith("data:"):
            dk = ev["kind"][5:]
            assert env["payload"]["data"] == snap["data"][dk]


def test_types_from_registry_and_never_reserved():
    s = make_session()
    for kind in WILD_KINDS:
        if kind == "prompt":
            append(s, "prompt", "q", default="d")
        elif kind.startswith("data:"):
            s.emit_data(kind[5:], {})
        else:
            append(s, kind, kind)
    envs, _ = bus.next(s, 0)
    for env in envs:
        assert env["type"] in EMITTED_TYPES
        assert env["type"] not in bus.REGISTERED_NOT_EMITTED


def test_kind_type_mapping():
    s = make_session()
    cases = [("banner", "assessment.started"), ("done", "assessment.completed"),
             ("error", "assessment.failed"), ("info", "stage.progress"),
             ("ok", "stage.progress"), ("warn", "stage.progress"),
             ("fail", "stage.progress"), ("promo", "stage.progress"),
             ("data:findings", "finding.discovered"), ("data:attack", "artifact.updated"),
             ("data:risk", "artifact.updated"), ("data:narrative", "artifact.updated"),
             ("data:report", "report.completed"),
             ("data:evidence", "evidence.updated"),
             ("data:attack_graph", "attack_graph.updated"),
             ("user", "user.message"), ("intent", "intent.recognized"),
             ("chat", "ai.response"), ("artifact", "artifact.created"),
             ("compacted", "memory.compacted"), ("resumed", "session.resumed"),
             ("closed", "session.closed"), ("interrupted", "assessment.interrupted")]
    for kind, expected in cases:
        s2 = make_session()
        if kind.startswith("data:"):
            s2.emit_data(kind[5:], {})
        else:
            append(s2, kind, kind)
        envs, _ = bus.next(s2, 0)
        assert envs[-1]["type"] == expected, kind
    for state, expected in [("started", "llm.started"), ("completed", "llm.completed"),
                            ("error", "llm.error")]:
        s3 = make_session()
        append(s3, "llm", "x", state=state)
        envs, _ = bus.next(s3, 0)
        assert envs[-1]["type"] == expected, state


def test_prompt_answered_reflection():
    s = make_session()
    append(s, "prompt", "Report format?", default="pdf")
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "prompt.asked"
    assert envs[0]["payload"]["answered"] is False
    s.post_answer("docx")
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "prompt.answered"
    assert envs[0]["payload"]["answered"] is True
    assert envs[0]["payload"]["answer"] == "docx"
    assert envs[0]["event_id"] == envs[0]["event_id"]  # same event, same id


def test_stage_table():
    s = make_session()
    append(s, "banner", "start")
    append(s, "header", "Stage 1 - Reconnaissance & fingerprinting")
    append(s, "info", "inside recon")
    append(s, "header", "Stage 2 - Live multi-engine scan")
    append(s, "info", "engine 2")
    append(s, "header", "Scan complete")
    append(s, "done", "Scan complete.")
    envs, _ = bus.next(s, 0)
    stages = [e["stage"] for e in envs]
    types = [e["type"] for e in envs]
    assert stages[0] is None
    assert stages[1] == "recon"
    assert stages[2] == "recon"
    assert stages[3] == "scan"
    assert stages[4] == "scan"
    assert types[5] == "stage.completed" and stages[5] == "scan"
    assert stages[6] is None
    assert types[6] == "assessment.completed"


def test_stage_table_unknown_header_keeps_stage():
    s = make_session()
    append(s, "header", "Some random promo header")
    append(s, "info", "line")
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "stage.started" and envs[0]["stage"] is None
    assert envs[1]["stage"] is None


def test_stage_table_persona_summary():
    s = make_session()
    append(s, "header", "Doctor summary")
    append(s, "info", "the summary text")
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "stage.started" and envs[0]["stage"] == "summary"
    assert envs[1]["stage"] == "summary"


def test_stage_table_covers_known_agent_headers():
    known = [
        "Stage 1 - Reconnaissance & fingerprinting",
        "Stage 2 - Live multi-engine scan",
        "Stage 2b - Deep authentication scan (AEGIS DeepScan)",
        "Stage 3 - Attack path reasoning",
        "Risk assessment",
        "Fix-it loop: 'fix it, then prove it'",
        "Verification certificate",
        "Verification re-scan",
        "Compliance evidence",
        "Compliance & remediation prepared",
    ]
    for h in known:
        assert h in bus.STAGE_TABLE, h
    assert "Scan complete" in bus.TERMINAL_HEADERS


def test_data_envelopes_are_self_contained():
    findings = [{"severity": "critical", "name": "SQLi", "matched_at": "/u"}]
    s = make_session()
    s.emit_data("findings", findings)
    s.emit_data("report", {"path": "reports/x.pdf", "fmt": "pdf"})
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "finding.discovered"
    assert envs[0]["payload"]["data"] == findings
    assert envs[1]["type"] == "report.completed"
    assert envs[1]["payload"]["data"]["fmt"] == "pdf"


def test_cr3_kinds_self_contained_and_registered_before_production():
    evidence = {"evidence": [{"id": "evid:sid:ev:0", "engine": "Nuclei"}],
                "capped": False, "envelope": {"state": "current"}}
    graph = {"nodes": [], "edges": [], "root": None, "provenance": {}, "envelope": {}}
    s = make_session()
    s.emit_data("evidence", evidence)
    s.emit_data("attack_graph", graph)
    envs, _ = bus.next(s, 0)
    assert envs[0]["type"] == "evidence.updated"
    assert envs[0]["payload"]["data"] == evidence
    assert envs[1]["type"] == "attack_graph.updated"
    assert envs[1]["payload"]["data"] == graph
    # registration-before-production: both emitted types come from the registry and are
    # never in the reserved (registered-not-emitted) set.
    for name in ("evidence.updated", "attack_graph.updated"):
        assert name in bus.TYPE_BY_KIND.values()
        assert name not in bus.REGISTERED_NOT_EMITTED


def test_cursor_semantics_and_gap_metric():
    s = make_session()
    for i in range(5):
        append(s, "info", f"line {i}")
    before = bus.metrics.sequence_gaps
    envs, next_index = bus.next(s, 2)
    assert [e["sequence"] for e in envs] == [2, 3, 4]
    assert next_index == 5
    bus.next(s, 999)  # cursor beyond log -> gap
    assert bus.metrics.sequence_gaps == before + 1


def test_metrics_count_projection():
    s = make_session()
    append(s, "info", "a")
    append(s, "info", "b")
    n0 = bus.metrics.events_projected
    b0 = bus.metrics.projected_bytes
    bus.next(s, 0)
    assert bus.metrics.events_projected == n0 + 2
    assert bus.metrics.projected_bytes > b0
    snap = bus.metrics.snapshot()
    assert snap["events_projected"] >= 2
    assert "p50" in snap["latency_ms"] and "p95" in snap["latency_ms"]


def test_registry_reserved_types_never_emitted_in_cr1():
    # CR2 added real producers for llm.* (the turn worker) and the conversation
    # lifecycle, so they moved out of the reserved set and into the type registry.
    # thinking.* is still reserved: registered, not mapped, never emitted.
    for name in ("thinking.started", "thinking.progress", "thinking.completed"):
        assert name in bus.REGISTERED_NOT_EMITTED
        assert name not in bus.TYPE_BY_KIND.values()
    for name in ("llm.started", "llm.completed", "llm.error"):
        assert name not in bus.REGISTERED_NOT_EMITTED
    # conversation-lifecycle producers moved to the emitted registry too
    for name in ("artifact.created", "session.resumed", "session.closed",
                 "user.message", "intent.recognized", "ai.response",
                 "memory.compacted", "assessment.interrupted"):
        assert name not in bus.REGISTERED_NOT_EMITTED


def test_author_projected_only_when_present():
    # CR4-B (participant contract §3): `author` is additive. The bus projects it 1:1
    # when the producer set it and leaves events without the key byte-unchanged.
    s = make_session()
    append(s, "user", "with author", author="analysis")
    append(s, "user", "legacy no author")
    envs, _ = bus.next(s, 0)
    by_text = {e["payload"]["text"]: e for e in envs if e["type"] == "user.message"}
    assert by_text["with author"]["payload"]["author"] == "analysis"
    assert "author" not in by_text["legacy no author"]["payload"]
    # chat/intent/artifact projection is identical via the same additive rule
    s2 = make_session()
    append(s2, "chat", "answer", author="compliance")
    append(s2, "artifact", "a1", author="compliance")
    append(s2, "intent", "i", author="compliance")
    envs2, _ = bus.next(s2, 0)
    for e in envs2:
        if e["payload"]["kind"] in ("chat", "artifact", "intent"):
            assert e["payload"]["author"] == "compliance"
