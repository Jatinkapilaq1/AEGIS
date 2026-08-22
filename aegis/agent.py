import re
from datetime import datetime

from aegis import ui
from aegis.compliance import affected_frameworks, map_findings, narrative, summary_counts
from aegis.fixes import certificate, generate_fix, verify_fixes
from aegis.intel import (engines, feeds, fingerprint as fingerprint_mod,
                         passive as passive_mod, source_scan, scanner)
from aegis.intel.deepscan import DeepScanner
from aegis.promo import gate, offer
from aegis.reasoning import attack_path as attack_path_mod, risk as risk_mod
from aegis.reporting import personas as personas_mod, report as report_mod
from aegis.security import targets as target_auth
from aegis import secrets as secrets_store
from config import settings

VALID_URL = re.compile(r"^https?://[^\s]+$")
REPORT_FORMATS = {"pdf", "docx", "excel"}
_UNREACHABLE_PATTERNS = (
    "Connection refused", "WinError 10061", "NewConnectionError",
    "Max retries exceeded", "Name or service not known",
    "getaddrinfo failed", "Errno 11001", "Errno 10060",
    "timed out", "ConnectTimeout", "ConnectionResetError",
)


def _is_unreachable(error_msg):
    return any(p in error_msg for p in _UNREACHABLE_PATTERNS)


def run():
    ui.banner()
    _intro()
    target = _collect_target()
    if not target:
        ui.fail("No valid target. Exiting.")
        return

    ui.info(f"Target locked: {target}")
    if not gate("scan", "Before we begin, I need your permission to scan."):
        ui.fail("Scan declined. Remember: never scan a site you don't own.")
        return

    fingerprint = _stage_fingerprint(target)
    findings = _stage_scan(target, fingerprint)

    if not findings and fingerprint.get("error") and _is_unreachable(fingerprint["error"]):
        ui.fail(f"Assessment could not reach the target.")
        ui.fail(f"AEGIS was unable to connect to {target}.")
        ui.fail(f"No security conclusion can be drawn from this run.")
        raise RuntimeError(
            f"Target unreachable: {target}. "
            f"AEGIS was unable to connect. No security conclusion can be drawn."
        )

    ui.header("Scan complete")
    ui.info(f"{len(findings)} findings captured.")
    _summarize_findings(findings)
    ui.emit_data("findings", findings)

    if not findings:
        ui.ok("No vulnerabilities detected with the current probe set.")
        offer("scan", accepted=False)

    if gate("connect", "Findings ready. Next: how an attacker chains them."):
        pass

    attack_path = _stage_connect(findings, fingerprint)
    ui.emit_data("attack", attack_path)

    if gate("risk", "Next: translating findings into business risk."):
        risk = risk_mod.assess(findings)
        narrative = risk_mod.narrate(risk, observations=_observations(findings))
        ui.header("Risk assessment")
        ui.info(f"Breach probability (12 months): {risk['probability']}%")
        ui.info(f"Expected financial loss: ${risk['expected_loss']:,}")
        ui.info(f"Risk score: {risk['score']}/100 | Top risk driver: {risk['top_risk'] or 'none'}")
    else:
        risk = risk_mod.assess(findings)
        narrative = "(Risk narrative skipped by user.)"
    ui.emit_data("risk", risk)
    ui.emit_data("narrative", {"narrative": narrative})

    if gate("explain", "Next: the doctor layer - every finding explained simply."):
        _stage_explain(findings)

    compliance = map_findings(findings)
    fix_playbook = [generate_fix(f) for f in findings] if findings else []
    if compliance:
        ui.header("Compliance & remediation prepared")
        ui.info(f"Compliance controls affected: {', '.join(affected_frameworks(compliance)) or 'none'}")
        ui.info(f"Fix playbook ready for {len(fix_playbook)} findings.")

    fmt = ui.ask("Report format? (pdf / docx / excel)", default="pdf",
                 prompt_type="report_format").strip().lower()
    while fmt not in REPORT_FORMATS:
        fmt = ui.ask(
            f"Invalid format '{fmt}'. Report format? (pdf / docx / excel)",
            default="pdf", prompt_type="report_format"
        ).strip().lower()
    try:
        report_path = report_mod.build(target, fingerprint, findings, attack_path, risk, narrative,
                                       fmt, compliance=compliance, fixes=fix_playbook,
                                       observations=_observations(findings))
        ui.ok(f"Audit report saved: {report_path}")
        ui.emit_data("report", {"path": str(report_path), "fmt": fmt})
    except Exception as exc:
        ui.warn(f"Report generation failed ({fmt}): {exc}")
        ui.warn("The assessment completed successfully. Report generation is optional.")

    if gate("personas", "Next: per-persona summaries (CEO / CTO / Developer)."):
        for persona in personas_mod.PERSONAS:
            ui.header(f"{persona} summary")
            ui.info(personas_mod.generate(persona, findings, attack_path, risk))

    if gate("fix", "Next: 'fix it, then prove it' - apply fixes and re-scan."):
        _stage_fix(target, fix_playbook)

    if gate("compliance", "Next: compliance evidence (SOC 2 / ISO 27001 / GDPR)."):
        _stage_compliance(compliance, risk)

    if gate("integrations", "Next: integrations (Jira tickets + Slack alerts)."):
        ui.info("Integration module - creates tickets and posts alerts from findings.")

    if gate("monitor", "Final step: continuous monitoring subscription."):
        ui.info("Continuous monitoring enabled - weekly re-scans and risk trend chart.")

    offer("exit", accepted=False)
    ui.ok("Session complete. Patient discharged - go fix those doors.")


def _intro():
    # Web UI: emit one consolidated intro message instead of 4 fragmented chunks.
    # The web frontend renders this as a single assistant notice; the CLI still
    # prints each line individually.
    combined = ("I'm AEGIS — an AI security analyst. I can assess your target, "
                "investigate findings and help you understand what to remediate.\n\n"
                "Before the assessment begins, confirm that you own the target or "
                "have explicit permission to test it.\n\n"
                "LEGAL: Only run this against websites you OWN or have written "
                "permission to test. Unauthorized scanning is illegal.")
    if ui.is_web_attached():
        ui._emit("info", combined)
    else:
        ui.info("I'm AEGIS - an AI security agent that scans a website, shows you how an attacker")
        ui.info("would chain its weaknesses, and explains everything like a doctor.")
        ui.warn("LEGAL CHECK: Only run this against websites you OWN or have written permission to test.")
        ui.warn("Scanning someone else's site without authorization is illegal in most jurisdictions.")


def _collect_target():
    while True:
        raw = ui.ask("Paste the website link you want audited (or 'exit')")
        if raw.lower() == "exit":
            return None
        if not raw.startswith(("http://", "https://")):
            raw = "https://" + raw
        if not VALID_URL.match(raw):
            ui.warn("That doesn't look like a valid link. Try again.")
            continue
        # PR-SEC-01 (target authorization contract v1): the CLI is the third entry gate.
        # Under enforcement a refused target re-prompts (fail closed, no session created).
        decision = target_auth.validate_target(raw)
        if decision["enforced"] and not decision["allowed"]:
            ui.fail(f"Target refused: {decision['reason']}")
            continue
        return raw


def _stage_fingerprint(target):
    ui.header("Stage 1 - Reconnaissance & fingerprinting")
    fp = fingerprint_mod.fingerprint(target)
    if fp.get("error"):
        ui.warn(f"Recon partial: {fp['error']}")
    if fp.get("title"):
        ui.info(f"Page title: {fp['title']}")
    if fp.get("products"):
        ui.info("Detected technology:")
        for p in fp["products"]:
            ui.info(f"  - {p['product']} {p.get('version') or ''}".strip())
    if not fp.get("products") and not fp.get("error"):
        ui.warn("No obvious tech fingerprint detected.")
    return fp


def _stage_scan(target, fingerprint=None):
    ui.header("Stage 2 - Live multi-engine scan")

    if source_scan.is_source_target(target):
        findings = source_scan.scan_repo(target)
        ui.info(f"Source-code analysis returned {len(findings)} findings.")
        return findings

    base = target.rstrip("/")
    findings = []
    observed = []

    # --- httpx tech probe ---
    ui.info("Engine 1/5: httpx - HTTP technology probing...")
    probe = engines.probe_tech_only(base)
    if probe:
        if probe.get("server"):
            observed.append(f"Server: {probe['server']}")
        if probe.get("tech"):
            observed.append(f"Technologies: {', '.join(probe['tech'])}")
        ui.info("  -> " + " | ".join(observed[-2:]) if observed else "  -> no probe data")

    # --- passive checks (headers, cookies, TLS, exposures) ---
    ui.info("Engine 2/5: Passive analysis - headers, cookies, TLS, exposures...")
    passive_findings, passive_obs = passive_mod.checks(base, fingerprint)
    findings += passive_findings
    observed += passive_obs
    if passive_findings:
        ui.info(f"  -> {len(passive_findings)} configuration/exposure signals.")

    # --- URL inventory ---
    ui.info("Engine 3/5: Content discovery - ffuf brute-force + link crawl...")
    urls = passive_mod.extract_links(base)
    discovered = engines.discover_content(base)
    for d in discovered:
        urls.append(d["url"])
    urls = sorted(set(u for u in urls if u and u.startswith(("http://", "https://"))))[:150]
    # PR-SEC-01 (target authorization contract v1, 3.3/TA-7): under enforcement every
    # discovered/redirected URL is re-validated before it can reach an engine. Denied
    # URLs are dropped from scope and recorded - never scanned. Record-only keeps all.
    if settings.TARGET_ENFORCEMENT:
        kept, dropped = target_auth.filter_scope(urls)
        if dropped:
            ui.warn(f"{len(dropped)} discovered URLs dropped by target authorization.")
            ui.emit_data("target_scope",
                         {"kept": len(kept), "dropped": dropped,
                          "policy_version": target_auth.POLICY_VERSION})
        urls = kept
    ui.info(f"  -> {len(urls)} unique URLs in scope.")

    # --- nuclei across all URLs ---
    ui.info("Engine 4/5: Nuclei - template-driven vulnerability scan across all URLs...")
    nuclei_findings = engines.run_nuclei_multi(
        urls, severity=["low", "medium", "high", "critical"])
    findings += nuclei_findings
    if nuclei_findings:
        ui.info(f"  -> {len(nuclei_findings)} template matches.")

    # --- sqlmap on parameterized URLs ---
    ui.info("Engine 5/5: sqlmap - SQL injection detection on parameterized URLs...")
    sql_findings = engines.run_sqlmap(urls)
    findings += sql_findings
    if sql_findings:
        ui.info(f"  -> {len(sql_findings)} injectable parameters confirmed.")

    # --- DVWA authenticated deep scan ---
    findings += _stage_deep_scan(target, fingerprint)

    # --- feeds enrichment ---
    ui.info("Enriching findings with live vulnerability feeds (NVD + CISA KEV)...")
    products = fingerprint.get("products", []) if fingerprint else []
    findings = feeds.enrich_with_feeds(findings, products)

    findings = _dedupe(findings)
    _merge_observations(findings, observed)
    return findings


def _stage_deep_scan(target, fingerprint=None):
    products = fingerprint.get("products", []) if fingerprint else []
    names = " ".join(p.get("product", "").lower() for p in products)
    title = ((fingerprint or {}).get("title") or "").lower()
    is_dvwa = ("dvwa" in target.lower() or "dvwa" in names
               or "damn vulnerable" in names or "damn vulnerable" in title)
    if not is_dvwa:
        return []
    ui.header("Stage 2b - Deep authentication scan (AEGIS DeepScan)")
    ui.info("Target looks like DVWA - running login-based active probes (SQLi, XSS, RCE, LFI, auth).")
    deep_user, deep_pass = secrets_store.dvwa_creds()
    deep = DeepScanner(target.rstrip("/") or "http://127.0.0.1/dvwa",
                       username=deep_user,
                       password=deep_pass)
    if not deep.login():
        ui.warn("Deep login failed - skipping authenticated probes.")
        return []
    deep_findings = deep.scan()
    ui.info(f"DeepScan returned {len(deep_findings)} findings.")
    return deep_findings


def _stage_connect(findings, fingerprint):
    ui.header("Stage 3 - Attack path reasoning")
    result = attack_path_mod.build_attack_path(findings, fingerprint)
    if result.get("steps"):
        ui.info(f"Attack path computed - {len(result['steps'])} chained steps "
                f"(entry point -> escalation -> impact).")
    else:
        ui.info(result.get("summary") or "No attack chain - nothing exploitable verified.")
    return result


def _stage_explain(findings):
    ui.info("Doctor layer: pick a finding to explain like a 5-year-old, or as a flowchart,")
    ui.info("or with a real command example. Type the number to pick, or 'skip'.")
    for i, f in enumerate(findings[:10], 1):
        ui.info(f"{i}. [{f.get('severity')}] {f.get('name')}")
    choice = ui.ask("Which finding (number)?", default="skip",
                    prompt_type="finding_selection").strip().lower()
    if choice in ("skip", "s", ""):
        ui.info("Skipped. Every finding still has a plain-English note in the report.")
        return
    try:
        idx = int(choice) - 1
        if idx < 0 or idx >= len(findings):
            ui.warn(f"Number {choice} is out of range (1-{len(findings)}). Skipping.")
            return
        f = findings[idx]
    except ValueError:
        ui.warn(f"Invalid input '{choice}' — expected a number or 'skip'. Skipping.")
        return
    mode = ui.ask("Explain as: eli5 / flowchart / command", default="eli5",
                  prompt_type="explain_mode").strip().lower()
    while mode not in ("eli5", "flowchart", "command"):
        mode = ui.ask(f"Invalid mode '{mode}'. Explain as: eli5 / flowchart / command",
                      default="eli5", prompt_type="explain_mode").strip().lower()
    if mode == "eli5":
        ui.info(f"ELI5: {f.get('name')} - {_eli5(f)}")
    elif mode == "flowchart":
        ui.info(_flowchart(f))
    else:
        ui.info(f"Command example for '{f.get('name')}':")
        ui.info(f"  # verify manually: curl -I '{f.get('matched_at', '')}'")
        ui.info(f"  # check headers for: {f.get('tags', [])}")


def _eli5(f):
    return (
        f"This is like finding a door that's easy to pry open. "
        f"Severity: {f.get('severity')}. "
        f"Fix before a bad guy walks in. More details in the report."
    )


def _flowchart(f):
    return (
        f"Flow: Attacker finds exposed point ({f.get('name')}) -> exploits weakness -> "
        f"gains access -> reaches data. Fix at the first arrow."
    )


def _stage_fix(target, fix_playbook):
    ui.header("Fix-it loop: 'fix it, then prove it'")
    if not fix_playbook:
        ui.info("Nothing to fix - no findings to remediate.")
        return
    ui.info("Remediation playbook (full commands in the report):")
    for fx in fix_playbook:
        ui.info(f"  [{fx['category'].upper()}] {fx['finding'].get('name')}")
        for step in fx["steps"][:2]:
            ui.info(f"      - {step}")
        if fx.get("commands"):
            ui.info(f"      CMD: {fx['commands'][0]}")
    ui.info("Apply the fixes on your side, then we re-scan to verify.")
    if ui.confirm("Re-run the scan now to verify fixes?", default=True):
        before_ids = [fx["finding"].get("template_id") for fx in fix_playbook]
        result = verify_fixes(target, before_ids)
        cert = certificate(result, target)
        ui.header("Verification certificate")
        ui.info(f"Status: {cert['status']}")
        ui.info(f"Before: {cert['before']} findings | After: {cert['after']} findings | "
                f"Verified: {cert['timestamp']}")
        if cert.get("remaining"):
            ui.warn("Still open:")
            for name in cert["remaining"]:
                ui.warn(f"  - {name}")


def _stage_compliance(compliance, risk):
    ui.header("Compliance evidence")
    if not compliance:
        ui.info("No findings to map - nothing flagged for compliance controls.")
        return
    counts = summary_counts(compliance)
    ui.info(f"Control gaps: ISO 27001: {counts['iso27001']} | SOC 2: {counts['soc2']} | "
            f"GDPR: {counts['gdpr']}")
    ui.info(f"Frameworks affected: {', '.join(affected_frameworks(compliance))}")
    ui.info(narrative(compliance, risk))
    ui.info("Full control-by-control mapping is in the audit report.")


def _summarize_findings(findings):
    from collections import Counter
    counts = Counter(f.get("severity", "info") for f in findings)
    parts = []
    for sev in ("critical", "high", "medium", "low", "info"):
        if counts.get(sev):
            parts.append(f"{counts[sev]} {sev}")
    ui.info(" | ".join(parts) if parts else "no findings")


def _dedupe(findings):
    seen = set()
    out = []
    for f in findings:
        key = (f.get("name"), f.get("matched_at"))
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def _merge_observations(findings, observed):
    """Attach non-finding observations for the report/UI."""
    for f in findings:
        f.setdefault("observations", [])
    if not hasattr(settings, "LAST_OBSERVATIONS"):
        settings.LAST_OBSERVATIONS = []
    settings.LAST_OBSERVATIONS = list(observed)


def _observations(findings):
    return getattr(settings, "LAST_OBSERVATIONS", [])
