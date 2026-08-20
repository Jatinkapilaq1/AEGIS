"""PR-SEC-03 secrets/rotation - API matrix tests.

Contract: docs/specs/secrets_rotation_contract_v1.md (§11 matrices).

Exercises the rotation/revocation behavior through the real HTTP surface: overlap
rotation (R-01/R-02), malformed-file last-good (V-01), runtime-empty fail-closed (R-07),
the orphan/rotate/revoke/re-add determinism chain (RST-*), exposure cleanliness of health
and error bodies (E-02/E-03), and audit log hygiene (A-01/A-04). A hermetic registry
records (target, owner) so no real scan thread starts; the secrets file lives under
tmp_path.
"""
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis import secrets as secrets_store
from aegis.observability import (
    setup as obs_setup, shutdown as obs_shutdown, sync,
)
from aegis.web import auth as auth_mod
from aegis.web.server import app

KEY_OLD = "aa11bb22cc33dd44"
KEY_NEW = "ee55ff66gg77hh88"
KEY_X = "zz99xx88yy77ww66"
FP_OLD = auth_mod.fingerprint(KEY_OLD)
FP_NEW = auth_mod.fingerprint(KEY_NEW)


def _auth(key):
    return {"Authorization": f"Bearer {key}"}


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def _lines(path):
    text = Path(path).read_text(encoding="utf-8").strip()
    return [json.loads(line) for line in text.splitlines()] if text else []


def _events(path, event):
    return [r for r in _lines(path) if r["event"] == event]


def _session_stub(owner):
    execution = type("Exec", (), {
        "cancel": lambda self, **kw: None, "execution_id": "exec-1",
        "state": "running", "active_stage": None, "metadata": {}})()
    return type("S", (), {
        "owner": owner, "start": lambda self: None, "data": {}, "report": None,
        "sid": None, "target": None, "state": "running",
        "created_at": 0.0, "finished_at": None, "execution": execution,
        "events": [],
        "post_answer": lambda self, answer: None,
        "snapshot": lambda self, since=0: {"state": "running", "report": None},
    })()


class OwnerRegistry:
    def __init__(self):
        self.sessions = {}
        self.created = []
        self.lock = threading.Lock()
        self._n = 0

    def create(self, target, owner="anonymous"):
        self._n += 1
        sid = f"sid{self._n}"
        self.created.append((target, owner))
        stub = _session_stub(owner)
        stub.sid = sid
        stub.target = target
        self.sessions[sid] = stub
        return sid, False

    def get(self, sid):
        return self.sessions.get(sid)

    def list(self):
        return [{"sid": s.sid, "target": s.target, "state": s.state,
                 "findings": 0, "severity": {}, "risk": None, "ts": s.created_at,
                 "finished_at": None, "report": s.report} for s in self.sessions.values()]

    def lookup(self, host):
        host = (host or "").lower().rstrip(".").split(":")[0]
        for s in self.sessions.values():
            try:
                thost = s.target.replace("http://", "").replace("https://", "")
                thost = thost.split("/")[0].split(":")[0].lower().rstrip(".")
            except Exception:
                continue
            if thost == host:
                return s
        return None


@pytest.fixture(autouse=True)
def _reset_store():
    secrets_store.reset_for_tests()
    yield
    secrets_store.reset_for_tests()


@pytest.fixture
def enforcement(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", [])
    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(settings, "DVWA_USER", "")
    monkeypatch.setattr(settings, "DVWA_PASS", "")
    monkeypatch.setattr(settings, "SECRETS_RELOAD_S", 0.0)


@pytest.fixture
def registry(monkeypatch):
    reg = OwnerRegistry()
    monkeypatch.setattr("aegis.web.server.REGISTRY", reg)
    return reg


@pytest.fixture
def secrets_path(tmp_path, monkeypatch):
    path = tmp_path / "secrets.json"
    monkeypatch.setattr(settings, "SECRETS_FILE", str(path))
    return path


@pytest.fixture
def client():
    """Factory: the app lifespan (which loads the secrets file) must run AFTER the file
    is written, so each test enters its own TestClient in the body."""
    def _factory():
        return TestClient(app)
    return _factory


@pytest.fixture
def obs(tmp_path):
    path = tmp_path / "obs.log"
    yield path
    obs_shutdown()


def _make_session(client, key, target):
    return client.post("/api/sessions", json={"target": target}, headers=_auth(key))


# ---- R-* rotation / revocation over HTTP ----------------------------------
def test_r01_add_key_overlap_window(client, registry, enforcement, secrets_path):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with client() as c:
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200
        assert c.get("/api/sessions", headers=_auth(KEY_NEW)).status_code == 401
        _write(secrets_path, {"api_keys": [KEY_OLD, KEY_NEW]})
        # both authenticate within the operator-expressed overlap
        assert c.get("/api/sessions", headers=_auth(KEY_NEW)).status_code == 200
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200


def test_r02_remove_key_revokes(client, registry, enforcement, secrets_path, obs):
    _write(secrets_path, {"api_keys": [KEY_OLD, KEY_NEW]})
    with TestClient(app) as c:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200
        _write(secrets_path, {"api_keys": [KEY_NEW]})
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 401
        assert c.get("/api/sessions", headers=_auth(KEY_NEW)).status_code == 200
        sync()
        revoked = _events(obs, "secrets.revoked")
        assert revoked and revoked[-1]["fields"] == {"added": [], "revoked": [FP_OLD]}


def test_v01_malformed_file_keeps_last_good(client, registry, enforcement, secrets_path,
                                            obs):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with TestClient(app) as c:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200
        _write(secrets_path, {"api_keys": [KEY_NEW], "junk": "partial"})
        secrets_path.write_text("{definitely-not-json", encoding="utf-8")
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200
        assert c.get("/api/sessions", headers=_auth(KEY_NEW)).status_code == 401
        sync()
        assert _events(obs, "secrets.reload.failed")


def test_r07_runtime_empty_keys_fail_closed_but_running(client, registry, enforcement,
                                                        secrets_path):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with client() as c:
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 200
        _write(secrets_path, {"api_keys": []})
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 401
        assert c.get("/api/sessions", headers=_auth(KEY_X)).status_code == 401
        assert c.get("/api/health").status_code == 200
        assert c.get("/").status_code == 200


# ---- RST-* orphan/restart determinism over HTTP ----------------------------
def test_rotate_revoke_readd_orphan_semantics(client, registry, enforcement, secrets_path):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with client() as c:
        sid = _make_session(c, KEY_OLD, "http://a.example/").json()["sid"]
        assert registry.created == [("http://a.example/", FP_OLD)]
        # rotate: new key added, old retained — new key does NOT reach old sessions
        _write(secrets_path, {"api_keys": [KEY_OLD, KEY_NEW]})
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_NEW)).status_code == 404
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 200
        # revoke old: old key 401s at the gate; new key still cannot reach (orphan)
        _write(secrets_path, {"api_keys": [KEY_NEW]})
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 401
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_NEW)).status_code == 404
        assert c.get("/api/context", headers=_auth(KEY_NEW)).json()["context"].get(
            "session_id") is None
        # re-add the old value: deterministic re-derivation → session reachable again
        _write(secrets_path, {"api_keys": [KEY_NEW, KEY_OLD]})
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 200
        assert c.get("/api/context", headers=_auth(KEY_OLD)).json()["context"]["session_id"] \
            == sid


def test_restart_same_keys_sessions_reachable(enforcement, registry, secrets_path):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with TestClient(app) as c:
        sid = _make_session(c, KEY_OLD, "http://a.example/").json()["sid"]
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 200
    secrets_store.reset_for_tests()
    with TestClient(app) as c2:
        assert c2.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 200


# ---- E-* exposure cleanliness ----------------------------------------------
def test_e02_e03_health_and_error_bodies_clean(client, registry, enforcement, secrets_path):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with client() as c:
        sid = _make_session(c, KEY_OLD, "http://a.example/").json()["sid"]
        health = c.get("/api/health").json()
        deps = c.get("/api/health/dependencies").json()
        raw = c.get("/api/health").text + c.get("/api/health/dependencies").text
        assert health["secrets_configured"] is True
        assert KEY_OLD not in raw and KEY_NEW not in raw
        # 401 body (revoked key) and 404 body (foreign/unknown sid) carry no secrets
        _write(secrets_path, {"api_keys": [KEY_NEW]})
        r401 = c.get("/api/sessions", headers=_auth(KEY_OLD))
        assert r401.status_code == 401 and KEY_OLD not in r401.text
        r404 = c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_NEW))
        assert r404.status_code == 404 and KEY_NEW not in r404.text and KEY_OLD not in r404.text
        r404b = c.get("/api/sessions/no-such-sid/events", headers=_auth(KEY_NEW))
        assert r404b.status_code == 404 and KEY_NEW not in r404b.text
        assert isinstance(deps, dict)  # unchanged surface


# ---- A-* audit hygiene -----------------------------------------------------
def test_a01_a04_rotation_burst_audited_and_log_clean(client, registry, enforcement,
                                                      secrets_path, obs):
    _write(secrets_path, {"api_keys": [KEY_OLD]})
    with TestClient(app) as c:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        sid = _make_session(c, KEY_OLD, "http://a.example/").json()["sid"]
        _write(secrets_path, {"api_keys": [KEY_OLD, KEY_NEW]})
        assert c.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_OLD)).status_code == 200
        _write(secrets_path, {"api_keys": [KEY_NEW]})
        assert c.get("/api/sessions", headers=_auth(KEY_OLD)).status_code == 401
        assert c.get("/api/sessions", headers=_auth(KEY_NEW)).status_code == 200
        sync()
        events = _events(obs, "secrets.rotated") + _events(obs, "secrets.revoked") \
            + _events(obs, "secrets.loaded")
        assert any(e["event"] == "secrets.rotated" for e in events)
        assert any(e["event"] == "secrets.revoked" for e in events)
        raw = Path(obs).read_text(encoding="utf-8")
        assert KEY_OLD not in raw and KEY_NEW not in raw
        assert FP_OLD in raw and FP_NEW in raw  # fingerprints, not values
