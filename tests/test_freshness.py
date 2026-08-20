"""CR3 §13.3 conformance: freshness envelopes and the evidence-changes-after-render flow."""
import pytest

from config import settings
from aegis.reasoning import freshness
from aegis.web.driver import Session


@pytest.fixture(autouse=True)
def _investigate_on():
    """The Session-level projection flow only exists under FEATURE_INVESTIGATE."""
    was = settings.FEATURE_INVESTIGATE
    settings.FEATURE_INVESTIGATE = True
    yield
    settings.FEATURE_INVESTIGATE = was


def _finding(name="SQL Injection", matched_at="https://t.test/u", source="Nuclei",
             evidence_text="sqli"):
    return {"name": name, "severity": "high", "matched_at": matched_at,
            "source": source, "evidence": evidence_text}


def make_session():
    s = Session("fs1", "https://t.test")
    return s


def _graph_envelope(s):
    return (s.data.get("attack_graph") or {}).get("envelope")


def test_emission_bumps_durable_snapshot_versions():
    s = make_session()
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    assert s.data["_snapshots"] == {"findings": 1, "evidence": 1,
                                    "attack": 1, "attack_graph": 1}
    assert "_snapshots" in s.data          # durable, not in the trimmed event log


def test_projections_carry_freshness_envelopes():
    s = make_session()
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    ev = s.data["evidence"]
    gr = s.data["attack_graph"]
    assert "envelope" in ev and "envelope" in gr
    assert ev["envelope"]["snapshot"]["findings"] == 1
    assert gr["envelope"]["snapshot"] == {"findings": 1, "evidence": 1, "attack": 1}
    assert gr["envelope"]["derived_at"] > 0
    # projections reflect the data they were derived from (store-then-derive)
    assert ev["evidence"][0]["raw"] == "sqli"
    assert gr["provenance"]["tier_counts"]["observed"] >= 2


def test_fresh_derive_is_current():
    s = make_session()
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    latest = freshness.versions(s)
    assert freshness.state_of(s.data["evidence"]["envelope"], latest) == "current"
    assert freshness.state_of(_graph_envelope(s), latest) == "current"


def test_evidence_changes_after_render_flow():
    """§5.3: new evidence -> evidence.updated -> attack_graph.updated -> current."""
    s = make_session()
    s.emit_data("findings", [_finding(name="A", evidence_text="a")])
    s.emit_data("attack", {"steps": [{"title": "Exploit A"}]})
    latest = freshness.versions(s)
    assert freshness.state_of(_graph_envelope(s), latest) == "current"

    # 1. new engine output -> findings v2 -> evidence.updated; graph still v1
    s.emit_data("findings", [_finding(name="A", evidence_text="a"),
                             _finding(name="B", evidence_text="b")])
    latest = freshness.versions(s)
    assert latest["findings"] == 2 and latest["evidence"] == 2
    assert s.data["evidence"]["envelope"]["snapshot"]["findings"] == 2
    assert freshness.state_of(s.data["evidence"]["envelope"], latest) == "current"
    # the graph was NOT re-derived with the new evidence -> earlier snapshot
    assert freshness.state_of(_graph_envelope(s), latest) == "earlier snapshot"

    # 2. re-derived graph arrives (attack_graph.updated) -> current again
    s.emit_data("attack", {"steps": [{"title": "Exploit A"}]})
    latest = freshness.versions(s)
    assert _graph_envelope(s)["snapshot"]["evidence"] == 2
    assert freshness.state_of(_graph_envelope(s), latest) == "current"


def test_stale_render_is_never_labeled_current():
    s = make_session()
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    env = _graph_envelope(s)
    stale_versions = {"findings": 9, "evidence": 9, "attack": 1, "attack_graph": 1}
    assert freshness.state_of(env, stale_versions) == "earlier snapshot"


def test_interrupted_path_rederive_returns_to_current():
    s = make_session()
    s.emit_data("findings", [_finding(name="A", evidence_text="a")])
    s.emit_data("attack", {"steps": [{"title": "Exploit A"}]})
    # simulate interruption: newer findings land, no re-derived graph
    s.emit_data("findings", [_finding(name="A", evidence_text="a"),
                             _finding(name="B", evidence_text="b")])
    latest = freshness.versions(s)
    assert freshness.state_of(_graph_envelope(s), latest) == "earlier snapshot"
    # re-derive server-side: same deterministic algorithm, re-emits both projections
    assert s.rederive() is True
    latest = freshness.versions(s)
    assert latest["evidence"] == 3 and latest["attack_graph"] == 2
    assert freshness.state_of(s.data["evidence"]["envelope"], latest) == "current"
    assert freshness.state_of(_graph_envelope(s), latest) == "current"


def test_rederive_emits_events_in_order():
    s = make_session()
    s.emit_data("findings", [_finding(name="A", evidence_text="a")])
    s.emit_data("attack", {"steps": [{"title": "Exploit A"}]})
    n_before = len(s.events)
    s.rederive()
    kinds = [e["kind"] for e in s.events[n_before:]]
    assert kinds == ["data:evidence", "data:attack_graph"]


def test_partially_derived_states():
    envelope = {"derived_at": 1, "snapshot": {"findings": 1}}
    latest = {"findings": 1, "evidence": 1, "attack": 1, "attack_graph": 1}
    assert freshness.state_of(envelope, latest,
                              freshness.REASON_EVIDENCE_CAPPED) == "partially derived"
    assert freshness.state_of(envelope, latest,
                              freshness.REASON_GRAPH_TRUNCATED) == "partially derived"
    assert freshness.state_of(envelope, latest,
                              freshness.REASON_DERIVED_ON_READ) == "partially derived"


def test_updating_is_client_side_not_a_stored_state():
    # "updating" is a transient overlay when a newer snapshot arrived and the re-derived
    # render is in flight; the envelope API never fabricates it.
    envelope = {"derived_at": 1, "snapshot": {"findings": 1}}
    latest = {"findings": 2, "evidence": 2, "attack": 1, "attack_graph": 1}
    assert freshness.state_of(envelope, latest) == "earlier snapshot"


def test_snapshot_versions_survive_trimming():
    s = make_session()
    s.emit_data("findings", [_finding()])
    # trim the event log the way Session._append does (keep only the tail)
    s.events = s.events[-10:]
    assert s.data["_snapshots"]["findings"] == 1
    latest = freshness.versions(s)
    assert freshness.state_of(s.data["evidence"]["envelope"], latest) == "current"


def test_flag_off_is_unchanged_cr2_behavior():
    """AEGIS_FEATURE_INVESTIGATE off: emit_data stays exactly the CR2 path - no derived
    evidence/graph, no snapshot versions, no extra events."""
    was = settings.FEATURE_INVESTIGATE
    settings.FEATURE_INVESTIGATE = False
    try:
        s = make_session()
        s.emit_data("findings", [_finding()])
        assert "evidence" not in s.data and "attack_graph" not in s.data
        assert "_snapshots" not in s.data
        assert [e["kind"] for e in s.events] == ["data:findings"]
    finally:
        settings.FEATURE_INVESTIGATE = was
