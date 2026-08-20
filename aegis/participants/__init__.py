"""Participant registry (CR4-B, docs/specs/participant_contract_v1.md §2/§6).

A participant is an **identity, not a pipeline** (§1.1): a registry record
`{id, role, label, provider_module?, capabilities[]}` that attributes turns and
artifacts on the existing surfaces. There is no second execution system (§4) —
participants only act when delegated, through the existing handler/TurnWorker path.

Records:
- `user`        — the human; capabilities = the human's existing capabilities.
- `aegis`       — today's orchestrator; capabilities = today's full set.
- `recon`       — starter specialist: reconnaissance intents.
- `analysis`    — starter specialist: analysis/evidence intents.
- `compliance`  — starter specialist: compliance-mapping intents.
- `remediation` — CR4-C specialist (docs/specs/remediation_contract_v1.md §6, proposal
  D5/Appendix C): owns the fix-it → prove-it loop. This record is the ONE authorized
  growth of the frozen CR4-B starter set. Capability-record enforced; `fix` stays
  target_changing False and `verify` stays target_changing True (P-A15); inert until
  delegated. With AEGIS_FEATURE_REMEDIATE off the record is inert (flag-off, §13).

Fail-closed: `get_participant` returns the record or **None** (denied, never
defaulted to granted). Startup validation mirrors `validate_capabilities` and is an
integrity test: invalid id, unknown role, unknown capability name, duplicate id, or a
participant without a resolvable provider module is a hard failure.
"""
import importlib
import re

from aegis.capabilities import capability_names

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
ROLES = ("user", "orchestrator", "specialist")

# id -> record. `provider_module` is absent for `user` (human side has no provider).
PARTICIPANTS = {
    "user": {
        "id": "user",
        "role": "user",
        "label": "User",
        "capabilities": sorted(capability_names()),
    },
    "aegis": {
        "id": "aegis",
        "role": "orchestrator",
        "label": "AEGIS",
        "provider_module": "aegis.conversation",
        "capabilities": sorted(capability_names()),
    },
    "recon": {
        "id": "recon",
        "role": "specialist",
        "label": "Recon specialist",
        "provider_module": "aegis.conversation.response",
        "capabilities": ["scan", "open", "status", "monitor"],
    },
    "analysis": {
        "id": "analysis",
        "role": "specialist",
        "label": "Analysis specialist",
        "provider_module": "aegis.conversation.response",
        "capabilities": ["explain", "attack_path", "fix", "verify", "ceo"],
    },
    "compliance": {
        "id": "compliance",
        "role": "specialist",
        "label": "Compliance specialist",
        "provider_module": "aegis.conversation.response",
        "capabilities": ["compliance", "report", "status"],
    },
    # CR4-C (remediation contract §6, proposal D5/Appendix C): the one approved growth
    # of the frozen CR4-B starter set. fix (target_changing False) + verify
    # (target_changing True) — classification owned by the capability registry, P-A15.
    "remediation": {
        "id": "remediation",
        "role": "specialist",
        "label": "Remediation",
        "provider_module": "aegis.conversation.response",
        "capabilities": ["fix", "verify"],
    },
}


def get_participant(pid):
    """Fail-closed lookup: the record or None (unknown participant ⇒ denied)."""
    rec = PARTICIPANTS.get(pid)
    return dict(rec) if rec else None


def participant_names():
    return set(PARTICIPANTS)


def participants():
    return [dict(rec) for rec in PARTICIPANTS.values()]


def validate_participants():
    """Registry integrity (contract §2, §6). Hard failure on any invalid record.

    Also locks P-A15: participant capability ownership is attribution only — a
    participant's record carries no `target_changing` override, and every listed
    capability resolves in the capability registry whose classification is unchanged.
    """
    names = capability_names()
    seen = set()
    for pid, rec in PARTICIPANTS.items():
        assert ID_PATTERN.match(pid), f"invalid participant id: {pid}"
        assert rec.get("id") == pid, f"record id {rec.get('id')!r} != key {pid!r}"
        assert rec["role"] in ROLES, f"unknown role for {pid}: {rec['role']}"
        assert rec.get("label"), f"participant {pid} lacks a label"
        assert pid not in seen, f"duplicate participant id: {pid}"
        seen.add(pid)
        caps = rec.get("capabilities") or []
        assert caps, f"participant {pid} has no capabilities"
        assert len(set(caps)) == len(caps), f"duplicate capability in {pid}"
        for cap in caps:
            assert cap in names, f"participant {pid} lists unknown capability {cap}"
        # participant records never declare target_changing (P-A15: ownership is
        # attribution; the capability registry owns the classification)
        assert "target_changing" not in rec, f"{pid} must not override target_changing"
        if rec.get("provider_module"):
            importlib.import_module(rec["provider_module"])
    return True
