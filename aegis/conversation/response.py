"""AI Response Contract builder (proposal §5.9, conversation contract §4).

Every ai.response conforms to the five-layer shape (observation -> evidence -> reasoning ->
conclusion -> recommendation) with real `refs`. Claims that cannot reference a real
finding/engine/artifact are labeled `hypothesis: true`. When the LLM is unreachable the
answer is deterministic, grounded in the same data, and marked `offline`. The builder never
emits a finding (golden rule) — it explains, reports, and recommends.
"""
import time
from collections import Counter

from aegis.reasoning.llm import LLM
from aegis.conversation import memory

LAYER_LEVELS = ("observation", "evidence", "reasoning", "conclusion", "recommendation")

DOCTOR_SYSTEM = (
    "You are AEGIS, an AI security engineer who explains findings like a doctor: plain "
    "English first, then the technical detail, then the concrete next step. Answer only "
    "from the assessment evidence provided. NEVER invent findings, severities, or "
    "recommendations that are not in the provided context. If the provided context does "
    "not answer the question, say so plainly and, only if asked, give general guidance "
    "explicitly labeled as not from this scan."
)


class ResponseBuilder:
    def __init__(self, llm=None):
        self._llm = llm if llm is not None else LLM()

    # ---- public API ----
    def build(self, *, context, session=None, message="", intent=None, slots=None,
              grounding=None, recommendations=None, artifacts=None, handler_text=None,
              force_hypothesis=False):
        """Build an ai.response payload for one turn. `grounding` and `recommendations`
        are lists of {ref, text}; they come from real handler/engine data only."""
        grounding = grounding or []
        recommendations = recommendations or []
        artifacts = artifacts or []
        digest = memory.build_digest(session) if session else []

        grounded = (not force_hypothesis) and bool(session) and bool(digest or grounding or handler_text)
        offline = False

        if handler_text:
            text = handler_text
        else:
            assembled = memory.build_prompt_context(
                session, context, message=message or _intent_prompt(intent, slots))
            prompt = memory._render_prompt(assembled,
                                           message=message or _intent_prompt(intent, slots))
            text, offline = self._llm_answer(intent or "chat", context, prompt)

        layers = self._layers(context=context, session=session, digest=digest,
                              grounding=grounding, recommendations=recommendations,
                              artifacts=artifacts, offline=offline)
        if not grounded:
            layers = self._hypothesis_layers(context, layers, offline)

        return {
            "kind": "chat",
            "text": text,
            "ts": time.time(),
            "layers": layers,
            "artifacts": artifacts,
            "hypothesis": not grounded,
            "intent": intent or "chat",
            "offline": offline,
        }

    def greeting(self, message):
        """Pre-session greeting Q&A (/api/assistant). Transient; never persisted. Always
        hypothesis unless the model cites persisted posture data."""
        prompt = memory._render_prompt({"stack": {}, "digest": [], "summary": None,
                                        "turns": []}, message=message)
        text, offline = self._llm_answer("greeting", None, prompt)
        return {
            "kind": "chat",
            "text": text,
            "ts": time.time(),
            "layers": [{
                "level": "observation",
                "text": "No scan is bound to this conversation yet.",
                "refs": [],
            }],
            "artifacts": [],
            "hypothesis": True,
            "intent": "greeting",
            "offline": offline,
        }

    # ---- internals ----
    def _llm_answer(self, intent, context, prompt):
        system = DOCTOR_SYSTEM
        if context is not None and context.session_id:
            system += (f"\nCurrently discussing session {context.session_id}"
                       f" for {context.asset or 'this target'}.")
        if intent in ("report", "ceo", "compliance", "fix", "verify", "attack_path"):
            system += "\nThis answer describes work AEGIS just produced for the user."
        if not self._llm.enabled:
            return self._fallback_text(prompt), True
        try:
            reply = self._llm.chat(system, prompt, max_tokens=700)
            if reply and not reply.startswith("Offline mock"):
                return reply, False
        except Exception:
            pass
        return self._fallback_text(prompt), True

    def _fallback_text(self, prompt):
        digest = [l for l in (prompt or "").split("\n") if l.startswith("[")][:3]
        if digest:
            return ("(AI offline - deterministic fallback) Grounded in the current "
                    "assessment evidence: " + "; ".join(digest) + ".")
        return ("(AI offline - deterministic fallback) I can't reach a language model. "
                "I can still guide you from the assessment data on this machine, or answer "
                "general security questions once a scan is bound.")

    def _layers(self, *, context, session, digest, grounding, recommendations, artifacts, offline):
        sid = session.sid if session else None
        sev = Counter(f.get("severity", "info") for f in
                      (session.data.get("findings") or []) if session) if session else Counter()
        posture = ", ".join(f"{v} {k}" for k, v in sorted(sev.items(), key=lambda kv: kv[0])[::-1]) or "no findings"

        obs_refs = []
        if sid:
            obs_refs.append(f"session:{sid}")
        if context and context.asset:
            obs_refs.append(f"asset:{context.asset}")

        evidence_refs = [g["ref"] for g in grounding]
        if evidence_refs:
            all_refs = evidence_refs
        elif obs_refs:
            all_refs = obs_refs
        else:
            all_refs = [f"session:{sid}"] if sid else []

        observation = {
            "level": "observation",
            "text": (f"Discussing {getattr(context, 'asset', None) or 'this target'}"
                     + (f" (session {sid})" if sid else "") + "."),
            "refs": obs_refs,
        }
        evidence = {
            "level": "evidence",
            "text": "\n".join(g["text"] for g in grounding) if grounding
                    else ("Assessment evidence attached: " + "; ".join(digest[:3]) if digest
                          else "No engine evidence is attached to this turn."),
            "refs": evidence_refs,
        }
        reasoning = {
            "level": "reasoning",
            "text": ("Reasoning is confined to the assessment evidence referenced here; "
                     "it does not invent findings."),
            "refs": all_refs,
        }
        conclusion = {
            "level": "conclusion",
            "text": f"The current posture for this target: {posture}.",
            "refs": [f"session:{sid}"] if sid else [],
        }
        recommendation = {
            "level": "recommendation",
            "text": "\n".join(r["text"] for r in recommendations) if recommendations
                    else ("The report and fix playbook in this session give the ordered "
                          "next steps."),
            "refs": [r["ref"] for r in recommendations] or ([f"session:{sid}"] if sid else []),
        }
        return [observation, evidence, reasoning, conclusion, recommendation]

    def _hypothesis_layers(self, context, layers, offline):
        """Relabel when the answer cannot be grounded: hypothesis is surfaced honestly."""
        return [
            {
                "level": "observation",
                "text": (layers[0]["text"] if layers else "No scan is bound.") +
                        " This answer is hypothesis - general guidance, not from your scan.",
                "refs": [],
            },
            {
                "level": "evidence",
                "text": "No engine evidence backs this answer.",
                "refs": [],
            },
            {
                "level": "reasoning",
                "text": "General knowledge only; no session evidence was available.",
                "refs": [],
            },
            {
                "level": "conclusion",
                "text": "Treat this as educational, not as an assessment result.",
                "refs": [],
            },
            {
                "level": "recommendation",
                "text": "Run or resume a scan to get answers grounded in your actual target.",
                "refs": [],
            },
        ]


def _intent_prompt(intent, slots):
    slots = slots or {}
    if intent:
        extras = ", ".join(f"{k}={v}" for k, v in slots.items())
        return f"(recognized intent: {intent}" + (f"; {extras}" if extras else "") + ")"
    return ""
