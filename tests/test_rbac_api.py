"""PR-SEC-06 RBAC — API + adversarial tests (contract §8.2).

Tests the full enforcement chain: Auth (401) → Ownership (404) → RBAC (403) → Handler.
Uses TestClient with monkeypatched enforcement and two-key/two-role setup.
"""
import hashlib
import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.web.server import app
from aegis.security import targets as target_auth
from aegis.security import rbac
from aegis import secrets as secrets_store

PUBLIC_V4 = "93.184.216.34"
KEY_ADMIN = "test-admin-key-1234567890"
KEY_VIEWER = "test-viewer-key-1234567890"
KEY_UNLISTED = "unlisted-key-1234567890"

FP_ADMIN = hashlib.sha256(KEY_ADMIN.encode()).hexdigest()[:16]
FP_VIEWER = hashlib.sha256(KEY_VIEWER.encode()).hexdigest()[:16]


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    """Enable auth + RBAC enforcement, set up two-key/two-role store."""
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RBAC_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", False)
    # Two keys with distinct roles + unlisted key (no role → viewer)
    monkeypatch.setattr(secrets_store, "_configured", True)
    monkeypatch.setattr(secrets_store, "_current", secrets_store.Snapshot(
        api_keys=(KEY_ADMIN, KEY_VIEWER, KEY_UNLISTED),
        roles={FP_ADMIN: "admin", FP_VIEWER: "viewer"},
    ))


def _headers(key):
    return {"Authorization": f"Bearer {key}"}


# ---------------------------------------------------------------------------
# R-05: Unauthenticated → 401
# ---------------------------------------------------------------------------

class TestUnauthenticated:
    def test_no_key_returns_401(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"})
            assert r.status_code == 401

    def test_invalid_key_returns_401(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers={"Authorization": "Bearer bad-key-not-in-store"})
            assert r.status_code == 401


# ---------------------------------------------------------------------------
# R-01: Viewer cannot create sessions (scan)
# ---------------------------------------------------------------------------

class TestViewerCannotScan:
    def test_create_session_403(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 403
            assert "scan" in r.json()["detail"]

    def test_turn_403(self):
        """For turn/stop/answer/chat/report on a non-existent session,
        the session lookup fires first → 404 (ownership denies).
        This is correct D-04 layering: 401 → 404 → 403."""
        with TestClient(app) as c:
            r = c.post("/turn", json={"session_id": "fake", "message": "go"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404

    def test_stop_404(self):
        with TestClient(app) as c:
            r = c.post("/stop", json={"session_id": "fake"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404

    def test_answer_404(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions/fake/answer", json={"answer": "yes"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404

    def test_chat_404(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions/fake/chat", json={"message": "hi"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404

    def test_report_404(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions/fake/report?fmt=pdf",
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404

    def test_intent_403(self):
        """Intent has no session lookup — RBAC fires directly."""
        with TestClient(app) as c:
            r = c.post("/api/intent", json={"message": "scan http://example.com"},
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 403
            assert "scan" in r.json()["detail"]


# ---------------------------------------------------------------------------
# R-02: Viewer CAN read
# ---------------------------------------------------------------------------

class TestViewerCanRead:
    def test_list_sessions_200(self):
        with TestClient(app) as c:
            r = c.get("/api/sessions", headers=_headers(KEY_VIEWER))
            assert r.status_code == 200

    def test_capabilities_200(self):
        with TestClient(app) as c:
            r = c.get("/api/capabilities", headers=_headers(KEY_VIEWER))
            assert r.status_code == 200

    def test_context_200(self):
        with TestClient(app) as c:
            r = c.get("/api/context", headers=_headers(KEY_VIEWER))
            assert r.status_code == 200

    def test_assistant_200(self):
        with TestClient(app) as c:
            r = c.get("/api/assistant", headers=_headers(KEY_VIEWER))
            assert r.status_code == 200


# ---------------------------------------------------------------------------
# R-04: Admin can do everything
# ---------------------------------------------------------------------------

class TestAdminCanAll:
    def test_create_session_200(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers=_headers(KEY_ADMIN))
            assert r.status_code == 200

    def test_list_sessions_200(self):
        with TestClient(app) as c:
            r = c.get("/api/sessions", headers=_headers(KEY_ADMIN))
            assert r.status_code == 200

    def test_capabilities_200(self):
        with TestClient(app) as c:
            r = c.get("/api/capabilities", headers=_headers(KEY_ADMIN))
            assert r.status_code == 200


# ---------------------------------------------------------------------------
# R-06: Cross-owner + insufficient role → 404 (ownership denies first)
# ---------------------------------------------------------------------------

class TestLayering:
    def test_cross_owner_gets_404_not_403(self):
        """A viewer trying to access another user's session gets 404 (no existence
        oracle), not 403 (RBAC)."""
        # Admin creates a session
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers=_headers(KEY_ADMIN))
            assert r.status_code == 200
            sid = r.json()["sid"]
        # Viewer tries to access it — ownership check fires first → 404
        with TestClient(app) as c:
            r = c.get(f"/api/sessions/{sid}/events",
                       headers=_headers(KEY_VIEWER))
            assert r.status_code == 404


# ---------------------------------------------------------------------------
# R-08: Unlisted key gets viewer
# ---------------------------------------------------------------------------

class TestUnlistedKey:
    def test_unlisted_key_cannot_scan(self):
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers=_headers(KEY_UNLISTED))
            assert r.status_code == 403
            assert "scan" in r.json()["detail"]

    def test_unlisted_key_can_read(self):
        with TestClient(app) as c:
            r = c.get("/api/sessions", headers=_headers(KEY_UNLISTED))
            assert r.status_code == 200


# ---------------------------------------------------------------------------
# R-11: Malformed role fail-safe
# ---------------------------------------------------------------------------

class TestMalformedRoleFailSafe:
    def test_unknown_role_value_cannot_scan(self, monkeypatch):
        """A key with an unknown role value gets viewer permissions (fail-safe)."""
        bad_key = "bad-role-key-1234567890"
        bad_fp = hashlib.sha256(bad_key.encode()).hexdigest()[:16]
        # Include bad_key in api_keys so auth passes, but give it unknown role
        monkeypatch.setattr(secrets_store, "_current", secrets_store.Snapshot(
            api_keys=(bad_key,),
            roles={bad_fp: "superadmin"},
        ))
        with TestClient(app) as c:
            r = c.post("/api/sessions", json={"target": "http://example.com"},
                       headers=_headers(bad_key))
            assert r.status_code == 403
            assert "scan" in r.json()["detail"]

    def test_unknown_role_value_can_read(self, monkeypatch):
        bad_key = "bad-role-key-1234567890"
        bad_fp = hashlib.sha256(bad_key.encode()).hexdigest()[:16]
        monkeypatch.setattr(secrets_store, "_current", secrets_store.Snapshot(
            api_keys=(bad_key,),
            roles={bad_fp: "superadmin"},
        ))
        with TestClient(app) as c:
            r = c.get("/api/sessions", headers=_headers(bad_key))
            assert r.status_code == 200


# ---------------------------------------------------------------------------
# Health/auth exempt from RBAC
# ---------------------------------------------------------------------------

class TestExemptRoutes:
    def test_health_200_no_auth(self):
        with TestClient(app) as c:
            r = c.get("/api/health")
            assert r.status_code == 200

    def test_health_dep_200_no_auth(self):
        with TestClient(app) as c:
            r = c.get("/api/health/dependencies")
            assert r.status_code == 200
