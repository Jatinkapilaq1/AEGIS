"""PR-SEC-04 abuse controls / rate limiting.

Contract: docs/specs/abuse_rate_limit_contract_v1.md (PROPOSED, frozen).

Design invariants
-----------------
- Fixed-window counters (not token buckets) for rates; integer-capacity concurrency
  slots for expensive resources. In-memory and single-process, which matches today's
  single-process/single-writer deployment (multi-worker shared state is PR-SEC-08).
- Apple Rule: when limiting is inactive every method is a no-op and the request path is
  byte-identical to pre-PR-SEC-04; the only observable difference anywhere is the
  `rate_limiting` boolean on /api/health.
- Key privacy: identity buckets key on the SEC-02 fingerprint; source buckets key on
  sha256(normalized_source)[:16], held in memory only and never logged. Audit records
  carry masked display prefixes (IPv4 first 3 octets, IPv6 /64), never raw addresses.
- Fail-open on limiter-internal failure: `abuse.limiter_down` once per alert window,
  then the request proceeds. Authentication stays independently fail-closed.
- Rejected 503s never consume rate budget; slots are released in finally; abandoned or
  disconnected work must not permanently consume slots.
- X-Forwarded-For is authoritative only when the immediate peer is configured as a
  trusted proxy (AEGIS_TRUST_PROXY_HEADERS); otherwise the actual peer address is used
  and client-supplied forwarding headers are ignored for enforcement.
"""

import hashlib
import ipaddress
import math
import threading
import time

from config import settings
from aegis.observability import log as log_mod

_LOG = "aegis.security.ratelimit"
_ANONYMOUS = "anonymous"

# Evaluation precedence (spec §4.5.1): auth precedes rate limiting; ownership precedes
# any session-specific limiter. The middleware performs COARSE enforcement only for the
# cheap (read/default) classes; expensive classes are checked in-handler, after the
# ownership/404 gate, so an unowned session stays byte-identical 404 (S-04/S-05).
COARSE_ACTIONS = ("read", "default")


class AbuseDenied(Exception):
    """Raised when a request exceeds a rate or concurrency budget."""

    def __init__(self, status, reason, action, keyed_by, key, retry_after):
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.action = action
        self.keyed_by = keyed_by
        self.key = key
        self.retry_after = int(max(1, retry_after))

    @property
    def payload(self):
        return {
            "detail": "Too Many Requests" if self.status == 429 else "Unavailable",
            "reason": self.reason,
            "action": self.action,
        }

    @property
    def headers(self):
        return {"Retry-After": str(self.retry_after)}


class _Full(Exception):
    pass


def parse_rate(raw):
    """Parse "count/window_s" -> (count:int, window:float). Raises ValueError."""
    try:
        count, _, window = str(raw).strip().partition("/")
        if not count or not window:
            raise ValueError
        count = int(count)
        window = float(window)
        if count < 0 or window <= 0:
            raise ValueError
        return count, window
    except ValueError as exc:
        raise ValueError(f"invalid rate budget {raw!r} (expected 'count/window_s')") from exc


def classify(method, path):
    """Action class for a request (spec §4.2). Unknown /api paths fall to `default`,
    non-/api GETs are `read`; expensive classes are exact-path matches."""
    if path.startswith("/api/health"):
        return "health"
    if method == "POST" and path == "/api/sessions":
        return "scan"
    if path == "/turn":
        return "turn"
    if path == "/api/intent":
        return "intent"
    if path.startswith("/api/participants/") and path.endswith("/delegate"):
        return "intent"
    if path.startswith("/api/plans/"):
        if path.rsplit("/", 1)[-1] in ("decision", "restart", "resume", "advance", "plan"):
            return "intent"
    if method == "GET" and path == "/api/stream":
        return "stream"
    if method == "GET" and path.endswith("/events/stream"):
        return "stream"
    if method == "POST" and path.endswith("/chat"):
        return "chat"
    if method == "POST" and path.endswith("/report"):
        return "report"
    if method == "GET":
        return "read"
    return "default"


def _scope_of(obj):
    return obj.scope if hasattr(obj, "scope") else obj


def _peer_from_scope(scope):
    client = scope.get("client")
    if isinstance(client, tuple) and client:
        return str(client[0])
    return "unknown"


def _xff_from_scope(scope):
    """PR-SEC-08 D-07: extract the original client IP from X-Forwarded-For using the
    configured hop count (AEGIS_TRUST_PROXY_COUNT). The rightmost N values in the
    XFF chain are stripped (added by N trusted proxies); the remaining leftmost value
    is the original client. Falls back to rightmost (single-proxy legacy behavior)
    when TRUST_PROXY_COUNT is 1."""
    for name, value in scope.get("headers", []):
        if name.lower() == b"x-forwarded-for":
            parts = [p.strip() for p in value.decode("latin-1").split(",") if p.strip()]
            if not parts:
                break
            # D-07: strip rightmost TRUST_PROXY_COUNT entries (trusted proxy hops)
            hop_count = getattr(settings, "TRUST_PROXY_COUNT", 1)
            hop_count = max(1, hop_count)
            if len(parts) > hop_count:
                # Return the leftmost untrusted value (original client)
                return parts[0]
            # Fewer entries than hops: return rightmost (all are proxy hops,
            # but we must return something — rightmost preserves legacy behavior)
            return parts[-1]
    return None


def _normalized_source(scope):
    """Enforcement source: trusted-XFF rightmost value when configured, else the actual
    peer. IPv4 kept verbatim (single address); IPv6 collapsed to the /64 network."""
    raw = _peer_from_scope(scope)
    if settings.TRUST_PROXY_HEADERS:
        xff = _xff_from_scope(scope)
        if xff:
            raw = xff
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if addr.version == 4:
        return raw
    groups = addr.exploded.split(":")
    return ":".join(groups[:4]) + "::"


def source_key(request):
    """Memory-only key: sha256(normalized_source)[:16]. Never logged."""
    return hashlib.sha256(_normalized_source(_scope_of(request)).encode("utf-8")).hexdigest()[:16]


def source_display(request):
    """Masked display prefix for audit records (IPv4 first 3 octets, IPv6 /64)."""
    scope = _scope_of(request)
    raw = _peer_from_scope(scope)
    if settings.TRUST_PROXY_HEADERS:
        xff = _xff_from_scope(scope)
        if xff:
            raw = xff
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if addr.version == 4:
        return ".".join(raw.split(".")[:3]) + ".x"
    groups = addr.exploded.split(":")
    return ":".join(groups[:4]) + "::"


class Slot:
    """Idempotent concurrency slot; releasing twice is safe and always frees the budget."""

    __slots__ = ("_release", "_released")

    def __init__(self, release):
        self._release = release
        self._released = False

    def release(self):
        if not self._released:
            self._released = True
            self._release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


class Limiter:
    """Rate + concurrency state. One instance per process (module singleton).

    Thread-safety: a single threading.Lock guards every mutation. Reads of settings are
    dynamic, so tests may monkeypatch budgets and call reset_for_tests() to re-read them.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._rate = {}
        self._order = []
        self._concurrent = {}
        self._down_at = 0.0
        self._budgets = {}
        self._caps = {}
        self._bucket_cap = 4096
        self.configure()

    # -- lifecycle --------------------------------------------------------
    def configure(self):
        with self._lock:
            self._budgets = {
                "authfail": parse_rate(settings.RL_AUTHFAIL_RATE),
                "scan": parse_rate(settings.RL_SCAN_RATE),
                "turn": parse_rate(settings.RL_TURN_RATE),
                "chat": parse_rate(settings.RL_CHAT_RATE),
                "report": parse_rate(settings.RL_REPORT_RATE),
                "intent": parse_rate(settings.RL_INTENT_RATE),
                "read": parse_rate(settings.RL_READ_RATE),
                "default": parse_rate(settings.RL_DEFAULT_RATE),
            }
            self._caps = {
                "scan_global": max(0, settings.RL_CONCURRENT_SCANS),
                "scan_identity": 1,
                "stream_global": max(0, settings.RL_CONCURRENT_STREAMS),
                "stream_identity": max(0, settings.RL_CONCURRENT_STREAMS_PER_IDENTITY),
                "inflight": 1,
            }
            self._bucket_cap = max(1, settings.RL_BUCKET_CAP)

    def reset_for_tests(self):
        with self._lock:
            self._rate.clear()
            self._order.clear()
            self._concurrent.clear()
            self._down_at = 0.0
        self.configure()

    @property
    def active(self):
        return bool(settings.RATE_LIMIT_ENFORCEMENT)

    # -- internal ---------------------------------------------------------
    def _limiter_down(self):
        now = time.time()
        with self._lock:
            if now - self._down_at < settings.ALERT_WINDOW_S:
                return
            self._down_at = now
        log_mod.emit(_LOG, "abuse.limiter_down", "limiter state unavailable; failing open",
                     fields={"window_s": settings.ALERT_WINDOW_S})

    def _consume(self, key, budget, now):
        """Returns None when allowed, else the integer Retry-After in seconds."""
        count, window = budget
        with self._lock:
            entry = self._rate.get(key)
            if entry is None:
                if len(self._rate) >= self._bucket_cap:
                    oldest = self._order.pop(0)
                    self._rate.pop(oldest, None)
                    log_mod.emit(_LOG, "abuse.eviction", "limiter bucket table evicted",
                                 fields={"evicted_bucket": oldest, "cap": self._bucket_cap})
                self._rate[key] = {"count": 1, "start": now, "window": window}
                self._order.append(key)
                return None
            self._order.remove(key)
            self._order.append(key)
            if now - entry["start"] >= entry["window"]:
                entry["count"] = 1
                entry["start"] = now
                entry["window"] = window
                return None
            if entry["count"] < count:
                entry["count"] += 1
                return None
            return int(max(1, min(entry["window"],
                                  math.ceil(entry["start"] + entry["window"] - now))))

    # -- rate enforcement -------------------------------------------------
    def check_rate(self, action, identity, source, resource=None,
                   keyed_by="identity+source", now=None):
        if not self.active:
            return
        budget = self._budgets.get(action)
        if budget is None:
            return
        key = f"{action}|{identity or _ANONYMOUS}|{source}|{resource or '-'}"
        ts = time.time() if now is None else now
        try:
            retry = self._consume(key, budget, ts)
        except Exception:
            self._limiter_down()
            return
        if retry is not None:
            log_mod.emit(_LOG, "abuse.throttled", "request throttled",
                         fields={"reason": "rate", "action": action, "keyed_by": keyed_by,
                                 "key": key, "retry_after": retry})
            raise AbuseDenied(429, "rate", action, keyed_by, key, retry)

    def check_authfail(self, source, now=None):
        """Returns None (allow a 401) or integer Retry-After (send a 429)."""
        if not self.active:
            return None
        key = f"authfail|{source}"
        ts = time.time() if now is None else now
        try:
            return self._consume(key, self._budgets["authfail"], ts)
        except Exception:
            self._limiter_down()
            return None

    def evaluate_coarse(self, scope, identity):
        """Middleware coarse enforcement for cheap classes only (spec §4.5.1)."""
        if not self.active:
            return
        path = scope.get("path", "")
        if not path.startswith("/api/"):
            return
        action = classify(scope.get("method", "GET"), path)
        if action not in COARSE_ACTIONS:
            return
        self.check_rate(action, identity or _ANONYMOUS, source_key(scope),
                        keyed_by="identity+source")

    # -- concurrency ------------------------------------------------------
    def acquire(self, kind, keys):
        """All-or-nothing concurrency acquisition; AbuseDenied(503) when any key is full.
        No-op when limiting is inactive (Apple Rule: slots exist but never gate)."""
        if not self.active:
            return Slot(lambda: None)
        acquired = []
        try:
            with self._lock:
                for key, limit in keys:
                    if limit <= 0:
                        continue
                    if self._concurrent.get(key, 0) >= limit:
                        raise _Full(key)
                    self._concurrent[key] = self._concurrent.get(key, 0) + 1
                    acquired.append(key)
        except _Full as exc:
            with self._lock:
                for key in acquired:
                    self._concurrent[key] = self._concurrent.get(key, 0) - 1
            composite = "|".join(k for k, _ in keys)
            log_mod.emit(_LOG, "abuse.throttled", "request throttled",
                         fields={"reason": "concurrency", "action": kind,
                                 "keyed_by": "resource", "key": composite,
                                 "retry_after": settings.RL_CONCURRENCY_RETRY_AFTER})
            raise AbuseDenied(503, "concurrency", kind, "resource", composite,
                              settings.RL_CONCURRENCY_RETRY_AFTER) from exc
        except Exception:
            with self._lock:
                for key in acquired:
                    self._concurrent[key] = self._concurrent.get(key, 0) - 1
            self._limiter_down()
            return Slot(lambda: None)

        def release():
            with self._lock:
                for key in acquired:
                    self._concurrent[key] = self._concurrent.get(key, 0) - 1

        return Slot(release)

    def try_acquire(self, kind, keys):
        """Like acquire but returns None (never raises) when the budget is full. Still
        fails open on internal error (a no-op Slot is returned)."""
        try:
            return self.acquire(kind, keys)
        except AbuseDenied:
            return None

    # -- typed slots ------------------------------------------------------
    def scan_slot(self, identity, source):
        return self.acquire("scan", [
            ("scan|global", self._caps["scan_global"]),
            (f"scan|identity|{identity or _ANONYMOUS}", self._caps["scan_identity"]),
        ])

    def verify_slot(self):
        """Verification re-scan shares the scan|global counter (never the per-identity
        dimension, per spec §4.6.1). Non-raising: callers degrade to engine='busy'."""
        return self.try_acquire("verify", [("scan|global", self._caps["scan_global"])])

    def stream_slot(self, identity):
        return self.acquire("stream", [
            ("stream|global", self._caps["stream_global"]),
            (f"stream|identity|{identity or _ANONYMOUS}", self._caps["stream_identity"]),
        ])

    def in_flight_slot(self, kind, sid):
        return self.acquire(f"inflight:{kind}", [(f"inflight|{kind}|{sid}", self._caps["inflight"])])


limiter = Limiter()
