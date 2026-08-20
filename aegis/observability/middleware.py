"""PR-6 observability contract v1 (OBS-2): pure-ASGI request correlation.

A custom ASGI middleware — deliberately NOT `BaseHTTPMiddleware` — so the SSE
`/api/sessions/{sid}/events/stream` `StreamingResponse` is never buffered or consumed.
It only observes scope/receive/send: assigns `request_id`, sets `session_id` from a
`{sid}` path parameter into the context, emits `request.started` / `request.completed`
and resets the context in `finally`. Starlette propagates the context into the sync
handler threadpool (`anyio.to_thread` copies the current context).
"""
import time
import uuid

from aegis.observability import log as log_mod
from aegis.observability.trace import (
    request_id_var, session_id_var, reset_request_id, reset_session_id,
)


def _session_id_from_path(path):
    parts = [p for p in (path or "").split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "sessions":
        return parts[2]
    return ""


def _route_path(scope):
    route = scope.get("route")
    return route.path if route is not None else scope.get("path", "")


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = "req-" + uuid.uuid4().hex[:12]
        rid_token = request_id_var.set(request_id)
        session_id = _session_id_from_path(scope.get("path") or "")
        sid_token = session_id_var.set(session_id) if session_id else None
        start = time.time()
        status = 500

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        method = scope.get("method", "")
        log_mod.emit("aegis.web.server", "request.started", "request started",
                     fields={"method": method, "path": scope.get("path", "")})
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            log_mod.emit("aegis.web.server", "request.completed", "request completed",
                         fields={"method": method, "path": _route_path(scope),
                                 "status": status,
                                 "duration_ms": round((time.time() - start) * 1000.0, 1)})
            if sid_token is not None:
                reset_session_id(sid_token)
            reset_request_id(rid_token)
