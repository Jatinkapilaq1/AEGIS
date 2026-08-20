"""CR4 planning conformance tests (docs/specs/planning_contract_v1.md §14, T1-T18).

Unit-level T1-T14, T16-T18 at the compose/decide/run level. T15 (flag-off + full CR3/CR2
journeys) is the byte-identity regression run; the plan API gate + flag-off 404s live in
test_plan_api.py.
"""
import json
import time
import uuid

import pytest

from aegis.web.driver import REGISTRY
from aegis.web import bus
from aegis.conversation import TurnWorker
from aegis.conversation import plan as plan_mod
from aegis.conversation import interrupt
from aegis.artifacts import ArtifactRegistry
from aegis.commands.handlers import Services
from aegis.context import ContextResolver
from config import settings


@pytest.fixture(autouse=True)
def _investigate_on():
    """Plan staleness derives from the CR3 freshness envelope, whose snapshot versions
    bump on emit_data only when FEATURE_INVESTIGATE is on (driver.emit_data)."""
    was = settings.FEATURE_INVESTIGATE
    settings.FEATURE_INVESTIGATE = True
    yield
    settings.FEATURE_INVESTIGATE = was


def wait_for(predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def make_session(target=None, findings=None):
    sid, _ = REGISTRY.create(target or f"http://plan-{uuid.uuid4().hex}.test")
    s = REGISTRY.get(sid)
    if findings:
        s.data["findings"] = findings
        s.data["attack"] = {"steps": [{"title": "entry"}]}
    return s


def finding(name="SQLi", severity="high"):
    return {"name": name, "severity": severity, "matched_at": "/x", "info": "detected"}


@pytest.fixture
def services(tmp_path):
    arts = ArtifactRegistry(root=tmp_path / "artifacts")
    return Services(registry=REGISTRY, artifacts=arts, worker=TurnWorker())


def plan_kinds(session):
    return [e["kind"] for e in session.events if e["kind"].startswith("plan:")]


def set_steps(session, specs):
    """Replace the composed steps with test steps (e.g. a single target-changing one)."""
    plan = session.data["plan"]
    plan["steps"] = [
        {
            "index": i,
            "step_id": f"{i}:{intent}",
            "intent": intent,
            "capability": {"capability": intent, "target_changing": bool(tc)},
            "target_changing": bool(tc),
            "slots": dict(slots),
            "rationale": f"{intent} step",
            "refs": [],
            "expected_artifact": None,
            "state": "pending",
            "consent": None,
            "result": None,
        }
        for i, (intent, tc, slots) in enumerate(specs)
    ]
    plan_mod._update_plan(session, plan)


# ---------------------------------------------------------------------------
# T1 - consent invariant for target-changing steps
# ---------------------------------------------------------------------------
def test_t1_target_changing_step_never_executes_without_approval(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("scan", True, {"target": s.target})])
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert r["ok"] is True
    # runner must reach the explicit step gate and stop; nothing executes
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    time.sleep(0.3)
    # no scan was dispatched through the router: no intent-recognized event, no turn
    assert not any(e.get("kind") == "intent" and e.get("name") == "scan"
                   for e in s.events)
    assert not any(e.get("kind") == "user" for e in s.events)
    # the target-changing step is parked at the explicit consent gate (§4.3)
    assert s.data["plan"]["steps"][0]["state"] == "awaiting_consent"
    # an open R3 prompt exists (the step consent gate)
    assert interrupt.has_open_gate(s)
    # cancel -> terminal aborted, nothing ran
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")
    assert wait_for(lambda: s.data["plan"]["status"] == "aborted")
    assert not any(e.get("kind") == "chat" and e.get("intent") == "scan" for e in s.events)


# ---------------------------------------------------------------------------
# T2 - registry-driven fail-closed classification
# ---------------------------------------------------------------------------
def test_t2_unclassified_capability_defaults_true():
    from aegis.capabilities import is_target_changing, get_capability
    assert is_target_changing("no_such_capability") is True
    assert get_capability("no_such_capability") is None
    assert is_target_changing("verify") is True
    assert is_target_changing("scan") is True
    assert is_target_changing("explain") is False


def test_t2_proposal_rejects_reference_to_unclassified_capability():
    # The composer validates the whole registry at proposal time and only references
    # registered capabilities; an unclassified record fails registry integrity.
    from aegis.capabilities import validate_capabilities
    with pytest.raises(AssertionError):
        validate_capabilities(intent_names=["plan", "explain", "does_not_exist"])


# ---------------------------------------------------------------------------
# T3 - versioning, re-proposal, scoped step approval
# ---------------------------------------------------------------------------
def test_t3_version_monotonic_and_reproposal_new_plan_id(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    first = s.data["plan"]
    v0 = first["version"]
    assert v0 >= 1
    r = plan_mod.decide_plan(s, first["plan_id"], "reject")
    assert r["ok"] is True
    assert s.data["plan"]["version"] > v0
    plan_mod.compose_plan(s, "plan again", services)
    second = s.data["plan"]
    assert second["plan_id"] != first["plan_id"]
    assert second["version"] >= 1
    assert second["autopilot"] is False


def test_t3_stale_envelope_invalidates_step_approval(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert r["ok"] is True
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    # data moves past the plan's envelope -> step approval refused, plan labeled stale
    s.emit_data("findings", [finding(name="New injection")])
    res = plan_mod.decide_step(s, s.data["plan"]["plan_id"], 0, "approved")
    assert res["ok"] is False
    assert s.data["plan"]["status"] == "stale"


# ---------------------------------------------------------------------------
# T4 - autopilot never satisfies target-changing; only benign writes
# ---------------------------------------------------------------------------
def test_t4_autopilot_does_not_satisfy_target_changing_step(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("scan", True, {"target": s.target})])
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                             services=services)
    assert r["ok"] is True and r["autopilot"] is True
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    time.sleep(0.3)
    # target-changing step still requires EXPLICIT step approval (fail-closed)
    assert s.data["plan"]["steps"][0]["state"] != "completed"
    assert interrupt.has_open_gate(s)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")


def test_t4_autopilot_run_has_no_target_or_setting_writes(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    before = set(s.data.keys())
    # autopilot may only drive the composed non-target-changing steps
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    # no new findings / fixes / reports / remediation written; no new scan session
    assert set(s.data.keys()) == before | {"plan"}
    assert all(x["target_changing"] is False for x in s.data["plan"]["steps"])
    assert len(REGISTRY.sessions) == 1


# ---------------------------------------------------------------------------
# T5 - provenance: hypothesis immutable; output_ref never upgrades tier
# ---------------------------------------------------------------------------
def test_t5_metadata_provenance_immutable(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    assert s.data["plan"]["hypothesis"] is True
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "reject")
    assert s.data["plan"]["hypothesis"] is True
    plan_mod.restart_plan(s, services)
    assert s.data["plan"]["hypothesis"] is True
    pub = plan_mod.public_plan(s)
    assert pub["hypothesis"] is True
    assert all(x["target_changing"] is False for x in pub["steps"])


def test_t6_output_ref_resolves_or_is_honest_empty(services):
    # report-style step produces a real artifact -> output_ref resolves
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("status", False, {}), ("attack_path", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    ref = s.data["plan"]["output_ref"]
    if ref is not None:
        assert services.artifacts.get(ref) is not None
        assert services.artifacts.get(ref)["status"] == "ready"
    # honest-empty when nothing real was produced
    s2 = make_session(findings=[finding()])
    plan_mod.compose_plan(s2, "plan", services)
    set_steps(s2, [("status", False, {})])
    plan_mod.decide_plan(s2, s2.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s2.data["plan"]["status"] == "complete")
    assert s2.data["plan"]["output_ref"] is None


# ---------------------------------------------------------------------------
# T7 - executor reuses the turn-worker path; consent blocks FIFO
# ---------------------------------------------------------------------------
def test_t7_only_submit_primitive_and_no_execution_context(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    # the plan never touched the session's ExecutionContext (never started/attached)
    assert s.execution.state == "pending"
    # the step ran through the turn worker: user/intent/llm/chat events exist
    assert any(e.get("kind") == "intent" and e.get("name") == "status" for e in s.events)
    assert any(e.get("kind") == "llm" and e.get("state") == "completed" for e in s.events)


def test_t7_consent_prompt_blocks_fifo_queue(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    # plan-approval gate is open: the submitted turn must wait behind it (R3)
    services.worker.submit(s, message="status now", intent="status")
    time.sleep(0.4)
    assert not any(e.get("kind") == "chat" for e in s.events)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "reject")
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))


def test_t7_decision_endpoint_writes_consent_and_resolves_gate_only(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    time.sleep(0.2)
    # decision endpoint: sets consent + answers the prompt; nothing else runs
    res = plan_mod.decide_step(s, s.data["plan"]["plan_id"], 0, "approved")
    assert res["ok"] is True
    assert s.data["plan"]["steps"][0]["consent"]["decision"] == "approved"
    assert not any(e.get("kind") == "intent" for e in s.events)
    # the runner then executes the step via the turn worker
    assert wait_for(lambda: s.data["plan"]["steps"][0]["state"] == "completed")
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")


# ---------------------------------------------------------------------------
# T8 - plan.autopilot has no shared code path with prefs.autopilot
# ---------------------------------------------------------------------------
def test_t8_plan_autopilot_independent_of_prefs_autopilot(services):
    resolver = ContextResolver()
    resolver.set_defaults({"autopilot": True})
    services = Services(registry=REGISTRY, artifacts=services.artifacts,
                        worker=services.worker, resolver=resolver)
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    # prefs.autopilot is on, but a fresh plan defaults to off (independent state)
    assert s.data["plan"]["autopilot"] is False
    # approving with autopilot True is an explicit per-plan decision, not prefs
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert s.data["plan"]["autopilot"] is True
    # the preference itself is never mutated by plan operations
    assert resolver.defaults()["autopilot"] is True


# ---------------------------------------------------------------------------
# T9 - stop mid-plan aborts at a checkpoint; completed steps keep refs
# ---------------------------------------------------------------------------
def test_t9_stop_mid_plan_aborts_at_checkpoint(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    # approve step 0 so it executes and completes
    plan_mod.decide_step(s, s.data["plan"]["plan_id"], 0, "approved")
    assert wait_for(lambda: s.data["plan"]["steps"][0]["state"] == "completed")
    # cancel while step 1 is waiting for consent
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")
    assert wait_for(lambda: s.data["plan"]["status"] == "aborted")
    plan = s.data["plan"]
    assert plan["steps"][0]["state"] == "completed"
    assert all(st["state"] in ("pending", "aborted") for st in plan["steps"][1:])
    assert "plan:canceled" in plan_kinds(s)
    assert (plan["decision"] or {}).get("aborted", {}).get("reason") == "canceled by the user"


# ---------------------------------------------------------------------------
# T10 - replay is 1:1 and side-effect free
# ---------------------------------------------------------------------------
def test_t10_replay_identical_and_no_side_effects(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    ev_before = len(s.events)
    envs1, n1 = bus.next(s, 0)
    envs2, n2 = bus.next(s, 0)
    assert n1 == n2 and len(envs1) == len(envs2)
    assert [e["sequence"] for e in envs1] == list(range(n1))
    # snapshot().events equals the projected envelope payloads 1:1
    snap = s.snapshot(0)["events"]
    assert len(snap) == n1
    for idx, env in enumerate(envs1):
        assert env["payload"]["kind"] == snap[idx]["kind"]
    assert len(s.events) == ev_before  # zero side effects on replay


# ---------------------------------------------------------------------------
# T11 - restart = fresh proposal, autopilot not surviving
# ---------------------------------------------------------------------------
def test_t11_restart_fresh_proposal_no_autopilot(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    old_id = s.data["plan"]["plan_id"]
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, old_id, "approve", autopilot=True, services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    new = plan_mod.restart_plan(s, services)
    assert new is not None
    assert new["plan_id"] != old_id
    assert new["status"] == "proposed"
    assert new["autopilot"] is False
    # target-changing steps re-approve: fresh proposal is pending, never auto-running
    assert all(st["state"] == "pending" for st in new["steps"])


# ---------------------------------------------------------------------------
# T12 - stale plans are labeled and non-executable
# ---------------------------------------------------------------------------
def test_t12_stale_plan_non_executable(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    s.emit_data("findings", [finding(name="fresher")])
    assert plan_mod.is_stale(s.data["plan"], s) is True
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert r["ok"] is False and "stale" in r["error"].lower()
    assert s.data["plan"]["status"] == "stale"
    # re-proposal is offered and works (fresh envelope)
    new = plan_mod.restart_plan(s, services)
    assert new is not None and new["status"] == "proposed"
    assert plan_mod.is_stale(new, s) is False


# ---------------------------------------------------------------------------
# T13 - lifecycle transitions
# ---------------------------------------------------------------------------
def test_t13_terminal_state_is_single_aborted():
    assert "aborted" in plan_mod.PLAN_STATUSES
    assert "canceled" not in plan_mod.PLAN_STATUSES
    assert "completed" not in plan_mod.PLAN_STATUSES or "complete" in plan_mod.PLAN_STATUSES


def test_t13_forbidden_and_allowed_transitions(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    pid = s.data["plan"]["plan_id"]
    # proposed -> rejected
    r = plan_mod.decide_plan(s, pid, "reject")
    assert r["ok"] is True and s.data["plan"]["status"] == "rejected"
    # rejected -> approve is FORBIDDEN
    r = plan_mod.decide_plan(s, pid, "approve", services=services)
    assert r["ok"] is False and s.data["plan"]["status"] == "rejected"
    # rejected -> reject again FORBIDDEN
    r = plan_mod.decide_plan(s, pid, "reject")
    assert r["ok"] is False
    # rejected -> cancel FORBIDDEN (only approved/running can be canceled)
    r = plan_mod.decide_plan(s, pid, "cancel")
    assert r["ok"] is False
    # proposed -> cancel FORBIDDEN
    plan_mod.compose_plan(s, "again", services)
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")
    assert r["ok"] is False
    # running -> complete (autopilot single step)
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    # complete -> approve FORBIDDEN
    r = plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert r["ok"] is False
    # step pending -> aborted valid on reject
    s2 = make_session(findings=[finding()])
    plan_mod.compose_plan(s2, "plan", services)
    plan_mod.decide_plan(s2, s2.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s2.data["plan"]["status"] == "running")
    plan_mod.decide_step(s2, s2.data["plan"]["plan_id"], 0, "rejected")
    assert wait_for(lambda: s2.data["plan"]["status"] == "aborted")
    assert s2.data["plan"]["steps"][0]["state"] == "aborted"
    assert "plan:step:aborted" in plan_kinds(s2)
    # running -> reject lands the single terminal stop-state `aborted` (§4.1)
    s3 = make_session(findings=[finding()])
    plan_mod.compose_plan(s3, "plan", services)
    plan_mod.decide_plan(s3, s3.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s3.data["plan"]["status"] == "running")
    r = plan_mod.decide_plan(s3, s3.data["plan"]["plan_id"], "reject")
    assert r["ok"] is True and r["status"] == "aborted"
    assert wait_for(lambda: s3.data["plan"]["status"] == "aborted")
    assert "plan:rejected" in plan_kinds(s3)
    assert "plan:canceled" not in plan_kinds(s3)


def test_t13_canceled_event_maps_to_terminal_aborted(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "cancel")
    assert wait_for(lambda: s.data["plan"]["status"] == "aborted")
    assert "plan:canceled" in plan_kinds(s)
    assert "plan:aborted" not in plan_kinds(s)


# ---------------------------------------------------------------------------
# T14 - security boundary: no plan path reaches target mutation
# ---------------------------------------------------------------------------
def test_t14_composed_plan_is_derive_only():
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan")
    intents = {st["intent"] for st in s.data["plan"]["steps"]}
    assert intents <= {"status", "explain", "attack_path", "compliance", "fix", "report"}
    assert all(st["target_changing"] is False for st in s.data["plan"]["steps"])
    assert all(st["capability"]["target_changing"] is False for st in s.data["plan"]["steps"])


def test_t14_running_plan_writes_no_assessment_data(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    findings_before = len(s.data["findings"])
    set_steps(s, [("status", False, {}), ("attack_path", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", autopilot=True,
                         services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    assert len(s.data["findings"]) == findings_before
    assert "fixes" not in s.data and "remediation" not in s.data
    assert len(REGISTRY.sessions) == 1  # no extra scan session was spawned


# ---------------------------------------------------------------------------
# T16 - plan.* kinds registered + 1:1 projection
# ---------------------------------------------------------------------------
def test_t16_plan_kinds_registered_in_bus_and_protocol_spec():
    # §6 taxonomy is exactly these ten; `plan:started`/`plan:aborted` do not exist.
    for kind in ("plan:proposed", "plan:approved", "plan:rejected", "plan:step:consent",
                 "plan:step:started", "plan:step:completed", "plan:step:aborted",
                 "plan:completed", "plan:canceled", "plan:stale"):
        assert kind in bus.TYPE_BY_KIND, kind
        assert bus.TYPE_BY_KIND[kind] not in bus.REGISTERED_NOT_EMITTED
    assert "plan:started" not in bus.TYPE_BY_KIND
    assert "plan:aborted" not in bus.TYPE_BY_KIND
    spec = (__import__("pathlib").Path(__file__).resolve().parent.parent
            / "docs" / "specs" / "event_protocol_v1.md").read_text(encoding="utf-8")
    for type_ in sorted(set(bus.TYPE_BY_KIND[k] for k in bus.TYPE_BY_KIND
                            if k.startswith("plan:"))):
        assert type_ in spec, type_


def test_t16_plan_events_project_1to1(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    envs, _ = bus.next(s, 0)
    kinds = [e["kind"] for e in s.events if e["kind"].startswith("plan:")]
    assert kinds, "no plan events produced"
    types = {bus.TYPE_BY_KIND[k] for k in kinds}
    for kind in kinds:
        env = next(e for e in envs if e["payload"]["kind"] == kind)
        assert env["type"] == bus.TYPE_BY_KIND[kind]
        assert env["payload"]["plan_id"] == s.data["plan"]["plan_id"]
        assert env["payload"]["version"] == s.data["plan"]["version"]
        assert env["payload"]["author"] == "aegis"
        assert env["payload"]["plan"]["plan_id"] == s.data["plan"]["plan_id"]
    prop = next(e for e in envs if e["type"] == "plan.proposed")
    assert prop["payload"]["hypothesis"] is True
    assert prop["payload"]["goal"]
    assert prop["payload"]["steps_summary"] == [
        {"index": i, "intent": st["intent"], "target_changing": st["target_changing"]}
        for i, st in enumerate(s.data["plan"]["steps"])]


def test_t16_step_lifecycle_events_emitted(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    set_steps(s, [("status", False, {})])
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "approve", services=services)
    assert wait_for(lambda: s.data["plan"]["status"] == "running")
    plan_mod.decide_step(s, s.data["plan"]["plan_id"], 0, "approved")
    assert wait_for(lambda: s.data["plan"]["status"] == "complete")
    kinds = plan_kinds(s)
    for kind in ("plan:step:consent", "plan:step:started", "plan:step:completed",
                 "plan:completed"):
        assert kind in kinds, kind
    assert "plan:started" not in kinds and "plan:aborted" not in kinds
    envs, _ = bus.next(s, 0)
    started = next(e for e in envs if e["type"] == "plan.step.started")
    assert started["payload"]["step_id"] == "0:status"
    assert started["payload"]["intent"] == "status"
    completed = next(e for e in envs if e["type"] == "plan.step.completed")
    assert completed["payload"]["step_id"] == "0:status"
    assert completed["payload"]["honest_empty"] is True  # status step produced nothing
    assert completed["payload"]["author"] == "aegis"


# ---------------------------------------------------------------------------
# T17 - author is always aegis on plan events + data["plan"]
# ---------------------------------------------------------------------------
def test_t17_author_present_on_events_and_data(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    plan_mod.decide_plan(s, s.data["plan"]["plan_id"], "reject")
    assert s.data["plan"]["author"] == "aegis"
    assert plan_mod.public_plan(s)["author"] == "aegis"
    envs, _ = bus.next(s, 0)
    plan_envs = [e for e in envs if e["type"].startswith("plan.")]
    assert plan_envs
    for env in plan_envs:
        assert env["payload"].get("author") == "aegis"


# ---------------------------------------------------------------------------
# T18 - offline-safe, deterministic, no new deps
# ---------------------------------------------------------------------------
def test_t18_offline_proposal_and_serializable(services):
    s = make_session(findings=[finding()])
    plan_mod.compose_plan(s, "plan", services)
    assert any(e["kind"] == "plan:proposed" and e["text"] for e in s.events)
    # fully JSON-safe projection (no services/worker refs leak)
    json.dumps(plan_mod.public_plan(s))
    assert plan_mod.public_plan(s)["goal"] == "plan"
