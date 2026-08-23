"""Intent router (proposal §5.6/§5.7, conversation contract §8, docs/product/15 §3).

Every turn - natural language, /slash commands, the command palette - converges on the
router. Classification order (contract §8): slash exact -> keyword rules -> LLM fallback
constrained to the registry; unknowns degrade to `explain`. Authorization is the legal gate
plus the empty-target block: nothing is scanned without an explicit, sanctioned target.
One clarification max for missing slots; handlers call the SAME functions/routes the classic
buttons call (parity, proposal §11).
"""
import re
import time

from config import settings
from aegis.commands import registry
from aegis.commands.handlers import HANDLERS, Services
from aegis.context import Context
from aegis.conversation.response import ResponseBuilder
from aegis.reasoning.llm import LLM

LLM_CLASSIFY_SYSTEM = (
    "You are an intent classifier for a security assessment agent. Reply with exactly one "
    "intent name chosen from this list: {names}. Reply with the intent name only, nothing "
    "else."
)

_ACTIONS = ("scan", "open", "report", "stop", "prefs", "close")

# Pre-session conversational greetings / general questions that must never be routed
# to intent classification (where the LLM may return "scan" for short inputs like "hi").
_GREETING_PATTERNS = re.compile(
    r"^\s*(hi+|hello|hey|howdy|yo+|greetings|sup|what's up|thanks|thank you|thank"
    r"|who are you|what can you (do|help)|how (does|do) (aegis|this work|you work)"
    r"|can you help|what do you (do|think|mean)|tell me about yourself"
    r"|what is aegis|how does aegis work"
    r"|\?+\s*)\s*$",
    re.IGNORECASE,
)

# Pre-compiled keyword patterns: single words use \b word-boundary matching to avoid
# false positives (e.g. "assess" inside "assessment"), multi-word phrases use substring
# matching (specific enough to not need boundaries).
_KW_PATTERNS = []
for _rule_name, _keywords in registry.KEYWORD_RULES:
    _pats = []
    for _kw in _keywords:
        if " " not in _kw:
            _pats.append(re.compile(r"\b" + re.escape(_kw) + r"\b"))
        else:
            _pats.append(_kw)
    _KW_PATTERNS.append((_rule_name, _pats))


def _plan_enabled():
    return settings.FEATURE_PLAN


def _agents_enabled():
    return settings.FEATURE_AGENTS


def classify(message):
    """Deterministic, offline classification. Returns (intent_name|None, slots)."""
    m = (message or "").strip()
    name = None
    if m.startswith("/"):
        token = m[1:].split()[0].lower().strip(",.;: ")
        name = registry.by_alias(token)
        if name == "plan" and not _plan_enabled():
            name = None
        if name == "delegate" and not _agents_enabled():
            name = None
        if name:
            return name, _slots(m, name)
    lower = m.lower()
    for rule_name, pats in _KW_PATTERNS:
        if rule_name == "plan" and not _plan_enabled():
            continue
        if rule_name == "delegate" and not _agents_enabled():
            continue
        for pat in pats:
            if isinstance(pat, re.Pattern):
                if pat.search(lower):
                    return rule_name, _slots(m, rule_name)
            elif pat in lower:
                return rule_name, _slots(m, rule_name)
    return None, {}


def _slots(message, name):
    m = (message or "").strip()
    slots = {}
    if name == "scan":
        url = re.search(r"https?://[^\s]+", m)
        if url:
            slots["target"] = url.group(0)
        elif m.startswith("/"):
            rest = re.sub(r"^/scan\s*", "", m, flags=re.IGNORECASE)
            toks = rest.split()
            if toks:
                slots["target"] = toks[0].strip(",.;")
        else:
            toks = m.split()
            stop = {"scan", "audit", "assess", "site", "target", "me", "it", "this",
                    "that", "now", "please", "the", "a", "an", "my", "our", "run",
                    "check", "start", "injection", "finding", "app"}
            cand = toks[-1].strip(",.;") if toks else ""
            looks_host = "://" in cand or "." in cand or ":" in cand
            if cand and looks_host and cand.lower() not in stop:
                slots["target"] = cand
    elif name == "report":
        fmt = re.search(r"\b(pdf|docx|excel)\b", m.lower())
        if fmt:
            slots["format"] = fmt.group(1)
    elif name == "prefs":
        fmt = re.search(r"\b(pdf|docx|excel)\b", m.lower())
        if fmt:
            slots["format"] = fmt.group(1)
        if re.search(r"\bautopilot\b", m.lower()):
            slots["autopilot"] = True
    elif name == "ceo":
        aud = re.search(r"\b(board|executive|technical|developer|engineering)\b", m.lower())
        if aud:
            slots["audience"] = aud.group(1)
    elif name == "explain":
        idx = re.search(r"finding\s*#?\s*(\d{1,2})", m.lower())
        if not idx:
            idx = re.search(r"#\s*(\d{1,2})", m)
        if not idx and re.match(r"^/\w+\s+\d{1,2}$", m.lower()):
            idx = re.search(r"(\d{1,2})$", m)
        if idx:
            slots["finding_index"] = int(idx.group(1))
    elif name == "plan":
        g = re.sub(r"^(/plan\s*|plan(?: to| for| my| it)?\s*|make a plan|create a plan|"
                   r"propose a plan|step by step)\s*", "", m, flags=re.IGNORECASE)
        g = g.strip(" .?!,;:")
        if g:
            slots["goal"] = g[:200]
    elif name == "delegate":
        # CR4-B (D3 user-direct): /delegate <agent> <goal> — first token is the
        # registered participant id, the rest is the goal to classify and dispatch.
        prefixes = ("/delegate", "delegate this to", "delegate to", "hand off to",
                    "hand this to", "assign to")
        g = re.sub(r"^(?:" + "|".join(prefixes) + r")\s*", "", m, flags=re.IGNORECASE)
        g = g.strip(" ,.;:")
        toks = g.split()
        if toks:
            slots["agent"] = toks[0].strip(",;")
            rest = " ".join(toks[1:]).strip()
            if rest:
                slots["goal"] = rest
    return slots


class IntentRouter:
    """Wires classification, authorization, clarification, and handler execution."""

    def __init__(self, resolver=None, registry_=None, artifacts=None, worker=None,
                 builder=None, llm=None):
        self.resolver = resolver
        self.registry = registry_
        self.artifacts = artifacts
        self.worker = worker
        self.builder = builder or ResponseBuilder()
        self.services = Services(registry=registry_, resolver=resolver,
                                 artifacts=artifacts, worker=worker)
        self._llm = llm if llm is not None else LLM()
        self._pending = {}  # key=(sid|"none", intent) -> missing slot, for the 1-question cap

    # ---- classification ----
    def _llm_classify(self, message):
        if not self._llm.enabled:
            return None
        # Flag-off: the plan intent is invisible to classification exactly as before CR4,
        # so a /plan request degrades to the pre-CR4 path instead of reaching plan code.
        names = " ".join(sorted(n for n in registry.intent_names()
                                if (n != "plan" or settings.FEATURE_PLAN)
                                and (n != "delegate" or settings.FEATURE_AGENTS)))
        try:
            reply = self._llm.chat(LLM_CLASSIFY_SYSTEM.format(names=names),
                                   message or "", max_tokens=20).strip().lower()
            if reply in registry.intent_names() and (reply != "plan" or settings.FEATURE_PLAN) \
                    and (reply != "delegate" or settings.FEATURE_AGENTS):
                return reply
        except Exception:
            pass
        return None

    # ---- authorization / clarification ----
    def _missing(self, intent, slots, ctx):
        """Fill target from resolved context, then return still-missing required slots."""
        if intent["name"] == "scan" and not slots.get("target") and ctx and ctx.asset:
            slots["target"] = ctx.asset
        return [s for s in intent["requires"] if not slots.get(s)]

    def _route_path(self, message, session_id=None, author="aegis", owner=None):
        """Classify + authorize + execute. Returns a plan dict for the server.

        CR4-B: `author` is the producing participant for this turn; it is threaded onto
        the routing context (so artifact-producing handlers stamp manifests from it,
        participant contract §7) and into every worker.submit call the plan dispatches.
        PR-SEC-02: `owner` is the authenticated identity; it is threaded onto the
        routing context so handler-created sessions (e.g. /scan) are owned by the
        requester, and it scopes default-session resolution. Never client-supplied."""
        ctx = None
        if self.resolver:
            try:
                ctx = self.resolver.resolve(session_id=session_id, registry=self.registry,
                                            owner=owner)
            except Exception:
                ctx = Context()
        if ctx is None:
            ctx = Context()
        ctx.author = author or "aegis"
        ctx.owner = owner or "anonymous"
        session = ctx.session if ctx else None

        # Pre-session greeting intercept: when no session is bound and the message is a
        # conversational greeting / general question, return a transient assistant response
        # instead of routing through intent classification (where short inputs like "hi"
        # can be misclassified as "scan" and turned into bogus targets like http://HI).
        if not session and _GREETING_PATTERNS.search(message or ""):
            response = self.builder.greeting(message)
            return {"type": "transient", "intent": "greeting", "slots": {},
                    "session": None, "response": response}

        name, slots = classify(message)
        if name is None:
            name = self._llm_classify(message)
            slots = _slots(message, name) if name else {}
        if name is None:
            name = "explain"
        intent = registry.get_intent(name)

        missing = self._missing(intent, slots, ctx)
        if missing:
            key = f"{session.sid if session else 'none'}:{name}"
            pending = self._pending.get(key)
            if pending and pending == missing[0]:
                # one clarification max: the user sent the same intent again without the slot
                self._pending.pop(key, None)
                msg = (f"I still need a {missing[0]} to {name}. "
                       f"Give me one value, for example {_example(name, missing[0])}.")
                return {"type": "refuse", "intent": name, "slots": slots,
                        "session": session, "message": msg}
            self._pending[key] = missing[0]
            msg = (f"To {name} I need a {missing[0]}. "
                   f"For example: {_example(name, missing[0])}.")
            return {"type": "clarify", "intent": name, "slots": slots,
                    "session": session, "message": msg}
        if session is not None:
            self._pending.pop(f"{session.sid}:{name}", None)
            self._pending.pop(f"none:{name}", None)

        result = HANDLERS[name](slots, ctx, self.services)
        if result["type"] == "action":
            return {"type": "action", "intent": name, "slots": slots,
                    "session": session, "result": result["result"]}
        if session is None:
            handler_text = result.get("handler_text") or result.get("error")
            response = self.builder.build(
                context=ctx, session=None, message=message, intent=name, slots=slots,
                handler_text=handler_text, force_hypothesis=True)
            return {"type": "transient", "intent": name, "slots": slots,
                    "session": None, "response": response}
        if result.get("error"):
            result["handler_text"] = result["error"]
            result["force_hypothesis"] = True
        return {"type": "conversation", "intent": name, "slots": slots,
                "session": session, "handler": result}

    # ---- public entry ----
    def route(self, message, session_id=None, author="aegis", owner=None):
        plan = self._route_path(message, session_id=session_id, author=author, owner=owner)

        if plan["type"] in ("clarify", "refuse"):
            if plan["session"] is not None:
                self.worker.submit(plan["session"], message=message, intent=plan["intent"],
                                   slots=plan["slots"], handler_text=plan["message"],
                                   force_hypothesis=True, author=author)
                return {"ok": True, "queued": True, "clarify": True}
            return {"ok": True, "queued": False, "reply": self._transient_plan(plan)}

        if plan["type"] == "transient":
            return {"ok": True, "queued": False, "reply": plan["response"]}

        if plan["type"] == "action":
            session = plan["session"]
            if session is None and plan["result"].get("sid"):
                session = self.registry.get(plan["result"]["sid"]) if self.registry else None
            if session is None:
                return {"ok": False, "reply": self.builder.build(
                    context=Context(), session=None, intent=plan["intent"],
                    slots=plan["slots"], handler_text="No session could be created for this "
                    "intent.", force_hypothesis=True)}
            confirm = _confirm(plan["intent"], plan["result"])
            self.worker.submit(session, message=message, intent=plan["intent"],
                               slots=plan["slots"], handler_text=confirm,
                               finding_index=plan["slots"].get("finding_index"),
                               author=author)
            return {"ok": True, "queued": True}

        handler = plan["handler"]
        self.worker.submit(plan["session"], message=message, intent=plan["intent"],
                           slots=plan["slots"], grounding=handler.get("grounding", []),
                           recommendations=handler.get("recommendations", []),
                           artifacts=handler.get("artifacts", []),
                           handler_text=handler.get("handler_text"),
                           finding_index=plan["slots"].get("finding_index"),
                           force_hypothesis=handler.get("force_hypothesis", False),
                           author=author)
        return {"ok": True, "queued": True}

    def _transient_plan(self, plan):
        return self.builder.build(
            context=Context(), session=None, intent=plan["intent"], slots=plan["slots"],
            handler_text=plan["message"], force_hypothesis=True)


def _example(name, slot):
    return {
        ("scan", "target"): "/scan http://127.0.0.1:8080",
    }.get((name, slot), "give me the value")


def _confirm(intent, result):
    if result.get("error"):
        return result["error"]
    if intent == "scan":
        if result.get("reused"):
            return (f"An assessment for {result['target']} is already running - "
                    f"continuing that session ({result['sid']}).")
        return f"Assessment started for {result['target']} ({result['sid']})."
    if intent == "report":
        return f"Report generated: {result.get('name')} (session {result.get('sid')})."
    if intent == "open":
        return (f"Session {result.get('sid')} for {result.get('target')}: "
                f"{result.get('state')}, {result.get('findings', 0)} findings.")
    if intent == "stop":
        return result.get("message", "Stop requested.")
    if intent == "prefs":
        return result.get("message", "Preferences updated.")
    if intent == "close":
        return result.get("message", "Thread closed.")
    return "Done."
