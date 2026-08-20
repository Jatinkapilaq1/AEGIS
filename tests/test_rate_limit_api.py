"""PR-SEC-04 abuse controls - API matrix (spec §7.2/§7.3).

HTTP-level assertions via TestClient: health diagnostic, Apple Rule, coarse 429,
authfail brute-force, scan concurrency 503 (503s don't consume rate), stream cap,
ownership-404 precedence (S-04/S-05), and auth-before-rate precedence.
"""
import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.security import ratelimit as rate_mod
from aegis.security.ratelimit import AbuseDenied, Slot
from aegis.web.driver import REGISTRY
from aegis.web.server import app

KEY_A = "test-key-a-aaaaaa1"
KEY_B = "test-key-b-bbbbb2"

try:
    from aegis.web import auth as auth_mod
    FP_A = auth_mod.fingerprint(KEY_A)
    FP_B = auth_mod.fingerprint(KEY_B)
except Exception:
    FP_A = FP_B = None


class _FakeSession:
    def __init__(self, sid, target, owner="anonymous"):
        self.sid = sid
        self.target = target
        self.state = "pending"
        self.owner = owner
        self.data = {}
        self.report = None
        self.created_at = 0.0
        self.finished_at = None
        self._on_finish = None
        self.events = []
        self.cond = None
        self.error = None
        self.execution = type("E", (), {
            "cancel": lambda self, **kw: None,
            "execution_id": "eid", "state": "pending",
            "active_stage": None, "metadata": {},
        })()

    def start(self, on_finish=None):
        self._on_finish = on_finish

    def snapshot(self, since=0):
        return {"state": self.state, "events": [], "report": self.report}

    def emit_data(self, kind, payload=None):
        pass

    def post_answer(self, answer):
        pass


class _FakeRegistry:
    def __init__(self):
        self.sessions = {}

    def create(self, target, owner="anonymous"):
        import secrets
        target = target.strip()
        for s in self.sessions.values():
            if s.state in ("pending", "running") and s.target == target \
               and (getattr(s, "owner", None) or "anonymous") == owner:
                return s.sid, True
        sid = secrets.token_hex(16)
        self.sessions[sid] = _FakeSession(sid, target, owner=owner)
        return sid, False

    def get(self, sid):
        return self.sessions.get(sid)

    def list(self):
        return list(self.sessions.values())


class _FakeWorker:
    def submit(self, session, **kw):
        pass


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "API_KEYS", [])
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "FEATURE_SSE", False)
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "E2E_CONTROL", False)
    monkeypatch.setattr(settings, "FEATURE_PLAN", False)
    monkeypatch.setattr(settings, "FEATURE_INVESTIGATE", False)
    monkeypatch.setattr(settings, "FEATURE_AGENTS", False)
    rate_mod.limiter.reset_for_tests()
    REGISTRY.sessions = {}
    yield
    rate_mod.limiter.reset_for_tests()
    REGISTRY.sessions = {}


@pytest.fixture
def registry(monkeypatch):
    reg = _FakeRegistry()
    monkeypatch.setattr("aegis.web.server.REGISTRY", reg)
    return reg


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A, KEY_B])


def _auth(key):
    return {"Authorization": f"Bearer {key}"}


def _health():
    with TestClient(app) as c:
        return c.get("/api/health")


# ---- health diagnostic ----
def test_health_rate_limiting_field_off():
    r = _health()
    assert r.status_code == 200
    assert r.json()["rate_limiting"] is False


def test_health_rate_limiting_field_on(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    r = _health()
    assert r.json()["rate_limiting"] is True


# ---- Apple Rule: master off -> byte-identical ----
def test_apple_rule_off_is_inert(registry, auth_on, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "API_KEYS", [])
    with TestClient(app) as c:
        for _ in range(5):
            assert c.post("/api/sessions", json={"target": "http://x.test"}).status_code == 200
    assert rate_mod.limiter._rate == {}
    assert rate_mod.limiter._concurrent == {}


# ---- authfail brute-force (D-02) ----
def test_authfail_flips_401_to_429(auth_on, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_AUTHFAIL_RATE", "2/60")
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        assert c.get("/api/sessions", headers=_auth("wrong")).status_code == 401
        assert c.get("/api/sessions", headers=_auth("wrong")).status_code == 401
        r = c.get("/api/sessions", headers=_auth("wrong"))
        assert r.status_code == 429
        assert r.json()["reason"] == "authfail"
        assert r.headers.get("Retry-After") is not None
        assert c.get("/api/sessions", headers=_auth(KEY_A)).status_code == 200


# ---- coarse 429 (read/default) ----
def test_coarse_read_burst_429(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_READ_RATE", "3/60")
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        for _ in range(3):
            assert c.get("/api/sessions", headers=_auth(KEY_A)).status_code == 200
        r = c.get("/api/sessions", headers=_auth(KEY_A))
        assert r.status_code == 429
        body = r.json()
        assert body["reason"] == "rate"
        assert body["action"] == "read"
        ra = int(r.headers["Retry-After"])
        assert 1 <= ra <= 60


# ---- auth precedes rate (§4.5.1) ----
def test_auth_precedes_rate(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_READ_RATE", "2/60")
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        c.get("/api/sessions", headers=_auth(KEY_A))
        c.get("/api/sessions", headers=_auth(KEY_A))
        r = c.get("/api/sessions", headers=_auth("wrong"))
        assert r.status_code == 401


# ---- scan concurrency + slot release (503s don't consume rate) ----
def test_scan_concurrency_503_and_rate_independence(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_CONCURRENT_SCANS", 1)
    monkeypatch.setattr(settings, "RL_SCAN_RATE", "100/60")
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        r1 = c.post("/api/sessions", json={"target": "http://a.test"}, headers=_auth(KEY_A))
        assert r1.status_code == 200
        held = [s for s in registry.sessions.values() if s._on_finish]
        assert len(held) == 1
        r2 = c.post("/api/sessions", json={"target": "http://b.test"}, headers=_auth(KEY_A))
        assert r2.status_code == 503
        assert r2.json()["reason"] == "concurrency"
        assert r2.headers.get("Retry-After")
        held[0]._on_finish()
        r3 = c.post("/api/sessions", json={"target": "http://c.test"}, headers=_auth(KEY_A))
        assert r3.status_code == 200


# ---- scan per-identity rate ----
def test_scan_rate_per_identity(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_SCAN_RATE", "2/60")
    monkeypatch.setattr(settings, "RL_CONCURRENT_SCANS", 10)
    rate_mod.limiter.reset_for_tests()
    # Raise per-identity cap so concurrency doesn't interfere with the rate-only test.
    rate_mod.limiter._caps["scan_identity"] = 10
    with TestClient(app) as c:
        r1 = c.post("/api/sessions", json={"target": "http://a.test"}, headers=_auth(KEY_A))
        assert r1.status_code == 200
        r2 = c.post("/api/sessions", json={"target": "http://a.test"}, headers=_auth(KEY_A))
        assert r2.status_code == 200
        r3 = c.post("/api/sessions", json={"target": "http://a.test"}, headers=_auth(KEY_A))
        assert r3.status_code == 429 and r3.json()["action"] == "scan"
        r4 = c.post("/api/sessions", json={"target": "http://a.test"}, headers=_auth(KEY_B))
        assert r4.status_code == 200
        r5 = c.post("/api/sessions", json={"target": "http://b.test"}, headers=_auth(KEY_A))
        assert r5.status_code == 200


# ---- S-04/S-05 ownership 404 precedes session limiter ----
def test_ownership_404_precedes_turn_limiter(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_TURN_RATE", "2/60")
    rate_mod.limiter.reset_for_tests()
    sid, _ = registry.create("http://owner-a.test", owner=FP_A)
    with TestClient(app) as c:
        for _ in range(5):
            r = c.post("/turn", json={"session_id": sid, "message": "hi"}, headers=_auth(KEY_B))
            assert r.status_code == 404
            assert r.json() == {"detail": "Session not found"}
        monkeypatch.setattr("aegis.web.server._worker", _FakeWorker())
        r = c.post("/turn", json={"session_id": sid, "message": "hi"}, headers=_auth(KEY_A))
        assert r.status_code == 200


# ---- turn rate per-session ----
def test_turn_rate_per_session(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_TURN_RATE", "2/60")
    rate_mod.limiter.reset_for_tests()
    monkeypatch.setattr("aegis.web.server._worker", _FakeWorker())
    sid_a, _ = registry.create("http://ta.test", owner=FP_A)
    sid_b, _ = registry.create("http://tb.test", owner=FP_A)
    with TestClient(app) as c:
        c.post("/turn", json={"session_id": sid_a, "message": "1"}, headers=_auth(KEY_A))
        c.post("/turn", json={"session_id": sid_a, "message": "2"}, headers=_auth(KEY_A))
        r = c.post("/turn", json={"session_id": sid_a, "message": "3"}, headers=_auth(KEY_A))
        assert r.status_code == 429 and r.json()["action"] == "turn"
        r = c.post("/turn", json={"session_id": sid_b, "message": "1"}, headers=_auth(KEY_A))
        assert r.status_code == 200


# ---- SSE stream cap ----
def test_stream_slot_503(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_CONCURRENT_STREAMS", 1)
    monkeypatch.setattr(settings, "FEATURE_SSE", True)
    rate_mod.limiter.reset_for_tests()
    sid, _ = registry.create("http://stream.test", owner=FP_A)
    registry.sessions[sid].state = "running"
    with TestClient(app) as c:
        held = rate_mod.limiter.stream_slot(FP_A)
        try:
            r = c.get(f"/api/sessions/{sid}/events/stream", headers=_auth(KEY_A))
            assert r.status_code == 503
            assert r.json()["reason"] == "concurrency"
        finally:
            held.release()


# ---- report in-flight slot ----
def test_report_in_flight_slot(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_REPORT_RATE", "10/60")
    rate_mod.limiter.reset_for_tests()
    sid, _ = registry.create("http://rpt.test", owner=FP_A)
    session = registry.get(sid)
    session.data["findings"] = [{"title": "x", "severity": "high",
                                 "category": "generic", "detail": "d"}]
    monkeypatch.setattr("aegis.fixes.FIX_KB", {
        "generic": {"summary": "s", "steps": [], "commands": [], "verify": ""}
    })
    monkeypatch.setattr("aegis.compliance.classify", lambda f: "generic")
    monkeypatch.setattr("aegis.reporting.report.build", lambda *a, **k: "/tmp/fake.pdf")
    with TestClient(app) as c:
        r = c.post(f"/api/sessions/{sid}/report?fmt=pdf", headers=_auth(KEY_A))
        assert r.status_code == 200


# ---- verify busy ----
def test_verify_busy_engine(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_CONCURRENT_SCANS", 1)
    rate_mod.limiter.reset_for_tests()
    held = rate_mod.limiter.scan_slot("held", "s")
    try:
        from aegis.fixes import verify_fixes
        from pathlib import Path
        monkeypatch.setattr(Path, "exists", lambda self: True)
        monkeypatch.setitem(settings.PATHS, "nuclei", "nuclei.exe")
        result = verify_fixes("http://x.test", ["T1"],
                              items=[{"template_id": "T1", "name": "n1"}])
        assert result["engine"] == "busy"
        assert result["after_count"] == 0
        assert result["results"][0]["resolved"] is False
    finally:
        held.release()


# ---- exempt surface: health/metrics never coarse-limited ----
def test_exempt_surface_never_coarse_limited(auth_on, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_DEFAULT_RATE", "2/60")
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        for _ in range(10):
            assert c.get("/api/health").status_code == 200
            assert c.get("/api/metrics").status_code == 200


# ---- scan/verify: 503 doesn't consume rate budget (§4.6.1 pin) ----
def test_scan_slot_rejection_does_not_consume_scan_rate(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_SCAN_RATE", "2/60")
    monkeypatch.setattr(settings, "RL_CONCURRENT_SCANS", 1)
    rate_mod.limiter.reset_for_tests()
    held = rate_mod.limiter.scan_slot("iH", "sH")
    with TestClient(app) as c:
        c.post("/api/sessions", json={"target": "http://x1.test"}, headers=_auth(KEY_A))
        c.post("/api/sessions", json={"target": "http://x2.test"}, headers=_auth(KEY_A))
    held.release()
    rate_mod.limiter.reset_for_tests()
    rate_mod.limiter.scan_slot("iH", "sH")
    r = rate_mod.limiter.check_rate("scan", "iH", "sH", resource="x", now=1000.0)
    assert r is None


# ---- slot covers execution lifetime, not HTTP request ----
def test_scan_slot_released_on_finish_not_http_close(auth_on, registry, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "RL_CONCURRENT_SCANS", 1)
    rate_mod.limiter.reset_for_tests()
    with TestClient(app) as c:
        r = c.post("/api/sessions", json={"target": "http://h.test"},
                    headers=_auth(KEY_A))
    assert r.status_code == 200
    held = [s for s in registry.sessions.values() if s._on_finish]
    assert len(held) == 1
    assert rate_mod.limiter._concurrent.get("scan|global", 0) == 1
    held[0]._on_finish()
    assert rate_mod.limiter._concurrent.get("scan|global", 0) == 0
