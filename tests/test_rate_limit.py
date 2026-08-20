"""PR-SEC-04 abuse controls - unit matrix (spec §7.1/§7.3).

Fixed-window counters, classification, source keying/privacy, concurrency slots,
eviction, fail-open, Retry-After, and the inverse-isolation matrix (I-01..I-07).
Direct limiter calls with an explicit `now`; no HTTP surface here.
"""
import hashlib
import json

import pytest

from config import settings
from aegis.security import ratelimit as r
from aegis.security.ratelimit import (
    AbuseDenied, Limiter, Slot, classify, parse_rate,
)

T0 = 1_000_000.0


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", True)
    r.limiter.reset_for_tests()
    yield
    r.limiter.reset_for_tests()


def _scope(client=("203.0.113.7", 5555), method="GET", path="/api/sessions",
           headers=None):
    return {"client": client, "method": method, "path": path,
            "headers": list(headers or [])}


def _scope_request(client=("203.0.113.7", 5555), method="GET", path="/api/sessions",
                   headers=None):
    return type("Req", (), {"scope": _scope(client, method, path, headers)})()


# ---- §7.1.1 bucket primitive / parse ----
def test_parse_rate_valid_and_invalid():
    assert parse_rate("15/60") == (15, 60.0)
    assert parse_rate(" 300/5 ") == (300, 5.0)
    for bad in ("", "15", "15/", "/60", "-1/60", "15/0", "x/60", "15/x"):
        with pytest.raises(ValueError):
            parse_rate(bad)


def test_fixed_window_resets_after_window():
    lim = Limiter()
    budget = (2, 10.0)
    assert lim._consume("k", budget, T0) is None
    assert lim._consume("k", budget, T0 + 5) is None
    retry = lim._consume("k", budget, T0 + 9)
    assert retry is not None and 1 <= retry <= 10
    assert lim._consume("k", budget, T0 + 10) is None  # window expired, refills


def test_retry_after_integer_clamped_to_window():
    lim = Limiter()
    budget = (2, 60.0)
    lim._consume("k", budget, T0)
    lim._consume("k", budget, T0 + 1)
    retry = lim._consume("k", budget, T0 + 2)
    assert isinstance(retry, int) and 1 <= retry <= 60
    # window-boundary: remaining = 60 - 2 = 58
    assert retry == 58


def test_bucket_cap_evicts_oldest(monkeypatch):
    monkeypatch.setattr(settings, "RL_BUCKET_CAP", 2)
    r.limiter.reset_for_tests()
    r.limiter.check_rate("read", "i1", "s1", now=T0)
    r.limiter.check_rate("read", "i2", "s2", now=T0)
    r.limiter.check_rate("read", "i3", "s3", now=T0)
    assert len(r.limiter._rate) == 2
    assert "read|i1|s1|-" not in r.limiter._rate
    assert "read|i2|s2|-" in r.limiter._rate


# ---- §7.1.2 classification ----
def test_classify_action_matrix():
    assert classify("GET", "/api/health") == "health"
    assert classify("GET", "/api/health/dependencies") == "health"
    assert classify("POST", "/api/sessions") == "scan"
    assert classify("POST", "/turn") == "turn"
    assert classify("POST", "/api/intent") == "intent"
    assert classify("POST", "/api/participants/9/delegate") == "intent"
    assert classify("POST", "/api/plans/9/decision") == "intent"
    assert classify("POST", "/api/plans/9/restart") == "intent"
    assert classify("GET", "/api/sessions/abc/events/stream") == "stream"
    assert classify("POST", "/api/sessions/abc/chat") == "chat"
    assert classify("POST", "/api/sessions/abc/report") == "report"
    assert classify("GET", "/api/sessions") == "read"
    assert classify("GET", "/api/context") == "read"
    assert classify("GET", "/api/sessions/abc/events") == "read"
    assert classify("GET", "/") == "read"  # non-/api GET -> read (edge, coarse skips)
    assert classify("POST", "/api/metrics/client") == "default"
    assert classify("PUT", "/api/whatever") == "default"
    assert classify("DELETE", "/api/sessions/abc") == "default"


# ---- §7.1.3 rate enforcement ----
def test_check_rate_exhausts_and_recovers(monkeypatch):
    monkeypatch.setattr(settings, "RL_READ_RATE", "2/60")
    r.limiter.reset_for_tests()
    r.limiter.check_rate("read", "i", "s", now=T0)
    r.limiter.check_rate("read", "i", "s", now=T0 + 1)
    with pytest.raises(AbuseDenied) as exc:
        r.limiter.check_rate("read", "i", "s", now=T0 + 2)
    assert exc.value.status == 429
    assert exc.value.reason == "rate"
    assert exc.value.action == "read"
    assert exc.value.headers["Retry-After"] == "58"
    r.limiter.check_rate("read", "i", "s", now=T0 + 60)  # recovered


def test_unknown_action_is_noop():
    r.limiter.check_rate("health", "i", "s", now=T0)  # no budget -> never raises


def test_inactive_limiter_is_inert(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENFORCEMENT", False)
    for _ in range(50):
        r.limiter.check_rate("read", "i", "s", now=T0)
    slot = r.limiter.scan_slot("i", "s")
    assert isinstance(slot, Slot)
    slot.release()
    assert r.limiter._rate == {}
    assert r.limiter._concurrent == {}


def test_fail_open_on_internal_error(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(r.limiter, "_consume", boom)
    r.limiter.check_rate("read", "i", "s", now=T0)  # must not raise
    assert r.limiter._down_at > 0


# ---- §7.1.4 source keying / privacy ----
def test_source_key_is_sha256_fingerprint_of_normalized_source():
    scope = _scope(client=("203.0.113.7", 5555))
    expected = hashlib.sha256(b"203.0.113.7").hexdigest()[:16]
    assert r.source_key(scope) == expected


def test_source_display_masks_ipv4():
    assert r.source_display(_scope(client=("10.1.2.3", 99))) == "10.1.2.x"


def test_source_display_masks_ipv6_64():
    disp = r.source_display(_scope(client=("2001:db8:85a3:0:0:8a2e:370:7334", 1)))
    assert disp == "2001:0db8:85a3:0000::"
    key = r.source_key(_scope(client=("2001:db8:85a3:0:0:8a2e:370:7334", 1)))
    assert key == hashlib.sha256(b"2001:0db8:85a3:0000::").hexdigest()[:16]


def test_xff_ignored_without_trust(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    scope = _scope(client=("203.0.113.7", 1),
                   headers=[(b"x-forwarded-for", b"198.51.100.9")])
    assert r.source_key(scope) == hashlib.sha256(b"203.0.113.7").hexdigest()[:16]


def test_xff_authoritative_only_when_trusted(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(settings, "TRUST_PROXY_COUNT", 1)
    scope = _scope(client=("203.0.113.7", 1),
                   headers=[(b"x-forwarded-for", b"198.51.100.9")])
    assert r.source_key(scope) == hashlib.sha256(b"198.51.100.9").hexdigest()[:16]
    # D-07: with hop_count=1, rightmost 1 entry is stripped (trusted proxy hop).
    # With 2 entries, the leftmost is the original client.
    scope = _scope(client=("203.0.113.7", 1),
                   headers=[(b"x-forwarded-for", b"10.0.0.2, 198.51.100.9")])
    assert r.source_key(scope) == hashlib.sha256(b"10.0.0.2").hexdigest()[:16]


def test_no_raw_source_or_credential_in_state(monkeypatch):
    scope = _scope(client=("203.0.113.7", 5555))
    r.limiter.evaluate_coarse(scope, "deadbeef")
    state = json.dumps(r.limiter._rate)
    assert "203.0.113.7" not in state
    assert "deadbeef" in state  # fingerprint only, never the raw key


def test_key_privacy_composite_never_contains_raw_source(monkeypatch):
    monkeypatch.setattr(settings, "RL_READ_RATE", "2/60")
    r.limiter.reset_for_tests()
    scope = _scope(client=("203.0.113.7", 5555))
    with pytest.raises(AbuseDenied) as exc:
        for _ in range(3):
            r.limiter.check_rate("read", "i", r.source_key(scope), now=T0 + _)
    assert "203.0.113.7" not in exc.value.key
    assert r.source_display(scope) == "203.0.113.x"


# ---- §7.1.5 concurrency slots ----
def test_concurrency_global_cap_and_release():
    a = r.limiter.scan_slot("iA", "sA")
    b = r.limiter.scan_slot("iB", "sB")
    with pytest.raises(AbuseDenied) as exc:
        r.limiter.scan_slot("iC", "sC")
    assert exc.value.status == 503
    assert exc.value.reason == "concurrency"
    assert exc.value.headers["Retry-After"] == str(settings.RL_CONCURRENCY_RETRY_AFTER)
    b.release()
    assert r.limiter.scan_slot("iC", "sC") is not None


def test_concurrency_per_identity_cap():
    r.limiter.scan_slot("iA", "s1")
    with pytest.raises(AbuseDenied):
        r.limiter.scan_slot("iA", "s2")  # identity cap 1 even for another target
    r.limiter.scan_slot("iB", "s1")  # other identity unaffected


def test_slot_release_idempotent():
    s = r.limiter.scan_slot("iA", "s1")
    s.release()
    s.release()  # double release safe
    r.limiter.scan_slot("iB", "s1")


def test_try_acquire_returns_none_on_full():
    a = r.limiter.scan_slot("iA", "s1")
    assert r.limiter.verify_slot() is not None  # global 1 of 2
    assert r.limiter.verify_slot() is None      # global full
    a.release()
    assert r.limiter.verify_slot() is not None  # freed


def test_verify_slot_shares_global_scan_counter():
    r.limiter._concurrent.clear()
    a = r.limiter.scan_slot("iA", "s1")
    b = r.limiter.verify_slot()
    assert b is not None  # verify shares global only, identity never blocks it
    assert r.limiter.verify_slot() is None  # global cap 2 reached
    a.release()
    assert r.limiter.verify_slot() is not None


def test_stream_slots_global_and_per_identity(monkeypatch):
    monkeypatch.setattr(settings, "RL_CONCURRENT_STREAMS", 2)
    monkeypatch.setattr(settings, "RL_CONCURRENT_STREAMS_PER_IDENTITY", 1)
    r.limiter.reset_for_tests()
    a = r.limiter.stream_slot("iA")
    with pytest.raises(AbuseDenied):
        r.limiter.stream_slot("iA")  # per-identity cap
    b = r.limiter.stream_slot("iB")
    with pytest.raises(AbuseDenied):
        r.limiter.stream_slot("iC")  # global cap
    a.release()
    r.limiter.stream_slot("iA")


def test_in_flight_slot_per_session():
    a = r.limiter.in_flight_slot("chat", "sid1")
    with pytest.raises(AbuseDenied):
        r.limiter.in_flight_slot("chat", "sid1")
    r.limiter.in_flight_slot("chat", "sid2")  # another session fine


# ---- §7.1.6 evaluation precedence (auth/ownership before limiter) ----
def test_coarse_skips_expensive_and_health_actions():
    # expensive classes are never coarse-limited in the middleware
    assert r.limiter.evaluate_coarse(_scope(method="POST", path="/api/sessions"),
                                     "i") is None
    assert r.limiter.evaluate_coarse(_scope(path="/api/health"), "i") is None
    # but coarse state IS unchanged for them
    assert r.limiter._rate == {}


def test_coarse_consumes_read_and_default_only():
    r.limiter.evaluate_coarse(_scope(path="/api/sessions"), "i")
    r.limiter.evaluate_coarse(_scope(method="POST", path="/api/metrics/client"), "i")
    assert len(r.limiter._rate) == 2  # read + default, never scan/expensive


def test_coarse_skips_non_api_paths():
    r.limiter.evaluate_coarse(_scope(path="/"), "i")
    assert r.limiter._rate == {}


# ---- §7.3 inverse isolation I-01..I-07 ----
def test_i01_identity_rate_isolated():
    r.limiter.check_rate("read", "iA", "s", now=T0)
    r.limiter.check_rate("read", "iA", "s", now=T0)
    r.limiter.check_rate("read", "iB", "s", now=T0)  # B unaffected


def test_i02_source_rate_isolated():
    r.limiter.check_rate("read", "i", "sA", now=T0)
    r.limiter.check_rate("read", "i", "sA", now=T0)
    r.limiter.check_rate("read", "i", "sB", now=T0)  # other source unaffected


def test_i03_session_rate_isolated():
    r.limiter.check_rate("turn", "iA", "s", resource="sidA", now=T0)
    r.limiter.check_rate("turn", "iA", "s", resource="sidA", now=T0)
    r.limiter.check_rate("turn", "iA", "s", resource="sidB", now=T0)


def test_i04_target_rate_isolated():
    r.limiter.check_rate("scan", "iA", "s", resource="http://a.test", now=T0)
    r.limiter.check_rate("scan", "iA", "s", resource="http://a.test", now=T0)
    r.limiter.check_rate("scan", "iA", "s", resource="http://b.test", now=T0)


def test_i05_scan_concurrency_per_identity():
    r.limiter.scan_slot("iA", "s")
    r.limiter.scan_slot("iB", "s")  # B's own scan proceeds


def test_i06_stream_concurrency_per_identity(monkeypatch):
    monkeypatch.setattr(settings, "RL_CONCURRENT_STREAMS_PER_IDENTITY", 1)
    monkeypatch.setattr(settings, "RL_CONCURRENT_STREAMS", 4)
    r.limiter.reset_for_tests()
    r.limiter.stream_slot("iA")
    r.limiter.stream_slot("iB")
    r.limiter.stream_slot("iC")


def test_i07_source_level_authfail_is_shared():
    # authfail is source-only: identity A flooding it affects identity B from the SAME
    # source, but a different source is never affected.
    ret = [r.limiter.check_authfail("srcH") for _ in range(16)]
    assert ret[-1] is not None  # shared source exhausted
    assert r.limiter.check_authfail("srcOther") is None  # other source unaffected


# ---- §7.1.7 display / audit hygiene ----
def test_masked_display_never_raw():
    assert "203.0.113.7" not in r.source_display(_scope())
    assert "203.0.113.x" == r.source_display(_scope())
