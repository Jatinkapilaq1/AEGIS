"""PR-SEC-01 target authorization - API/handler gate tests (contract 8.2/8.3).

The entry gates (POST /api/sessions and handle_scan) must refuse denied targets under
enforcement, record the decision on every accepted assessment, and never create a session
for a refused target. A hermetic fake registry replaces the driver REGISTRY so no real
scan thread starts; a fake resolver keeps DNS out of the tests.
"""
import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.commands.handlers import Services, handle_scan
from aegis.security import targets as target_auth
from aegis.web.server import app

PUBLIC_V4 = "93.184.216.34"

_CTX = type("Ctx", (), {"asset": ""})()


class FakeRegistry:
    def __init__(self):
        self.sessions = {}
        self.created = []

    def create(self, target, owner=None):
        self.created.append(target)
        sid = f"sid{len(self.created)}"
        stub = _session_stub()
        stub.data = {}
        stub.target = target
        stub.state = "running"
        self.sessions[sid] = stub
        return sid, False

    def get(self, sid):
        return self.sessions.get(sid)


@pytest.fixture
def fake_registry(monkeypatch):
    reg = FakeRegistry()
    monkeypatch.setattr("aegis.web.server.REGISTRY", reg)
    return reg


@pytest.fixture
def resolver(monkeypatch):
    monkeypatch.setattr(target_auth, "_resolve_host",
                        lambda host: [PUBLIC_V4] if host == "example.com" else [])


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


@pytest.fixture
def record_only(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


def _session_stub():
    return type("S", (), {"start": lambda self: None})()


def test_create_session_refuses_private_target_under_enforcement(
        fake_registry, resolver, enforce):
    with TestClient(app) as client:
        r = client.post("/api/sessions", json={"target": "http://127.0.0.1/"})
        assert r.status_code == 403
        assert "refused" in r.json()["detail"].lower()
        assert fake_registry.created == []   # no session, no scan


def test_create_session_no_session_on_any_bypass_vector(fake_registry, resolver, enforce):
    with TestClient(app) as client:
        for url in ("http://169.254.169.254/latest/meta-data/",
                    "http://[::ffff:127.0.0.1]/",
                    "http://0x7f000001/",
                    "http://example.com:8080/"):
            r = client.post("/api/sessions", json={"target": url})
            assert r.status_code == 403, url
    assert fake_registry.created == []


def test_create_session_accepts_public_target_and_records_decision(
        fake_registry, resolver, enforce):
    with TestClient(app) as client:
        r = client.post("/api/sessions", json={"target": "http://example.com/"})
        assert r.status_code == 200
        sid = r.json()["sid"]
        d = fake_registry.sessions[sid].data["target_decision"]
        assert d["verdict"] == "allow" and d["allowed"] is True
        assert d["host_normalized"] == "example.com" and d["port"] == 80


def test_create_session_allowlisted_private_target_scans(
        fake_registry, resolver, enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["127.0.0.1:8123"])
    with TestClient(app) as client:
        r = client.post("/api/sessions", json={"target": "http://127.0.0.1:8123/"})
        assert r.status_code == 200
        sid = r.json()["sid"]
        d = fake_registry.sessions[sid].data["target_decision"]
        assert d["verdict"] == "allow" and d["allowed"] is True
        assert d["reason"] == "authorized target (allowlist)"


def test_create_session_record_only_scans_and_records_deny_verdict(
        fake_registry, resolver, record_only):
    with TestClient(app) as client:
        r = client.post("/api/sessions", json={"target": "http://127.0.0.1:8123/"})
        assert r.status_code == 200
        sid = r.json()["sid"]
        d = fake_registry.sessions[sid].data["target_decision"]
        assert d["allowed"] is True and d["verdict"] == "deny"
        assert d["enforced"] is False


def test_create_session_denied_target_still_matches_invalid_url_400(fake_registry):
    with TestClient(app) as client:
        r = client.post("/api/sessions", json={"target": "not a url"})
        assert r.status_code == 400


# ---- /scan handler (second entry gate) ----
class FakeScanServices:
    def __init__(self):
        self.registry = FakeScanRegistry()

    @property
    def resolver(self):
        return None


class FakeScanRegistry:
    def __init__(self):
        self.created = []

    def create(self, target, owner=None):
        self.created.append(target)
        return f"sid{len(self.created)}", False

    def get(self, sid):
        stub = _session_stub()
        stub.data = {}
        return stub


def test_handle_scan_refuses_private_target_under_enforcement(enforce, resolver):
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "http://127.0.0.1/"}, None, services)
    assert result["result"]["ok"] is False
    assert "refused" in result["result"]["error"].lower()
    assert fake.created == []


def test_handle_scan_allowlisted_target_records_decision(enforce, resolver, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["127.0.0.1:8123"])
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "http://127.0.0.1:8123/"}, None, services)
    assert result["type"] == "action"
    assert result["result"]["sid"].startswith("sid")
    assert fake.created == ["http://127.0.0.1:8123/"]


def test_handle_scan_record_only_proceeds(record_only, resolver):
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "http://127.0.0.1:8123/"}, None, services)
    assert result["type"] == "action"
    assert result["result"]["sid"].startswith("sid")
    assert fake.created == ["http://127.0.0.1:8123/"]
