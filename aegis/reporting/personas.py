from aegis.reasoning.llm import LLM

SYSTEM = (
    "You are AEGIS, an AI security agent. Produce a concise summary of an audit report for "
    "the exact audience named by the user. Match the tone: executives need risk in business "
    "terms and no jargon; technical leads need architecture impact and risk ranking; "
    "developers need exact file/endpoint level fixes. Max 200 words. Plain text."
)


def generate(persona, findings, attack_path, risk):
    llm = LLM()
    user = (
        f"Audience: {persona}.\n"
        f"Total findings: {len(findings)}.\n"
        f"Breach probability: {risk['probability']}%, expected loss ${risk['expected_loss']:,}.\n"
        f"Attack path:\n{attack_path['narrative']}\n"
        f"Findings:\n" + "\n".join(
            f"- [{f.get('severity')}] {f.get('name')}: {(f.get('info') or '')[:150]}"
            for f in findings[:15]
        )
    )
    return llm.chat(SYSTEM, user, max_tokens=600)


PERSONAS = ["CEO / Executive", "CTO / Security Lead", "Developer"]
