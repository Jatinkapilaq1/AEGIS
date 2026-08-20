"""CR2 workspace API integration tests (additive endpoints, feature-flagged)."""
import time

from fastapi.testclient import TestClient

from aegis.web.server import app
from aegis.web.driver import REGISTRY


def wait_for(predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.03)
    return False


def make_session():
    sid, _ = REGISTRY.create(f"http://api-{time.time():.4f}.test")
    return sid


def test_health_exposes_workspace_feature():
    with TestClient(app) as client:
        data = client.get("/api/health").json()
        assert isinstance(data["features"]["workspace"], bool)


def test_context_endpoint_shape():
    with TestClient(app) as client:
        data = client.get("/api/context").json()
        assert set(data) >= {"context", "thread", "defaults", "pins", "modes"}
        assert set(data["context"]) >= {"asset", "session_id", "finding", "defaults"}
        assert isinstance(data["modes"], list)
        assert data["modes"], "at least the mode list is derived"


def test_prefs_endpoint_additive():
    with TestClient(app) as client:
        r = client.post("/api/context/prefs", json={"format": "docx", "autopilot": True})
        assert r.status_code == 200
        assert r.json()["defaults"]["format"] == "docx"
        r2 = client.post("/api/context/prefs", json={"format": "pdf"})
        assert r2.json()["defaults"]["format"] == "pdf"


def test_assistant_transient_greeting():
    with TestClient(app) as client:
        r = client.get("/api/assistant", params={"message": "hi"})
        assert r.status_code == 200
        body = r.json()
        assert body["kind"] == "chat"
        assert body["hypothesis"] is True
        assert body["intent"] == "greeting"


def test_intent_help_transient():
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"message": "help"})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True and body["queued"] is False
        assert body["reply"]["intent"] == "help"


def test_intent_scan_clarifies_target():
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"message": "/scan"})
        body = r.json()
        assert body["ok"] is True
        assert "target" in body["reply"]["text"]


def test_turn_streams_answer_into_session():
    sid = make_session()
    with TestClient(app) as client:
        r = client.post("/turn", json={"session_id": sid, "message": "how is my posture",
                                       "intent": "status"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert wait_for(lambda: _has_chat(client, sid))
        envs = client.get(f"/api/sessions/{sid}/events").json()
        kinds = [e["kind"] for e in envs["events"]]
        assert "user" in kinds and "intent" in kinds and "chat" in kinds


def test_stop_endpoint_requests_cooperative_stop():
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        assert s.execution.cancel_request_active() is False
        r = client.post("/stop", json={"session_id": sid})
        assert r.status_code == 200
        assert r.json()["sid"] == sid
        assert REGISTRY.get(sid).execution.cancel_request_active() is True
        s.execution.cancellation_token.clear()  # reset for other tests


def test_artifacts_list_endpoint():
    with TestClient(app) as client:
        r = client.get("/api/artifacts")
        assert r.status_code == 200
        assert isinstance(r.json(), list)


def test_session_inventory_is_additive_for_history_journey():
    """Slice 3: the /api/sessions inventory must carry risk, finished_at and the
    report it produced so dashboard/report-history can render without new endpoints.
    Existing keys are untouched (additive only)."""
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        s.data["risk"] = {"score": 72, "level": "high"}
        s.data["report"] = {"path": f"reports/AEGIS_audit_{sid}.pdf", "format": "pdf"}
        s.finished_at = "2026-08-14T10:30:00Z"
        rows = client.get("/api/sessions").json()
        row = next(r for r in rows if r["sid"] == sid)
        assert row["risk"] == 72
        assert row["finished_at"] == "2026-08-14T10:30:00Z"
        assert row["report"] == f"AEGIS_audit_{sid}.pdf"
        assert {"sid", "target", "state", "findings", "severity", "ts"} <= set(row)


def test_session_inventory_report_falls_back_to_session_report():
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        s.report = f"AEGIS_audit_{sid}.docx"
        rows = client.get("/api/sessions").json()
        row = next(r for r in rows if r["sid"] == sid)
        assert row["report"] == f"AEGIS_audit_{sid}.docx"
        assert row["risk"] is None


def _has_chat(client, sid):
    data = client.get(f"/api/sessions/{sid}/events").json()
    return any(e.get("kind") == "chat" for e in data.get("events", []))
