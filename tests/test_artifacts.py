"""Artifact registry tests (proposal §5.5, docs/product/19)."""
import json
import tempfile
from pathlib import Path

from aegis.artifacts import ArtifactRegistry, artifact_id


def make_registry():
    tmp = tempfile.mkdtemp()
    return ArtifactRegistry(Path(tmp))


def test_lifecycle_and_versions():
    reg = make_registry()
    a1 = reg.create("s1", "attack_path", {"steps": []})
    a2 = reg.create("s1", "attack_path", {"steps": [1]})
    assert a1["version"] == 1 and a1["status"] == "ready"
    assert a2["version"] == 2
    assert reg.latest("s1", "attack_path")["version"] == 2
    assert reg.load_payload(a1["id"]) == {"steps": []}
    assert reg.load_payload(a2["id"]) == {"steps": [1]}


def test_unknown_type_rejected():
    reg = make_registry()
    try:
        reg.start("s1", "nope")
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_reference_artifacts_not_copied():
    reg = make_registry()
    ref = reg.create("s1", "report", reference="C:/nope/AEGIS_audit_2026.pdf", text="hi")
    assert ref["reference"] == "C:/nope/AEGIS_audit_2026.pdf"
    loaded = reg.load_payload(ref["id"])
    assert loaded["reference"] == "C:/nope/AEGIS_audit_2026.pdf"


def test_pinning_exempts_retention_prune():
    reg = make_registry()
    reg._data["artifacts"] = {}
    ids = [reg.create("s1", "risk_dashboard", {"n": i})["id"] for i in range(8)]
    reg.pin(ids[0])
    dropped = reg.prune("s1")
    assert ids[0] not in dropped  # pinned survives
    assert "s1" in [a["sid"] for a in reg.list_for("s1")]
    # only pinned + last RETENTION kept
    assert len(reg.list_for("s1")) <= 6


def test_serve_path_traversal_guarded():
    reg = make_registry()
    reg.create("s1", "attack_path", {"ok": 1})
    # tamper with the record to try escaping the root
    aid = artifact_id("s1", "attack_path", 1)
    rec = reg._data["artifacts"][aid]
    rec["type"] = "../../evil"
    reg._save()
    assert reg.serve_path(aid) is None
    rec["type"] = "attack_path"
    reg._save()
    assert reg.serve_path(aid) is not None


def test_resolve_ref():
    reg = make_registry()
    a = reg.create("s1", "fix_plan", {"steps": []})
    assert reg.resolve_ref("s1", f"artifact:{a['id']}")["id"] == a["id"]
    assert reg.resolve_ref("s1", "attack_path:v1") is None
    b = reg.create("s1", "attack_path", {"steps": []})
    assert reg.resolve_ref("s1", "attack_path:v1")["id"] == b["id"]
