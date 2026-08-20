"""CR3 evidence capture at the engine-result normalization boundary
(docs/specs/investigation_contract_v1.md §3).

Evidence records are created **only** here - the same boundary where agent._dedupe and
ui.emit_data("findings", ...) operate. Records are captured verbatim from each finding's
`evidence` field; a finding with no machine evidence yields no record (honest-empty).
The AI never creates, edits, or summarizes an evidence record.
"""
import time

EVIDENCE_CAP = 200
RAW_CAP = 1000


def finding_id(f):
    """Stable finding key built from the exact fields agent._dedupe dedupes on
    (`name`, `matched_at`) plus `source`, so a finding that survives dedupe has a unique,
    deterministic id and distinct engines never collide (§3.2)."""
    return f"{f.get('name')}|{f.get('matched_at')}|{f.get('source')}"


def _evidence_of(f):
    """The machine-evidence string of a finding, or None (no evidence record)."""
    raw = f.get("evidence")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def capture_evidence(findings, sid, existing=None, seq=0):
    """Build the evidence records for the deduped findings list.

    - `existing`: previously captured records for the session, keyed by finding_id so a
      re-captured finding keeps its stable `evid:{sid}:ev:{seq}` id (monotonic seq is
      consumed only by genuinely new records - "stable once captured", §3.2).
    - Records are dropped with their findings; their seq numbers stay consumed so a
      removed record's deep link honestly reads "no longer present" (§7.5).

    Returns `(records, seq_used, capped)` - pure, no session access.
    """
    by_id = {r.get("finding_id"): r for r in (existing or [])}
    records = []
    seen = set()
    for i, f in enumerate(findings):
        raw = _evidence_of(f)
        if raw is None:
            continue
        fid = finding_id(f)
        if fid in seen:                      # dedupe-away duplicate -> no orphan record
            continue
        seen.add(fid)
        rec = by_id.get(fid)
        if rec is None:
            rec = {
                "id": f"evid:{sid}:ev:{seq}",
                "seq": seq,
                "engine": f.get("source"),
                "source": f.get("source"),
                "matched_at": f.get("matched_at"),
                "raw": raw[:RAW_CAP],
                "captured_at": time.time(),
                "finding_id": fid,
                "finding_ref": f"finding:{sid}:{i}",
            }
            seq += 1
        else:
            rec = {**rec,
                   "matched_at": f.get("matched_at"),
                   "finding_ref": f"finding:{sid}:{i}"}
        records.append(rec)
    records.sort(key=lambda r: r.get("seq", 0))
    capped = len(records) > EVIDENCE_CAP
    if capped:
        records = records[-EVIDENCE_CAP:]
    return records, seq, capped


def evidence_for_session(session):
    """The full evidence index for a session (records + capped flag). Envelope is attached
    by the caller (aegis.reasoning.freshness) before storage, so the index records the
    snapshot versions it was derived from."""
    findings = session.data.get("findings") or []
    existing = ((session.data.get("evidence") or {}) or {}).get("evidence") or []
    seq = int(session.data.get("_evidence_seq") or 0)
    records, seq_used, capped = capture_evidence(findings, session.sid, existing, seq)
    session.data["_evidence_seq"] = seq_used
    return {"evidence": records, "capped": capped}


def records_for_finding(evidence, finding_ref):
    """Forward mapping (§3.5): the evidence records attached to one finding ref."""
    return [r for r in (evidence or []) if r.get("finding_ref") == finding_ref]
