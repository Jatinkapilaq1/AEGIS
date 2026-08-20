"""Artifact manifest tests (Architectural Correction #1, Addition #4).

Artifacts are self-describing: id, type, title, summary, origin, version, created_at,
references, permissions, preview, download, render. Legacy records still produce a full
manifest via defaults.
"""
import json

from aegis.artifacts import ArtifactRegistry, ARTIFACT_META


def make_registry(tmp_path):
    return ArtifactRegistry(root=tmp_path)


def test_create_records_manifest_fields(tmp_path):
    reg = make_registry(tmp_path)
    rec = reg.create("s1", "attack_path", {"steps": [{"title": "Footprint"}]},
                     references=["finding:s1:0"])
    assert rec["status"] == "ready"
    assert rec["title"] == ARTIFACT_META["attack_path"]["title"]
    assert rec["origin"] == ARTIFACT_META["attack_path"]["origin"]
    assert rec["references"] == ["finding:s1:0"]


def test_manifest_is_self_describing(tmp_path):
    reg = make_registry(tmp_path)
    reg.create("s1", "compliance_matrix", {"iso27001": 3, "soc2": 2})
    m = reg.manifest("s1:compliance_matrix:v1")
    expected = {"id", "sid", "type", "title", "summary", "origin", "version",
                "created_at", "status", "pinned", "references", "permissions",
                "preview", "download", "render"}
    assert set(m) >= expected
    assert m["type"] == "compliance_matrix"
    assert m["render"] == "matrix"
    assert m["permissions"]["download"] is True
    assert m["download"] == "/api/artifacts/s1:compliance_matrix:v1"
    assert m["preview"]  # derived from the payload
    assert m["origin"]["provider"] == "compliance"


def test_manifest_report_reference_only(tmp_path):
    reg = make_registry(tmp_path)
    reg.create("s1", "report", reference="AEGIS_audit_test.pdf",
               text="Audit report ready for http://x.test.")
    m = reg.manifest("s1:report:v1")
    assert m["render"] == "report"
    assert m["download"] is not None
    assert "ready" in m["preview"] or "Audit report" in m["preview"]


def test_manifest_author_additive_with_default(tmp_path):
    # CR4-B (participant contract §7): manifest gains an additive `author`, default
    # `aegis`, stamped from the producing turn when provided.
    reg = make_registry(tmp_path)
    reg.create("s1", "compliance_matrix", {"iso27001": 3})
    assert reg.manifest("s1:compliance_matrix:v1")["author"] == "aegis"
    reg.create("s1", "attack_path", {"steps": []}, author="analysis")
    assert reg.manifest("s1:attack_path:v1")["author"] == "analysis"


def test_manifest_legacy_record_gets_defaults(tmp_path):
    reg = make_registry(tmp_path)
    reg.create("s1", "fix_plan", {"steps": []})
    # simulate a legacy record with no manifest fields
    with reg._lock:
        rec = reg._data["artifacts"]["s1:fix_plan:v1"]
        rec.pop("title", None)
        rec.pop("summary", None)
        rec.pop("origin", None)
        rec.pop("references", None)
    m = reg.manifest("s1:fix_plan:v1")
    assert m["title"] == ARTIFACT_META["fix_plan"]["title"]
    assert m["summary"] == ARTIFACT_META["fix_plan"]["summary"]
    assert m["origin"] == ARTIFACT_META["fix_plan"]["origin"]
    assert m["references"] == []
    assert m["render"] == "fix_plan"


def test_manifests_all_and_scoped(tmp_path):
    reg = make_registry(tmp_path)
    reg.create("s1", "executive_summary", {"narrative": "Board brief."})
    reg.create("s2", "risk_dashboard", {"score": 42})
    all_m = reg.manifests()
    assert len(all_m) == 2
    only_s1 = reg.manifests(sids=["s1"])
    assert len(only_s1) == 1 and only_s1[0]["sid"] == "s1"


def test_manifest_unknown_returns_none(tmp_path):
    reg = make_registry(tmp_path)
    assert reg.manifest("nope") is None
