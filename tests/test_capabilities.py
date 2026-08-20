"""Capability registry tests (Architectural Correction #1, Addition #1).

Intent addresses capability; capability addresses provider+mode. Callers (router, bus,
API) surface capabilities, never implementation modules.
"""
from aegis.capabilities import (CAPABILITIES, get_capability, capability_names,
                                capability_of, provider_of, providers,
                                validate_capabilities)
from aegis.commands.registry import get_intent, intent_names, validate_registry


def test_registry_shape_and_integrity():
    assert validate_capabilities() is True
    for name, rec in CAPABILITIES.items():
        assert rec["provider"] and rec["mode"]
        assert get_capability(name)["name"] == name


def test_every_intent_has_a_capability():
    validate_registry()
    for intent in intent_names():
        cap = capability_of(intent)
        assert cap in CAPABILITIES
        assert get_intent(intent)["capability"] == cap


def test_provider_of():
    assert provider_of("fix") == "fixes"
    assert provider_of("verify") == "fixes"   # shared provider, distinct modes
    assert get_capability("fix")["mode"] == "generate"
    assert get_capability("verify")["mode"] == "verify"
    assert provider_of("scan") == "driver"


def test_unknown_capability_returns_none():
    assert get_capability("teleport") is None
    assert capability_of("no_such_intent") is None


def test_providers_are_sorted_and_known():
    assert "driver" in providers()
    assert providers() == sorted(providers())
    assert all(any(c["provider"] == p for c in CAPABILITIES.values()) for p in providers())


def test_intent_metadata_carries_capability():
    meta = get_intent("report")
    assert meta["capability"] == "report"
    assert meta["kind"] == "action"
    assert get_intent("explain")["capability"] == "explain"
    assert get_intent("explain")["kind"] == "conversation"
