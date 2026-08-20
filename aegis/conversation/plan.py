"""CR4 AI planning + step execution (docs/specs/planning_contract_v1.md §1-§12).

Compose (registry-grounded, deterministic, hypothesis-labelled), consent (the existing R3
prompt gate, D1), and execute (each approved step through the existing command/handler
path, streamed by the turn worker). The planner never calls an engine, scanner, report
generator or LLM directly and never attaches an ExecutionContext (§7.3, D3) - steps flow
exclusively through `TurnWorker.submit` and `HANDLERS`.

Staleness applies the CR3 freshness rule (§9/G5): a plan carries the snapshot versions it
was proposed against; any source kind moving past that envelope makes the plan
non-executable. `plan.autopilot` is per-plan batch consent (recorded at approval, default
off) with no shared code path with `prefs.autopilot` (§3, T8). Restart is a fresh
"continue plan" proposal with re-approval (D4); autopilot never survives a restart.

Everything is additive and gated by settings.FEATURE_PLAN (§13); with the flag off the CR3
workspace stays byte-identical.
"""
import threading
import time

from config import settings
from aegis.commands.handlers import HANDLERS, Services
from aegis.capabilities import capability_of, is_target_changing, validate_capabilities
from aegis.reasoning import freshness
from aegis.conversation import interrupt

# Author recorded on plan events and data["plan"] (D5). Plans stay hypothesis forever.
AUTHOR = "aegis"

# One terminal stop state (contract §4/A8): `aborted`.
PLAN_STATUSES = ("proposed", "approved", "rejected", "running", "aborted", "complete")

# Contract §4.3 step states: pending -> awaiting_consent -> running -> completed | aborted.
# A non-target-changing step may skip awaiting_consent under autopilot or an explicit
# step approval (pending -> running). There is no `approved` or `failed` step state.
STEP_STATES = ("pending", "awaiting_consent", "running", "completed", "aborted")

CONSENT_TIMEOUT = 600
STEP_TIMEOUT = 300
IDLE_TIMEOUT = 60
STEP_POLL = 0.05

# In-memory runner handles (never persisted; plans themselves live in session.data["plan"]).
RUNNERS = {}


# ---------------------------------------------------------------------------
# composition
# ---------------------------------------------------------------------------
def _capability_ref(intent, slot_values):
    rec = None
    from aegis.capabilities import get_capability
    rec = get_capability(intent)
    if rec is None:
        return None
    return {
        "capability": intent,
        "provider": rec["provider"],
        "mode": rec["mode"],
        "target_changing": bool(rec["target_changing"]),
        "slots": slot_values,
    }


def _expected_artifact(intent):
    return {
        "attack_path": "attack_path",
        "compliance": "compliance_matrix",
        "fix": "fix_plan",
        "report": "report",
        "verify": "verification_certificate",
    }.get(intent)


def _rationale(intent, target):
    return {
        "status": f"Current posture of {target} from stored assessment data.",
        "explain": "Plain-language explanation of the most severe finding.",
        "attack_path": "Chained steps from entry point to impact (stored data).",
        "compliance": "Findings mapped to ISO 27001 / SOC 2 / GDPR controls.",
        "fix": "Ordered remediation steps for the top findings.",
        "report": "Professional audit report (PDF) from the stored assessment.",
        "verify": "Re-scan to prove fixes (live activity - explicit approval only).",
        "scan": "Live assessment of the target (live activity - explicit approval only).",
    }.get(intent, f"{intent} step.")


def _top_finding_index(findings):
    rank = settings.SEVERITY_RANK
    best, best_i = -1, None
    for i, f in enumerate(findings):
        r = rank.get(f.get("severity", "info"), 0)
        if r > best:
            best, best_i = r, i
    return best_i


def compose_plan(session, goal, services=None):
    """Compose a deterministic, registry-grounded plan proposal for a bound session.

    Derive-only steps referencing registered capabilities (all non-target-changing, all
    labelled hypothesis, `author: aegis`). Returns the plan dict and stores it as
    `session.data["plan"]`; emits `plan:proposed` and opens the R3 plan-approval gate.
    Returns None (and proposes nothing) when the session has no assessed data yet - a
    plan needs stored findings, and a live scan is target activity, not a plan step.
    """
    if not session:
        return None
    findings = session.data.get("findings") or []
    if not findings:
        return None
    validate_capabilities()
    existing = session.data.get("plan")

    plan = {
        "plan_id": _new_plan_id(),
        "version": 0,
        "status": "proposed",
        "author": AUTHOR,
        "goal": goal or session.target,
        "target": session.target,
        "session_id": session.sid,
        "hypothesis": True,
        "autopilot": False,
        "envelope": freshness.envelope(freshness.versions(session),
                                       freshness.SNAPSHOT_KINDS),
        "created_at": time.time(),
        "approved_at": None,
        "started_at": None,
        "completed_at": None,
        "decision": None,
        "output_ref": None,
        "steps": [],
    }

    if existing and existing.get("status") in ("proposed", "approved", "running"):
        _supersede(session, existing, superseded_by=plan["plan_id"])

    top = _top_finding_index(findings)
    top = 0 if top is None else top
    step_specs = [
        ("status", {}),
        ("explain", {"finding_index": top}),
        ("attack_path", {}),
        ("compliance", {}),
        ("fix", {}),
        ("report", {"format": "pdf"}),
    ]
    refs = [{"ref": f"session:{session.sid}",
             "text": f"Stored assessment for {session.target}: {len(findings)} findings."}]
    refs.append({"ref": f"finding:{session.sid}:{top}",
                 "text": "Most severe finding drives the explain step."})

    for i, (intent, slots) in enumerate(step_specs):
        plan["steps"].append({
            "index": i,
            "step_id": f"{i}:{intent}",
            "intent": intent,
            "capability": _capability_ref(intent, slots),
            "target_changing": bool(is_target_changing(intent)),
            "slots": dict(slots),
            "rationale": _rationale(intent, session.target),
            "refs": list(refs),
            "expected_artifact": _expected_artifact(intent),
            "state": "pending",
            "consent": None,
            "result": None,
        })

    _update_plan(session, plan)
    _emit_plan(session, "plan:proposed",
               f"Plan proposed for {session.target} ({len(plan['steps'])} steps) - "
               "awaiting approval.",
               extra={
                   "goal": plan["goal"],
                   "steps_summary": [
                       {"index": st["index"], "intent": st["intent"],
                        "target_changing": bool(st["target_changing"])}
                       for st in plan["steps"]
                   ],
                   "hypothesis": True,
               })
    _open_gate(session, _plan_prompt_text(plan))
    return plan


def _supersede(session, plan, superseded_by=None):
    """Mark an existing live plan non-executable by a newer proposal (contract §4)."""
    plan["status"] = "stale"
    for step in plan.get("steps", []):
        if step.get("state") in ("pending", "awaiting_consent", "running"):
            step["state"] = "aborted"
    _update_plan(session, plan)
    _emit_plan(session, "plan:stale",
               f"Plan {plan['plan_id']} superseded by a newer proposal.",
               extra={"superseded_by": superseded_by})


def restart_plan(session, services=None):
    """D4: restart = history preserved + a fresh 'continue plan' proposal with
    re-approval. Autopilot never survives a restart."""
    existing = session.data.get("plan") if session else None
    goal = existing.get("goal") if existing else None
    plan = compose_plan(session, goal, services)
    return plan


def _new_plan_id():
    import uuid
    return uuid.uuid4().hex[:12]


def _plan_prompt_text(plan):
    names = ", ".join(s["intent"] for s in plan["steps"])
    return (f"Plan {plan['plan_id']} for {plan['target']}: {len(plan['steps'])} steps "
            f"({names}). Approve to start, or reject.")


def _open_gate(session, text):
    """Open the R3 prompt gate for plan/step consent (never auto-resolved)."""
    with session.cond:
        session._append({"kind": "prompt", "text": text, "default": "approve",
                         "ts": time.time()})


# ---------------------------------------------------------------------------
# decision (authorization-only; execution always flows from the runner)
# ---------------------------------------------------------------------------
def decide_plan(session, plan_id, action, decision=None, autopilot=None, services=None):
    """Record a user decision and resolve the R3 gate. Authorization only - no handler,
    no engine, no data write beyond the plan record. Execution starts the runner, which
    drives steps through the existing command/handler path."""
    plan = session.data.get("plan") if session else None
    if not plan or plan.get("plan_id") != plan_id:
        return {"ok": False, "error": "Plan not found."}
    status = plan.get("status")

    if action == "approve":
        if status not in ("proposed",):
            return {"ok": False, "error": f"Plan is {status}, not awaiting approval."}
        if is_stale(plan, session):
            mark_stale(session, plan)
            return {"ok": False, "error": "Plan is stale - data moved past its "
                                          "envelope. Ask for a fresh plan."}
        with session.cond:
            plan["status"] = "approved"
            plan["approved_at"] = time.time()
            plan["autopilot"] = bool(autopilot)
            plan["decision"] = {"decision": "approved", "by": "user",
                                "autopilot": bool(autopilot), "ts": time.time()}
        _update_plan(session, plan)
        session.post_answer("approved")
        _emit_plan(session, "plan:approved",
                   f"Plan {plan['plan_id']} approved - starting execution.",
                   extra={"approved_at": plan["approved_at"]})
        if not services or not services.worker:
            abort_plan(session, plan, "no step executor available")
            return {"ok": False, "error": "No step executor available."}
        runner = PlanRunner(session, plan, services)
        RUNNERS[plan_id] = runner
        runner.start()
        return {"ok": True, "plan_id": plan_id, "status": "approved",
                "autopilot": bool(autopilot)}

    if action == "reject":
        # §4.1: reject is valid from proposed/approved (terminal `rejected`) AND while
        # running (terminal `aborted` - the plan had begun executing). One terminal
        # stop-state; the event is always plan:rejected.
        if status not in ("proposed", "approved", "running"):
            return {"ok": False, "error": f"Plan is {status} - cannot reject now."}
        reject_at = time.time()
        with session.cond:
            plan["status"] = "aborted" if status == "running" else "rejected"
            plan["decision"] = {"decision": "rejected", "by": "user",
                                "rejected_at": reject_at, "ts": reject_at}
            if status == "running":
                for step in plan.get("steps", []):
                    if step.get("state") in ("pending", "awaiting_consent"):
                        step["state"] = "aborted"
        _update_plan(session, plan)
        session.post_answer("rejected")
        _emit_plan(session, "plan:rejected",
                   f"Plan {plan['plan_id']} rejected - "
                   + ("execution stopped." if status == "running"
                      else "nothing executed."),
                   extra={"rejected_at": reject_at,
                          "reason": "rejected while running" if status == "running"
                          else None})
        return {"ok": True, "plan_id": plan_id, "status": plan["status"]}

    if action == "cancel":
        if status not in ("approved", "running"):
            return {"ok": False, "error": f"Plan is {status} - cannot cancel now."}
        abort_plan(session, plan, "canceled by the user", event_kind="plan:canceled")
        session.post_answer("canceled")
        return {"ok": True, "plan_id": plan_id, "status": "aborted"}

    return {"ok": False, "error": f"Unknown decision action: {action}"}


def decide_step(session, plan_id, index, decision):
    """Step-level consent (contract §2.3): one named step, exact index, non-stale plan,
    running state, unchanged composition. Authorization only; the runner acts on it."""
    plan = session.data.get("plan") if session else None
    if not plan or plan.get("plan_id") != plan_id:
        return {"ok": False, "error": "Plan not found."}
    if plan.get("status") != "running":
        return {"ok": False, "error": f"Plan is {plan.get('status')} - steps are not "
                                      "awaiting consent."}
    if is_stale(plan, session):
        mark_stale(session, plan)
        return {"ok": False, "error": "Plan is stale - steps cannot be approved."}
    try:
        step = plan["steps"][int(index)]
    except (ValueError, TypeError, IndexError):
        return {"ok": False, "error": "Step not found."}
    if decision not in ("approved", "rejected"):
        return {"ok": False, "error": "decision must be approved or rejected"}
    with session.cond:
        step["consent"] = {"decision": decision, "by": "user", "ts": time.time()}
    _update_plan(session, plan)
    session.post_answer(decision)
    return {"ok": True, "plan_id": plan_id, "index": step["index"],
            "decision": decision}


# ---------------------------------------------------------------------------
# staleness (CR3 freshness rule, contract §9/G5)
# ---------------------------------------------------------------------------
def is_stale(plan, session):
    snap = (plan.get("envelope") or {}).get("snapshot") or {}
    current = freshness.versions(session)
    return any(int(snap.get(kind, 0)) < int(current.get(kind, 0))
               for kind in snap)


def mark_stale(session, plan):
    if plan.get("status") in ("stale", "aborted", "complete", "rejected"):
        return
    with session.cond:
        plan["status"] = "stale"
        for step in plan.get("steps", []):
            if step.get("state") in ("pending", "awaiting_consent", "running"):
                step["state"] = "aborted"
    _update_plan(session, plan)
    _emit_plan(session, "plan:stale",
               f"Plan {plan['plan_id']} is stale - data moved past its envelope. "
               "Propose a fresh plan to continue.",
               extra={"superseded_by": None})


# ---------------------------------------------------------------------------
# event + storage helpers
# ---------------------------------------------------------------------------
def abort_plan(session, plan, reason, event_kind=None):
    """Abort into the single terminal stop state `aborted` (A8).

    A user-initiated stop emits `plan:canceled`; runtime/system failures set the state
    only (the taxonomy has no plan-level crash event - the failing step emits
    `plan:step:aborted` and the R8 interruption summary reports honestly)."""
    if plan.get("status") in ("aborted", "complete", "stale", "rejected"):
        return
    with session.cond:
        plan["status"] = "aborted"
        plan["decision"] = plan.get("decision") or {}
        plan["decision"]["aborted"] = {"reason": reason, "ts": time.time()}
        for step in plan.get("steps", []):
            if step.get("state") in ("pending", "awaiting_consent", "running"):
                step["state"] = "aborted"
    _update_plan(session, plan)
    if event_kind:
        _emit_plan(session, event_kind, f"Plan {plan['plan_id']} aborted: {reason}",
                   extra={"reason": reason})


def _update_plan(session, plan):
    with session.cond:
        plan["version"] = plan.get("version", 0) + 1
        session.data["plan"] = plan
        session.cond.notify_all()


def _emit_plan(session, kind, text, extra=None):
    """Append a plan.* event. Every envelope carries `author`, `plan_id` and `version`
    (contract §6); `extra` holds the per-kind payload fields."""
    plan = session.data.get("plan")
    event = {"kind": kind, "text": text,
             "plan_id": plan.get("plan_id") if plan else None,
             "version": plan.get("version") if plan else None,
             "author": AUTHOR, "ts": time.time()}
    if extra:
        event.update(extra)
    with session.cond:
        session._append(event)


def current_plan(session):
    return session.data.get("plan") if session else None


def session_for_plan(registry, plan_id):
    if not registry:
        return None
    with registry.lock:
        for s in registry.sessions.values():
            plan = s.data.get("plan")
            if plan and plan.get("plan_id") == plan_id:
                return s
    return None


def public_plan(session):
    """Stable, JSON-safe projection of the plan (never the services/worker refs)."""
    plan = current_plan(session)
    if not plan:
        return None
    out = {
        "plan_id": plan.get("plan_id"),
        "version": plan.get("version"),
        "status": plan.get("status"),
        "author": plan.get("author"),
        "goal": plan.get("goal"),
        "target": plan.get("target"),
        "session_id": plan.get("session_id"),
        "hypothesis": bool(plan.get("hypothesis")),
        "autopilot": bool(plan.get("autopilot")),
        "envelope": plan.get("envelope"),
        "created_at": plan.get("created_at"),
        "approved_at": plan.get("approved_at"),
        "started_at": plan.get("started_at"),
        "completed_at": plan.get("completed_at"),
        "decision": plan.get("decision"),
        "output_ref": plan.get("output_ref"),
        "steps": [
            {
                "index": s.get("index"),
                "step_id": s.get("step_id") or f"{s.get('index')}:{s.get('intent')}",
                "intent": s.get("intent"),
                "capability": s.get("capability"),
                "target_changing": bool(s.get("target_changing")),
                "slots": dict(s.get("slots") or {}),
                "rationale": s.get("rationale"),
                "refs": list(s.get("refs") or []),
                "expected_artifact": s.get("expected_artifact"),
                "state": s.get("state"),
                "consent": s.get("consent"),
                "result": s.get("result"),
            }
            for s in (plan.get("steps") or [])
        ],
    }
    return out


# ---------------------------------------------------------------------------
# executor
# ---------------------------------------------------------------------------
def _action_confirm(intent, result):
    if result.get("error"):
        return result["error"]
    if intent == "report":
        return f"Report generated: {result.get('name')} (session {result.get('sid')})."
    if intent == "scan":
        return f"Assessment started for {result.get('target')} ({result.get('sid')})."
    return "Done."


class PlanRunner:
    """Drives an approved plan, one step at a time, through the existing command/handler
    path and the turn worker. Never calls an engine directly and never attaches an
    ExecutionContext (D3). Checks the plan is still live and current at every boundary."""

    def __init__(self, session, plan, services):
        self.session = session
        self.plan = plan
        self.services = services
        self.worker = services.worker
        self.manager = interrupt.InterruptManager()

    def start(self):
        t = threading.Thread(target=self._run, daemon=True)
        t.start()

    # ---- boundaries ----
    def _current(self):
        plan = self.session.data.get("plan")
        return plan if plan and plan.get("plan_id") == self.plan.get("plan_id") else None

    def _check_stale(self):
        plan = self._current()
        if plan is None:
            return False
        if is_stale(plan, self.session):
            mark_stale(self.session, plan)
            return True
        return False

    def _abort(self, plan, reason, event_kind=None):
        if plan.get("status") in ("aborted", "complete", "stale", "rejected"):
            return
        with self.session.cond:
            plan["status"] = "aborted"
            plan["decision"] = plan.get("decision") or {}
            plan["decision"]["aborted"] = {"reason": reason, "ts": time.time()}
            for step in plan.get("steps", []):
                if step.get("state") in ("pending", "awaiting_consent", "running"):
                    step["state"] = "aborted"
        _update_plan(self.session, plan)
        if event_kind:
            _emit_plan(self.session, event_kind,
                       f"Plan {plan['plan_id']} aborted: {reason}",
                       extra={"reason": reason})

    # ---- main loop ----
    def _run(self):
        try:
            self._run_steps()
        except Exception as exc:
            plan = self._current()
            if plan and plan.get("status") == "running":
                with self.session.cond:
                    plan["status"] = "aborted"
                    plan["decision"] = plan.get("decision") or {}
                    plan["decision"]["aborted"] = {"reason": f"runner error: {exc}",
                                                   "ts": time.time()}
                    for step in plan.get("steps", []):
                        if step.get("state") in ("pending", "awaiting_consent",
                                                 "running"):
                            step["state"] = "aborted"
                _update_plan(self.session, plan)

    def _run_steps(self):
        plan = self._current()
        if not plan or plan.get("status") != "approved":
            return
        if self._check_stale():
            return
        with self.session.cond:
            plan["status"] = "running"
            plan["started_at"] = time.time()
        _update_plan(self.session, plan)

        for step in plan.get("steps") or []:
            plan = self._current()
            if not plan or plan.get("status") != "running":
                break
            if self._check_stale():
                break
            if not self._consent(step):
                break
            if self._check_stale():
                break
            if not self._execute(step):
                plan = self._current()
                if plan and plan.get("status") == "running":
                    self._abort(plan, f"step '{step.get('intent')}' failed")
                break

        plan = self._current()
        if plan and plan.get("status") == "running":
            with self.session.cond:
                plan["status"] = "complete"
                plan["completed_at"] = time.time()
                plan["output_ref"] = self._output_ref(plan)
            _update_plan(self.session, plan)
            _emit_plan(self.session, "plan:completed",
                       f"Plan {plan['plan_id']} complete - {len(plan['steps'])} steps "
                       "executed.",
                       extra={"output_refs": plan.get("output_ref")})

    # ---- step consent ----
    def _consent(self, step):
        plan = self._current()
        autopilot = bool(plan.get("autopilot")) and not step.get("target_changing")
        if autopilot:
            # pending -> running directly (non-target-changing, autopilot covers it)
            with self.session.cond:
                step["consent"] = {"decision": "approved", "by": "autopilot",
                                   "ts": time.time()}
                step["state"] = "running"
            _update_plan(self.session, plan)
            return True
        if step.get("target_changing"):
            # Fail-closed: live target activity ALWAYS needs explicit step approval,
            # even under plan autopilot (contract §2.2, §3).
            autopilot = False
        plan = self._current()
        with self.session.cond:
            step["state"] = "awaiting_consent"
        _update_plan(self.session, plan)
        _emit_plan(self.session, "plan:step:consent",
                   f"Plan step {step['index'] + 1} of {len(plan['steps'])}: "
                   f"run '{step['intent']}' on {self.session.target}?",
                   extra={"step_id": step.get("step_id")
                          or f"{step.get('index')}:{step.get('intent')}",
                          "intent": step.get("intent"),
                          "requires_approval": True})
        _open_gate(self.session,
                   f"Plan step {step['index'] + 1} of {len(plan['steps'])}: "
                   f"run '{step['intent']}' on {self.session.target}? Approve or reject.")
        deadline = time.time() + CONSENT_TIMEOUT
        while time.time() < deadline:
            plan = self._current()
            if not plan or plan.get("status") != "running":
                return False
            consent = step.get("consent")
            if consent:
                if consent.get("decision") == "approved":
                    # awaiting_consent -> running (explicit step approval, §4.3)
                    with self.session.cond:
                        step["state"] = "running"
                    _update_plan(self.session, plan)
                    return True
                # awaiting_consent -> aborted (user rejects the step, §4.3)
                with self.session.cond:
                    step["state"] = "aborted"
                _update_plan(self.session, plan)
                _emit_plan(self.session, "plan:step:aborted",
                           f"Plan step {step['index'] + 1} '{step['intent']}' "
                           "rejected by the user.",
                           extra={"step_id": step.get("step_id")
                                  or f"{step.get('index')}:{step.get('intent')}",
                                  "reason": "rejected by the user"})
                self._abort(plan, f"step '{step.get('intent')}' rejected by the user")
                return False
            time.sleep(STEP_POLL)
        self._abort(plan, "step consent timed out")
        return False

    # ---- step execution ----
    def _execute(self, step):
        session = self.session
        step_id = step.get("step_id") or f"{step.get('index')}:{step.get('intent')}"
        _emit_plan(session, "plan:step:started",
                   f"Plan step {step['index'] + 1}: '{step['intent']}' started.",
                   extra={"step_id": step_id, "intent": step.get("intent"),
                          "execution_id": None})
        if not _wait_idle(session, self.manager, IDLE_TIMEOUT):
            return self._finish_step(step, False, step_id, None,
                                     "session not idle")
        ctx = None
        if self.services and self.services.resolver:
            try:
                ctx = self.services.resolver.resolve(
                    session_id=session.sid, registry=self.services.registry,
                    finding_index=(step.get("slots") or {}).get("finding_index"))
            except Exception:
                ctx = None
        from aegis.context import Context
        ctx = ctx or Context(session=session, asset=session.target)
        # PR-SEC-02 (§5.3): plan steps execute under the session's owner so any
        # handler-created sub-objects (e.g. /scan) inherit the authenticated identity
        # instead of "anonymous". Never client-controlled.
        try:
            from aegis.web.auth import effective_owner
            ctx.owner = effective_owner(session)
        except Exception:
            pass
        result = HANDLERS[step["intent"]](step.get("slots") or {}, ctx,
                                          self.services or Services())
        if result.get("type") == "action":
            handler_text = _action_confirm(step["intent"], result.get("result") or {})
            grounding, recommendations, artifacts = [], [], []
            step_result = result.get("result")
        else:
            step_result = result.get("result")
            handler_text = result.get("handler_text") or result.get("error")
            grounding = result.get("grounding") or []
            recommendations = result.get("recommendations") or []
            artifacts = result.get("artifacts") or []
        message = (f"Plan step {step['index'] + 1}: {step['intent']} "
                   f"({step.get('rationale') or ''})")
        # Snapshot BEFORE submit: the worker may complete the turn before submit()
        # returns, so the completed event is always at index >= base.
        base = len(session.events)
        ok = self.worker.submit(
            session, message=message, intent=step["intent"],
            slots=step.get("slots") or {}, grounding=grounding,
            recommendations=recommendations, artifacts=artifacts,
            handler_text=handler_text,
            finding_index=(step.get("slots") or {}).get("finding_index"),
            force_hypothesis=bool(result.get("force_hypothesis", True)))
        if not ok:
            return self._finish_step(step, False, step_id, step_result,
                                     "turn queue overflow")
        done = _wait_for_step_done(session, base, STEP_TIMEOUT)
        return self._finish_step(step, done, step_id, step_result,
                                 "step turn failed" if not done else None)

    def _finish_step(self, step, done, step_id, step_result, failure_reason):
        """Label the step's terminal state and emit the step lifecycle event. Completion
        is only recorded while the plan is still live; otherwise the step is `aborted`
        (partial work is never silently presented as success)."""
        session = self.session
        plan = self._current()
        live = plan is not None and plan.get("status") == "running"
        if done and live:
            ref = self._step_output_ref(step)
            with session.cond:
                step["state"] = "completed"
                step["output_ref"] = ref
                if step_result is not None:
                    step["result"] = step_result
            if plan:
                _update_plan(session, plan)
            _emit_plan(session, "plan:step:completed",
                       f"Plan step {step['index'] + 1} '{step['intent']}' completed.",
                       extra={"step_id": step_id, "intent": step.get("intent"),
                              "output_ref": ref, "refs": step.get("refs") or [],
                              "honest_empty": not ref,
                              "author": AUTHOR})
            return True
        reason = failure_reason or "aborted while the plan stopped"
        with session.cond:
            step["state"] = "aborted"
        if plan:
            _update_plan(session, plan)
        _emit_plan(session, "plan:step:aborted",
                   f"Plan step {step['index'] + 1} '{step['intent']}' "
                   f"did not complete: {reason}",
                   extra={"step_id": step_id, "reason": reason})
        return False

    def _step_output_ref(self, step):
        """Resolve the step's produced artifact (contract §5.4/§5.5). `None` when the
        step's expected artifact type produced nothing real -> honest-empty."""
        services = self.services
        if not services or not services.artifacts:
            return None
        atype = step.get("expected_artifact")
        if not atype:
            return None
        rec = services.artifacts.latest(self.session.sid, atype)
        return rec["id"] if rec else None

    def _output_ref(self, plan):
        services = self.services
        if not services or not services.artifacts:
            return None
        produced = []
        for step in plan.get("steps") or []:
            atype = step.get("expected_artifact")
            if not atype:
                continue
            rec = services.artifacts.latest(self.session.sid, atype)
            if rec:
                produced.append(rec)
        if not produced:
            return None
        best = max(produced, key=lambda r: (r.get("created_at") or 0,
                                            r.get("version") or 0))
        return best["id"]


# ---------------------------------------------------------------------------
# waiters (queue is FIFO; one consumer per session - the next completed turn after
# submit is this step's)
# ---------------------------------------------------------------------------
def _wait_idle(session, manager, timeout):
    """Wait until the session's turn queue is empty and no turn is in flight."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        in_flight = False
        with session.cond:
            for ev in reversed(session.events):
                if ev.get("kind") == "llm":
                    in_flight = ev.get("state") == "started"
                    break
        if manager.queue_for(session.sid).size() == 0 and not in_flight:
            return True
        time.sleep(STEP_POLL)
    return False


def _wait_for_step_done(session, base_index, timeout):
    """Wait for the llm.completed that follows our submit (index >= base_index)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with session.cond:
            events = session.events
            window = events[base_index:]
        for ev in window:
            if ev.get("kind") == "llm":
                if ev.get("state") == "completed":
                    return True
                if ev.get("state") == "error":
                    return False
        time.sleep(STEP_POLL)
    return False
