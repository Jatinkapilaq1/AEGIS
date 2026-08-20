"""CR3 attack graph - a deterministic projection, never AI-authored
(docs/specs/investigation_contract_v1.md §4).

Derived from (1) the deduped verified findings, (2) the LLM-authored attack-path artifact,
and (3) the evidence index. Every element that originates in the LLM artifact is labeled
`hypothesis`; the only way a real finding attaches to a step is the deterministic evidence
match (§4.4), which is `derived`. This module never calls an LLM.

Tier rules (pinned by conformance tests):
  entry       observed (probe-backed) / derived (from scope)
  finding     observed
  step        hypothesis - ALWAYS
  impact      hypothesis (observed only when it is a verified finding node)
  empty       observed (honest-empty)
  chain edges hypothesis - ALWAYS
  evidence    derived (only via the deterministic evidence match)
  entry edges derived (scope containment)
"""
import re

GRAPH_MAX_NODES = 60
GRAPH_MAX_EDGES = 120
MIN_MATCH_LEN = 4

HONESTY = ("Derived by reasoning.graph v1. AI-authored content is labeled hypothesis; "
           "no node or edge is authored by the AI.")
EMPTY_LABEL = "no exploitable vulnerabilities verified by the live engines"

TIERS = ("observed", "derived", "hypothesis")


def build_attack_graph(findings, attack, sid, evidence=None, entry=None,
                       attack_version=0):
    """Deterministic attack graph (§4.4). Pure: same inputs, same output."""
    evidence = evidence or []
    findings = list(findings or [])
    steps = list((attack or {}).get("steps") or [])

    nodes, edges = [], []
    edge_idx = 0
    kind_idx = {}
    tier_counts = {t: 0 for t in TIERS}

    def _node(kind, label, tier, refs=None, severity=None, finding_refs=None):
        nonlocal kind_idx
        kind_idx[kind] = kind_idx.get(kind, 0) + 1
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        n = {
            "id": f"node:{sid}:{kind}:{kind_idx[kind] - 1}",
            "kind": kind,
            "label": label,
            "severity": severity,
            "tier": tier,
            "refs": list(refs or []),
            "findings": list(finding_refs or []),
        }
        nodes.append(n)
        return n

    def _edge(source, target, kind, tier, refs=None):
        nonlocal edge_idx
        e = {
            "id": f"edge:{sid}:{edge_idx}",
            "source": source,
            "target": target,
            "kind": kind,
            "tier": tier,
            "refs": list(refs or []),
            "hypothesis": tier == "hypothesis",
        }
        edges.append(e)
        edge_idx += 1
        return e

    # ---- honest-empty graph (§4.6): the root is a real node, never a bare canvas ----
    if not findings:
        empty = _node("empty", EMPTY_LABEL, "observed")
        return _payload(nodes, edges, empty["id"], sid, attack_version,
                        tier_counts, truncated=False)

    # ---- entry node (§4.4.2): probe-backed -> observed, else derived from scope ----
    entry_label = entry or "target"
    entry_tier = "observed" if str(entry or "").startswith(("http://", "https://")) \
        else "derived"
    entry_node = _node("entry", entry_label, entry_tier, refs=["session:" + sid])

    entry_base = _base_of(entry)

    # ---- findings (§4.4.1): observed; refs point at their evidence records ----
    ev_by_finding = {}
    for r in evidence:
        ev_by_finding.setdefault(r.get("finding_ref"), []).append(r["id"])
    finding_nodes = []
    for i, f in enumerate(findings):
        ref = f"finding:{sid}:{i}"
        n = _node("finding", str(f.get("name") or "Finding"), "observed",
                  refs=[ref] + ev_by_finding.get(ref, []),
                  severity=f.get("severity"), finding_refs=[ref])
        finding_nodes.append(n)
        if entry_base and str(f.get("matched_at") or "").startswith(entry_base):
            _edge(entry_node["id"], n["id"], "entry", "derived", refs=[ref])

    # ---- steps (§4.4.3): hypothesis ALWAYS ----
    step_nodes = []
    for j, s in enumerate(steps):
        n = _node("step", str(s.get("title") or f"Step {j + 1}"), "hypothesis",
                  severity=None)
        step_nodes.append(n)

    # ---- evidence match (§4.4.4): the ONLY finding -> step edge source, derived ----
    for j, s in enumerate(steps):
        text = _step_text(s)
        matched = []
        for i, f in enumerate(findings):
            if _matches(f, text):
                matched.append(i)
        for i in matched:
            fref = f"finding:{sid}:{i}"
            _edge(finding_nodes[i]["id"], step_nodes[j]["id"], "evidence", "derived",
                  refs=[fref] + ev_by_finding.get(fref, []))
        step_nodes[j]["refs"] = ([f"finding:{sid}:{i}" for i in matched]
                                 + [r for i in matched
                                    for r in ev_by_finding.get(f"finding:{sid}:{i}", [])])

    # ---- chain (§4.4.5): step -> next step, hypothesis ALWAYS ----
    for j in range(len(steps) - 1):
        _edge(step_nodes[j]["id"], step_nodes[j + 1]["id"], "chain", "hypothesis")

    # ---- impact (§4.4.6): terminal narrative, hypothesis (observed only if verified) ----
    if steps and (steps[-1].get("impact") or "").strip():
        last = steps[-1]
        impact_text = str(last.get("impact") or "").strip()
        impact_node = _node("impact", impact_text[:160], "hypothesis",
                            refs=[step_nodes[-1]["id"]])
        _edge(step_nodes[-1]["id"], impact_node["id"], "impact", "hypothesis",
              refs=[impact_node["id"]])

    root = entry_node["id"]

    # ---- bounds (§4.6): never draw a partial graph as complete ----
    if len(nodes) > GRAPH_MAX_NODES or len(edges) > GRAPH_MAX_EDGES:
        truncated_nodes = [{"id": entry_node["id"], "kind": "entry",
                            "label": entry_label, "severity": None,
                            "tier": entry_tier, "refs": [], "findings": []}]
        return _payload(truncated_nodes, [], root, sid, attack_version, tier_counts,
                        truncated=True)

    return _payload(nodes, edges, root, sid, attack_version, tier_counts,
                    truncated=False)


def _payload(nodes, edges, root, sid, attack_version, tier_counts, truncated):
    return {
        "nodes": nodes,
        "edges": edges,
        "root": root,
        "truncated": truncated,
        "provenance": {
            "mode": "deterministic",
            "ai_input": [f"data:attack:v{attack_version}"],
            "tier_counts": dict(tier_counts),
            "honesty": HONESTY,
            "truncated": truncated,
        },
        "envelope": None,
    }


def _base_of(url):
    m = re.match(r"^https?://[^/]+", url or "")
    return m.group(0) if m else None


def _step_text(s):
    return " ".join(str(s.get(k) or "") for k in ("title", "action", "why", "example"))


def _matches(f, step_text):
    """Deterministic evidence match (§4.4.4): the finding's `name` or `evidence`
    (length >= 4) appears case-insensitively in the step's title/action/why/example."""
    hay = step_text.lower()
    name = (f.get("name") or "")
    if len(name) >= MIN_MATCH_LEN and name.lower() in hay:
        return True
    ev = (f.get("evidence") or "")
    return len(ev) >= MIN_MATCH_LEN and ev.lower() in hay
