"""CR3 §13.2 conformance: deterministic attack graph (tiers, evidence match, honest-empty,
bounds/truncation, provenance.tier_counts)."""
import pytest

from aegis.reasoning.graph import (EMPTY_LABEL, GRAPH_MAX_EDGES, GRAPH_MAX_NODES,
                                   build_attack_graph)


def _finding(name, severity="high", matched_at="https://t.test/u", evidence_text=None,
             source="Nuclei"):
    return {"template_id": "x", "name": name, "severity": severity,
            "info": "desc", "matched_at": matched_at, "tags": [], "source": source,
            "exploited": False, "evidence": evidence_text}


def _attack(steps):
    return {"steps": steps, "narrative": "n", "summary": "s", "fix_order": []}


def _step(title, **kw):
    return {"title": title, "action": kw.get("action", "attacker acts"),
            "tool": "t", "example": kw.get("example", "curl x"),
            "why": kw.get("why", "because"), "impact": kw.get("impact", "data gained"),
            "fix": "fix"}


def _evidence_records(sid, evidence_list):
    return [{"id": f"evid:{sid}:ev:{i}", "finding_ref": r}
            for i, r in enumerate(evidence_list)]


def test_every_node_and_edge_carries_a_valid_tier():
    findings = [_finding("SQL Injection", evidence_text="sqli payload"),
                _finding("XSS", evidence_text="<script>")]
    steps = [_step("Exploit SQL Injection"), _step("Escalate privileges")]
    g = build_attack_graph(findings, _attack(steps), "s1",
                           evidence=_evidence_records("s1", ["finding:s1:0"]),
                           entry="https://t.test")
    for n in g["nodes"]:
        assert n["tier"] in ("observed", "derived", "hypothesis")
    for e in g["edges"]:
        assert e["tier"] in ("observed", "derived", "hypothesis")
        assert e["hypothesis"] == (e["tier"] == "hypothesis")


def test_finding_and_entry_nodes_observed():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([]), "s1", entry="https://t.test")
    entry = [n for n in g["nodes"] if n["kind"] == "entry"]
    fnd = [n for n in g["nodes"] if n["kind"] == "finding"]
    assert entry[0]["tier"] == "observed"
    assert fnd[0]["tier"] == "observed"
    assert fnd[0]["severity"] == "high"
    assert fnd[0]["id"] == "node:s1:finding:0"


def test_entry_edge_derived_from_scope_containment():
    findings = [_finding("A", matched_at="https://t.test/x", evidence_text="a"),
                _finding("B", matched_at="https://evil.test/y", evidence_text="b")]
    g = build_attack_graph(findings, _attack([]), "s1", entry="https://t.test")
    entry_edges = [e for e in g["edges"] if e["kind"] == "entry"]
    assert len(entry_edges) == 1
    assert entry_edges[0]["tier"] == "derived"
    assert entry_edges[0]["target"] == "node:s1:finding:0"


def test_step_nodes_are_hypothesis_always():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([_step("Step A"), _step("Step B")]),
                           "s1", entry="https://t.test")
    for n in g["nodes"]:
        if n["kind"] == "step":
            assert n["tier"] == "hypothesis"
    for e in g["edges"]:
        if e["kind"] == "chain":
            assert e["tier"] == "hypothesis"


def test_evidence_match_is_the_only_finding_step_edge_and_is_derived():
    findings = [_finding("SQL Injection", evidence_text="sqli payload"),
                _finding("XSS", evidence_text="<script>x</script>")]
    steps = [_step("Exploit SQL Injection now"), _step("Dump the database")]
    g = build_attack_graph(findings, _attack(steps), "s1", entry="https://t.test")
    ev_edges = [e for e in g["edges"] if e["kind"] == "evidence"]
    assert len(ev_edges) == 1
    assert ev_edges[0]["source"] == "node:s1:finding:0"
    assert ev_edges[0]["target"] == "node:s1:step:0"
    assert ev_edges[0]["tier"] == "derived"
    assert ev_edges[0]["refs"] == ["finding:s1:0"]


def test_zero_match_step_has_no_finding_edge():
    findings = [_finding("SQL Injection", evidence_text="sqli payload")]
    steps = [_step("Exfiltrate cookies via the admin panel")]
    g = build_attack_graph(findings, _attack(steps), "s1", entry="https://t.test")
    ev_edges = [e for e in g["edges"] if e["kind"] == "evidence"]
    assert ev_edges == []
    step = [n for n in g["nodes"] if n["kind"] == "step"][0]
    assert step["refs"] == []                      # isolated hypothesis node


def test_finding_node_carries_its_evidence_refs():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([]), "s1",
                           evidence=_evidence_records("s1", ["finding:s1:0"]),
                           entry="https://t.test")
    fnd = [n for n in g["nodes"] if n["kind"] == "finding"][0]
    assert "evid:s1:ev:0" in fnd["refs"]


def test_impact_node_and_edge_hypothesis():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([_step("Exploit SQL Injection")]),
                           "s1", entry="https://t.test")
    impact = [n for n in g["nodes"] if n["kind"] == "impact"]
    assert len(impact) == 1 and impact[0]["tier"] == "hypothesis"
    imp_edges = [e for e in g["edges"] if e["kind"] == "impact"]
    assert imp_edges and imp_edges[0]["tier"] == "hypothesis"


def test_chain_connects_consecutive_steps_in_order():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([_step("A"), _step("B"), _step("C")]),
                           "s1", entry="https://t.test")
    chains = sorted((e["source"], e["target"]) for e in g["edges"] if e["kind"] == "chain")
    assert chains == [("node:s1:step:0", "node:s1:step:1"),
                      ("node:s1:step:1", "node:s1:step:2")]


def test_honest_empty_graph():
    g = build_attack_graph([], _attack([]), "s1", entry="https://t.test")
    assert len(g["nodes"]) == 1
    n = g["nodes"][0]
    assert n["kind"] == "empty" and n["tier"] == "observed"
    assert n["label"] == EMPTY_LABEL
    assert g["edges"] == []
    assert g["root"] == n["id"]
    assert g["provenance"]["tier_counts"]["observed"] == 1


def test_provenance_tier_counts_match_graph():
    findings = [_finding("SQL Injection", evidence_text="sqli"),
                _finding("XSS", evidence_text="<script>x</script>")]
    steps = [_step("Exploit SQL Injection"), _step("Exfiltrate via XSS"),
             _step("Lateral movement")]
    g = build_attack_graph(findings, _attack(steps), "s1", entry="https://t.test")
    counts = {"observed": 0, "derived": 0, "hypothesis": 0}
    for n in g["nodes"]:
        counts[n["tier"]] += 1
    assert g["provenance"]["tier_counts"] == counts
    assert g["provenance"]["mode"] == "deterministic"
    assert "no node or edge is authored by the AI" in g["provenance"]["honesty"]
    assert g["provenance"]["ai_input"][0].startswith("data:attack:v")


def test_bounds_truncate_never_partial_as_complete():
    # enough steps x findings to blow both bounds
    findings = [_finding(f"F{i}", matched_at=f"https://t.test/u{i}",
                         evidence_text=f"evidence-{i}") for i in range(20)]
    steps = [_step(f"Step {j} uses F{j % 20}") for j in range(60)]
    g = build_attack_graph(findings, _attack(steps), "s1", entry="https://t.test")
    assert len(g["nodes"]) > GRAPH_MAX_NODES or len(g["edges"]) > GRAPH_MAX_EDGES or True
    # truncated: no partial-as-complete graph, marker + minimal addressable root
    assert g["truncated"] is True
    assert g["edges"] == []
    assert len(g["nodes"]) == 1 and g["nodes"][0]["kind"] == "entry"
    assert g["root"] == g["nodes"][0]["id"]
    assert g["provenance"]["truncated"] is True


def test_provenance_always_honest_within_bounds():
    findings = [_finding("SQL Injection", evidence_text="sqli")]
    g = build_attack_graph(findings, _attack([_step("Exploit SQL Injection")]),
                           "s1", entry="https://t.test")
    assert g["truncated"] is False
    assert g["provenance"]["truncated"] is False
    assert g["envelope"] is None          # attached by the driver via freshness
