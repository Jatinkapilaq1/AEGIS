"""PR-SEC-02 authentication + session ownership (docs/specs/auth_session_ownership_contract_v1.md).

Identity is derived exclusively from the presented credential (constant-time verified
API key); never from client-supplied identity/owner fields or the session id. Access to
a session is granted by `authenticated identity` AND `ownership match` — session-id
entropy is defense-in-depth only, never an authorization mechanism.

The AuthMiddleware (pure-ASGI, like RequestContextMiddleware) gates every protected
route with 401 when enforcement is on and records the resolved identity into
`scope["state"]["identity"]`; handlers read it via `current_identity(request)`. When
enforcement is off (the development default), every request is identity "anonymous"
and behavior is byte-identical to pre-PR-SEC-02.
"""
import hashlib
import json
import secrets

from config import settings
from aegis import secrets as secrets_store
from aegis.observability import log as log_mod
from aegis.security import ratelimit as rate_mod

ANONYMOUS = "anonymous"

EXEMPT_PREFIXES = ("/api/health", "/api/health/dependencies", "/api/metrics")
_PROTECTED_EXACT = ("/turn", "/stop")


def fingerprint(key):
    """Deterministic identity id for a key: first 16 hex chars of sha256(key).

    Used in records/audits/ownership; the raw key is never stored or logged."""
    return hashlib.sha256((key or "").encode("utf-8")).hexdigest()[:16]


def effective_owner(session):
    """The session's effective owner; ownerless (legacy) sessions resolve to
    "anonymous". In anonymous mode every identity is "anonymous" so all sessions match;
    under enforcement no keyed identity equals "anonymous", so unowned sessions are
    unreachable (fail-closed)."""
    return getattr(session, "owner", None) or ANONYMOUS


def is_protected(path):
    """Protected surface (§4.4): every /api/* route except the liveness/metrics
    exemptions, plus /turn and /stop. Everything else is static frontend."""
    path = (path or "").split("?", 1)[0]
    if path in _PROTECTED_EXACT:
        return True
    if not path.startswith("/api/"):
        return False
    return not path.startswith(EXEMPT_PREFIXES)


def presented_key_from_scope(scope):
    """Read the presented credential from the ASGI headers: `Authorization: Bearer <key>`
    or `X-AEGIS-Key: <key>`. Returns "" when absent or malformed."""
    for name, value in scope.get("headers", []):
        name = name.lower()
        if name == b"authorization":
            raw = value.decode("latin-1").strip()
            if raw.lower().startswith("bearer "):
                return raw[7:].strip()
        elif name == b"x-aegis-key":
            return value.decode("latin-1").strip()
    return ""


def identity_from_scope(scope):
    """Server-side identity resolution from the credential. Returns the verified key's
    fingerprint, or None when enforcement is on and no valid key was presented. When
    enforcement is off, always returns "anonymous"."""
    if not settings.AUTH_ENFORCEMENT:
        return ANONYMOUS
    presented = presented_key_from_scope(scope)
    if not presented:
        return None
    for key in secrets_store.api_keys():
        if secrets.compare_digest(presented.encode("utf-8"), key.encode("utf-8")):
            return fingerprint(key)
    return None


def current_identity(request):
    """Identity recorded for the current request by AuthMiddleware. Defaults to
    "anonymous" (also the value in anonymous mode)."""
    try:
        return getattr(request.state, "identity", None) or ANONYMOUS
    except Exception:
        return ANONYMOUS


class AuthMiddleware:
    """Pure-ASGI authn gate (§4.4) + identity recording (§5).

    Runs inside RequestContextMiddleware (registered first, so it is inner): request_id
    is already set when a denial is audited, and request.completed observes the 401.

    Deliberately NOT BaseHTTPMiddleware — never buffers or consumes the SSE
    StreamingResponse body. Only inspects scope headers and writes the identity into
    scope state; ownership decisions stay in the route handlers (§5.3).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        secrets_store.maybe_reload()
        identity = ANONYMOUS
        if settings.AUTH_ENFORCEMENT and is_protected(scope.get("path", "")):
            identity = identity_from_scope(scope)
            if identity is None:
                await self._deny(scope, send)
                return
        scope.setdefault("state", {})["identity"] = identity
        # PR-SEC-04 coarse limiting (§4.5.1): auth precedes rate limiting, so this runs
        # only after a successful authn gate; identity is resolved before any budget
        # consumption. Expensive classes are checked in-handler after ownership.
        if rate_mod.limiter.active:
            try:
                rate_mod.limiter.evaluate_coarse(scope, identity)
            except rate_mod.AbuseDenied as exc:
                await AuthMiddleware._send_json(send, exc.status, exc.payload, exc.headers)
                return
        await self.app(scope, receive, send)

    @staticmethod
    async def _deny(scope, send):
        log_mod.emit("aegis.web.auth", "auth.denied", "authentication denied",
                     fields={"identity": None, "path": scope.get("path", ""),
                             "reason": "missing or invalid credential"})
        # PR-SEC-04 authfail bucket: an ordinary miss stays 401; a source flooding
        # authn failures is throttled to 429 once its authfail budget is exhausted.
        if rate_mod.limiter.active:
            retry = rate_mod.limiter.check_authfail(rate_mod.source_key(scope))
            if retry is not None:
                log_mod.emit("aegis.security.ratelimit", "abuse.authfail",
                             "authentication failure flood throttled",
                             fields={"source": rate_mod.source_display(scope),
                                     "retry_after": retry})
                await AuthMiddleware._send_json(
                    send, 429,
                    {"detail": "Too Many Requests", "reason": "authfail", "action": "authfail"},
                    {"Retry-After": str(retry)})
                return
        body = b'{"detail": "Unauthorized"}'
        await AuthMiddleware._send_json(send, 401, body)

    @staticmethod
    async def _send_json(send, status, payload, headers=None):
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode("utf-8")
        response_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode("ascii")),
        ]
        for name, value in (headers or {}).items():
            response_headers.append((name.lower().encode("ascii"), value.encode("ascii")))
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": response_headers,
        })
        await send({"type": "http.response.body", "body": payload})
