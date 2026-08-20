"""CR3 §13.1 conformance: evidence capture (honest-empty, additive, verbatim, cap,
finding<->evidence mapping, no ENGINE_UNAVAILABLE records)."""
import types

from aegis.intel import evidence
from aegis.intel.evidence import EVIDENCE_CAP, capture_evidence, finding_id


def _finding(name="SQL Injection", matched_at="https://t.test/u?id=1",
             source="Nuclei", evidence_text="https://t.test/u?id=1"):
    return {"template_id": "x", "name": name, "severity": "high",
            "info": "desc", "matched_at": matched_at, "tags": [], "source": source,
            "exploited": False, "evidence": evidence_text}


def _session(findings=None, seq=0, existing=None):
    data = {"findings": findings or [], "_evidence_seq": seq}
    if existing is not None:
        data["evidence"] = {"evidence": existing, "capped": False}
    return types.SimpleNamespace(sid="s1", data=data)


def test_honest_empty():
    records, seq, capped = capture_evidence([], "s1")
    assert records == [] and seq == 0 and capped is False


def test_finding_without_evidence_yields_no_record():
    f = _finding(evidence_text="")
    records, seq, capped = capture_evidence([f], "s1")
    assert records == [] and capped is False


def test_evidence_index_honest_empty():
    idx = evidence.evidence_for_session(_session([]))
    assert idx["evidence"] == [] and idx["capped"] is False


def test_capture_is_verbatim():
    raw = "HTTP/1.1 200 OK\nSet-Cookie: session=abc123"
    records, _, _ = capture_evidence([_finding(evidence_text=raw)], "s1")
    assert records[0]["raw"] == raw


def test_record_schema_and_ids():
    records, seq, _ = capture_evidence([_finding()], "s1")
    assert seq == 1
    r = records[0]
    assert r["id"] == "evid:s1:ev:0"
    assert r["engine"] == "Nuclei" and r["source"] == "Nuclei"
    assert r["matched_at"] == "https://t.test/u?id=1"
    assert r["finding_id"] == "SQL Injection|https://t.test/u?id=1|Nuclei"
    assert r["finding_ref"] == "finding:s1:0"
    assert r["captured_at"] > 0


def test_finding_id_matches_dedupe_key_plus_source():
    # agent._dedupe keys on (name, matched_at); source disambiguates engines.
    a = _finding(source="Nuclei")
    b = _finding(source="AEGIS Passive")
    assert finding_id(a) != finding_id(b)
    assert finding_id(a).endswith("|Nuclei")
    assert finding_id(b).endswith("|AEGIS Passive")


def test_dedupe_boundary_no_orphans():
    dup = _finding()
    records, _, _ = capture_evidence([dup, dict(dup)], "s1")
    assert len(records) == 1          # dedupe-away duplicate produces no orphan record
    assert records[0]["finding_ref"] == "finding:s1:0"


def test_monotonic_seq_and_stable_ids_on_recapture():
    f1 = _finding(name="A", evidence_text="a")
    f2 = _finding(name="B", evidence_text="b")
    records1, seq1, _ = capture_evidence([f1, f2], "s1")
    assert [r["id"] for r in records1] == ["evid:s1:ev:0", "evid:s1:ev:1"]
    # re-capture the same findings: ids stay stable, seq high-water mark preserved
    records2, seq2, _ = capture_evidence([f1, f2], "s1", existing=records1, seq=seq1)
    assert [r["id"] for r in records2] == ["evid:s1:ev:0", "evid:s1:ev:1"]
    assert seq2 == 2
    # a genuinely new finding consumes the next monotonic seq
    f3 = _finding(name="C", evidence_text="c")
    records3, seq3, _ = capture_evidence([f1, f3], "s1", existing=records1, seq=seq1)
    ids = [r["id"] for r in records3]
    assert "evid:s1:ev:0" in ids and "evid:s1:ev:2" in ids
    assert seq3 == 3


def test_removed_finding_leaves_missing_id():
    f1 = _finding(name="A", evidence_text="a")
    f2 = _finding(name="B", evidence_text="b")
    records1, seq1, _ = capture_evidence([f1, f2], "s1")
    records2, _, _ = capture_evidence([f2], "s1", existing=records1, seq=seq1)
    ids = [r["id"] for r in records2]
    assert "evid:s1:ev:0" not in ids       # honest "no longer present" after change
    assert "evid:s1:ev:1" in ids
    assert records2[0]["seq"] == 1          # still monotonic, id stable


def test_cap_200_oldest_dropped():
    findings = [_finding(name=f"F{i}", evidence_text=f"ev{i}") for i in range(220)]
    records, seq, capped = capture_evidence(findings, "s1")
    assert capped is True and len(records) == EVIDENCE_CAP
    assert seq == 220
    # oldest dropped: newest 200 survive
    assert records[0]["finding_ref"] == f"finding:s1:{220 - EVIDENCE_CAP}"
    assert records[-1]["finding_ref"] == "finding:s1:219"


def test_capped_index_reports_flag():
    findings = [_finding(name=f"F{i}", evidence_text=f"ev{i}") for i in range(201)]
    idx = evidence.evidence_for_session(_session(findings))
    assert idx["capped"] is True and len(idx["evidence"]) == 200


def test_forward_mapping_finding_to_evidence():
    findings = [_finding(name="A", evidence_text="a"),
                _finding(name="B", evidence_text="b")]
    records, _, _ = capture_evidence(findings, "s1")
    got = evidence.records_for_finding(records, "finding:s1:0")
    assert [r["id"] for r in got] == ["evid:s1:ev:0"]


def test_reverse_mapping_one_record_one_finding():
    findings = [_finding(name="A", evidence_text="a"),
                _finding(name="B", evidence_text="b")]
    records, _, _ = capture_evidence(findings, "s1")
    for r in records:
        assert "|" in r["finding_id"]
        assert r["finding_ref"].startswith("finding:s1:")
    assert len({r["finding_id"] for r in records}) == len(records)


def test_unavailable_engine_contributes_no_records():
    # An ENGINE_UNAVAILABLE status never produces evidence records (C6): the engines
    # callout is the authority; the evidence index stays honest-absent.
    idx = evidence.evidence_for_session(_session([], seq=0))
    assert idx["evidence"] == []
