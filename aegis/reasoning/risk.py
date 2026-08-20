import math

from config import settings
from aegis.reasoning.llm import LLM

BASE_BREACH_COST = {
    "small": 120_000,
    "medium": 1_000_000,
    "large": 5_000_000,
}

SEVERITY_WEIGHT = {"info": 0.05, "low": 0.10, "medium": 0.30, "high": 0.55, "critical": 0.85}
FINDING_EXPOSURE = {"critical": 0.9, "high": 0.65, "medium": 0.4, "low": 0.15, "info": 0.05}


def assess(findings, company_size="medium"):
    base = BASE_BREACH_COST.get(company_size, BASE_BREACH_COST["medium"])

    breakdown = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        sev = f.get("severity", "info")
        breakdown[sev if sev in breakdown else "info"] += 1

    if not findings:
        return {
            "probability": 0.0, "expected_loss": 0, "score": 0,
            "base": base, "confidence": "low", "top_risk": None,
            "severity_breakdown": breakdown, "top_risks": [], "drivers": [],
        }

    weights = [SEVERITY_WEIGHT.get(f.get("severity", "info"), 0.05) for f in findings]
    weight_sum = sum(weights)
    count_factor = 1.0 - 0.92 ** len(findings)
    exploited_boost = 0.2 if any(f.get("exploited") for f in findings) else 0.0
    probability = min(0.95, (weight_sum / (2.5 + weight_sum)) * count_factor + exploited_boost)

    worst = max(findings, key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0))
    exposure = FINDING_EXPOSURE.get(worst.get("severity", "low"), 0.15)
    expected_loss = base * probability * exposure

    score = round(min(100, max(5, round(probability * 100 * 0.8 + (expected_loss / base) * 45))))

    ranked = sorted(findings, key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0),
                    reverse=True)
    top_risks = [f.get("name") for f in ranked[:5] if f.get("severity") in ("high", "critical")]
    drivers = [
        {
            "name": f.get("name"),
            "severity": f.get("severity"),
            "weight_pct": round(SEVERITY_WEIGHT.get(f.get("severity", "info"), 0.05) * 100),
        }
        for f in ranked[:6]
    ]

    return {
        "probability": round(probability * 100, 1),
        "expected_loss": round(expected_loss),
        "score": score,
        "base": base,
        "confidence": "medium",
        "top_risk": worst.get("name") if worst else None,
        "severity_breakdown": breakdown,
        "top_risks": top_risks,
        "drivers": drivers,
    }


def narrate(risk, observations=None, company_size="medium"):
    observations = observations or []
    if not risk.get("top_risk") and not observations:
        return ("No exploitable vulnerabilities were verified in this scan. "
                "Because nothing was confirmed exploitable, the modelled breach probability "
                "for the next 12 months is effectively 0.0% with an expected financial loss "
                "of $0. This does not mean the target is 'perfect' - it means the probe set "
                "could not prove a break-in path. Re-scan when the application changes, and "
                "keep patching dependencies promptly. The configuration signals observed in "
                "this scan are listed in the report under observations.")

    llm = LLM()
    system = (
        "You are a senior cybersecurity risk consultant (the equivalent of a CA running "
        "an audit). Translate a quantitative risk model into a concise professional "
        "assessment: what the number means, which assets/weaknesses drive it, why it "
        "matters in business terms, and the single highest-value next step. 2-3 short "
        "paragraphs. No fabricated numbers beyond what is provided."
    )
    user = (
        f"Breach probability (12 months): {risk['probability']}%. "
        f"Expected financial loss: ${risk['expected_loss']:,} (base {company_size} business "
        f"value ${risk['base']:,}). "
        f"Top risk driver: {risk['top_risk']}. "
        f"Top risks: {', '.join(risk.get('top_risks') or [])}. "
        f"Severity breakdown: {risk.get('severity_breakdown')}. "
        f"Configuration observations: {observations[:8]}."
    )
    return llm.chat(system, user, max_tokens=700)
