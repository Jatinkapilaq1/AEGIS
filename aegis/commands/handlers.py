"""One thin handler per intent (proposal §5.6, parity table §11).

Every handler calls the SAME functions/routes the old button called: session creation,
report generation, compliance mapping, fix generation, verification, persona summaries.
No new engines, no new generation logic. Handlers return either an "action" result or
"conversation" grounding/recommendations/artifacts that the turn worker streams into the
thread as an ai.response.
"""
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config import settings
from aegis.compliance import map_findings, summary_counts
from aegis.fixes import FIX_KB, generate_fix, verify_fixes, certificate
from aegis.intel import refs as refs_mod
from aegis.observability import get_logger
from aegis.reporting import personas as personas_mod, report as report_mod
from aegis.reasoning.risk import assess as risk_assess
from aegis.security import targets as target_auth

VALID_URL = re.compile(r"^https?://[^\s]+$")

_log = get_logger(__name__)


@dataclass
class Services:
    registry: object = None
    resolver: object = None
    artifacts: object = None
    worker: object = None


def _no_session():
    return {"type": "conversation", "grounding": [], "recommendations": [],
            "artifacts": [], "handler_text": None,
            "error": "No session is open. Start with /scan <url> or open a past session "
                     "from the sidebar first."}


def _action(result):
    return {"type": "action", "result": result}


def _conversation(**kwargs):
    return {"type": "conversation", "grounding": kwargs.get("grounding", []),
            "recommendations": kwargs.get("recommendations", []),
            "artifacts": kwargs.get("artifacts", []),
            "handler_text": kwargs.get("handler_text"),
            "force_hypothesis": kwargs.get("force_hypothesis", False),
            "error": kwargs.get("error")}


# ---- actions ----
def handle_scan(slots, context, services):
    target = (slots.get("target") or context.asset or "").strip()
    if not target.startswith(("http://", "https://")):
        target = "http://" + target
    if not VALID_URL.match(target):
        return _action({"ok": False, "error": "Not a valid link. Use a full URL like "
                                              "http://127.0.0.1:8080"})
    # PR-SEC-01 (target authorization contract v1): same choke point as POST /api/sessions.
    decision = target_auth.validate_target(target)
    if decision["enforced"] and not decision["allowed"]:
        _log.info("target.authorization", "target refused",
                  {"host": decision["host_normalized"], "port": decision["port"],
                   "verdict": decision["verdict"], "enforced": decision["enforced"],
                   "reason": decision["reason"]})
        return _action({"ok": False, "error": f"Target refused: {decision['reason']}"})
    sid, reused = services.registry.create(target, owner=getattr(context, "owner", "anonymous"))
    session = services.registry.get(sid)
    if session is not None and hasattr(session, "data"):
        session.data["target_decision"] = decision
    _log.info("target.authorization", "target accepted",
              {"sid": sid, "host": decision["host_normalized"],
               "port": decision["port"], "verdict": decision["verdict"],
               "enforced": decision["enforced"]})
    if not reused:
        session.start()
    return _action({"sid": sid, "target": target, "reused": reused})


def handle_open(slots, context, services):
    session = context.session
    if not session:
        return _action({"ok": False, "error": "No session to open."})
    findings = session.data.get("findings") or []
    return _action({"sid": session.sid, "target": session.target,
                    "state": session.state, "findings": len(findings)})


def handle_report(slots, context, services):
    session = context.session
    if not session:
        return _action({"ok": False, "error": "No session to report on."})
    fmt = (slots.get("format") or context.defaults.get("format") or "pdf").strip().lower()
    if fmt not in ("pdf", "docx", "excel"):
        return _action({"ok": False, "error": "format must be pdf, docx or excel"})
    data = session.data
    findings = data.get("findings") or []
    if not findings:
        return _action({"ok": False, "error": "This session has no findings to report"})
    attack = data.get("attack", {}) or {}
    risk = data.get("risk", {}) or {}
    narrative = data.get("narrative")
    narrative = narrative.get("narrative") if isinstance(narrative, dict) else (narrative or "")
    compliance = map_findings(findings)
    fixes = []
    for f in findings:
        cat = _category(f)
        base = FIX_KB.get(cat, FIX_KB["generic"])
        fixes.append({"finding": f, "category": cat, "summary": base["summary"],
                      "steps": base["steps"], "commands": base["commands"],
                      "verify": base["verify"]})
    fingerprint = {"final_url": session.target, "title": None, "products": []}
    path = report_mod.build(session.target, fingerprint, findings, attack, risk,
                            narrative, fmt, compliance=compliance, fixes=fixes)
    artifact = None
    if services.artifacts:
        artifact = services.artifacts.create(
            session.sid, "report", reference=path,
            text=f"Audit report ({fmt}) ready for {session.target}.",
            author=context.author)
    return _action({"path": path, "name": Path(path).name, "fmt": fmt,
                    "sid": session.sid, "artifact": artifact})


def handle_stop(slots, context, services):
    session = context.session
    if not session:
        return _action({"ok": False, "error": "No running session to stop."})
    session.execution.cancel(reason="stop requested by the user")
    return _action({"ok": True, "sid": session.sid,
                    "message": "Stop requested - the assessment will halt at its next "
                               "checkpoint and preserve partial results."})


def handle_prefs(slots, context, services):
    if services.resolver:
        updates = {}
        if slots.get("format"):
            updates["format"] = slots["format"]
        if slots.get("autopilot") is not None:
            updates["autopilot"] = slots["autopilot"]
        services.resolver.set_defaults(updates)
    return _action({"ok": True, "defaults": context.defaults,
                    "message": "Preferences updated."})


def handle_close(slots, context, services):
    session = context.session
    if not session:
        return _action({"ok": False, "error": "No session to close."})
    session.data["closed"] = True
    session._append({"kind": "closed", "text": "Conversation thread closed.",
                     "ts": _now()})
    return _action({"ok": True, "sid": session.sid,
                    "message": "Thread closed. Start /scan for a new assessment."})


# ---- conversational ----
def _finding_refs(session, findings, limit=5):
    refs = []
    for idx, f in enumerate(findings[:limit]):
        refs.append({"ref": f"finding:{session.sid}:{idx}",
                     "text": f"[{f.get('severity')}] {f.get('name')} at "
                             f"{f.get('matched_at', '')}: {(f.get('info') or '')[:200]}"})
    return refs


def handle_explain(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    findings = session.data.get("findings") or []
    if not findings:
        return _conversation(handler_text="This session has no findings to explain yet.")
    idx = slots.get("finding_index")
    if idx is None:
        idx = context.finding_index
    if idx is None:
        idx = _top_finding_index(findings)
    if idx is None or idx >= len(findings):
        return _conversation(handler_text="I couldn't find that finding index.")
    f = findings[idx]
    cat = _category(f)
    grounding = [{"ref": f"finding:{session.sid}:{idx}",
                  "text": f"[{f.get('severity')}] {f.get('name')} at "
                          f"{f.get('matched_at', '')}: {(f.get('info') or '')[:300]}"}]
    # CR3 §6 explain extension: surface the finding's evidence records and graph node as
    # deterministic deep-link refs. Missing projections yield nothing (never fabricated).
    for link in refs_mod.refs_for_finding(session, idx):
        kind = "node" if link.startswith("node:") else "evidence record"
        grounding.append({"ref": link,
                          "text": f"Investigation deep link to this finding's {kind}."})
    recommendations = [{"ref": f"finding:{session.sid}:{idx}",
                        "text": FIX_KB.get(cat, FIX_KB["generic"])["summary"]}]
    return _conversation(grounding=grounding, recommendations=recommendations,
                         artifacts=[])


def handle_status(slots, context, services):
    session = context.session
    if not session:
        sessions = services.registry.list() if services.registry else []
        if not sessions:
            return _conversation(handler_text="No assessments yet. Start with /scan "
                                              "<url> to assess a target you own.",
                                 force_hypothesis=True)
        latest = sessions[0]
        return _conversation(handler_text=_posture_text(latest),
                             grounding=[{"ref": f"session:{latest['sid']}",
                                         "text": f"Most recent assessment: "
                                                 f"{latest['target']} - {latest['state']}"}])
    findings = session.data.get("findings") or []
    risk = session.data.get("risk") or {}
    text = _posture_text({"target": session.target, "state": session.state,
                          "findings": len(findings), "severity": _sev_counts(findings)})
    if risk.get("score") is not None:
        text += f" Risk score: {risk['score']}/100."
    return _conversation(handler_text=text,
                         grounding=_finding_refs(session, findings, limit=3))


def handle_help(slots, context, services):
    text = ("I can: /scan <url>, /explain [finding #], /report [pdf|docx|excel], /ceo, "
            "/attack_path, /compliance, /fix, /verify, /status, /stop, /prefs, /monitor, "
            "/close. Or just ask in plain English.")
    return _conversation(handler_text=text, force_hypothesis=True)


def handle_attack_path(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    attack = session.data.get("attack") or {}
    if not attack:
        return _conversation(handler_text="No attack path was computed for this session.")
    artifact = services.artifacts.create(session.sid, "attack_path", attack,
                                         author=context.author) \
        if services.artifacts else None
    steps = len(attack.get("steps") or [])
    handler = (attack.get("narrative") or attack.get("summary")
               or f"Attack path computed - {steps} chained steps.")
    return _conversation(
        handler_text=handler,
        grounding=[{"ref": f"artifact:{session.sid}:attack_path:v1",
                    "text": f"{steps} chained steps from entry point to impact."}],
        artifacts=[f"artifact:{session.sid}:attack_path:v1"])


def handle_compliance(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    findings = session.data.get("findings") or []
    if not findings:
        return _conversation(handler_text="No findings to map to compliance controls.")
    mappings = map_findings(findings)
    artifact = services.artifacts.create(session.sid, "compliance_matrix", mappings,
                                         author=context.author) \
        if services.artifacts else None
    counts = summary_counts(mappings)
    text = (f"Compliance mapping ready. Control gaps - ISO 27001: {counts['iso27001']}, "
            f"SOC 2: {counts['soc2']}, GDPR: {counts['gdpr']}. Control-by-control detail is "
            "in the compliance matrix artifact and the audit report.")
    return _conversation(handler_text=text,
                         grounding=[{"ref": f"artifact:{session.sid}:compliance_matrix:v1",
                                     "text": text}],
                         artifacts=[f"artifact:{session.sid}:compliance_matrix:v1"])


def handle_fix(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    findings = session.data.get("findings") or []
    if not findings:
        return _conversation(handler_text="This session has no findings to fix yet.")
    playbook = [generate_fix(f) for f in findings[:5]]
    artifact = services.artifacts.create(session.sid, "fix_plan", playbook,
                                         author=context.author) \
        if services.artifacts else None
    grounding = []
    for i, (f, fx) in enumerate(zip(findings[:5], playbook)):
        grounding.append({"ref": f"finding:{session.sid}:{i}",
                          "text": f"{f.get('name')}: {fx['summary']}"})
    text = (f"Fix plan ready for {len(playbook)} findings - ordered steps and commands "
            "are in the fix plan artifact. Apply them, then /verify to re-scan.")
    artifacts = [f"artifact:{session.sid}:fix_plan:v1"]
    if settings.FEATURE_REMEDIATE:
        # CR4-C (remediation contract §2/§4, D1/D2): the /fix turn IS the user-action
        # acknowledgment for work-items (open -> in_progress -> fixed) and refreshes the
        # exact-match fix plan. Suggestions never mutate the target (fix is
        # target_changing False, no gate). Board artifact rides alongside (D7).
        _track_fix_turn(session, findings, context, services, artifact)
        board = _board_artifact(session, services, context.author)
        if board:
            artifacts.append(f"artifact:{session.sid}:remediation_board:v{board['version']}")
    return _conversation(handler_text=text, grounding=grounding,
                         recommendations=[{"ref": f"artifact:{session.sid}:fix_plan:v1",
                                           "text": "Follow the ordered fix steps, then "
                                                   "re-verify."}],
                         artifacts=artifacts)


def handle_verify(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    findings = session.data.get("findings") or []
    if not findings:
        return _conversation(handler_text="Nothing to verify - no findings recorded.")
    before_ids = [f.get("template_id") for f in findings if f.get("template_id")]
    if not before_ids:
        return _conversation(handler_text="The recorded findings carry no template ids, "
                                          "so a re-scan cannot attribute them.")
    if settings.FEATURE_REMEDIATE:
        return _verify_remediated(session, findings, context, services)
    result = verify_fixes(session.target, before_ids)
    cert = certificate(result, session.target)
    artifact = services.artifacts.create(session.sid, "verification_certificate", cert,
                                         author=context.author) \
        if services.artifacts else None
    text = (f"Verification: {cert['status']}. Before {cert['before']} findings, after "
            f"{cert['after']}. Verified {cert['timestamp']}.")
    if cert.get("remaining"):
        text += " Still open: " + ", ".join(cert["remaining"][:5])
    return _conversation(handler_text=text,
                         grounding=[{"ref": f"artifact:{session.sid}:verification_certificate:v1",
                                     "text": cert["status"]}],
                         artifacts=[f"artifact:{session.sid}:verification_certificate:v1"])


def handle_ceo(slots, context, services):
    session = context.session
    if not session:
        return _no_session()
    findings = session.data.get("findings") or []
    if not findings:
        return _conversation(handler_text="No findings yet - nothing to summarize for "
                                          "executives.")
    attack = session.data.get("attack") or {}
    risk = session.data.get("risk") or risk_assess(findings)
    persona = slots.get("audience") or "CEO / Executive"
    text = personas_mod.generate(persona, findings, attack, risk)
    return _conversation(handler_text=text, grounding=_finding_refs(session, findings, limit=3))


def handle_monitor(slots, context, services):
    return _conversation(
        handler_text="Continuous monitoring is a Phase 7 capability and isn't wired yet. "
                     "For now I can show risk evolution from past sessions with /status, "
                     "or run a fresh /scan.",
        force_hypothesis=True)


def handle_plan(slots, context, services):
    """CR4: compose a plan proposal over the bound session's stored data.

    The plan itself performs no target activity (contract §2.2/§3): it orchestrates
    derive-only steps. The approval gate and step executor live in
    aegis.conversation.plan; this handler only composes and surfaces the proposal."""
    if not settings.FEATURE_PLAN:
        return _conversation(
            handler_text="AI planning isn't enabled (AEGIS_FEATURE_PLAN=off). I can "
                         "still run each step on demand.",
            force_hypothesis=True)
    session = context.session
    if not session:
        return _no_session()
    from aegis.conversation import plan as plan_mod
    goal = slots.get("goal") or session.target
    plan = plan_mod.compose_plan(session, goal, services)
    if plan is None:
        return _conversation(
            handler_text="This session has no findings yet - a plan needs assessed "
                         "data. Run /scan <url> first, then plan the follow-up steps.",
            force_hypothesis=True)
    return _conversation(
        handler_text=f"I drafted a {len(plan['steps'])}-step plan for "
                     f"{session.target}. Review it in the plan panel.",
        force_hypothesis=True)


def handle_delegate(slots, context, services):
    """CR4-B D3 user-direct: /delegate <agent> <goal> routes a goal turn to a
    registered participant with author=<agent> (participant contract §5).

    The capability record is the authorization boundary: the goal must deterministically
    classify to a capability the participant actually lists, and the denial happens
    before any delegated handler runs (P-A5, default-deny). On success the goal turn is a
    normal worker.submit(..., author=<agent>) — same queue, same R3/R6 checks, same
    llm.error failure path (P-A8). This handler is the delegate intent's own shim; it
    never executes the delegated capability itself."""
    if not settings.FEATURE_AGENTS:
        return _conversation(
            handler_text="Delegation isn't enabled (AEGIS_FEATURE_AGENTS=off). I can "
                         "handle that directly.",
            force_hypothesis=True)
    session = context.session
    if not session:
        return _no_session()
    from aegis.commands import classify
    from aegis.commands.registry import get_intent
    from aegis.capabilities import capability_of, get_capability
    from aegis.participants import get_participant

    agent = (slots.get("agent") or "").strip()
    goal = (slots.get("goal") or "").strip()
    if not agent or not goal:
        return _conversation(
            handler_text="To delegate, tell me who and what: /delegate <agent> <goal>, "
                         "e.g. /delegate recon status.",
            force_hypothesis=True)
    rec = get_participant(agent)
    if rec is None or rec["role"] == "user":
        return _conversation(
            handler_text=f"{agent} isn't a registered participant I can delegate to.",
            force_hypothesis=True)
    intent, gslots = classify(goal)
    if intent is None:
        return _conversation(
            handler_text=f"I couldn't turn that goal into a capability for "
                         f"{rec['label']}. Rephrase it as a single action.",
            force_hypothesis=True)
    cap = capability_of(intent)
    if cap is None or get_capability(cap) is None or cap not in rec["capabilities"]:
        return _conversation(
            handler_text=f"{rec['label']} can't run that ({intent}) - it's outside its "
                         f"authorized capabilities.",
            force_hypothesis=True)
    # empty-target block: target-changing work still needs an explicit, sanctioned
    # target (P-A7) - the delegated handler must not run without one.
    meta = get_intent(intent)
    if intent == "scan" and not gslots.get("target") and context.asset:
        gslots["target"] = context.asset
    missing = [s for s in (meta["requires"] if meta else []) if not gslots.get(s)]
    if missing:
        return _conversation(
            handler_text=f"{rec['label']} needs a {missing[0]} before acting. Give me "
                         f"one value, e.g. /delegate {agent} scan http://127.0.0.1:8080.",
            force_hypothesis=True)
    services.worker.submit(session, message=goal, intent=intent, slots=gslots,
                           author=agent)
    return _conversation(
        handler_text=f"Delegated to {rec['label']}: {goal}",
        force_hypothesis=True)


HANDLERS = {
    "scan": handle_scan, "open": handle_open, "explain": handle_explain,
    "report": handle_report, "ceo": handle_ceo, "attack_path": handle_attack_path,
    "compliance": handle_compliance, "fix": handle_fix, "verify": handle_verify,
    "status": handle_status, "stop": handle_stop, "prefs": handle_prefs,
    "monitor": handle_monitor, "plan": handle_plan, "delegate": handle_delegate,
    "close": handle_close,
    "help": handle_help,
}


# ---- helpers ----
def _now():
    import time
    return time.time()


def _category(f):
    from aegis.compliance import classify
    return classify(f)


# ---- CR4-C remediation workflow (docs/specs/remediation_contract_v1.md) ----
def _track_fix_turn(session, findings, context, services, plan_artifact):
    """CR4-C: work-item tracking on the /fix acknowledgment turn (contract §2, D1/D2).

    One item per finding (new items start `open`); every non-verified item advances one
    permitted user-action step (`open -> in_progress -> fixed`); plan_ref/author/updated
    refresh in place. Purely a state-machine + provenance write - no target activity
    (fix stays target_changing False). The slice rides data/sessions/{sid}.json (§12)."""
    from aegis.fixes import advance_work_status, ensure_work_items, REMEDIATION_VERSION
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    slice_ = session.data.setdefault(
        "remediation", {"version": REMEDIATION_VERSION, "items": []})
    items = slice_.setdefault("items", [])
    by_ref = {it["finding_ref"]: it for it in items}
    for candidate in ensure_work_items(findings, session.sid,
                                       author=context.author, now=now):
        ref = candidate["finding_ref"]
        it = by_ref.get(ref)
        if it is None:
            it = dict(candidate)
            items.append(it)
            by_ref[ref] = it
        it["status"] = advance_work_status(it["status"])
        if plan_artifact:
            it["plan_ref"] = plan_artifact["id"]
        it["template_id"] = candidate["template_id"]
        it["name"] = candidate["name"]
        it["severity"] = candidate["severity"]
        it["category"] = candidate["category"]
        it["author"] = context.author
        it["updated"] = now
    _persist_remediation(session, services)
    return slice_


def _verify_remediated(session, findings, context, services):
    """CR4-C: proof-only `verified` (contract §3/§4, amendment 4) on the /verify turn.

    Runs the SAME whole-session `verify_fixes` re-scan as today, diffed per work-item;
    only a per-item `resolved: true` result from a real completed scan may move a `fixed`
    item to `verified`. An unavailable/failed engine changes no work-item (honest).
    `verify` remains the only target-changing capability and keeps its R3 gate (§7)."""
    from aegis.fixes import (apply_verification, certificate, ensure_work_items,
                             REMEDIATION_VERSION, verify_fixes)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    slice_ = session.data.setdefault(
        "remediation", {"version": REMEDIATION_VERSION, "items": []})
    items = slice_.setdefault("items", [])
    by_ref = {it["finding_ref"]: it for it in items}
    for candidate in ensure_work_items(findings, session.sid,
                                       author=context.author, now=now):
        ref = candidate["finding_ref"]
        if ref not in by_ref:
            it = dict(candidate)
            items.append(it)
            by_ref[ref] = it
    before_ids = [f.get("template_id") for f in findings if f.get("template_id")]
    result = verify_fixes(session.target, before_ids, items=items)
    cert = certificate(result, session.target)
    artifact = services.artifacts.create(session.sid, "verification_certificate", cert,
                                         author=context.author) \
        if services.artifacts else None
    verified = []
    if result.get("engine") == "completed":
        verified = apply_verification(items, result.get("results"),
                                      artifact["id"] if artifact else None,
                                      author=context.author, now=now)
    board = _board_artifact(session, services, context.author)
    _persist_remediation(session, services)
    text = (f"Verification: {cert['status']}. Before {cert['before']} findings, after "
            f"{cert['after']}. Verified {cert['timestamp']}.")
    if cert.get("remaining"):
        text += " Still open: " + ", ".join(cert["remaining"][:5])
    if result.get("engine") == "unavailable":
        text += " Re-scan could not run (engine unavailable) - no work-item status changed."
    elif verified:
        text += f" {len(verified)} work-item(s) proven verified by this certificate."
    artifacts = [f"artifact:{session.sid}:verification_certificate:v1"]
    if board:
        artifacts.append(f"artifact:{session.sid}:remediation_board:v{board['version']}")
    return _conversation(handler_text=text,
                         grounding=[{"ref": f"artifact:{session.sid}:verification_certificate:v1",
                                     "text": cert["status"]}],
                         artifacts=artifacts)


def _board_artifact(session, services, author="aegis"):
    """Render-only remediation_board artifact (D7): the audit/replay projection of the
    work-item slice. Derived, never authoritative - the slice + certificates are."""
    from aegis.fixes import board_payload
    slice_ = session.data.get("remediation")
    if not slice_ or not services.artifacts:
        return None
    payload = board_payload(session, slice_.get("items", []))
    try:
        return services.artifacts.create(session.sid, "remediation_board", payload=payload,
                                         author=author)
    except Exception:
        return None


def _persist_remediation(session, services):
    """Durably write the slice via the existing session-persistence seam (§12). A
    registry without a persist() hook (test doubles) is skipped gracefully."""
    reg = services.registry if services else None
    if reg is not None and hasattr(reg, "persist"):
        try:
            reg.persist(session.sid)
        except Exception:
            pass


def _top_finding_index(findings):
    rank = settings.SEVERITY_RANK
    best, best_i = -1, None
    for i, f in enumerate(findings):
        r = rank.get(f.get("severity", "info"), 0)
        if r > best:
            best, best_i = r, i
    return best_i


def _sev_counts(findings):
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        sev = f.get("severity", "info")
        counts[sev] = counts.get(sev, 0) + 1
    return counts


def _posture_text(s):
    sev = s.get("severity") or {}
    parts = [f"{k}: {v}" for k, v in sev.items() if v]
    return (f"Target {s.get('target')} is {s.get('state')} with {s.get('findings', 0)} "
            f"findings" + (" (" + ", ".join(parts) + ")" if parts else "") + ".")
