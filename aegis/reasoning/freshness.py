"""CR3 freshness envelope (docs/specs/investigation_contract_v1.md §5).

Snapshot versions are durable per-session monotonic counters
(`session.data["_snapshots"]`), immune to event-log trimming. Every projection carries an
envelope with the versions it was derived from; `state` is computed **on render** against
the latest snapshot versions — it is never stored as a claim. A stale render is never
presented as current.
"""
import time

SNAPSHOT_KEY = "_snapshots"
# Data kinds that bump a durable per-session snapshot version on emission.
SNAPSHOT_KINDS = ("findings", "evidence", "attack", "attack_graph")

# Inputs the evidence index is derived from, and the graph is derived from.
EVIDENCE_INPUTS = ("findings",)
GRAPH_INPUTS = ("findings", "evidence", "attack")

# Partial-derivation reasons (contract §5.2): never confused with "earlier snapshot".
REASON_EVIDENCE_CAPPED = "evidence_capped"
REASON_GRAPH_TRUNCATED = "graph_truncated"
REASON_DERIVED_ON_READ = "derived_on_read"


def bump(session, kind):
    """Increment and return the durable snapshot version for a data kind."""
    snaps = session.data.setdefault(SNAPSHOT_KEY, {})
    snaps[kind] = snaps.get(kind, 0) + 1
    return snaps[kind]


def versions(session):
    """Latest snapshot versions for every tracked kind (0 when never emitted)."""
    snaps = session.data.get(SNAPSHOT_KEY) or {}
    return {k: snaps.get(k, 0) for k in SNAPSHOT_KINDS}


def envelope(snapshot_versions, inputs, derived_at=None):
    """A freshness envelope recording the versions `inputs` were read at."""
    return {
        "derived_at": derived_at or time.time(),
        "snapshot": {k: snapshot_versions.get(k, 0) for k in inputs},
    }


def state_of(envelope, snapshot_versions, partial_reason=None):
    """Freshness state derived against the latest snapshot versions.

    - `partially derived` when a reason is supplied (capped/truncated/derived-on-read) or
      carried on the envelope (`partial_reason`).
    - `earlier snapshot` when any input source has moved past the envelope's snapshot.
    - `current` otherwise. `updating` is a client-side transient overlay (a newer snapshot
      has arrived and the re-derived render is in flight), not a stored state.
    """
    envelope = envelope or {}
    partial_reason = partial_reason or envelope.get("partial_reason")
    if partial_reason:
        return "partially derived"
    snap = envelope.get("snapshot") or {}
    for kind, version in snap.items():
        if version < snapshot_versions.get(kind, 0):
            return "earlier snapshot"
    return "current"


def attach(session, payload, kind, snapshot_inputs, seq=None, partial_reason=None):
    """Attach a freshness envelope to a projection payload.

    Called *after* the source snapshot versions are current (bumps happen when the source
    data is emitted) and *before* `emit_data(kind, payload)` bumps its own version.
    `partial_reason` marks an honest reconstruction (e.g. derived-on-read for a pre-CR3
    session); capped/truncated flags live on the payload itself.
    """
    payload["envelope"] = envelope(versions(session), snapshot_inputs)
    if partial_reason:
        payload["envelope"]["partial_reason"] = partial_reason
    return payload
