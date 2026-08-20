"""CR3 §7 deep-link ref validation, precedence, and resolution (server side).

Ids are validated structurally and never touch the filesystem. Resolution is against a
bound session's own in-memory data; a structurally valid id that no longer exists resolves
to None so the UI can honestly say "no longer present in the latest projection" (§7.5).
"""
import re

SID = r"[A-Za-z0-9_-]{1,64}"
NODE_RE = re.compile(rf"^node:({SID}):(entry|finding|step|impact|empty):(\d+)$")
EVID_RE = re.compile(rf"^evid:({SID}):ev:(\d+)$")
FINDING_RE = re.compile(rf"^finding:({SID}):(\d+)$")
ART_RE = re.compile(rf"^({SID}):({SID}):v(\d+)$")

# Deep-link precedence (§7.3): most specific wins.
PRIORITY = ("node", "evid", "finding", "art")

_KINDS = ("entry", "finding", "step", "impact", "empty")


def parse_node(ref):
    m = NODE_RE.match(ref or "")
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3))


def parse_evid(ref):
    m = EVID_RE.match(ref or "")
    if not m:
        return None
    return m.group(1), int(m.group(2))


def parse_finding(ref):
    m = FINDING_RE.match(ref or "")
    if not m:
        return None
    return m.group(1), int(m.group(2))


def _valid_for(kind, value):
    if kind == "node":
        p = parse_node(value)
        return bool(p and p[1] in _KINDS)
    if kind == "evid":
        return parse_evid(value) is not None
    if kind == "finding":
        return parse_finding(value) is not None
    if kind == "art":
        return bool(ART_RE.match(value or ""))
    return False


def pick_anchor(params):
    """Highest-precedence deep-link anchor present in the query params (§7.3).

    Returns {"kind", "value", "valid"} or None. An invalid (traversal-style) value is
    still reported as the winning anchor so the UI shows "invalid address" instead of
    silently falling through to a lower-precedence param (never silent re-routing).
    """
    for kind in PRIORITY:
        value = (params or {}).get(kind)
        if value:
            return {"kind": kind, "value": value, "valid": _valid_for(kind, value)}
    return None


def resolve_node(session, ref):
    parsed = parse_node(ref)
    if not parsed or parsed[0] != session.sid:
        return None
    nodes = ((session.data.get("attack_graph") or {}) or {}).get("nodes") or []
    for n in nodes:
        if n.get("id") == ref:
            return n
    return None


def resolve_evid(session, ref):
    parsed = parse_evid(ref)
    if not parsed or parsed[0] != session.sid:
        return None
    records = ((session.data.get("evidence") or {}) or {}).get("evidence") or []
    for r in records:
        if r.get("id") == ref:
            return r
    return None


def resolve_finding(session, ref):
    parsed = parse_finding(ref)
    if not parsed or parsed[0] != session.sid:
        return None
    idx = parsed[1]
    findings = session.data.get("findings") or []
    if 0 <= idx < len(findings):
        return findings[idx]
    return None


def refs_for_finding(session, idx):
    """Deep-link refs that deterministically surface one finding's evidence records and
    graph node (§3.5, §6 explain extension, §7). Only ids that exist in the current
    projections are returned; a missing projection yields [] — no fabricated or dangling
    refs. The tier of a returned `node:` id is read from the graph, never from the AI."""
    findings = session.data.get("findings") or []
    if not (0 <= idx < len(findings)):
        return []
    fref = f"finding:{session.sid}:{idx}"
    refs = []
    for r in ((session.data.get("evidence") or {}) or {}).get("evidence") or []:
        if r.get("finding_ref") == fref:
            refs.append(r["id"])
    for n in ((session.data.get("attack_graph") or {}) or {}).get("nodes") or []:
        if fref in (n.get("findings") or []):
            refs.append(n["id"])
    return refs
