from datetime import datetime
from pathlib import Path

from config import settings
from aegis import ui
from aegis.compliance import classify
from aegis.intel import scanner
from aegis.reasoning.llm import LLM
from aegis.security import ratelimit as rate_mod
from aegis.security import execution

FIX_KB = {
    "sql-injection": {
        "summary": "Queries built by string concatenation let an attacker alter the SQL.",
        "steps": [
            "Replace string-concatenated SQL with parameterized queries / prepared statements in all code paths.",
            "Apply least-privilege DB accounts - the web app should not connect as an admin user.",
            "Add a WAF rule blocking classic SQLi payloads as defense in depth.",
        ],
        "commands": [
            "grep -rniE 'select.*(\\$_|\\$_GET|\\$_POST)' src/",
            "git grep -niE '\\bshell_exec\\b|\\bpassthru\\b|\\bsystem\\(' -- src/",
        ],
        "verify": "Re-run the scanner and confirm zero sqli templates match.",
    },
    "xss": {
        "summary": "User input is reflected/rendered without encoding, allowing script injection.",
        "steps": [
            "Context-aware output encoding everywhere user input is rendered.",
            "Add a strict Content-Security-Policy header.",
            "Set X-Content-Type-Options: nosniff and disable inline scripts where possible.",
        ],
        "commands": [
            "grep -rniE 'innerHTML|document.write|\\$\\{\\}' src/",
            "curl -I https://TARGET | grep -i content-security-policy",
        ],
        "verify": "Re-run the scanner; xss templates should no longer match.",
    },
    "rce": {
        "summary": "An attacker can execute commands or code on the server.",
        "steps": [
            "Validate and whitelist all user input; never pass raw input to system/shell APIs.",
            "Disable dangerous PHP/OS functions or containerize the app with least privilege.",
            "Apply the vendor patch for the vulnerable component immediately.",
        ],
        "commands": [
            "git grep -niE 'shell_exec|passthru|system\\(|eval\\(' -- src/",
            "php -r 'echo ini_get(\"disable_functions\");'",
        ],
        "verify": "Re-run the scanner; rce templates should no longer match.",
    },
    "default-login": {
        "summary": "Default credentials are still active - trivial for attackers.",
        "steps": [
            "Change every default username/password on the exposed service immediately.",
            "Enforce MFA on admin accounts.",
            "Ban the known default credential strings in the password policy.",
        ],
        "commands": [
            "curl -u admin:admin -I https://TARGET/admin",
            "passwd admin   # or the equivalent for the product",
        ],
        "verify": "Attempt the default credential again - it must fail.",
    },
    "weak-credentials": {
        "summary": "Login endpoints allow brute-force guessing or weak passwords.",
        "steps": [
            "Implement account lockout and exponential backoff on failed attempts.",
            "Add rate limiting on the login endpoint.",
            "Enforce a strong password policy and MFA.",
        ],
        "commands": [
            "curl -s -X POST https://TARGET/login -d 'user=admin&pass=test123' -w '%{http_code}'",
        ],
        "verify": "Send 10 rapid bad logins - account must lock / requests must be throttled.",
    },
    "misconfig": {
        "summary": "Headers/settings expose or weaken the application.",
        "steps": [
            "Set recommended security headers (HSTS, X-Frame-Options, X-Content-Type-Options, CSP).",
            "Fix CORS to allow only trusted origins.",
            "Mark sensitive cookies HttpOnly, Secure, SameSite.",
        ],
        "commands": [
            "curl -I https://TARGET | grep -iE 'strict-transport|x-frame|x-content-type|csp|set-cookie'",
        ],
        "verify": "Re-run the scanner; misconfig templates should no longer match.",
    },
    "exposure": {
        "summary": "Files/directories that should be private are reachable.",
        "steps": [
            "Remove or protect sensitive files and backups from the web root.",
            "Disable directory listing on the web server.",
            "Move secrets to environment variables / a secrets manager.",
        ],
        "commands": [
            "curl -s https://TARGET/.git/config -o /dev/null -w '%{http_code}'",
            "curl -s https://TARGET/backup.zip -o /dev/null -w '%{http_code}'",
        ],
        "verify": "Re-run the scanner; exposure templates should no longer match.",
    },
    "outdated": {
        "summary": "A known-vulnerable version is running - patches exist.",
        "steps": [
            "Update the component to the latest patched version.",
            "If updating is not possible, apply the vendor workaround or virtual patch.",
            "Enable automatic security updates where supported.",
        ],
        "commands": [
            "npm update --save   # or: pip install --upgrade -r requirements.txt",
            "apt-get update && apt-get upgrade",
        ],
        "verify": "Re-run the scanner; the CVE check should no longer match.",
    },
    "tls": {
        "summary": "Weak/old TLS configuration allows interception.",
        "steps": [
            "Disable TLS 1.0/1.1 and older cipher suites.",
            "Install/rotate the certificate if expired or self-signed.",
            "Enforce HSTS.",
        ],
        "commands": [
            "nmap --script ssl-enum-ciphers -p 443 TARGET",
        ],
        "verify": "Re-run the scanner; tls templates should no longer match.",
    },
    "disclosure": {
        "summary": "The server reveals versions/stack details that aid attackers.",
        "steps": [
            "Hide the Server and X-Powered-By headers.",
            "Use generic 404/500 error pages that reveal no stack traces.",
        ],
        "commands": [
            "curl -I https://TARGET | grep -iE 'server|x-powered-by'",
        ],
        "verify": "Re-run the scanner; fingerprint/disclosure templates should no longer match.",
    },
    "redirect": {
        "summary": "An unvalidated redirect can be used for phishing.",
        "steps": [
            "Validate redirect targets against an allowlist of internal hosts.",
            "Never use user input directly as the Location header value.",
        ],
        "commands": [
            "grep -rniE 'location.*(\\$_GET|\\$_POST|next|redirect)' src/",
        ],
        "verify": "Re-run the scanner; open-redirect templates should no longer match.",
    },
    "ssrf": {
        "summary": "The app fetches URLs supplied by users, letting attackers reach internal networks.",
        "steps": [
            "Validate and restrict the URLs the app will fetch.",
            "Block access to internal/private IP ranges (169.254.x, 10.x, 172.16-31.x, 192.168.x).",
            "Route outbound requests through an egress proxy.",
        ],
        "commands": [
            "grep -rniE 'file_get_contents|curl_exec|urllib.request.urlopen' src/",
        ],
        "verify": "Attempt to fetch a private-range URL - it must be blocked.",
    },
    "generic": {
        "summary": "Review the finding details and address the underlying root cause.",
        "steps": [
            "Review the finding description and vendor advisory.",
            "Apply the recommended patch or configuration change.",
            "Confirm the fix with a re-scan.",
        ],
        "commands": ["echo 'see report for details'"],
        "verify": "Re-run the scanner; the finding should no longer appear.",
    },
}

FIX_SYSTEM = (
    "You are AEGIS, a remediation engineer. Given a finding, produce 2-4 concrete, "
    "actionable remediation steps plus one verification command. Be specific to the "
    "finding, technical, and short. Output plain text with 'STEPS:' and 'VERIFY:'."
)


def generate_fix(finding):
    """Exact-match provenance (contract §4, amendment 3): steps/commands/verify come
    verbatim from the KB entry for the classified category (`generic` fallback). The LLM
    enriches only the additive `llm_note` field — honest-empty (``) when the LLM is
    disabled/offline; no LLM text ever lands in steps/commands/verify."""
    category = classify(finding)
    base = FIX_KB.get(category, FIX_KB["generic"])
    llm = LLM()
    enriched = ""
    if llm.enabled:
        user = (
            f"Finding: {finding.get('name')}\n"
            f"Severity: {finding.get('severity')}\n"
            f"Description: {(finding.get('info') or '')[:400]}\n"
            f"Affected URL: {finding.get('matched_at')}\n"
            f"Category: {category}"
        )
        enriched = (llm.chat(FIX_SYSTEM, user, max_tokens=600) or "").strip()
    return {
        "finding": finding,
        "category": category,
        "summary": base["summary"],
        "steps": list(base["steps"]),
        "commands": list(base["commands"]),
        "verify": base["verify"],
        "llm_note": enriched,
    }


def verify_fixes(target, before_ids, timeout=300, items=None):
    """Whole-session re-scan (contract §5, D4): same `run_nuclei` as today, diffed per
    work-item when `items` is provided. Byte-identical result dict when `items` is None
    (flag-off path); with `items` it adds `engine` (completed|unavailable) and a per-item
    `results` list ({template_id, name, resolved}) so a `verified` transition is provable.
    An unavailable engine produces no real scan: every per-item result is `resolved: False`
    and nothing may be verified (contract §3/§8).

    PR-SEC-05 (execution isolation contract v1, D-04): the verify path must authorize
    before execution. resolve_and_pin() is called before every engine launch. If the
    target now resolves to a blocked IP, the verify is denied."""
    ui.header("Verification re-scan")
    engine = "completed"
    after = []
    nuclei = settings.PATHS.get("nuclei")
    if not nuclei or not Path(str(nuclei)).exists():
        engine = "unavailable"
    else:
        # PR-SEC-05 D-04: authorize before engine launch
        pinned_target = target
        try:
            pinned = execution.resolve_and_pin(target)
            pinned_target = pinned.pinned_url
        except Exception:
            engine = "unavailable"
            ui.warn("Target authorization failed for verify — skipping re-scan.")
            after = []
        if engine != "unavailable":
            # PR-SEC-04 §4.6.1: the verification re-scan shares the global scan concurrency
            # counter (no per-identity dimension). Non-raising: when the budget is full the
            # engine is reported "busy" and no scan runs (results then have no real diff).
            slot = rate_mod.limiter.verify_slot()
            if slot is None:
                engine = "busy"
            else:
                try:
                    after = scanner.run_nuclei(pinned_target, timeout=timeout)
                finally:
                    slot.release()
    after_ids = {f.get("template_id") for f in after}
    remaining = [f for f in after if f.get("template_id") in before_ids]
    fixed = [fid for fid in before_ids if fid not in after_ids]
    result = {
        "before_count": len(before_ids),
        "after_count": len(after),
        "fixed_ids": fixed,
        "remaining": remaining,
        "fully_resolved": not remaining,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    if items is not None:
        result["engine"] = engine
        result["results"] = [
            {"template_id": it.get("template_id"), "name": it.get("name"),
             "resolved": bool(engine == "completed" and it.get("template_id")
                              and it["template_id"] not in after_ids)}
            for it in items
        ]
    return result


def certificate(verify_result, target):
    """Certify a re-scan (contract §3). Byte-identical to the pre-CR4-C shape when the
    result carries no `engine`/`results`; with a per-item diff the certificate is additive:
    `results` (+ `engine`) ride alongside the unchanged PASS/PARTIAL/FAIL status. An
    unavailable engine is never a PASS — it is an honest FAIL that changes no work-item."""
    if verify_result.get("engine") in ("unavailable", "busy"):
        status = f"FAIL - re-scan could not run (engine {verify_result.get('engine')})"
    elif verify_result["fully_resolved"]:
        status = "PASS - all identified issues resolved"
    elif verify_result["fixed_ids"]:
        status = f"PARTIAL - {len(verify_result['fixed_ids'])} resolved, " \
                 f"{len(verify_result['remaining'])} remaining"
    else:
        status = "FAIL - issues still present"
    cert = {
        "status": status,
        "target": target,
        "timestamp": verify_result["timestamp"],
        "before": verify_result["before_count"],
        "after": verify_result["after_count"],
        "remaining": [f.get("name") for f in verify_result["remaining"]],
    }
    if "results" in verify_result:
        cert["results"] = verify_result["results"]
        cert["engine"] = verify_result["engine"]
    return cert


# ---- CR4-C remediation work-items (contract §2/§3) -------------------------------
# Pure, deterministic helpers over the additive `session.data["remediation"]` slice
# `{"version": 1, "items": [...]}`. Handlers orchestrate; these functions hold the
# state machine and the certificate-driven status rules so unit tests can prove them
# without a session or engine.

REMEDIATION_VERSION = 1
WORK_STATUSES = ("open", "in_progress", "fixed", "verified")


def finding_ref(sid, index):
    return f"finding:{sid}:{index}"


def ensure_work_items(findings, sid, author="aegis", now=None):
    """One work-item per finding (contract §2): new findings get an item at `open`;
    existing items are returned as-is for in-place refresh. Returns a list of items."""
    now = now or datetime.now().strftime("%Y-%m-%d %H:%M")
    items = []
    for i, f in enumerate(findings):
        items.append({
            "finding_ref": finding_ref(sid, i),
            "template_id": f.get("template_id"),
            "name": f.get("name"),
            "severity": f.get("severity", "info"),
            "category": classify(f),
            "status": "open",
            "plan_ref": None,
            "verify_ref": None,
            "author": author,
            "updated": now,
        })
    return items


def advance_work_status(status):
    """The one permitted user-action step per `/fix` acknowledgment turn (contract §2):
    `open → in_progress`, `in_progress → fixed`. `fixed`/`verified` are terminal here —
    only a certificate moves `fixed → verified`, and `verified` is never demoted."""
    if status == "open":
        return "in_progress"
    if status == "in_progress":
        return "fixed"
    return status


def apply_verification(items, results, cert_ref, author="aegis", now=None):
    """Certificate-driven status update (contract §3, amendment 4): only a per-item
    `resolved: True` result from a real completed re-scan may move a `fixed` item to
    `verified`. No other actor or evidence sets `verified`; a `fixed` item that did not
    resolve stays `fixed`; open/in_progress items are untouched (the user must
    acknowledge them via `/fix` first). Returns the list of items that became verified."""
    now = now or datetime.now().strftime("%Y-%m-%d %H:%M")
    by_ref = {it["finding_ref"]: it for it in items}
    verified = []
    for r in results or []:
        if not r.get("resolved"):
            continue
        for ref, it in by_ref.items():
            if it.get("template_id") == r.get("template_id") and it["status"] == "fixed":
                it["status"] = "verified"
                it["verify_ref"] = cert_ref
                it["author"] = author
                it["updated"] = now
                verified.append(it)
    return verified


def board_payload(session, items, updated=None):
    """Render-only board projection (D7): the audit/replay artifact for the work-item
    slice plus summary counts. Purely derived — never written back to the slice."""
    updated = updated or datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = {"open": 0, "in_progress": 0, "fixed": 0, "verified": 0}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {
        "version": REMEDIATION_VERSION,
        "sid": session.sid,
        "target": session.target,
        "updated": updated,
        "counts": counts,
        "items": items,
    }
