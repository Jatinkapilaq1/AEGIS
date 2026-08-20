"""PR-SEC-02 authentication + session ownership - unit tests.

Contract: docs/specs/auth_session_ownership_contract_v1.md.

These tests pin the primitives the route matrix builds on: fingerprint determinism,
effective-owner resolution (legacy ownerless -> "anonymous", fail-closed under
enforcement), same-owner-only session reuse, owner immutability through the JSON
persistence round-trip, 128-bit session-id entropy (defense-in-depth only), and the
protected/exempt surface classification.
"""
import asyncio
import hashlib

import pytest

from config import settings
from aegis.web import auth as auth_mod
from aegis.web.driver import Registry, Session

ANON = auth_mod.ANONYMOUS


# ---- fingerprint (§5.2) ----
def test_fingerprint_is_deterministic_and_16_hex():
    assert auth_mod.fingerprint("key-a") == auth_mod.fingerprint("key-a")
    fp = auth_mod.fingerprint("key-a")
    assert len(fp) == 16
    int(fp, 16)  # hex only


def test_fingerprint_differs_per_key_and_never_leaks_key():
    assert auth_mod.fingerprint("key-a") != auth_mod.fingerprint("key-b")
    assert "key-a" not in auth_mod.fingerprint("key-a")
    assert auth_mod.fingerprint("") == hashlib.sha256(b"").hexdigest()[:16]


# ---- effective_owner (§5.1) ----
def test_effective_owner_prefers_explicit_owner():
    s = type("S", (), {"owner": "f" * 16})()
    assert auth_mod.effective_owner(s) == "f" * 16


def test_effective_owner_legacy_ownerless_is_anonymous():
    s = type("S", (), {})()                       # no owner attribute
    assert auth_mod.effective_owner(s) == ANON
    s2 = type("S", (), {"owner": None})()         # explicit None
    assert auth_mod.effective_owner(s2) == ANON
    s3 = type("S", (), {"owner": ""})()           # empty string
    assert auth_mod.effective_owner(s3) == ANON


# ---- protected surface (§4.4) ----
def test_protected_surface_classification():
    assert auth_mod.is_protected("/api/sessions")
    assert auth_mod.is_protected("/api/sessions/sid123/events")
    assert auth_mod.is_protected("/api/lookup")
    assert auth_mod.is_protected("/api/context")
    assert auth_mod.is_protected("/api/intent")
    assert auth_mod.is_protected("/api/artifacts")
    assert auth_mod.is_protected("/api/reports")
    assert auth_mod.is_protected("/turn")
    assert auth_mod.is_protected("/stop")
    assert not auth_mod.is_protected("/api/health")
    assert not auth_mod.is_protected("/api/health/dependencies")
    assert not auth_mod.is_protected("/api/metrics")
    assert not auth_mod.is_protected("/")
    assert not auth_mod.is_protected("/index.html")
    assert not auth_mod.is_protected("/static/js/main.js")


# ---- scope credential parsing (§5.2) ----
def test_presented_key_bearer_and_header():
    def scope(headers):
        return {"headers": [(n.lower().encode(), v.encode()) for n, v in headers]}

    assert auth_mod.presented_key_from_scope(
        scope([("authorization", "Bearer sekret")])) == "sekret"
    assert auth_mod.presented_key_from_scope(
        scope([("authorization", "bearer sekret")])) == "sekret"
    assert auth_mod.presented_key_from_scope(
        scope([("X-AEGIS-Key", "sekret")])) == "sekret"
    assert auth_mod.presented_key_from_scope(scope([])) == ""
    assert auth_mod.presented_key_from_scope(
        scope([("authorization", "Basic abc")])) == ""


def test_identity_from_scope_anonymous_when_enforcement_off(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "API_KEYS", ["key-a"])
    scope = {"headers": [(b"authorization", b"Bearer wrong")]}
    assert auth_mod.identity_from_scope(scope) == ANON


def test_identity_from_scope_verifies_key_under_enforcement(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", ["key-a", "key-b"])
    scope = {"headers": [(b"authorization", b"Bearer key-b")]}
    assert auth_mod.identity_from_scope(scope) == auth_mod.fingerprint("key-b")
    # invalid / missing -> None (401 gate)
    assert auth_mod.identity_from_scope(
        {"headers": [(b"authorization", b"Bearer nope")]}) is None
    assert auth_mod.identity_from_scope({"headers": []}) is None
    # empty key set + enforcement on -> fail closed
    monkeypatch.setattr(settings, "API_KEYS", [])
    assert auth_mod.identity_from_scope(
        {"headers": [(b"authorization", b"Bearer key-a")]}) is None


# ---- owner immutability + persistence round-trip (§5.1, C-03) ----
def test_owner_survives_to_dict_from_dict(monkeypatch):
    s = Session("s1", "http://example.test", restored=True, owner="f" * 16)
    restored = Session.from_dict(s.to_dict())
    assert restored.owner == "f" * 16


def test_legacy_payload_without_owner_round_trips_to_anonymous():
    s = Session("s1", "http://example.test", restored=True, owner="f" * 16)
    payload = s.to_dict()
    del payload["owner"]
    restored = Session.from_dict(payload)
    assert restored.owner == ANON
    assert auth_mod.effective_owner(restored) == ANON


# ---- session id entropy (G-02/G-03: defense-in-depth only) ----
def test_new_session_ids_are_128bit_hex(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sids = {reg.create(f"http://t{i}.test", owner=ANON)[0] for i in range(50)}
    assert len(sids) == 50
    for sid in sids:
        assert len(sid) == 32          # secrets.token_hex(16) == 128 bits
        int(sid, 16)


# ---- Registry.create reuse rules (§5.5, R-01..R-03) ----
def _pending(sid, target, owner):
    s = Session(sid, target, restored=True, owner=owner)
    s.state = "pending"
    return s


def test_reuse_same_target_same_owner(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid, _ = reg.create("http://t.test", owner="f" * 16)
    reg.sessions[sid].state = "running"
    sid2, reused = reg.create("http://t.test", owner="f" * 16)
    assert reused is True
    assert sid2 == sid


def test_reuse_denied_across_owners(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid_a, _ = reg.create("http://t.test", owner="a" * 16)
    reg.sessions[sid_a].state = "running"
    sid_b, reused = reg.create("http://t.test", owner="b" * 16)
    assert reused is False
    assert sid_b != sid_a
    assert reg.sessions[sid_b].owner == "b" * 16
    assert reg.sessions[sid_a].owner == "a" * 16


def test_finished_session_not_reused(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid_a, _ = reg.create("http://t.test", owner="a" * 16)
    reg.sessions[sid_a].state = "done"
    sid_b, reused = reg.create("http://t.test", owner="a" * 16)
    assert reused is False
    assert sid_b != sid_a


def test_legacy_anonymous_session_not_reused_by_keyed_identity(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid_a, _ = reg.create("http://t.test", owner=ANON)   # pre-PR-SEC-02 / anonymous
    reg.sessions[sid_a].state = "running"
    sid_b, reused = reg.create("http://t.test", owner="f" * 16)
    assert reused is False
    assert sid_b != sid_a


# ---- list dedup is (target, owner)-scoped: one owner's scan never masks another (§5.6) ----
def test_list_dedup_per_owner_not_masked_across_owners(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid_a, _ = reg.create("http://shared.test", owner="a" * 16)
    reg.sessions[sid_a].state = "running"
    sid_b, _ = reg.create("http://shared.test", owner="b" * 16)
    reg.sessions[sid_b].state = "running"
    entries = reg.list()
    # both owners' sessions for the SAME target must be visible to the owner filter
    assert sorted(e["sid"] for e in entries) == sorted([sid_a, sid_b])


def test_list_dedup_same_owner_same_target_most_recent_wins(monkeypatch):
    monkeypatch.setattr(settings, "API_KEYS", [])
    reg = Registry()
    reg.sessions = {}
    sid1, _ = reg.create("http://dup.test", owner="a" * 16)
    reg.sessions[sid1].state = "done"
    import time as _t
    reg.sessions[sid1].created_at = _t.time() - 100
    sid2, _ = reg.create("http://dup.test", owner="a" * 16)
    reg.sessions[sid2].state = "running"
    entries = reg.list()
    assert [e["sid"] for e in entries] == [sid2]
    # anonymous mode dedups by target alone (byte-identical to pre-PR-SEC-02)
    reg2 = Registry()
    reg2.sessions = {}
    x1, _ = reg2.create("http://anon.test", owner=ANON)
    reg2.sessions[x1].created_at = _t.time() - 100
    x2, _ = reg2.create("http://anon.test", owner=ANON)
    assert len(reg2.list()) == 1
    assert reg2.list()[0]["sid"] == x2


# ---- AuthMiddleware records identity; denies only under enforcement ----
def _asgi_scope(path, headers):
    return {"type": "http", "path": path, "headers": headers,
            "state": {"request_id": "rid-1"}}


class _SendRecorder:
    def __init__(self):
        self.started = None
        self.messages = []

    async def __call__(self, message):
        self.messages.append(message)
        if message["type"] == "http.response.start":
            self.started = message


async def _run_middleware(scope, app):
    out = _SendRecorder()

    async def noop_send(_):
        pass

    await auth_mod.AuthMiddleware(app)(scope, noop_send, out)
    return scope, out


def test_middleware_401_without_key_under_enforcement(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", ["key-a"])
    scope, out = asyncio.run(_run_middleware(
        _asgi_scope("/api/sessions", []), lambda *_: None))
    assert out.started["status"] == 401
    assert out.messages[-1]["type"] == "http.response.body"


def test_middleware_records_identity_for_valid_key(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", ["key-a"])
    seen = {}

    async def app(scope, receive, send):
        seen["identity"] = scope["state"]["identity"]

    scope, out = asyncio.run(_run_middleware(
        _asgi_scope("/api/sessions", [(b"authorization", b"Bearer key-a")]), app))
    assert seen.get("identity") == auth_mod.fingerprint("key-a")
    assert out.messages == []


def test_middleware_passes_exempt_and_anonymous(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "API_KEYS", ["key-a"])
    seen = {}

    async def app(scope, receive, send):
        seen["identity"] = scope["state"]["identity"]

    # exempt health path: no key required, identity recorded as anonymous
    asyncio.run(_run_middleware(_asgi_scope("/api/health", []), app))
    assert seen["identity"] == ANON
    # enforcement off: no gate, identity anonymous everywhere
    monkeypatch.setattr(settings, "AUTH_ENFORCEMENT", False)
    asyncio.run(_run_middleware(_asgi_scope("/api/sessions", []), app))
    assert seen["identity"] == ANON
