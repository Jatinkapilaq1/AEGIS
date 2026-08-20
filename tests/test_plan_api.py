"""CR4 planning API tests (contract §10/§11, §14 T15 partial).

Feature gate (404 when AEGIS_FEATURE_PLAN=off), GET plan, authorization-only decision
endpoints, step consent, restart. The byte-identity + CR3 23/23 + CR2 11/11 part of T15 is
the full regression run, not an API test.
"""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.web.driver import REGISTRY
from aegis.web.server import app
from aegis.conversation import plan as plan_mod


@pytest.fixture(autouse=True)
def _plan_on():
    was = settings.FEATURE_PLAN
    settings.FEATURE_PLAN = True
    yield
    settings.FEATURE_PLAN = was


def wait_for(predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def make_session(target=None, findings=True):
    sid, _ = REGISTRY.create(target or f"http://planapi-{uuid.uuid4().hex}.test")
    s = REGISTRY.get(sid)
    if findings:
        s.data["findings"] = [{"name": "SQLi", "severity": "high", "matched_at": "/x",
                               "info": "detected"}]
    return sid


def propose(sid, client, message="/plan"):
    r = client.post("/api/intent", json={"message": message, "session_id": sid})
    assert r.status_code == 200
    s = REGISTRY.get(sid)
    assert s.data.get("plan") and s.data["plan"]["status"] == "proposed"
    return s.data["plan"]["plan_id"]


def test_plan_endpoints_gated_by_feature_flag():
    settings.FEATURE_PLAN = False
    try:
        sid = make_session()
        with TestClient(app) as client:
            assert client.get(f"/api/sessions/{sid}/plan").status_code == 404
            assert client.get("/api/plans/whatever").status_code == 404
            assert client.post("/api/plans/whatever/decision",
                               json={"decision": "approve"}).status_code == 404
            assert client.post("/api/plans/whatever/steps/0/decision",
                               json={"decision": "approved"}).status_code == 404
            assert client.post("/api/plans/whatever/restart").status_code == 404
            assert client.get("/api/health").json()["features"]["plan"] is False
    finally:
        settings.FEATURE_PLAN = True


def test_flag_off_byte_identical_capabilities_and_classification():
    """T15: flag off == pre-CR4 surface — no `plan` capability, no `target_changing`
    field, no plan provider, no plan intent, and /plan no longer classifies."""
    from aegis.commands import classify
    settings.FEATURE_PLAN = False
    try:
        with TestClient(app) as client:
            body = client.get("/api/capabilities").json()
        names = [c["name"] for c in body["capabilities"]]
        assert "plan" not in names
        assert all("target_changing" not in c for c in body["capabilities"])
        assert "planning" not in body["providers"]
        assert "plan" not in body["intents"]
        assert classify("/plan")[0] is None
        assert classify("make a plan for the findings")[0] is None
    finally:
        settings.FEATURE_PLAN = True
    assert classify("/plan")[0] == "plan"
    assert classify("propose a plan for the findings")[0] == "plan"


def test_unknown_plan_is_404():
    with TestClient(app) as client:
        assert client.get("/api/plans/nope").status_code == 404
        assert client.post("/api/plans/nope/decision",
                           json={"decision": "approve"}).status_code == 404


def test_propose_via_intent_and_get_plan():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        body = client.get(f"/api/sessions/{sid}/plan").json()
        assert body["plan"]["plan_id"] == pid
        assert body["plan"]["author"] == "aegis"
        assert body["plan"]["hypothesis"] is True
        assert body["plan"]["status"] == "proposed"
        by_id = client.get(f"/api/plans/{pid}").json()
        assert by_id["plan"]["plan_id"] == pid
        assert by_id["session_id"] == sid


def test_reject_plan_via_decision_endpoint():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        r = client.post(f"/api/plans/{pid}/decision", json={"decision": "reject"})
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        body = client.get(f"/api/sessions/{sid}/plan").json()
        assert body["plan"]["status"] == "rejected"
        # a rejected plan cannot be approved
        r = client.post(f"/api/plans/{pid}/decision", json={"decision": "approve"})
        assert r.json()["ok"] is False


def test_approve_runs_single_step_and_completes():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        # prune to a single, fast, derive-only step so the run completes quickly
        s = REGISTRY.get(sid)
        s.data["plan"]["steps"] = [s.data["plan"]["steps"][0]]  # status
        r = client.post(f"/api/plans/{pid}/decision",
                        json={"decision": "approve", "autopilot": True})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert wait_for(lambda: s.data["plan"]["status"] == "complete")
        body = client.get(f"/api/sessions/{sid}/plan").json()
        assert body["plan"]["status"] == "complete"
        assert body["plan"]["steps"][0]["state"] == "completed"


def test_step_decision_endpoint_executes_named_step():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        r = client.post(f"/api/plans/{pid}/decision", json={"decision": "approve"})
        assert r.json()["ok"] is True
        s = REGISTRY.get(sid)
        assert wait_for(lambda: s.data["plan"]["status"] == "running")
        # the plan is awaiting step 0's explicit consent (R3 prompt open)
        assert any(e.get("kind") == "prompt" and not e.get("answered")
                   for e in s.events)
        r = client.post(f"/api/plans/{pid}/steps/0/decision",
                        json={"decision": "approved"})
        assert r.status_code == 200 and r.json()["decision"] == "approved"
        assert wait_for(lambda: s.data["plan"]["steps"][0]["state"] == "completed")
        client.post(f"/api/plans/{pid}/decision", json={"decision": "cancel"})


def test_restart_api_creates_fresh_proposal():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        s = REGISTRY.get(sid)
        s.data["plan"]["steps"] = [s.data["plan"]["steps"][0]]
        client.post(f"/api/plans/{pid}/decision",
                    json={"decision": "approve", "autopilot": True})
        assert wait_for(lambda: s.data["plan"]["status"] == "complete")
        r = client.post(f"/api/plans/{pid}/restart")
        assert r.status_code == 200 and r.json()["ok"] is True
        new = s.data["plan"]
        assert new["plan_id"] != pid
        assert new["status"] == "proposed"
        assert new["autopilot"] is False


def test_plan_events_stream_via_bus():
    sid = make_session()
    with TestClient(app) as client:
        pid = propose(sid, client)
        r = client.post(f"/api/plans/{pid}/decision", json={"decision": "reject"})
        assert r.json()["ok"] is True
        s = REGISTRY.get(sid)
        envs, _ = __import__("aegis.web", fromlist=["bus"]).bus.next(s, 0)
        types = [e["type"] for e in envs if e["type"].startswith("plan.")]
        assert "plan.proposed" in types
        assert "plan.rejected" in types
        plan_env = next(e for e in envs if e["type"] == "plan.proposed")
        assert plan_env["payload"]["author"] == "aegis"
        assert plan_env["payload"]["plan"]["plan_id"] == pid
