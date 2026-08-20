"""Capability registry (Architectural Correction #1, Addition #1).

The platform's module-agnostic vocabulary. An intent resolves to a capability; a
capability resolves to a provider + mode. Handlers, the intent router and (in the future)
AI agents address *capabilities*, never implementation modules - so a capability can be
re-hosted onto a different provider without touching its callers.

CR2 keeps a 1:1 intent <-> capability map (each capability is its own registry entry),
but the shape is the extension seam: tomorrow several intents may share one capability,
and a capability may fan out to nested executions / background jobs.
"""
# capability -> {provider, mode, target_changing}
# `target_changing` is the deterministic, fail-closed classification (planning contract
# §2.2): true when the capability performs live activity against the target (scan, verify,
# monitor contact); false when it only derives from stored session data. Decided by the
# provider at registry-definition time, never by the executor, LLM, or user.
CAPABILITIES = {
    "scan":        {"provider": "driver",       "mode": "assess",    "target_changing": True},
    "open":        {"provider": "driver",       "mode": "resume",    "target_changing": False},
    "stop":        {"provider": "execution",    "mode": "control",   "target_changing": False},
    "close":       {"provider": "conversation", "mode": "close",     "target_changing": False},
    "help":        {"provider": "conversation", "mode": "guide",     "target_changing": False},
    "explain":     {"provider": "reasoning",    "mode": "explain",   "target_changing": False},
    "status":      {"provider": "workspace",    "mode": "posture",   "target_changing": False},
    "prefs":       {"provider": "workspace",    "mode": "prefs",     "target_changing": False},
    "report":      {"provider": "reporting",    "mode": "generate",  "target_changing": False},
    "attack_path": {"provider": "attack_path",  "mode": "compute",   "target_changing": False},
    "fix":         {"provider": "fixes",        "mode": "generate",  "target_changing": False},
    "verify":      {"provider": "fixes",        "mode": "verify",    "target_changing": True},
    "compliance":  {"provider": "compliance",   "mode": "map",       "target_changing": False},
    "ceo":         {"provider": "personas",     "mode": "summarize", "target_changing": False},
    "monitor":     {"provider": "monitor",      "mode": "observe",   "target_changing": True},
    "plan":        {"provider": "planning",     "mode": "plan",      "target_changing": False},
    # CR4-B (participant contract §5, D3): `delegate` is a routing/dispatch capability -
    # it performs no live target activity, so target_changing is explicitly False. The
    # delegated capability (the goal) keeps its own registry classification.
    "delegate":    {"provider": "orchestration", "mode": "delegate", "target_changing": False},
}

# intent -> capability (CR2: identity map; kept explicit as the future seam)
CAPABILITY_BY_INTENT = {intent: intent for intent in CAPABILITIES}

# The modules the providers map onto (what the handlers actually call).
PROVIDER_MODULES = {
    "driver": "aegis.web.driver",
    "execution": "aegis.execution",
    "conversation": "aegis.conversation",
    "reasoning": "aegis.conversation.response",
    "workspace": "aegis.context",
    "reporting": "aegis.reporting",
    "attack_path": "aegis.reporting.attack_path",
    "fixes": "aegis.fixes",
    "compliance": "aegis.compliance",
    "personas": "aegis.reporting.personas",
    "monitor": "aegis.monitor",   # future provider
    "planning": "aegis.conversation.plan",
    "orchestration": "aegis.conversation",  # CR4-B: delegation is a normal turn (D3)
}


def get_capability(name):
    """Return the capability record or None.

    The record carries the deterministic `target_changing` classification. Fail-closed:
    an entry without an explicit record (or an unknown capability) reads as True.
    """
    if name not in CAPABILITIES:
        return None
    rec = dict(CAPABILITIES[name])
    rec.setdefault("target_changing", True)
    rec["name"] = name
    return rec


def is_target_changing(name):
    """Registry-driven classification (planning contract §2.2), fail-closed: unknown or
    unclassified capabilities are treated as target-changing."""
    rec = get_capability(name)
    if rec is None:
        return True
    return bool(rec["target_changing"])


def capability_names():
    return set(CAPABILITIES)


def provider_of(name):
    rec = get_capability(name)
    return rec["provider"] if rec else None


def capability_of(intent):
    """The capability an intent addresses (CR2: identity, but resolved centrally)."""
    return CAPABILITY_BY_INTENT.get(intent)


def providers():
    return sorted({c["provider"] for c in CAPABILITIES.values()})


def validate_capabilities(intent_names=None):
    """Registry integrity: every capability resolves, every intent has one, and every
    capability carries an explicit boolean `target_changing` classification."""
    for name, rec in CAPABILITIES.items():
        assert rec.get("provider") and rec.get("mode"), f"incomplete capability {name}"
        assert rec["provider"] in PROVIDER_MODULES, f"unknown provider for {name}"
        assert isinstance(rec.get("target_changing"), bool), \
            f"capability {name} lacks explicit target_changing"
    if intent_names is not None:
        for intent in intent_names:
            assert capability_of(intent) in CAPABILITIES, \
                f"intent {intent} has no capability"
    return True
