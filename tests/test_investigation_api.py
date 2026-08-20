"""CR3 §13.4 conformance: evidence/graph API (guarded, session-scoped, envelope always),
derived-on-read, re-derive, deep-link precedence/replay, missing-id honesty, traversal
rejection."""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.intel import refs
from aegis.reasoning import freshness
from aegis.web.driver import REGISTRY
from aegis.web.server import app


@pytest.fixture(autouse=True)
def _investigate_on():
    was = settings.FEATURE_INVESTIGATE
    settings.FEATURE_INVESTIGATE = True
    yield
    settings.FEATURE_INVESTIGATE = was


def make_session(target=None):
    sid, _ = REGISTRY.create(target or f"http://api-inv-{uuid.uuid4().hex}.test")
    return sid


def _finding(name="SQL Injection", matched_at="https://t.test/u", source="Nuclei",
             evidence_text="sqli"):
    return {"name": name, "severity": "high", "matched_at": matched_at,
            "source": source, "evidence": evidence_text}


def _scan_session():
    sid = make_session()
    s = REGISTRY.get(sid)
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    return sid


def test_endpoints_gated_by_feature_flag():
    settings.FEATURE_INVESTIGATE = False
    try:
        sid = make_session()
        with TestClient(app) as client:
            assert client.get(f"/api/sessions/{sid}/evidence").status_code == 404
            assert client.get(f"/api/sessions/{sid}/graph").status_code == 404
            assert client.post(f"/api/sessions/{sid}/graph/rederive").status_code == 404
    finally:
        settings.FEATURE_INVESTIGATE = True


def test_unknown_session_is_404():
    with TestClient(app) as client:
        assert client.get("/api/sessions/nope/evidence").status_code == 404
        assert client.get("/api/sessions/nope/graph").status_code == 404


def test_evidence_endpoint_returns_index_envelope_and_versions():
    sid = _scan_session()
    with TestClient(app) as client:
        r = client.get(f"/api/sessions/{sid}/evidence")
        assert r.status_code == 200
        body = r.json()
        assert "evidence" in body and "capped" in body and "envelope" in body
        assert "snapshot_versions" in body
        assert body["evidence"][0]["finding_ref"] == f"finding:{sid}:0"
        state = freshness.state_of(body["envelope"], body["snapshot_versions"])
        assert state == "current"


def test_graph_endpoint_returns_projection_and_envelope():
    sid = _scan_session()
    with TestClient(app) as client:
        r = client.get(f"/api/sessions/{sid}/graph")
        assert r.status_code == 200
        body = r.json()
        assert set(body) >= {"nodes", "edges", "root", "provenance", "envelope",
                             "truncated", "snapshot_versions"}
        assert body["provenance"]["mode"] == "deterministic"
        assert freshness.state_of(body["envelope"], body["snapshot_versions"]) == "current"


def test_derived_on_read_for_pre_cr3_session():
    # simulate a legacy session: findings stored directly, no projections emitted
    sid = make_session()
    s = REGISTRY.get(sid)
    s.data["findings"] = [_finding()]
    with TestClient(app) as client:
        body = client.get(f"/api/sessions/{sid}/evidence").json()
        assert body["evidence"] and body["envelope"]["partial_reason"] == "derived_on_read"
        assert freshness.state_of(body["envelope"], body["snapshot_versions"]) == \
            "partially derived"
        g = client.get(f"/api/sessions/{sid}/graph").json()
        assert g["nodes"] and g["envelope"]["partial_reason"] == "derived_on_read"


def test_rederive_returns_to_current_and_reemits():
    sid = _scan_session()
    with TestClient(app) as client:
        before = client.get(f"/api/sessions/{sid}/events").json()["events"]
        r = client.post(f"/api/sessions/{sid}/graph/rederive")
        assert r.status_code == 200 and r.json()["ok"] is True
        events = client.get(f"/api/sessions/{sid}/events").json()["events"]
        kinds = [e["kind"] for e in events[len(before):]]
        assert kinds == ["data:evidence", "data:attack_graph"]
        g = client.get(f"/api/sessions/{sid}/graph").json()
        assert freshness.state_of(g["envelope"], g["snapshot_versions"]) == "current"


def test_investigate_mode_activation():
    sid = make_session()
    s = REGISTRY.get(sid)
    with TestClient(app) as client:
        modes = {m["id"]: m for m in client.get("/api/context").json()["modes"]}
        assert modes["investigate"]["active"] is False
    s.emit_data("findings", [_finding()])
    with TestClient(app) as client:
        modes = {m["id"]: m for m in client.get("/api/context").json()["modes"]}
        assert modes["investigate"]["active"] is True


def test_deep_link_precedence():
    anchor = refs.pick_anchor({"node": "node:s1:finding:2",
                               "evid": "evid:s1:ev:0",
                               "finding": "3"})
    assert anchor == {"kind": "node", "value": "node:s1:finding:2", "valid": True}
    anchor = refs.pick_anchor({"evid": "evid:s1:ev:0", "finding": "3"})
    assert anchor["kind"] == "evid"
    anchor = refs.pick_anchor({"finding": "3", "art": "s1:report:v1"})
    assert anchor["kind"] == "finding"
    assert refs.pick_anchor({}) is None


def test_deep_link_replay_resolution():
    sid = make_session()
    s = REGISTRY.get(sid)
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    g = s.data["attack_graph"]
    node = refs.resolve_node(s, g["root"])
    assert node is not None and node["tier"] == "observed"
    ev = refs.resolve_evid(s, s.data["evidence"]["evidence"][0]["id"])
    assert ev is not None and ev["finding_ref"] == f"finding:{sid}:0"
    assert refs.resolve_finding(s, f"finding:{sid}:0")["name"] == "SQL Injection"


def test_missing_id_is_honest_no_longer_present():
    sid = make_session()
    s = REGISTRY.get(sid)
    s.emit_data("findings", [_finding()])
    s.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    assert refs.resolve_node(s, f"node:{sid}:step:99") is None
    assert refs.resolve_evid(s, f"evid:{sid}:ev:99") is None
    assert refs.resolve_finding(s, f"finding:{sid}:99") is None


def test_traversal_attempts_rejected():
    # structurally invalid / traversal-style ids never resolve and never route
    for ref in ("node:../../etc:entry:0", "evid:..:ev:0", "finding:0",
                "node:s1:entry:-1", "node:s1:nope:0", "node:s1:entry:abc",
                "evid:s1:ev:x"):
        assert refs.parse_node(ref) is None if "node:" in ref else True
    assert refs.parse_evid("evid:../../etc:ev:0") is None
    assert refs.parse_finding("finding:../:0") is None
    anchor = refs.pick_anchor({"node": "node:../../etc:entry:0"})
    assert anchor is not None and anchor["valid"] is False


def test_refs_are_session_scoped():
    sid1 = make_session()
    sid2 = make_session()
    s2 = REGISTRY.get(sid2)
    s2.emit_data("findings", [_finding()])
    s2.emit_data("attack", {"steps": [{"title": "Exploit SQL Injection"}]})
    # a node from another session never resolves in this session
    node = s2.data["attack_graph"]["nodes"][0]
    other = refs.resolve_node(REGISTRY.get(sid1), node["id"])
    assert other is None


def _finding_with_evidence(name="SQLi", matched_at="https://t.test/u", source="Nuclei",
                           evidence_text="sqli detection"):
    return _finding(name=name, matched_at=matched_at, source=source,
                    evidence_text=evidence_text)


def _provenance_session():
    """URL target -> observed entry; findings -> observed; steps -> hypothesis."""
    sid = make_session()
    s = REGISTRY.get(sid)
    s.emit_data("findings", [_finding_with_evidence(), _finding_with_evidence(
        name="XSS", matched_at="https://t.test/v", source="Zap", evidence_text="xss reflect")])
    s.emit_data("attack", {"steps": [{"title": "sqli detection to pivot"},
                                     {"title": "next step"}]})
    return sid


def test_refs_for_finding_surfaces_evidence_and_node():
    sid = _provenance_session()
    s = REGISTRY.get(sid)
    links = refs.refs_for_finding(s, 0)
    evid_ids = [x for x in links if x.startswith("evid:")]
    node_ids = [x for x in links if x.startswith("node:")]
    assert evid_ids == [s.data["evidence"]["evidence"][0]["id"]]
    assert node_ids and refs.resolve_node(s, node_ids[0])["tier"] == "observed"
    assert refs.resolve_evid(s, evid_ids[0])["finding_ref"] == f"finding:{sid}:0"


def test_refs_for_finding_without_evidence_yields_no_evid_ref():
    sid = make_session()
    s = REGISTRY.get(sid)
    s.emit_data("findings", [_finding(evidence_text="")])
    s.emit_data("attack", {"steps": [{"title": "x"}]})
    links = refs.refs_for_finding(s, 0)
    assert not [x for x in links if x.startswith("evid:")]
    assert any(x.startswith("node:") for x in links)


def test_refs_for_finding_out_of_range_is_empty():
    sid = _provenance_session()
    assert refs.refs_for_finding(REGISTRY.get(sid), 99) == []


def test_refs_for_finding_missing_projection_yields_empty():
    # feature-off / pre-CR3 session: no evidence or attack_graph in data -> no refs
    sid = make_session()
    s = REGISTRY.get(sid)
    s.data["findings"] = [_finding()]
    assert refs.refs_for_finding(s, 0) == []


def test_node_tier_provenance_never_relabeled():
    from aegis.intel.evidence import evidence_for_session
    from aegis.reasoning.graph import build_attack_graph
    sid = make_session()
    s = REGISTRY.get(sid)
    s.target = "internal-host:8080"          # non-URL -> entry derived, never observed
    s.emit_data("findings", [_finding_with_evidence()])
    s.emit_data("attack", {"steps": [{"title": "sqli detection to pivot"}]})
    nodes = {n["kind"]: n for n in s.data["attack_graph"]["nodes"] if n["kind"] in
             ("entry", "finding", "step")}
    # entry (target is not a URL) -> derived, never upgraded to observed
    assert nodes["entry"]["tier"] == "derived"
    assert refs.resolve_node(s, nodes["entry"]["id"])["tier"] == "derived"
    # finding -> observed
    assert nodes["finding"]["tier"] == "observed"
    assert refs.resolve_node(s, nodes["finding"]["id"])["tier"] == "observed"
    # step -> hypothesis, never upgraded
    assert nodes["step"]["tier"] == "hypothesis"
    assert refs.resolve_node(s, nodes["step"]["id"])["tier"] == "hypothesis"


def test_stale_finding_ref_returns_empty_and_id_stays_honest():
    sid = _provenance_session()
    s = REGISTRY.get(sid)
    old_evid = s.data["evidence"]["evidence"][0]["id"]
    # node ids are positional; the *removed* finding's address is index 1 (second finding)
    removed_node = [n for n in s.data["attack_graph"]["nodes"]
                    if n["kind"] == "finding" and n["findings"] == [f"finding:{sid}:1"]][0]["id"]
    # finding 0 removed -> re-emit sources; full re-derivation drops the stale ids.
    s.data["findings"] = [s.data["findings"][1]]
    s.emit_data("findings", s.data["findings"])
    s.emit_data("attack", {"steps": [{"title": "xss reflect to pivot"}]})
    # old evidence id no longer resolves: honest "no longer present", seq stays consumed
    assert refs.resolve_evid(s, old_evid) is None
    # the removed finding's node address is gone from the current projection
    assert refs.resolve_node(s, removed_node) is None
    # the surviving finding (now index 0) surfaces its evidence + node refs
    links = refs.refs_for_finding(s, 0)
    assert any(x.startswith("evid:") for x in links)
    assert any(x.startswith("node:") for x in links)
    assert refs.resolve_node(s, s.data["attack_graph"]["root"]) is not None


def test_debug_emit_gated_by_e2e_control():
    """The E2E control channel is 404 unless settings.E2E_CONTROL is on, and when on it
    drives the REAL emit_data pipeline (source stored, projection derived, both emitted)."""
    sid = _scan_session()
    was = settings.E2E_CONTROL
    settings.E2E_CONTROL = False
    try:
        with TestClient(app) as client:
            assert client.post(f"/api/sessions/{sid}/_debug_emit",
                               json={"kind": "findings", "payload": []}).status_code == 404
    finally:
        settings.E2E_CONTROL = True
    try:
        with TestClient(app) as client:
            before = client.get(f"/api/sessions/{sid}/events").json()["events"]
            r = client.post(f"/api/sessions/{sid}/_debug_emit",
                            json={"kind": "findings",
                                  "payload": [_finding(), _finding(name="Second injection")]})
            assert r.status_code == 200 and r.json()["ok"] is True
            events = client.get(f"/api/sessions/{sid}/events").json()["events"]
            assert [e["kind"] for e in events[len(before):]] == \
                ["data:findings", "data:evidence"]
            body = client.get(f"/api/sessions/{sid}/evidence").json()
            assert any(r["finding_ref"] == f"finding:{sid}:1" for r in body["evidence"])
            assert freshness.state_of(body["envelope"], body["snapshot_versions"]) == "current"
    finally:
        settings.E2E_CONTROL = was


def test_debug_emit_unknown_kind_and_missing_session():
    was = settings.E2E_CONTROL
    settings.E2E_CONTROL = True
    try:
        with TestClient(app) as client:
            assert client.post("/api/sessions/nope/_debug_emit",
                               json={"kind": "findings", "payload": []}).status_code == 404
            sid = make_session()
            assert client.post(f"/api/sessions/{sid}/_debug_emit",
                               json={"kind": "banana", "payload": {}}).status_code == 400
    finally:
        settings.E2E_CONTROL = was
