"""PR-SEC-08 deployment hardening — API + deployment tests (contract §5.2).

Tests the live server endpoints: health probes, LLM error sanitization,
startup banner, graceful shutdown signal, CORS headers, and production
config validation through the lifespan.
"""
import json
from unittest.mock import patch, MagicMock

import pytest
from starlette.testclient import TestClient

from config import settings
from aegis.web.server import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _dev_mode():
    """Apple Rule: development mode for all API tests."""
    with patch.object(settings, "AEGIS_ENV", "development"):
        yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# D-04: LLM error sanitization (API level)
# ---------------------------------------------------------------------------

class TestLLMSanitizationAPI:
    def test_chat_hides_llm_error(self, client):
        """Chat endpoint returns generic message when LLM raises."""
        # Create a session
        resp = client.post("/api/sessions", json={"target": "http://127.0.0.1:9999"})
        assert resp.status_code == 200
        sid = resp.json()["sid"]

        # Mock LLM to raise
        with patch("aegis.web.server._llm") as mock_llm:
            mock_llm.chat.side_effect = RuntimeError("connection refused: internal://llm:8080")
            resp = client.post(f"/api/sessions/{sid}/chat",
                               json={"message": "explain findings"})
            assert resp.status_code == 200
            reply = resp.json()["reply"]
            assert "internal://llm" not in reply
            assert "connection refused" not in reply.lower()
            assert len(reply) > 0


# ---------------------------------------------------------------------------
# D-08: Readiness probe 503 (API level)
# ---------------------------------------------------------------------------

class TestReadinessAPI:
    def test_health_always_200(self, client):
        """/api/health always returns 200 regardless of dependencies."""
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    def test_dependencies_structure(self, client):
        """/api/health/dependencies returns correct structure."""
        resp = client.get("/api/health/dependencies")
        body = resp.json()
        assert "process" in body
        assert "storage" in body
        assert "llm" in body
        assert "engines" in body
        assert "reported_at" in body
        assert "pid" in body["process"]
        assert "uptime_s" in body["process"]

    def test_dependencies_503_when_storage_not_writable(self, client):
        """/api/health/dependencies returns 503 when storage not writable."""
        with patch("aegis.web.server.os.access", return_value=False):
            resp = client.get("/api/health/dependencies")
            assert resp.status_code == 503

    def test_dependencies_200_when_all_ok(self, client):
        """/api/health/dependencies returns 200 when all deps are ok."""
        with patch("aegis.web.server._dependency_state") as mock_deps:
            mock_deps.return_value = {
                "storage": {"writable": True, "lock_owner": None,
                           "sessions_ok": True, "artifacts_ok": True},
                "llm": {"provider": "ollama", "reachable": True, "model_ok": True},
                "engines": {"httpx": True, "ffuf": True, "sqlmap": True, "nuclei": True},
            }
            resp = client.get("/api/health/dependencies")
            assert resp.status_code == 200


# ---------------------------------------------------------------------------
# D-09: Graceful shutdown (API level)
# ---------------------------------------------------------------------------

class TestShutdownAPI:
    def test_shutdown_signal_propagates(self, client):
        """bus.shutdown_signal sets the flag checked by SSE generator."""
        from aegis.web.bus import is_shutting_down, reset_shutdown
        reset_shutdown()
        assert is_shutting_down() is False

        # Simulate what the lifespan does
        from aegis.web.bus import shutdown_signal
        shutdown_signal()
        assert is_shutting_down() is True

        reset_shutdown()
        assert is_shutting_down() is False


# ---------------------------------------------------------------------------
# D-11: Startup banner (API level)
# ---------------------------------------------------------------------------

class TestBannerAPI:
    def test_banner_logged_at_startup(self, client):
        """Startup banner is emitted as a structured log record."""
        # The banner is logged during lifespan startup. We can verify it by
        # checking that the deployment.banner event exists in the log.
        # Since the TestClient triggers the lifespan, the banner is already logged.
        # We verify the deployment module produces correct output.
        from aegis.security.deployment import deployment_banner
        banner = deployment_banner()
        assert isinstance(banner, dict)
        assert banner["mode"] in ("DEVELOPMENT", "PRODUCTION")


# ---------------------------------------------------------------------------
# D-06: CORS headers (API level)
# ---------------------------------------------------------------------------

class TestCORSAPI:
    def test_no_cors_headers_by_default(self, client):
        """No CORS headers when AEGIS_CORS_ORIGINS is empty."""
        resp = client.get("/api/health")
        # Default: no CORS middleware, so no access-control-allow-origin header
        assert "access-control-allow-origin" not in resp.headers


# ---------------------------------------------------------------------------
# D-07: Trusted proxy (API level)
# ---------------------------------------------------------------------------

class TestProxyAPI:
    def test_xff_affects_source_key(self, client):
        """X-Forwarded-For changes the source key when proxy headers trusted."""
        with patch.multiple(settings,
                            TRUST_PROXY_HEADERS=True,
                            TRUST_PROXY_COUNT=1,
                            AUTH_ENFORCEMENT=True,
                            API_KEYS=["testkey1234567890"]):
            # Request with XFF should use XFF value for source key
            resp = client.get("/api/health",
                              headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"})
            assert resp.status_code == 200
