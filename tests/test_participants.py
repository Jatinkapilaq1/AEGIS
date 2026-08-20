"""CR4-B participant registry tests (participant contract §2, §4, §6, §13 — P-A4, P-A15,
P-A3 structural).

A participant is an identity/provider-metadata record, never a pipeline. The capability
registry owns capability classification (incl. `target_changing`); the TurnWorker owns
execution. This module locks: registry integrity, fail-closed lookup, provider-module
resolution, capability-ownership attribution, feature-flag independence, and flag-off
behavior.
"""
import importlib

import pytest

from config import settings
from aegis.participants import (PARTICIPANTS, get_participant, participant_names,
                                participants, validate_participants)
from aegis.capabilities import (CAPABILITIES, capability_names, is_target_changing,
                                get_capability, validate_capabilities)


# ---- P-A4: registry integrity ----

def test_registry_validates():
    assert validate_participants() is True


def test_builtins_present_and_resolve():
    for pid in ("user", "aegis"):
        rec = get_participant(pid)
        assert rec is not None, pid
        assert rec["id"] == pid
        assert rec["role"] in ("user", "orchestrator", "specialist")
    assert get_participant("user")["role"] == "user"
    assert get_participant("aegis")["role"] == "orchestrator"
    assert get_participant("aegis")["label"]


def test_starter_specialists_resolve():
    for pid in ("recon", "analysis", "compliance"):
        rec = get_participant(pid)
        assert rec is not None, pid
        assert rec["role"] == "specialist"
        assert rec["label"]
        assert rec["capabilities"], pid
        # every listed capability resolves in the capability registry
        for cap in rec["capabilities"]:
            assert cap in capability_names(), f"{pid} lists unknown capability {cap}"


# ---- CR4-C (remediation contract §6, proposal D5/Appendix C): the one approved
# ---- growth of the frozen CR4-B starter set + P-A15 classification ----

def test_remediation_specialist_registered_with_fix_verify():
    rec = get_participant("remediation")
    assert rec is not None
    assert rec["role"] == "specialist"
    assert rec["label"] == "Remediation"
    assert rec["capabilities"] == ["fix", "verify"]
    for cap in rec["capabilities"]:
        assert cap in capability_names()
    assert rec["provider_module"] == "aegis.conversation.response"


def test_remediation_capabilities_keep_authoritative_classification():
    # P-A15: the specialist record owns attribution only - the capability registry
    # still classifies fix (suggestion) and verify (target-changing, R3 gate).
    assert is_target_changing("fix") is False
    assert get_capability("fix")["target_changing"] is False
    assert is_target_changing("verify") is True
    assert get_capability("verify")["target_changing"] is True
    # delegation can never relax this (P-A15)
    rec = get_participant("remediation")
    assert "target_changing" not in rec


def test_remediation_flag_defaults_off_and_independent():
    assert settings.FEATURE_REMEDIATE is False
    # independent of FEATURE_AGENTS/FEATURE_PLAN (proposal D6)
    was_agents = settings.FEATURE_AGENTS
    was_plan = settings.FEATURE_PLAN
    try:
        settings.FEATURE_AGENTS = True
        settings.FEATURE_PLAN = True
        assert settings.FEATURE_REMEDIATE is False
        settings.FEATURE_REMEDIATE = True
        assert settings.FEATURE_REMEDIATE is True
        assert settings.FEATURE_AGENTS is True  # toggling remediate flips no other flag
        assert settings.FEATURE_PLAN is True
    finally:
        settings.FEATURE_REMEDIATE = False
        settings.FEATURE_AGENTS = was_agents
        settings.FEATURE_PLAN = was_plan


def test_remediation_flag_never_touches_autopilot_prefs():
    # Decoupled from prefs.autopilot (D8), like the agents flag
    from aegis.context import ContextResolver
    r = ContextResolver()
    before = r.defaults()
    settings.FEATURE_REMEDIATE = False
    assert r.defaults() == before
    settings.FEATURE_REMEDIATE = True
    assert r.defaults() == before
    settings.FEATURE_REMEDIATE = False


def test_unknown_participant_fails_closed():
    assert get_participant("ghost") is None
    assert get_participant("") is None
    assert get_participant("AEGIS") is None  # case-sensitive


def test_duplicate_ids_rejected(monkeypatch):
    bad = dict(PARTICIPANTS)
    # two records must not resolve to the same id
    bad["analysis"] = dict(PARTICIPANTS["aegis"])  # id "aegis" now duplicated
    monkeypatch.setattr("aegis.participants.PARTICIPANTS", bad)
    with pytest.raises(AssertionError):
        validate_participants()


def test_invalid_role_rejected(monkeypatch):
    bad = dict(PARTICIPANTS)
    bad["user"] = {**bad["user"], "role": "admin"}
    monkeypatch.setattr("aegis.participants.PARTICIPANTS", bad)
    with pytest.raises(AssertionError):
        validate_participants()


def test_unknown_capability_rejected(monkeypatch):
    bad = dict(PARTICIPANTS)
    bad["recon"] = {**bad["recon"], "capabilities": ["teleport"]}
    monkeypatch.setattr("aegis.participants.PARTICIPANTS", bad)
    with pytest.raises(AssertionError):
        validate_participants()


def test_unresolvable_provider_module_fails_closed(monkeypatch):
    bad = dict(PARTICIPANTS)
    bad["analysis"] = {**bad["analysis"],
                       "provider_module": "aegis.does_not_exist"}
    monkeypatch.setattr("aegis.participants.PARTICIPANTS", bad)
    with pytest.raises(ImportError):
        validate_participants()


def test_provider_modules_resolve():
    for pid, rec in PARTICIPANTS.items():
        mod = rec.get("provider_module")
        if mod:
            importlib.import_module(mod)  # must not raise


def test_every_specialist_capability_classified():
    # All specialist capabilities carry an explicit, registry-owned target_changing
    # classification (deterministic and fail-closed).
    for pid in ("recon", "analysis", "compliance"):
        for cap in PARTICIPANTS[pid]["capabilities"]:
            assert isinstance(is_target_changing(cap), bool), (pid, cap)


# ---- P-A15: capability ownership — attribution only ----

def test_registry_owns_target_changing_exclusively():
    # No participant record carries target_changing: the capability registry is the
    # sole owner of the classification (contract §6).
    for rec in participants():
        assert "target_changing" not in rec
        assert "mode" not in rec


def test_participant_record_never_overrides_capability_classification(monkeypatch):
    # Even if a record tried to smuggle target_changing, validation rejects it.
    bad = dict(PARTICIPANTS)
    bad["recon"] = {**bad["recon"], "target_changing": False}
    monkeypatch.setattr("aegis.participants.PARTICIPANTS", bad)
    with pytest.raises(AssertionError):
        validate_participants()


def test_registration_never_changes_capability_classification():
    before = {name: get_capability(name)["target_changing"] for name in capability_names()}
    assert validate_participants() is True
    validate_capabilities()
    after = {name: get_capability(name)["target_changing"] for name in capability_names()}
    assert before == after


def test_specialist_owned_capability_classified_like_any_other():
    # A capability listed by a specialist keeps the same target_changing the registry
    # assigns it — provider registration never relaxes it (P-A15).
    for cap in capability_names():
        expected = bool(CAPABILITIES[cap]["target_changing"])
        assert is_target_changing(cap) == expected, cap
        # compare against the same computation a participant-less capability would get
        assert get_capability(cap)["target_changing"] == expected, cap


# ---- P-A3 structural: registry has no execution machinery ----

def test_registry_is_metadata_only():
    for rec in participants():
        # identity/provider metadata fields only — never a pipeline
        assert set(rec) <= {"id", "role", "label", "provider_module", "capabilities"}
        for v in rec.values():
            assert not callable(v)


def test_participants_module_has_no_execution_imports():
    import aegis.participants as participants_mod
    import inspect
    src = inspect.getsource(participants_mod)
    for banned in ("threading", "subprocess", "asyncio", "queue", "scheduler"):
        assert banned not in src, f"participants module must not reference {banned}"


# ---- §13 flag-off + independence ----

def test_agents_flag_defaults_off_and_independent_of_plan():
    assert settings.FEATURE_AGENTS is False
    # default: both flags off
    was_plan = settings.FEATURE_PLAN
    try:
        settings.FEATURE_PLAN = True
        assert settings.FEATURE_AGENTS is False  # plan does not flip agents
        settings.FEATURE_PLAN = False
        assert settings.FEATURE_AGENTS is False
    finally:
        settings.FEATURE_PLAN = was_plan


def test_agents_flag_never_touches_autopilot_prefs():
    # Decoupled from prefs.autopilot (D8): toggling agents leaves defaults untouched.
    from aegis.context import ContextResolver
    r = ContextResolver()
    before = r.defaults()
    settings.FEATURE_AGENTS = False
    assert r.defaults() == before
    settings.FEATURE_AGENTS = True
    assert r.defaults() == before
    settings.FEATURE_AGENTS = False


def test_flag_off_exposes_no_participant_api(monkeypatch):
    # With the flag off there is no participant endpoint/route surface (404/404-style).
    from fastapi.testclient import TestClient
    from aegis.web.server import app
    was = settings.FEATURE_AGENTS
    settings.FEATURE_AGENTS = False
    try:
        with TestClient(app) as client:
            assert client.get("/api/health").json()["features"]["agents"] is False
            assert client.get("/api/participants").status_code == 404
    finally:
        settings.FEATURE_AGENTS = was
