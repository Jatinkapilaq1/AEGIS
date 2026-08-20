"""CR4-B participant API tests (participant contract §5, §8, §9, §11 — P-A5, P-A7,
P-A8, P-A16).

The delegation surface is authorization-only: it enforces the capability record before
any handler runs (P-A5), is session-scoped and traversal-guarded with the flag off
404ing everything (P-A16), never bypasses consent (P-A7), and routes failures through
the existing `llm.error` path (P-A8). Execution always flows through the existing
router/handler/worker path — nothing runs inside the endpoint, and no participant is
active until delegated.
"""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.web.server import app, _worker
from aegis.web.driver import REGISTRY
from aegis import capabilities as capabilities_mod
from aegis import participants as participants_mod


@pytest.fixture
def agents_on():
    was = settings.FEATURE_AGENTS
    settings.FEATURE_AGENTS = True
    yield
    settings.FEATURE_AGENTS = was


def wait_for(predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.03)
    return False


def make_session():
    sid, _ = REGISTRY.create(f"http://agent-api-{uuid.uuid4().hex[:8]}.test")
    return REGISTRY.get(sid)


def turn_events(sid):
    return [e for e in REGISTRY.get(sid).events
            if e.get("kind") in ("user", "intent", "chat")]


def _has_chat(sid):
    return any(e.get("kind") == "chat" for e in REGISTRY.get(sid).events)


def _has_llm_error(sid):
    return any(e.get("kind") == "llm" and e.get("state") == "error"
               for e in REGISTRY.get(sid).events)


# ---- P-A16: session-scoped, traversal-guarded, flag-off 404 ----

def test_participant_endpoints_404_with_flag_off():
    with TestClient(app) as client:
        assert client.get("/api/participants").status_code == 404
        assert client.get("/api/participants/recon").status_code == 404
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": "any", "message": "/status"})
        assert r.status_code == 404


def test_participants_list_and_detail_with_flag_on(agents_on):
    with TestClient(app) as client:
        data = client.get("/api/participants").json()
        pids = {p["id"] for p in data["participants"]}
        assert {"user", "aegis", "recon", "analysis", "compliance"} <= pids
        rec = client.get("/api/participants/recon").json()
        assert rec["id"] == "recon"
        assert rec["role"] == "specialist"
        assert "scan" in rec["capabilities"]


# ---- CR4-C (remediation contract §6): remediation participant inert flag-off ----

def test_remediation_participant_hidden_when_flag_off(agents_on):
    # With AEGIS_FEATURE_REMEDIATE off the remediation record is inert: it is never
    # listed, never resolvable, and delegation to it fails closed - with the agents flag
    # on, the record stays hidden regardless (feature-independence, D6).
    with TestClient(app) as client:
        data = client.get("/api/participants").json()
        assert "remediation" not in {p["id"] for p in data["participants"]}
        assert client.get("/api/participants/remediation").status_code == 404
        s = make_session()
        r = client.post("/api/participants/remediation/delegate",
                        json={"session_id": s.sid, "message": "/fix"})
        assert r.status_code == 404


def test_remediation_participant_visible_with_flag_on(agents_on, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "FEATURE_REMEDIATE", True)
    with TestClient(app) as client:
        data = client.get("/api/participants").json()
        rec = {p["id"]: p for p in data["participants"]}["remediation"]
        assert rec["capabilities"] == ["fix", "verify"]
        detail = client.get("/api/participants/remediation").json()
        assert detail["role"] == "specialist"


def test_remediation_delegation_runs_through_existing_path(agents_on, monkeypatch):
    # delegation to the remediation specialist is a normal attributed turn - the same
    # queue, gate, and llm.error path; nothing new runs inside the endpoint (P-A5/A8).
    from config import settings
    monkeypatch.setattr(settings, "FEATURE_REMEDIATE", True)
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/remediation/delegate",
                        json={"session_id": s.sid, "message": "/fix"})
        assert r.status_code == 200
        assert r.json()["participant"] == "remediation"
        assert r.json()["capability"] == "fix"
        assert wait_for(lambda: _has_chat(s.sid))
        evs = turn_events(s.sid)
        assert evs and all(e.get("author") == "remediation" for e in evs)


def test_delegate_unknown_session_traversal_guard(agents_on):
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": "no-such-session", "message": "/status"})
        assert r.status_code == 404
        assert "Session not found" in r.json()["detail"]


def test_delegate_unknown_participant_fails_closed(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/ghost/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 404
        assert not any(e.get("kind") == "user" for e in s.events)


def test_delegate_cannot_target_the_user_participant(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/user/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 404


# ---- P-A5: capability-record enforcement, denied before any handler runs ----

def test_delegate_out_of_record_capability_denied_before_any_handler(agents_on):
    # compliance owns compliance/report/status; a scan goal is out of record -> the
    # request is denied and NOTHING is queued (no user event, no handler, no turn).
    s = make_session()
    with TestClient(app) as client:
        before = len(s.events)
        r = client.post("/api/participants/compliance/delegate",
                        json={"session_id": s.sid,
                              "message": "scan http://127.0.0.1:8080"})
        assert r.status_code == 403
        assert "not authorized" in r.json()["detail"]
        assert len(s.events) == before
        assert len(REGISTRY.sessions) == 1  # no scan session was created


def test_delegate_unresolvable_goal_denied(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "lorem ipsum dolor"})
        assert r.status_code == 400
        assert len(s.events) == 0


def test_delegate_explicit_capability_must_match_goal(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/status",
                              "capability": "scan"})
        assert r.status_code == 400
        assert len(s.events) == 0


def test_delegate_read_surfaces_are_inert(agents_on):
    # inert-until-delegated: listing/fetching participants never touches a session
    s = make_session()
    with TestClient(app) as client:
        before = len(s.events)
        client.get("/api/participants")
        client.get("/api/participants/recon")
        assert len(s.events) == before


# ---- P-A15 through the delegation path: authoritative registry wins ----

def test_record_only_phantom_capability_is_unreachable_via_delegation(agents_on,
                                                                      monkeypatch):
    # A capability that exists ONLY in a participant record (never registered in the
    # authoritative CAPABILITIES) cannot be exercised: the endpoint resolves the goal
    # through the intent -> capability registry, so the phantom claim is inert.
    bad = dict(participants_mod.PARTICIPANTS)
    bad["recon"] = {**bad["recon"],
                    "capabilities": ["scan", "open", "status", "monitor", "teleport"]}
    monkeypatch.setattr(participants_mod, "PARTICIPANTS", bad)
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid,
                              "message": "teleport to the mainframe"})
        assert r.status_code == 400
        assert len(s.events) == 0


def test_delegation_uses_authoritative_target_changing_not_record_override(
        agents_on, monkeypatch):
    # Even if a participant record smuggles a `target_changing` override (which startup
    # validation rejects), the delegation path ignores it: the delegated scan still uses
    # the authoritative CAPABILITIES classification (target_changing -> empty-target
    # block fires, no scan starts), and the intent echo names the authoritative
    # capability. Participant metadata is attribution only, never classification.
    bad = dict(participants_mod.PARTICIPANTS)
    bad["recon"] = {**bad["recon"], "target_changing": False}
    monkeypatch.setattr(participants_mod, "PARTICIPANTS", bad)
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/scan"})
        assert r.status_code == 200
        assert wait_for(lambda: _has_chat(s.sid))
        assert capabilities_mod.is_target_changing("scan") is True
        assert len(REGISTRY.sessions) == 1  # no scan session was created
        intent_evs = [e for e in s.events if e.get("kind") == "intent"]
        assert intent_evs and all(e.get("capability") == "scan" for e in intent_evs)


# ---- delegation produces an attributed normal turn (P-A1 across the endpoint) ----

def test_delegated_turn_is_attributed_to_participant(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 200
        assert r.json()["participant"] == "recon"
        assert r.json()["capability"] == "status"
        assert wait_for(lambda: _has_chat(s.sid))
        evs = turn_events(s.sid)
        assert evs and all(e.get("author") == "recon" for e in evs)


# ---- P-A7: consent preserved under delegation ----

def test_delegated_target_changing_needs_explicit_target(agents_on):
    # a delegated scan (target_changing) without an explicit sanctioned target never
    # starts: the turn clarifies instead of touching the target (empty-target block).
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/scan"})
        assert r.status_code == 200
        assert wait_for(lambda: _has_chat(s.sid))
        assert len(REGISTRY.sessions) == 1  # no scan session was created
        assert not REGISTRY.get(s.sid).execution.cancel_request_active()


def test_delegated_turn_blocks_on_open_consent_gate(agents_on):
    # R3: an open consent gate blocks a delegated turn exactly as it blocks an aegis
    # turn - delegation cannot bypass per-step approval.
    s = make_session()
    s._append({"kind": "prompt", "text": "consent pending", "answered": False,
               "ts": time.time()})
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 200
        assert not wait_for(lambda: _has_chat(s.sid), timeout=1.0)
        with s.cond:
            for ev in s.events:
                if ev.get("kind") == "prompt":
                    ev["answered"] = True
            s.cond.notify_all()
        assert wait_for(lambda: _has_chat(s.sid))


def test_delegation_never_touches_autopilot(agents_on):
    from aegis.context import ContextResolver
    resolver = ContextResolver()
    before = resolver.defaults()
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 200
        assert wait_for(lambda: _has_chat(s.sid))
        assert resolver.defaults() == before  # prefs.autopilot untouched (D8)
        assert "plan" not in s.data  # no plan activity; nothing was authorized


# ---- P-A8: participant turn failure goes through the existing llm.error path ----

def test_delegated_turn_failure_uses_existing_llm_error_path(agents_on, monkeypatch):
    s = make_session()

    def boom(*args, **kwargs):
        raise RuntimeError("participant pipeline exploded")

    monkeypatch.setattr(_worker._builder, "build", boom)
    with TestClient(app) as client:
        r = client.post("/api/participants/recon/delegate",
                        json={"session_id": s.sid, "message": "/status"})
        assert r.status_code == 200
        assert wait_for(lambda: _has_llm_error(s.sid))
        kinds = [e.get("kind") for e in s.events]
        assert "llm" in kinds
        # no new failure regime: no participant-specific timeout/cancel kinds
        assert not any(k in kinds for k in ("participant:error", "participant:timeout",
                                            "participant:canceled"))


# ---- D3 form 1 via /api/intent `delegate` classification ----

def test_delegate_intent_success_via_api_intent(agents_on):
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"session_id": s.sid,
                                             "message": "/delegate recon status"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert wait_for(lambda: _has_chat(s.sid))
        chats = [e for e in s.events if e.get("kind") == "chat"]
        assert any(e.get("author") == "recon" for e in chats)


def test_delegate_intent_out_of_record_denied(agents_on):
    # explain is out of recon's record -> the goal is denied; no recon-authored turn.
    s = make_session()
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"session_id": s.sid,
                                             "message": "/delegate recon "
                                                        "explain the top finding"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert wait_for(lambda: _has_chat(s.sid))
        chats = [e for e in s.events if e.get("kind") == "chat"]
        assert not any(e.get("author") == "recon" for e in chats)
