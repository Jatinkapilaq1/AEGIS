"""PR-SEC-02 authentication + session ownership - API matrix tests.

Contract: docs/specs/auth_session_ownership_contract_v1.md (§6 matrices).

Covers the authenticated surface (A-*), ownership (O-*, incl. O-15 inverse isolation and
O-16 client-supplied identity integrity), session-id entropy vs authorization (G-*),
reuse (R-*), and owner immutability / client influence (C-*). A hermetic registry
records (target, owner) so no real scan thread starts; enforcement and key sets are
monkeypatched per test. Anonymous-mode behavior is asserted to stay byte-identical.
"""
import threading

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.web import auth as auth_mod
from aegis.web.server import app

KEY_A = "key-a"
KEY_B = "key-b"
ID_A = auth_mod.fingerprint(KEY_A)
ID_B = auth_mod.fingerprint(KEY_B)


def _auth(key):
    return {"Authorization": f"Bearer {key}"}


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
    """Hermetic registry that records (target, owner) and returns owned stubs."""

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


@pytest.fixture
def enforcement(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", [KEY_A, KEY_B])


@pytest.fixture
def registry(monkeypatch):
    reg = OwnerRegistry()
    monkeypatch.setattr("aegis.web.server.REGISTRY", reg)
    return reg


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


# ---- A-*: authentication gate (§6.1) ----
def test_a01_protected_routes_require_key(client, registry, enforcement):
    for method, url, kwargs in [
        ("get", "/api/sessions", {}),
        ("get", "/api/context", {}),
        ("get", "/api/lookup?url=http://x", {}),
        ("get", "/api/artifacts", {}),
        ("get", "/api/reports", {}),
        ("post", "/api/sessions", {"json": {"target": "http://example.com/"}}),
        ("post", "/api/intent", {"json": {"message": "hello"}}),
        ("post", "/turn", {"json": {"session_id": "sid1", "message": "hi"}}),
        ("post", "/stop", {"json": {"session_id": "sid1"}}),
    ]:
        r = getattr(client, method)(url, **kwargs)
        assert r.status_code == 401, (method, url)


def test_a02_wrong_key_rejected(client, registry, enforcement):
    r = client.get("/api/sessions", headers=_auth("wrong-key"))
    assert r.status_code == 401
    r = client.post("/api/sessions", json={"target": "http://example.com/"},
                    headers=_auth("wrong-key"))
    assert r.status_code == 401


def test_a03_bearer_and_a04_header_transport_equivalent(client, registry, enforcement):
    r1 = client.get("/api/sessions", headers=_auth(KEY_A))
    r2 = client.get("/api/sessions", headers={"X-AEGIS-Key": KEY_A})
    assert r1.status_code == r2.status_code == 200


def test_a05_exempt_endpoints_open_without_key(client, registry, enforcement):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/health/dependencies").status_code == 200
    assert client.get("/api/metrics").status_code == 200


def test_a06_static_frontend_open_without_key(client, registry, enforcement):
    assert client.get("/").status_code == 200


# ---- A-07: anonymous mode stays byte-identical ----
def test_a07_anonymous_mode_no_key_and_owner_is_anonymous(client, registry, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "API_KEYS", [])
    r = client.post("/api/sessions", json={"target": "http://example.com/"})
    assert r.status_code == 200
    assert registry.created == [("http://example.com/", "anonymous")]
    # session routes work without any key
    sid = r.json()["sid"]
    assert client.get(f"/api/sessions/{sid}/events").status_code == 200
    assert client.get("/api/sessions").status_code == 200


# ---- O-*: ownership (§6.2) ----
def _make_session(client, key, target):
    return client.post("/api/sessions", json={"target": target}, headers=_auth(key))


def test_o01_owner_bound_to_authenticated_identity(client, registry, enforcement):
    r = _make_session(client, KEY_A, "http://example.com/")
    assert r.status_code == 200
    assert registry.created == [("http://example.com/", ID_A)]


def test_o02_non_owner_gets_404_not_existence_oracle(client, registry, enforcement):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    r = client.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_B))
    assert r.status_code == 404
    assert "Session not found" in r.json()["detail"]
    # unknown sid -> identical 404
    r = client.get("/api/sessions/no-such-sid/events", headers=_auth(KEY_A))
    assert r.status_code == 404
    assert r.json() == {"detail": "Session not found"}


def test_o03_session_list_is_identity_scoped(client, registry, enforcement):
    _make_session(client, KEY_A, "http://a.example/")
    _make_session(client, KEY_B, "http://b.example/")
    a_list = client.get("/api/sessions", headers=_auth(KEY_A)).json()
    b_list = client.get("/api/sessions", headers=_auth(KEY_B)).json()
    assert [e["target"] for e in a_list] == ["http://a.example/"]
    assert [e["target"] for e in b_list] == ["http://b.example/"]


def test_o04_o05_turn_and_stop_are_owned(client, registry, enforcement, monkeypatch):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    monkeypatch.setattr("aegis.web.server._worker",
                        type("W", (), {"submit": lambda *a, **k: None})())
    for url, payload in (("/turn", {"session_id": sid, "message": "hi"}),
                         ("/stop", {"session_id": sid})):
        assert client.post(url, json=payload, headers=_auth(KEY_B)).status_code == 404
        assert client.post(url, json=payload, headers=_auth(KEY_A)).status_code == 200


def test_o06_context_never_resolves_foreign_session(client, registry, enforcement):
    _make_session(client, KEY_A, "http://a.example/")
    ctx_b = client.get("/api/context", headers=_auth(KEY_B)).json()["context"]
    assert ctx_b.get("session_id") is None
    assert ctx_b.get("asset") is None
    ctx_a = client.get("/api/context", headers=_auth(KEY_A)).json()["context"]
    assert ctx_a.get("session_id") is not None


def test_o07_lookup_foreign_session_not_matched(client, registry, enforcement):
    _make_session(client, KEY_A, "http://a.example/")
    r = client.get("/api/lookup?url=http://a.example/x", headers=_auth(KEY_B))
    assert r.status_code == 200
    assert r.json()["matched"] is False
    r = client.get("/api/lookup?url=http://a.example/x", headers=_auth(KEY_A))
    assert r.json()["matched"] is True


def test_o08_artifact_download_owned(client, registry, enforcement, monkeypatch):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    art = {"sid": sid, "title": "t", "summary": "s", "origin": "probe",
           "version": 1, "type": "x", "created_at": 0.0, "status": "ready",
           "pinned": False, "references": [], "permissions": []}

    class _Arts:
        def get(self, aid):
            return art if aid == "art1" else None

        def serve_path(self, aid):
            import io
            import pathlib
            p = pathlib.Path(__file__).with_name("auth_api_stub.bin")
            p.write_bytes(b"stub")
            return p

        def manifests(self, sids=None):
            if sids and sid not in sids:
                return []
            return [{"id": "art1", "sid": sid}]

    monkeypatch.setattr("aegis.web.server.artifact_registry", _Arts())
    assert client.get("/api/artifacts/art1", headers=_auth(KEY_B)).status_code == 404
    assert client.get("/api/artifacts/art1", headers=_auth(KEY_A)).status_code == 200


def test_o09_artifact_list_scoped_by_sid(client, registry, enforcement, monkeypatch):
    sid_a = _make_session(client, KEY_A, "http://a.example/").json()["sid"]
    sid_b = _make_session(client, KEY_B, "http://b.example/").json()["sid"]

    class _Arts:
        def manifests(self, sids=None):
            return [] if sids is None else [{"id": f"a{s}"} for s in sids]

    monkeypatch.setattr("aegis.web.server.artifact_registry", _Arts())
    # B asking for A's session -> 404
    r = client.get(f"/api/artifacts?sid={sid_a}", headers=_auth(KEY_B))
    assert r.status_code == 404
    # A asking for A's session -> ok
    assert client.get(f"/api/artifacts?sid={sid_a}",
                      headers=_auth(KEY_A)).status_code == 200
    # unscoped list under enforcement is identity-scoped
    b_list = client.get("/api/artifacts", headers=_auth(KEY_B)).json()
    assert [m["id"] for m in b_list] == [f"a{sid_b}"]


def test_o10_reports_owned(client, registry, enforcement, monkeypatch, tmp_path):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    reg = registry
    reg.sessions[sid].report = "AEGIS_audit_x.pdf"
    monkeypatch.setattr(settings, "PATHS",
                        {"reports": tmp_path, "sessions": tmp_path,
                         "data": tmp_path, "logs": tmp_path, "certs": tmp_path,
                         "global": tmp_path})
    (tmp_path / "AEGIS_audit_x.pdf").write_bytes(b"pdf")
    # B: hidden from list + 404 on download
    assert client.get("/api/reports", headers=_auth(KEY_B)).json() == []
    assert client.get("/api/reports/AEGIS_audit_x.pdf",
                      headers=_auth(KEY_B)).status_code == 404
    # A: visible + downloadable
    a_list = client.get("/api/reports", headers=_auth(KEY_A)).json()
    assert [r["name"] for r in a_list] == ["AEGIS_audit_x.pdf"]
    assert client.get("/api/reports/AEGIS_audit_x.pdf",
                      headers=_auth(KEY_A)).status_code == 200


def test_o11_plan_routes_owned(client, registry, enforcement, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_PLAN", True)
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    registry.sessions[sid].data["plan"] = {
        "plan_id": "plan1", "version": 1, "status": "proposed", "author": "aegis",
        "goal": "g", "target": "http://example.com/", "session_id": sid,
        "hypothesis": False, "autopilot": False, "envelope": [], "created_at": 0.0,
        "approved_at": None, "started_at": None, "completed_at": None,
        "decision": None, "output_ref": None,
        "steps": [{"index": 0, "intent": "help", "rationale": "r", "slots": {}}],
    }
    for method, url, payload in (
            ("get", "/api/plans/plan1", None),
            ("get", f"/api/sessions/{sid}/plan", None),
            ("post", "/api/plans/plan1/decision", {"decision": "approve"}),
            ("post", "/api/plans/plan1/steps/0/decision", {"decision": "approve"}),
            ("post", "/api/plans/plan1/restart", {})):
        kwargs = {"json": payload} if payload is not None else {}
        r = getattr(client, method)(url, headers=_auth(KEY_B), **kwargs)
        assert r.status_code == 404, (method, url)
    # owner can read the plan
    assert client.get("/api/plans/plan1", headers=_auth(KEY_A)).status_code == 200
    assert client.get(f"/api/sessions/{sid}/plan",
                      headers=_auth(KEY_A)).status_code == 200


def test_o12_intent_with_foreign_session_id_404(client, registry, enforcement):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    r = client.post("/api/intent", json={"message": "open", "session_id": sid},
                    headers=_auth(KEY_B))
    assert r.status_code == 404


def test_o13_session_scoped_routes_owned(client, registry, enforcement, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_INVESTIGATE", True)
    monkeypatch.setattr(settings, "E2E_CONTROL", True)
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    cases = [
        ("get", f"/api/sessions/{sid}/events"),
        ("get", f"/api/sessions/{sid}/evidence"),
        ("get", f"/api/sessions/{sid}/graph"),
        ("post", f"/api/sessions/{sid}/answer", {"json": {"answer": "x"}}),
        ("post", f"/api/sessions/{sid}/graph/rederive", {}),
        ("post", f"/api/sessions/{sid}/_debug_emit",
         {"json": {"kind": "findings", "payload": {}}}),
        ("post", f"/api/sessions/{sid}/report", {"params": {"fmt": "pdf"}}),
        ("post", f"/api/sessions/{sid}/chat",
         {"json": {"message": "hi", "history": []}}),
    ]
    for case in cases:
        method, url = case[0], case[1]
        kwargs = case[2] if len(case) > 2 else {}
        with TestClient(app) as c:
            r = getattr(c, method)(url, headers=_auth(KEY_B), **kwargs)
            assert r.status_code == 404, (method, url)
    # owner still reaches them
    assert client.get(f"/api/sessions/{sid}/events",
                      headers=_auth(KEY_A)).status_code == 200


def test_o14_sse_stream_owned(client, registry, enforcement, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_SSE", True)
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    with client.stream("GET", f"/api/sessions/{sid}/events/stream",
                       headers=_auth(KEY_B)) as r:
        assert r.status_code == 404


def test_o15_inverse_isolation(client, registry, enforcement):
    """A/S1 and B/S2 are mutually invisible across every scoped surface."""
    s1 = _make_session(client, KEY_A, "http://one.example/").json()["sid"]
    s2 = _make_session(client, KEY_B, "http://two.example/").json()["sid"]
    assert s1 != s2
    # A cannot see S2; B cannot see S1
    assert client.get(f"/api/sessions/{s2}/events",
                      headers=_auth(KEY_A)).status_code == 404
    assert client.get(f"/api/sessions/{s1}/events",
                      headers=_auth(KEY_B)).status_code == 404
    # each list shows exactly its own session
    a_list = client.get("/api/sessions", headers=_auth(KEY_A)).json()
    b_list = client.get("/api/sessions", headers=_auth(KEY_B)).json()
    assert [e["sid"] for e in a_list] == [s1]
    assert [e["sid"] for e in b_list] == [s2]
    # lookup stays isolated both ways
    assert client.get("/api/lookup?url=http://one.example/x",
                      headers=_auth(KEY_B)).json()["matched"] is False
    assert client.get("/api/lookup?url=http://two.example/x",
                      headers=_auth(KEY_A)).json()["matched"] is False


# ---- O-16: client-supplied identity never wins (side-channel integrity) ----
def test_o16_client_supplied_owner_header_ignored(client, registry, enforcement):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    assert registry.created[0][1] == ID_A
    # header claiming B's identity is ignored: still A's session
    r = client.get(f"/api/sessions/{sid}/events",
                   headers={**_auth(KEY_A), "X-AEGIS-Owner": ID_B})
    assert r.status_code == 200
    # owner field in body is ignored on creation
    r = client.post("/api/sessions",
                    json={"target": "http://body.example/", "owner": ID_B},
                    headers=_auth(KEY_A))
    assert r.status_code == 200
    assert registry.created[1] == ("http://body.example/", ID_A)


def test_o16_query_and_sid_spoofing_ignored(client, registry, enforcement):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    # B with ?owner=A header spoof still 404 (identity is server-side only)
    assert client.get(f"/api/sessions/{sid}/events?owner={ID_A}",
                      headers=_auth(KEY_B)).status_code == 404
    # B crafting A's exact sid cannot reach it
    assert client.get(f"/api/sessions/{sid}/events", headers=_auth(KEY_B)
                      ).status_code == 404


# ---- G-*: entropy is defense-in-depth, never authorization (§6.3) ----
def test_g01_knowing_sid_grants_nothing(client, registry, enforcement):
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    # even a perfect guess of the sid by B is denied by ownership
    assert client.get(f"/api/sessions/{sid}/events",
                      headers=_auth(KEY_B)).status_code == 404


# ---- R-*: reuse (§5.5) ----
def test_r01_same_owner_reuses_active_session(client, registry, enforcement, monkeypatch):
    # make Registry.create reuse-aware: second create with same target+owner -> (sid, True)
    from aegis.web.driver import Registry
    real = Registry()
    real.sessions = {}
    s1 = auth_mod.fingerprint(KEY_A)
    sid, reused = real.create("http://r.example/", owner=s1)
    real.sessions[sid].state = "running"
    sid2, reused2 = real.create("http://r.example/", owner=s1)
    assert reused is False
    assert reused2 is True
    assert sid2 == sid


def test_r02_different_owner_never_reuses(client, registry, enforcement):
    s1 = auth_mod.fingerprint(KEY_A)
    s2 = auth_mod.fingerprint(KEY_B)
    from aegis.web.driver import Registry
    real = Registry()
    real.sessions = {}
    sid_a, _ = real.create("http://r.example/", owner=s1)
    real.sessions[sid_a].state = "running"
    sid_b, reused = real.create("http://r.example/", owner=s2)
    assert reused is False
    assert sid_b != sid_a
    assert real.sessions[sid_b].owner == s2


# ---- C-*: owner immutability (§5.1) ----
def test_c01_creation_owner_from_server_identity_only(client, registry, enforcement):
    r = client.post("/api/sessions",
                    json={"target": "http://imm.example/", "owner": "spoofed"},
                    headers=_auth(KEY_A))
    assert r.status_code == 200
    assert registry.created[-1] == ("http://imm.example/", ID_A)


def test_c02_no_route_mutates_owner(client, registry, enforcement, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_SSE", True)
    sid = _make_session(client, KEY_A, "http://example.com/").json()["sid"]
    # every interactive/read route leaves owner untouched (still A)
    for url, payload in (
            (f"/api/sessions/{sid}/events", None),
            (f"/api/sessions/{sid}/answer", {"answer": "x"}),
            (f"/api/sessions/{sid}/report", None)):
        if payload is not None:
            r = client.post(url, json=payload, headers=_auth(KEY_A))
        else:
            r = client.get(url, headers=_auth(KEY_A))
        assert r.status_code in (200, 404)
        assert registry.sessions[sid].owner == ID_A


# ---- anonymous mode byte-identity across enforcement-created sessions ----
def test_anonymous_mode_hides_nothing_and_reuses_legacy(monkeypatch):
    # a keyed session persisted from a past enforcement run keeps its owner; in
    # anonymous mode the surface must still list it (no enforcement -> no filtering)
    from aegis.web.driver import Registry, Session
    reg = Registry()
    reg.sessions = {}
    s = Session("legacy1", "http://old.example/", restored=True, owner=ID_A)
    s.state = "done"
    reg.sessions["legacy1"] = s
    entries = reg.list()
    assert len(entries) == 1 and entries[0]["sid"] == "legacy1"
