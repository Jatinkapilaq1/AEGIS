"""Intent registry (docs/product/15_COMMAND_SYSTEM.md §3, conversation contract §8).

Single source of truth for intent names, aliases, slot schemas, handler references, and
gates. Names are stable and additive. `kind` is "action" (returns a result synchronously)
or "conversation" (streams an ai.response into the thread). Every intent resolves to a
capability (aegis.capabilities) so callers address capabilities, not modules.
"""
from aegis.capabilities import capability_of
# (intent name, [keyword substrings]) — deterministic, offline, first match wins.
# CR4-B: the `delegate` rule is first so a delegation phrase wins over the intent the
# goal itself would match (e.g. "delegate to recon scan ..." routes to `delegate`).
KEYWORD_RULES = [
    ("delegate", ["delegate to", "delegate this to", "hand off to", "hand this to",
                  "assign to"]),
    ("scan", ["scan", "audit", "assess", "run a check", "check this site", "vulnerability scan",
              "run an assessment", "start an assessment", "do an assessment",
              "perform an assessment"]),
    ("open", ["open session", "open the session", "resume session", "show session"]),
    ("explain", ["explain", "tell me about", "what is this", "what does this", "why is this",
                 "break down", "walk me through this finding", "doctor"]),
    ("report", ["report", "generate a report", "board report", "pdf report", "docx", "excel",
                "export report", "write up"]),
    ("ceo", ["ceo", "executive summary", "board summary", "for executives", "stakeholder"]),
    ("attack_path", ["attack path", "attack chain", "how would an attacker", "chain of attack",
                     "exploitation path"]),
    ("compliance", ["compliance", "soc 2", "soc2", "iso 27001", "iso27001", "gdpr", "controls"]),
    ("verify", ["verify", "re-scan", "re scan", "re-verify", "certificate", "prove it",
                "did the fix work", "did my fix", "fix work"]),
    ("fix", ["fix", "remediate", "what should i fix", "how do i fix", "remediation",
             "fix plan", "patch"]),
    ("status", ["status", "posture", "how is", "what's my risk", "what is my risk", "overview",
                "summary of", "how's my"]),
    ("stop", ["stop", "cancel the scan", "halt", "abort"]),
    ("prefs", ["preference", "default format", "set default", "autopilot", "always pdf",
               "always auto"]),
    ("monitor", ["monitor", "continuous monitoring", "watch this", "drift"]),
    ("plan", ["make a plan", "create a plan", "propose a plan", "step by step",
              "plan to", "plan for", "plan it", "plan the", "plan my", "plan"]),
    ("close", ["close the conversation", "end the conversation", "goodbye", "exit"]),
    ("help", ["help", "what can you do", "commands", "what can i ask"]),
]

# Slash aliases (exact, lowercase). Includes the intent name itself.
SLASH_ALIASES = {
    "scan": "scan", "audit": "scan", "assess": "scan",
    "open": "open", "resume": "open",
    "explain": "explain", "explain3": "explain", "e": "explain",
    "report": "report", "reportpdf": "report", "pdf": "report", "docx": "report",
    "excel": "report", "board": "report",
    "ceo": "ceo", "exec": "ceo",
    "attack_path": "attack_path", "attackpath": "attack_path", "chain": "attack_path",
    "ap": "attack_path",
    "compliance": "compliance", "soc2": "compliance", "iso": "compliance", "gdpr": "compliance",
    "fix": "fix", "remediate": "fix", "fixplan": "fix",
    "verify": "verify", "rescan": "verify", "cert": "verify",
    "status": "status", "posture": "status",
    "stop": "stop", "cancel": "stop", "halt": "stop",
    "prefs": "prefs", "settings": "prefs",
    "monitor": "monitor",
    "plan": "plan",
    "delegate": "delegate",
    "close": "close", "bye": "close",
    "help": "help", "commands": "help", "?": "help",
}

REQUIRED_SLOTS = {
    "scan": ["target"],
}

CONVERSATIONAL_KINDS = ("explain", "status", "help", "attack_path", "compliance", "fix",
                        "verify", "ceo", "monitor", "plan", "delegate")


def intent_names():
    return set(SLASH_ALIASES.values())


def get_intent(name):
    if name not in intent_names():
        return None
    return {
        "name": name,
        "aliases": [a for a, n in SLASH_ALIASES.items() if n == name],
        "requires": REQUIRED_SLOTS.get(name, []),
        "kind": "conversation" if name in CONVERSATIONAL_KINDS else "action",
        "capability": capability_of(name),
    }


def by_alias(token):
    return SLASH_ALIASES.get((token or "").lower())


def validate_registry():
    """Registry integrity: unique canonical names, valid aliases, no empty rules,
    and a capability for every intent (capability registry alignment)."""
    from aegis.capabilities import validate_capabilities
    names = intent_names()
    assert len(names) > 0
    seen = set()
    for name in names:
        meta = get_intent(name)
        assert meta["name"] == name
        assert meta["capability"] is not None, f"intent {name} has no capability"
        for a in meta["aliases"]:
            assert a not in seen, f"duplicate alias {a}"
            seen.add(a)
        assert set(meta["requires"]) <= {"target", "finding", "format", "session_id"}
    for kw_name, _ in KEYWORD_RULES:
        assert kw_name in names, f"keyword rule for unknown intent {kw_name}"
    validate_capabilities(intent_names=names)
    return True
