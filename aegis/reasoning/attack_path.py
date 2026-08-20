import json
import re

from aegis.reasoning.llm import LLM
from config import settings

SYSTEM = (
    "You are AEGIS, a senior penetration-testing lead. You receive verified scan "
    "findings for a target. Build the ATTACK PATH: the realistic sequence of steps an "
    "attacker chains to reach sensitive data. NEVER invent findings - only use what is "
    "given. Every step must include a concrete demonstration example (a real curl "
    "command, HTTP request, or payload) an attacker would run.\n"
    "Respond with ONLY a JSON object, no markdown fences, matching exactly:\n"
    "{\n"
    "  \"intro\": \"2-3 sentence plain-English overview of the overall attacker story.\",\n"
    "  \"steps\": [\n"
    "    {\n"
    "      \"title\": \"short step name\",\n"
    "      \"action\": \"what the attacker does\",\n"
    "      \"tool\": \"tool or technique\",\n"
    "      \"example\": \"concrete command / request / payload\",\n"
    "      \"why\": \"why this works\",\n"
    "      \"impact\": \"what is gained\",\n"
    "      \"fix\": \"one-line remediation\"\n"
    "    }\n"
    "  ],\n"
    "  \"fix_order\": [\"remediation in priority order\"]\n"
    "}"
)


def build_attack_path(findings, fingerprint=None):
    real = [f for f in findings
            if (f.get("severity") in ("low", "medium", "high", "critical")
                and f.get("source") != "AEGIS Passive")
            or f.get("severity") in ("high", "critical")]
    if not findings:
        return _honest_empty()

    llm = LLM()
    payload = {
        "target": fingerprint.get("final_url") if fingerprint else None,
        "products": fingerprint.get("products", []) if fingerprint else [],
        "findings": [
            {
                "severity": f.get("severity"),
                "title": f.get("name"),
                "description": (f.get("info") or "")[:300],
                "url": f.get("matched_at"),
                "evidence": (f.get("evidence") or "")[:200],
                "tags": (f.get("tags") or [])[:8],
            }
            for f in findings[:25]
        ],
    }
    user = ("Scan findings:\n" + json.dumps(payload, indent=2, default=str)
            + "\n\nProduce the attack path JSON now.")
    try:
        narrative = llm.chat(SYSTEM, user, max_tokens=2600)
    except Exception as exc:
        return _fallback(findings, str(exc))

    parsed = _parse_json(narrative)
    if parsed and parsed.get("steps"):
        steps = parsed["steps"]
        for s in steps:
            s.setdefault("title", "Step")
            for k in ("action", "tool", "example", "why", "impact", "fix"):
                s.setdefault(k, "")
        return {
            "steps": steps,
            "narrative": parsed.get("intro") or _brief(findings),
            "summary": f"{len(steps)} chained steps from {steps[0]['title']} to "
                       f"{steps[-1]['title']}.",
            "fix_order": parsed.get("fix_order") or _default_fix_order(findings),
            "fabricated": False,
        }

    # fallback: parse markdown-ish output
    return _fallback(findings, narrative)


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


def _fallback(findings, text):
    steps = _parse_steps_from_markdown(text) if isinstance(text, str) else []
    if not steps:
        steps = _derived_steps(findings)
    return {
        "steps": steps,
        "narrative": _brief(findings),
        "summary": f"{len(steps)} chained steps from {steps[0]['title']} to "
                   f"{steps[-1]['title']}.",
        "fix_order": _default_fix_order(findings),
        "fabricated": False,
        "raw": text if isinstance(text, str) else None,
    }


def _parse_steps_from_markdown(text):
    steps = []
    blocks = re.split(r"(?m)^(?:#{1,3}\s*)?(?:Step\s*)?(\d+)\.?\s*[-:]*\s*(.+)$",
                      text)
    # simple approach: split on numbered lines
    current = None
    for line in text.splitlines():
        m = re.match(r"^\s*(?:Step\s*)?\d+[.)]\s*(.+)", line)
        if m:
            if current:
                steps.append(current)
            current = {"title": m.group(1), "action": m.group(1),
                       "tool": "", "example": "", "why": "", "impact": "", "fix": ""}
        elif current and line.strip():
            current["action"] += ("\n" + line.strip())
    if current:
        steps.append(current)
    return steps


def _derived_steps(findings):
    """Deterministic chain derived directly from findings (no LLM)."""
    ranked = sorted(findings,
                    key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0),
                    reverse=True)
    steps = []
    for i, f in enumerate(ranked[:6]):
        steps.append({
            "title": f"Exploit {f['name']}",
            "action": f"Attacker targets {f.get('matched_at') or 'the affected endpoint'} "
                      f"({f.get('info') or 'verified weakness'}).",
            "tool": f.get("source", "nuclei"),
            "example": f"# replicate: scan/verify the finding manually\n"
                       f"curl -s '{f.get('matched_at', '')}'",
            "why": "Verified by the live scan; severity " + str(f.get("severity")) + ".",
            "impact": f"Attacker gains what this weakness exposes "
                      f"(evidence: {f.get('evidence') or 'matched by template'}).",
            "fix": "See remediation playbook in the report.",
        })
    return steps


def _brief(findings):
    top = sorted(findings,
                 key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0),
                 reverse=True)
    names = ", ".join(f"{f['name']} ({f.get('severity')})" for f in top[:4])
    return (f"The attack surface exposes {len(findings)} verified weaknesses. "
            f"Highest severity: {names}." if names
            else "No exploitable weaknesses were verified.")


def _honest_empty():
    obs = list(getattr(settings, "LAST_OBSERVATIONS", []) or [])
    if obs:
        hardening = [
            {
                "title": f"Address configuration signal: {o[:60]}",
                "action": f"Observation: {o}. Not an active exploit, but reduces hardening "
                          f"posture if left.",
                "tool": "AEGIS Passive analysis",
                "example": "",
                "why": "Defense-in-depth: configuration gaps amplify any future real finding.",
                "impact": "Reduced residual risk over time.",
                "fix": "Apply the hardening recommendation in the report.",
            }
            for o in obs[:8]
        ]
        return {
            "steps": hardening,
            "narrative": ("No exploitable vulnerabilities were verified by the live engines. "
                          "The following configuration signals were observed and are worth "
                          "hardening - none of them are confirmed exploits."),
            "summary": f"No verified exploits. {len(hardening)} hardening signals reviewed.",
            "fix_order": ["No exploit to fix - apply hardening signals above."],
            "fabricated": False,
        }
    return {
        "steps": [],
        "narrative": ("No exploitable vulnerabilities were verified by the live engines, and "
                      "no notable configuration signals were observed."),
        "summary": "No verified exploits and no notable configuration signals.",
        "fix_order": [],
        "fabricated": False,
    }


def _default_fix_order(findings):
    ranked = sorted(findings,
                    key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0),
                    reverse=True)
    return [f"Fix {f['name']}" for f in ranked[:10]] or ["Nothing to fix."]
