import re

from aegis.reasoning.llm import LLM

CONTROL_LIBRARY = {
    "iso27001": {
        "A.8.28": "Secure coding principles applied during development",
        "A.8.8": "Management of technical vulnerabilities",
        "A.8.24": "Use of cryptography",
        "A.8.29": "Protection against security threats in use",
        "A.8.2": "Access rights management",
        "A.9.4": "Secure authentication technologies",
        "A.12.6": "Security operations procedures",
    },
    "soc2": {
        "CC6.1": "Logical and physical access control",
        "CC6.6": "Address unauthorized activity",
        "CC7.1": "Detect and identify vulnerabilities",
        "CC7.2": "Monitor system components",
        "CC7.3": "Identify and respond to anomalies",
        "CC8.1": "Change management",
    },
    "gdpr": {
        "Art 32": "Security of processing (organizational + technical measures)",
        "Art 25": "Data protection by design and by default",
        "Art 5(1)(f)": "Integrity and confidentiality principle",
    },
}

CATEGORY_CONTROLS = {
    "sql-injection":   {"iso27001": ["A.8.28"], "soc2": ["CC7.1", "CC7.3"], "gdpr": ["Art 32"]},
    "xss":             {"iso27001": ["A.8.28"], "soc2": ["CC7.1"], "gdpr": ["Art 32"]},
    "rce":             {"iso27001": ["A.8.28", "A.8.8"], "soc2": ["CC7.1", "CC7.3"], "gdpr": ["Art 32"]},
    "ssrf":            {"iso27001": ["A.8.28"], "soc2": ["CC7.1"], "gdpr": ["Art 32"]},
    "default-login":   {"iso27001": ["A.8.2", "A.9.4"], "soc2": ["CC6.1"], "gdpr": ["Art 25"]},
    "weak-credentials":{"iso27001": ["A.8.2", "A.9.4"], "soc2": ["CC6.1", "CC6.6"], "gdpr": ["Art 25"]},
    "misconfig":       {"iso27001": ["A.8.8", "A.12.6"], "soc2": ["CC7.2", "CC8.1"], "gdpr": ["Art 32"]},
    "exposure":        {"iso27001": ["A.8.8", "A.8.29"], "soc2": ["CC7.1", "CC7.2"], "gdpr": ["Art 32"]},
    "outdated":        {"iso27001": ["A.8.8"], "soc2": ["CC7.1"], "gdpr": ["Art 32"]},
    "tls":             {"iso27001": ["A.8.24"], "soc2": ["CC7.2"], "gdpr": ["Art 32"]},
    "disclosure":      {"iso27001": ["A.8.29"], "soc2": ["CC7.3"], "gdpr": ["Art 32"]},
    "redirect":        {"iso27001": ["A.8.28"], "soc2": ["CC7.1"], "gdpr": ["Art 32"]},
    "generic":         {"iso27001": ["A.8.28", "A.8.8"], "soc2": ["CC7.1"], "gdpr": ["Art 32"]},
}

CATEGORY_KEYWORDS = [
    ("rce", ["rce", "remote code execution", "command injection", "code execution", "code injection"]),
    ("sql-injection", ["sql injection", "sqli", "sql", "mysql", "postgres"]),
    ("xss", ["xss", "cross-site scripting", "cross site scripting", "reflected xss", "stored xss"]),
    ("ssrf", ["ssrf", "server-side request forgery", "server side request"]),
    ("default-login", ["default login", "default credential", "default password", "default-login", "admin/admin"]),
    ("weak-credentials", ["weak password", "brute force", "bruteforce", "rate limit", "basic auth", "no lockout", "login page"]),
    ("tls", ["tls", "ssl", "certificate", "https", "http-over", "ssl version"]),
    ("misconfig", ["misconfig", "cors", "security header", "hsts", "clickjacking", "x-frame", "cookie", "cache-control", "httponly"]),
    ("exposure", ["exposure", "exposed", "directory listing", "path traversal", "lfi", "publicly accessible", "sensitive file", "backup"]),
    ("outdated", ["cve-", "outdated", "deprecated", "vulnerable version", "old version", "end of life"]),
    ("disclosure", ["information disclosure", "version disclosure", "fingerprint", "server header", "error page", "tech-detection"]),
    ("redirect", ["open redirect", "redirect"]),
]


def classify(finding):
    blob = " ".join([
        (finding.get("name") or ""),
        (finding.get("info") or ""),
        " ".join(finding.get("tags", []) or []),
    ]).lower()
    for category, keywords in CATEGORY_KEYWORDS:
        for kw in keywords:
            if kw in blob:
                return category
    return "generic"


def map_findings(findings):
    mappings = []
    for f in findings:
        category = classify(f)
        controls = CATEGORY_CONTROLS.get(category, CATEGORY_CONTROLS["generic"])
        rows = []
        for framework, ids in controls.items():
            for cid in ids:
                rows.append({
                    "framework": framework,
                    "control_id": cid,
                    "control_name": CONTROL_LIBRARY[framework].get(cid, ""),
                    "status": "NON-COMPLIANT",
                })
        mappings.append({
            "finding": f,
            "category": category,
            "controls": rows,
        })
    return mappings


def affected_frameworks(mappings):
    touched = set()
    for m in mappings:
        for c in m["controls"]:
            touched.add(c["framework"])
    return sorted(touched)


def narrative(mappings, risk):
    llm = LLM()
    affected = affected_frameworks(mappings)
    system = (
        "You are a compliance consultant. Based on the audit findings, write a short "
        "compliance-gap narrative (max 150 words, plain English) telling an executive "
        "which frameworks are affected, why, and the one first action to take."
    )
    user = (
        f"Affected frameworks: {', '.join(affected) or 'none'}.\n"
        f"Breach probability: {risk['probability']}%.\n"
        f"Mapped controls:\n" + "\n".join(
            f"- {c['framework'].upper()} {c['control_id']} for [{m['category']}] {m['finding'].get('name')}"
            for m in mappings for c in m["controls"][:3]
        )
    )
    return llm.chat(system, user, max_tokens=500)


def summary_counts(mappings):
    counts = {"iso27001": 0, "soc2": 0, "gdpr": 0}
    for m in mappings:
        for c in m["controls"]:
            counts[c["framework"]] += 1
    return counts
