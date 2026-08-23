import asyncio
import json
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import settings
from aegis import ui
from aegis import storage
from aegis.reasoning.llm import LLM, _server_reachable as _llm_probe
from aegis.web.driver import REGISTRY, _evidence_projection, _graph_projection
from aegis.web import bus
from aegis.compliance import map_findings, classify
from aegis.fixes import FIX_KB
from aegis.reporting import report as report_mod
from aegis.artifacts import REGISTRY as artifact_registry
from aegis.commands import IntentRouter, classify as _classify
from aegis.commands.registry import intent_names as _intent_names
from aegis import capabilities as capabilities_mod
from aegis import participants as participants_mod
from aegis.context import ContextResolver
from aegis.conversation import TurnWorker
from aegis.conversation import plan as plan_mod
from aegis.conversation.interrupt import derive_thread_state
from aegis.reasoning import freshness
from aegis.observability import get_logger, setup as obs_setup, shutdown as obs_shutdown
from aegis.observability import alert as obs_alert
from aegis.observability.middleware import RequestContextMiddleware
from aegis.observability.trace import get_request_id
from aegis.security import targets as target_auth
from aegis.security import ratelimit as rate_mod
from aegis.security import rbac as rbac_mod
from aegis.security import deployment as deploy_mod
from aegis.web import auth as auth_mod
from aegis import secrets as secrets_store
from aegis.execution import EXECUTIONS
from aegis import __version__ as _VERSION
from aegis import APP_NAME, APP_TAGLINE

_log = get_logger(__name__)

# PR-6 OBS-3: process uptime for the separate dependency/storage surface.
_PROCESS_STARTED = time.time()
# Consecutive-down probe counters for the `health.dependency_down` alert condition.
_DEP_DOWN = {}


def _print_startup_banner():
    """Print a human-readable startup banner to stdout after all validation succeeds."""
    production = getattr(settings, "AEGIS_ENV", "development") == "production"
    mode = "production" if production else "development"
    host = settings.BIND_HOST
    port = settings.BIND_PORT

    if host in ("0.0.0.0", ""):
        browser_host = "127.0.0.1"
    else:
        browser_host = host

    llm_label = settings.LLM_PROVIDER.title()
    if settings.LLM_PROVIDER == "ollama":
        llm_label += f" ({settings.LLM_MODEL})"
    llm_status = "reachable" if _llm.enabled else "unreachable (offline mock mode)"
    llm_hint = "" if _llm.enabled else "  Run 'python web.py --check' for diagnostics"

    if production:
        security = "enforced"
    else:
        security = "development safeguards"

    lines = [
        "",
        "  +=====================================================+",
        "  |                      AEGIS                          |",
        "  |          AI-Native Security Assessment              |",
        "  +=====================================================+",
        "",
        f"  Version     : {_VERSION}",
        f"  Mode        : {mode}",
        f"  Workspace   : http://{browser_host}:{port}",
        f"  API         : http://{browser_host}:{port}/api",
        f"  Data        : {settings.DATA_DIR}",
        f"  LLM         : {llm_label} ({llm_status})",
        f"  Security    : {security}",
        f"  Status      : Ready",
    ]
    if llm_hint:
        lines.append(f"  Hint        : {llm_hint}")
    lines += [
        "",
        f"  Open the workspace in your browser:",
        f"  http://{browser_host}:{port}",
        "",
    ]
    print("\n".join(lines), flush=True)


def _iso_now():
    return datetime.now(tz=timezone.utc) \
        .isoformat(timespec="milliseconds").replace("+00:00", "Z")


@asynccontextmanager
async def _lifespan(app):
    """PR-4 storage contract v1 (SR-1): single-writer ownership of the data dir for the
    lifetime of the server; released on clean shutdown. Per-process reentrant, so the
    TestClient lifespan cycles used by the regression floor are no-ops in one process.

    PR-6 (OBS-2/OBS-8): logging is configured here (env-driven), startup/shutdown and
    the storage-lock lifecycle emit structured records. PR-SEC-03 §5.4: the secrets
    startup guard runs after logging is wired so a production refusal is audited; it
    raises (process refuses to bind) when the configuration is unsafe.

    PR-SEC-08: production deployment validation (D-03) runs after secrets, refuses
    to boot when mandatory security controls are disabled. Startup banner (D-11)
    logs deployment mode. Graceful shutdown (D-09) cancels active scans and signals
    SSE clients."""
    obs_setup()

    # D-11: startup banner — always logged for operator visibility
    deploy_mod.log_startup_banner()

    _log.info("server.started", "server started", {})
    try:
        secrets_store.startup_validate()
    except Exception as exc:
        _log.error("secrets.startup.refused", "secrets startup guard refused",
                   {"error": str(exc)})
        raise

    # D-03: production deployment validation (fail-closed)
    try:
        deploy_mod.validate_and_enforce()
    except deploy_mod.DeploymentStartupError as exc:
        _log.error("deployment.startup.refused", "deployment startup refused",
                   {"error": str(exc)})
        raise

    try:
        storage.acquire(settings.DATA_DIR)
        _log.info("storage.lock.acquired", "storage lock acquired",
                  {"data_dir": str(settings.DATA_DIR)})
    except storage.WriterLockError as exc:
        _log.error("storage.lock.refused", "storage lock refused",
                   {"data_dir": str(settings.DATA_DIR), "error": str(exc)})
        raise

    # Startup banner — printed after all validation succeeds
    _print_startup_banner()

    try:
        yield
    finally:
        # D-09: graceful shutdown — cancel active scans and signal SSE clients
        _graceful_shutdown()
        _log.info("storage.lock.released", "storage lock released",
                  {"data_dir": str(settings.DATA_DIR)})
        storage.release(settings.DATA_DIR)
        _log.info("server.stopped", "server stopped", {})
        obs_shutdown()


def _graceful_shutdown():
    """D-09: graceful shutdown — cancel all active scans and signal SSE clients."""
    # Cancel all active scan sessions that have a live thread
    for session in list(REGISTRY.sessions.values()):
        if session.state not in ("pending", "running"):
            continue
        thread = getattr(session, "thread", None)
        if thread is None or not thread.is_alive():
            continue
        try:
            execution = getattr(session, "execution", None)
            if execution is not None:
                execution.cancel(reason="server shutting down")
            sid = getattr(session, "sid", "?")
            target = getattr(session, "target", "?")
            _log.info("shutdown.scan.cancelled", "cancelled scan on shutdown",
                      {"sid": sid, "target": target})
        except Exception as exc:
            _log.warning("shutdown.scan.cancel_failed",
                         "failed to cancel scan on shutdown",
                         {"error": str(exc)})

    # Signal SSE clients via the event bus
    try:
        bus.shutdown_signal()
    except Exception as exc:
        _log.warning("shutdown.sse_signal_failed",
                     "failed to signal SSE clients", {"error": str(exc)})


app = FastAPI(title="AEGIS - AI Security Agent", lifespan=_lifespan)
# PR-SEC-02 (auth contract v1): AuthMiddleware is registered FIRST so it is INNER —
# RequestContextMiddleware (registered last = outermost) sets request_id and observes
# the 401. Pure-ASGI; never buffers SSE. Gate + identity recording only; ownership
# decisions live in the route handlers.
app.add_middleware(auth_mod.AuthMiddleware)
app.add_middleware(RequestContextMiddleware)

# D-06: CORS policy — configurable via AEGIS_CORS_ORIGINS. When unset, no CORS
# headers are sent (safe behind a reverse proxy). Production refuses wildcard.
_cors_origins = getattr(settings, "CORS_ORIGINS", "")
if _cors_origins:
    origins = [o.strip() for o in _cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )


# --- Cache policy (dev vs prod) ------------------------------------------
# Development: no-cache → browser revalidates every request (no stale assets).
# Production:  sensible max-age for static assets; HTML always revalidates.
class _CacheMiddleware:
    """Starlette middleware that sets Cache-Control on static asset responses."""

    _DEV = "no-store, no-cache, must-revalidate"
    _PROD_HTML = "no-cache"
    _PROD_STATIC = "public, max-age=3600"

    def __init__(self, app):
        self.app = app
        self._dev = settings.AEGIS_ENV == "development"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                path = scope.get("path", "")
                is_static = (path.startswith("/css/") or path.startswith("/js/")
                             or path.endswith(".js") or path.endswith(".css")
                             or path.startswith("/static/"))
                is_html = path == "/" or path.endswith(".html")
                is_asset = is_static or is_html

                if is_asset:
                    if self._dev:
                        cache = self._DEV
                    elif is_static:
                        cache = self._PROD_STATIC
                    else:
                        cache = self._PROD_HTML
                    hdrs = list(message.get("headers", []))
                    hdrs = [h for h in hdrs if h[0] != b"cache-control"]
                    hdrs.append((b"cache-control", cache.encode()))
                    message["headers"] = hdrs
            await send(message)

        await self.app(scope, receive, send_wrapper)

app.add_middleware(_CacheMiddleware)


@app.exception_handler(rate_mod.AbuseDenied)
async def _abuse_denied_handler(request, exc: rate_mod.AbuseDenied):
    """PR-SEC-04: uniform flat denial body for handler-raised denials. Middleware denials
    (coarse/authfail) are sent directly by AuthMiddleware; both paths carry Retry-After."""
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status, content=exc.payload, headers=exc.headers)

VALID_URL = re.compile(r"^https?://[^\s]+$")
STATIC = Path(__file__).parent / "static"


def _owns(request, session):
    """Ownership check (PR-SEC-02 §5). Enforcement-only: anonymous mode never checks,
    so the pre-PR-SEC-02 surface is byte-identical (Apple Rule)."""
    return auth_mod.effective_owner(session) == auth_mod.current_identity(request)


def _session_or_404(request, sid):
    """Resolve a session the caller may access. Unknown sid → 404. Under enforcement,
    a non-owner gets the SAME 404 (no sid-existence oracle) + an auth.forbidden audit."""
    session = REGISTRY.get(sid)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if settings.AUTH_ENFORCEMENT and not _owns(request, session):
        _log.info("auth.forbidden", "session ownership denied",
                  {"identity": auth_mod.current_identity(request),
                   "target_owner": auth_mod.effective_owner(session)})
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _session_for_report(name):
    """Owning session of a report file (by file name), or None. Report generation stores
    the path on the session (`report` or `data.report.path`)."""
    for s in list(REGISTRY.sessions.values()):
        ref = s.report or (s.data.get("report") or {}).get("path")
        if ref and Path(ref).name == name:
            return s
    return None


def _owned_sids(request):
    return [s.sid for s in REGISTRY.sessions.values()
            if auth_mod.effective_owner(s) == auth_mod.current_identity(request)]

_llm = LLM()
_resolver = ContextResolver(REGISTRY)
_worker = TurnWorker(resolver=_resolver, registry=REGISTRY)
_router = IntentRouter(resolver=_resolver, registry_=REGISTRY, artifacts=artifact_registry,
                       worker=_worker)


class ScanRequest(BaseModel):
    target: str


class AnswerRequest(BaseModel):
    answer: str


class ChatRequest(BaseModel):
    message: str


class ClientBeacon(BaseModel):
    session_id: str = ""
    fallback: int = 0


class IntentRequest(BaseModel):
    message: str
    session_id: str = ""


class TurnRequest(BaseModel):
    session_id: str
    message: str
    intent: str = ""
    slots: dict = {}
    finding_index: int | None = None


class DelegateRequest(BaseModel):
    """D3 user-direct delegation body (participant contract §5): a session-scoped goal
    to dispatch with author=<participant>. `capability`, when given, must match the
    capability the goal resolves to (defense in depth; enforcement still resolves from
    the goal by default)."""
    session_id: str
    message: str = ""
    capability: str = ""


class StopRequest(BaseModel):
    session_id: str = ""


class PrefsRequest(BaseModel):
    format: str = ""
    depth: str = ""
    autopilot: bool | None = None


class DebugEmitRequest(BaseModel):
    kind: str
    payload: object = None


class PlanDecisionRequest(BaseModel):
    decision: str
    autopilot: bool | None = None


class StepDecisionRequest(BaseModel):
    decision: str


@app.get("/")
def index():
    # Feature-flagged frontend split: the workspace shell (module-based) replaces the
    # classic single-file UI when FEATURE_WORKSPACE is on; flag off serves the legacy
    # index.html byte-for-byte.
    if settings.FEATURE_WORKSPACE:
        html = (STATIC / "workspace.html").read_text(encoding="utf-8")
        html = html.replace("{{VERSION}}", _VERSION)
        return Response(content=html, media_type="text/html")
    return FileResponse(STATIC / "index.html")


@app.get("/favicon.ico")
def favicon():
    # Match the inline AEGIS logo so browsers never 404 the icon.
    return Response(
        content=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                 '<path fill="#2dd4bf" d="M16 2l12 5v8c0 7.6-5 13.6-12 15C9 28.6 4 22.6 4 15V7z" '
                 'transform="scale(0.667)"/>'
                 '<path fill="#0b0d10" d="M16 6.5l7 3v5.6c0 5-3.3 9-7 10-3.7-1-7-5-7-10v-5.6z" '
                 'transform="scale(0.667)"/>'
                 '<path fill="#2dd4bf" d="M12 16.5l2.5 2.5 5.5-5.5" stroke="#2dd4bf" stroke-width="2" '
                 'fill="none" transform="scale(0.667)"/></svg>'),
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.post("/api/sessions")
def create_session(req: ScanRequest, request: Request):
    identity = auth_mod.current_identity(request)
    target = req.target.strip()
    if not target.startswith(("http://", "https://")):
        target = "http://" + target
    if not VALID_URL.match(target):
        raise HTTPException(status_code=400, detail="Not a valid link. Use a full URL like http://127.0.0.1:8080")
    # PR-SEC-06: scan permission required to create sessions
    rbac_mod.require_permission(request, "scan")
    # PR-SEC-01 (target authorization contract v1): single choke-point validation. A
    # denied target (enforcement on) produces no session and only an audit record.
    decision = target_auth.validate_target(target)
    if decision["enforced"] and not decision["allowed"]:
        _log.info("target.authorization", "target refused",
                  {"host": decision["host_normalized"], "port": decision["port"],
                   "verdict": decision["verdict"], "enforced": decision["enforced"],
                   "reason": decision["reason"]})
        raise HTTPException(status_code=403,
                            detail=f"Target refused: {decision['reason']}")
    # PR-SEC-02 (§5.1/§5.5): the session is owned by the authenticated identity;
    # cross-owner reuse of an active session is never allowed.
    # PR-SEC-04 (§4.5.1/§4.6.1): scan slot first, then rate. A rejected 503 never
    # consumes rate budget; a 429 releases the slot. The slot spans the scan's execution
    # lifetime and is acquired BEFORE create so a denial never leaves an orphan pending
    # session; a reused (already-running) scan releases it immediately.
    source = rate_mod.source_key(request)
    slot = rate_mod.limiter.scan_slot(identity, source)
    try:
        rate_mod.limiter.check_rate("scan", identity, source, resource=target,
                                    keyed_by="identity+target")
    except Exception:
        slot.release()
        raise
    sid, reused = REGISTRY.create(target, owner=identity)
    if reused:
        slot.release()
    session = REGISTRY.get(sid)
    if session is not None:
        session.data["target_decision"] = decision
    _log.info("target.authorization", "target accepted",
              {"sid": sid, "host": decision["host_normalized"],
               "port": decision["port"], "verdict": decision["verdict"],
               "enforced": decision["enforced"]})
    _log.info("auth.identity", "session owner bound",
              {"sid": sid, "identity": identity,
               "owner": auth_mod.effective_owner(session) if session else None})
    if not reused:
        try:
            session.start(on_finish=slot.release)
        except TypeError:
            session.start()
            slot.release()
    return {"sid": sid, "target": target, "reused": reused}


@app.get("/api/health")
def health():
    return {"ok": True, "llm": settings.LLM_PROVIDER, "model": settings.LLM_MODEL,
            "secrets_configured": secrets_store.secrets_configured(),
            "rate_limiting": bool(settings.RATE_LIMIT_ENFORCEMENT),
            "features": {"sse": settings.FEATURE_SSE,
                         "workspace": settings.FEATURE_WORKSPACE,
                         "investigate": settings.FEATURE_INVESTIGATE,
                         "plan": settings.FEATURE_PLAN,
                         "agents": settings.FEATURE_AGENTS,
                         "remediate": settings.FEATURE_REMEDIATE}}


def _dependency_state():
    """Read-only probe of storage/LLM/engine dependencies (OBS-3). Never writes to the
    product store (OBS-7); no secret material, no bodies (R-1/R-2)."""
    storage_state = {
        "writable": os.access(str(settings.DATA_DIR), os.W_OK),
        "lock_owner": storage.live_owner(settings.DATA_DIR),
        "sessions_ok": settings.PATHS["sessions"].is_dir(),
        "artifacts_ok": settings.PATHS["artifacts"].is_dir(),
    }
    if settings.LLM_PROVIDER == "ollama":
        reachable = _llm_probe(settings.LLM_BASE_URL, settings.LLM_MODEL)
    else:
        reachable = bool(secrets_store.llm_key())
    llm_state = {"provider": settings.LLM_PROVIDER, "reachable": reachable,
                 "model_ok": reachable}
    engines_state = {name: bool(settings.PATHS.get(key) and Path(settings.PATHS[key]).exists())
                      for name, key in (("httpx", "httpx"), ("ffuf", "ffuf"),
                                        ("sqlmap", "sqlmap"), ("nuclei", "nuclei"))}
    return {"storage": storage_state, "llm": llm_state, "engines": engines_state}


def _track_dependency_down(name, ok, fields):
    """OBS-5 `health.dependency_down`: fire when a dependency is down on two consecutive
    probes. Alerts are disabled by default (`AEGIS_ALERT_ROUTES` unset)."""
    count = _DEP_DOWN.get(name, 0)
    _DEP_DOWN[name] = count + 1 if not ok else 0
    if not ok and _DEP_DOWN[name] >= 2:
        obs_alert.notify("health.dependency_down", fields,
                         session_id="", request_id=get_request_id())


def _feed_dependency_alerts(deps):
    for name, ok in deps["engines"].items():
        _track_dependency_down(f"engine.{name}", ok, {"dependency": f"engine.{name}",
                                                       "ok": False})
    _track_dependency_down("llm", deps["llm"]["reachable"],
                           {"dependency": "llm", "ok": False})
    _track_dependency_down("storage.writable", deps["storage"]["writable"],
                           {"dependency": "storage.writable", "ok": False})


@app.get("/api/health/dependencies")
def health_dependencies():
    """PR-6 OBS-3: dependency/storage surface, separate from process liveness.

    Read-only; never gates `/api/health` `ok`; passive by default (reported, not
    failing). A deliberately missing engine binary is reported `false` while
    `/api/health` still returns `ok: True` (OBS-D3).

    PR-SEC-08 D-08: returns HTTP 503 when critical dependencies (storage
    writability, LLM reachability) are unavailable."""
    deps = _dependency_state()
    _feed_dependency_alerts(deps)

    # D-08: determine critical dependency health
    # Storage writability is critical — without it, sessions cannot persist.
    # LLM reachability is NOT critical — the app has a mock fallback.
    storage_ok = deps["storage"]["writable"]
    critical_ok = storage_ok

    status_code = 200 if critical_ok else 503
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=status_code,
        content={
            "process": {"ok": True, "uptime_s": round(time.time() - _PROCESS_STARTED, 1),
                        "pid": os.getpid()},
            "storage": deps["storage"],
            "llm": deps["llm"],
            "engines": deps["engines"],
            "reported_at": _iso_now(),
        },
    )


@app.get("/api/metrics")
def metrics():
    return bus.metrics.snapshot()


@app.post("/api/metrics/client")
def client_metrics(req: ClientBeacon):
    if req.fallback and req.session_id:
        bus.metrics.record_fallback(req.session_id)
    return {"ok": True}


@app.get("/api/sessions")
def list_sessions(request: Request):
    # PR-SEC-02 (§5.6): identity-scoped list under enforcement; anonymous mode lists all
    # (byte-identical).
    entries = REGISTRY.list()
    if not settings.AUTH_ENFORCEMENT:
        return entries
    identity = auth_mod.current_identity(request)
    return [e for e in entries
            if auth_mod.effective_owner(REGISTRY.get(e["sid"])) == identity]


def _host_of(url):
    try:
        parsed = urlparse(url if "://" in url else "http://" + url)
        return parsed.hostname or ""
    except Exception:
        return ""


@app.get("/api/lookup")
def lookup(url: str = "", request: Request = None):
    """Domain status for the browser extension / welcome hint. PR-SEC-02 (§5.6): under
    enforcement only the caller's own sessions match; anonymous mode matches all."""
    host = _host_of(url).lower()
    session = REGISTRY.lookup(host)
    if not session:
        return {"matched": False, "host": host}
    if settings.AUTH_ENFORCEMENT and not _owns(request, session):
        return {"matched": False, "host": host}
    findings = session.data.get("findings", []) or []
    risk = session.data.get("risk", {}) or {}
    sev = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        sev[f.get("severity", "info")] = sev.get(f.get("severity", "info"), 0) + 1
    top = sorted(findings, key=lambda f: settings.SEVERITY_RANK.get(f.get("severity", "info"), 0),
                 reverse=True)[:5]
    return {
        "matched": True,
        "host": host,
        "sid": session.sid,
        "target": session.target,
        "state": session.state,
        "ts": session.created_at,
        "findings": len(findings),
        "severity": sev,
        "risk": risk.get("score"),
        "top": [{"name": f.get("name", ""), "severity": f.get("severity", "info"),
                 "matched_at": f.get("matched_at", "")} for f in top],
        "report": session.report or (session.data.get("report") or {}).get("path"),
    }


@app.get("/api/context")
def context(request: Request):
    # PR-SEC-02 (§5.6): resolution is identity-scoped under enforcement (defaults can
    # only be the caller's own sessions); anonymous mode resolves as today.
    ctx = _resolver.resolve(registry=REGISTRY,
                            owner=auth_mod.current_identity(request)
                            if settings.AUTH_ENFORCEMENT else None)
    session = ctx.session
    return {
        "context": ctx.to_dict(),
        "thread": derive_thread_state(session) if session else "greeting",
        "defaults": _resolver.defaults(),
        "pins": _resolver.pins(),
        "modes": _modes(session),
        "execution": _execution_of(session),
    }


@app.get("/api/capabilities")
def capabilities():
    """Platform capability registry (read-only): capability -> provider/mode."""
    names = [n for n in sorted(capabilities_mod.capability_names())
             if (n != "plan" or settings.FEATURE_PLAN)
             and (n != "delegate" or settings.FEATURE_AGENTS)]
    intents = [n for n in sorted(_intent_names())
               if (n != "plan" or settings.FEATURE_PLAN)
               and (n != "delegate" or settings.FEATURE_AGENTS)]
    caps = [capabilities_mod.get_capability(n) for n in names]
    # Flag-off (T15): strip the CR4 additive `target_changing` field so the CR3
    # workspace payload is byte-identical to pre-CR4.
    if not settings.FEATURE_PLAN:
        caps = [{k: v for k, v in c.items() if k != "target_changing"} for c in caps]
        providers = sorted({c["provider"] for c in caps})
    else:
        providers = capabilities_mod.providers()
    return {
        "capabilities": caps,
        "providers": providers,
        "intents": {name: capabilities_mod.capability_of(name)
                    for name in intents},
    }


@app.post("/api/context/prefs")
def update_prefs(req: PrefsRequest):
    updates = {}
    if req.format:
        updates["format"] = req.format
    if req.depth:
        updates["depth"] = req.depth
    if req.autopilot is not None:
        updates["autopilot"] = req.autopilot
    _resolver.set_defaults(updates)
    return {"ok": True, "defaults": _resolver.defaults()}


@app.post("/api/intent")
def intent(req: IntentRequest, request: Request):
    identity = auth_mod.current_identity(request)
    if req.session_id:
        _session_or_404(request, req.session_id)
    # PR-SEC-06: scan permission required for intent routing
    rbac_mod.require_permission(request, "scan")
    rate_mod.limiter.check_rate("intent", identity, rate_mod.source_key(request),
                                keyed_by="identity")
    return _router.route(req.message, session_id=req.session_id or None,
                         owner=identity if settings.AUTH_ENFORCEMENT else None)


@app.post("/turn")
def turn(req: TurnRequest, request: Request):
    session = _session_or_404(request, req.session_id)
    # PR-SEC-06: scan permission required for turns
    rbac_mod.require_permission(request, "scan")
    # PR-SEC-04: turn rate is per-session (ownership already proven above; the 404 gate
    # always precedes this limiter — S-04/S-05).
    rate_mod.limiter.check_rate("turn", auth_mod.current_identity(request),
                                rate_mod.source_key(request), resource=session.sid,
                                keyed_by="session")
    if req.intent:
        _worker.submit(session, message=req.message, intent=req.intent,
                       slots=req.slots or {}, finding_index=req.finding_index)
    else:
        _worker.submit(session, message=req.message)
    return {"ok": True, "queued": True}


@app.post("/stop")
def stop(req: StopRequest, request: Request):
    session = _session_or_404(request, req.session_id)
    # PR-SEC-06: scan permission required to stop sessions
    rbac_mod.require_permission(request, "scan")
    session.execution.cancel(reason="stop requested via /stop")
    return {"ok": True, "sid": session.sid, "execution_id": session.execution.execution_id}


@app.get("/api/artifacts")
def artifacts(sid: str = "", request: Request = None):
    """Self-describing artifact manifests (id/title/summary/origin/references/
    permissions/preview/download/render). Optionally scoped to one session. PR-SEC-02
    (§5.4/§5.6): a sid filter must be owned (404 otherwise); the unscoped list is
    identity-scoped under enforcement, unchanged in anonymous mode."""
    if sid:
        session = _session_or_404(request, sid)
        return artifact_registry.manifests(sids=[session.sid])
    if not settings.AUTH_ENFORCEMENT:
        return artifact_registry.manifests()
    owned = _owned_sids(request)
    return artifact_registry.manifests(sids=owned) if owned else []


@app.get("/api/artifacts/{aid}")
def artifact(aid: str, request: Request):
    rec = artifact_registry.get(aid)
    if not rec:
        raise HTTPException(status_code=404, detail="Artifact not found")
    session = _session_or_404(request, rec["sid"])
    path = artifact_registry.serve_path(aid)
    if not path:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(path)


@app.get("/api/assistant")
def assistant(message: str = "How can I help you with your security assessment?"):
    return _router.builder.greeting(message)


# ---- CR4-B participants (docs/specs/participant_contract_v1.md §5/§11) ----
def _agents_feature_or_404():
    if not settings.FEATURE_AGENTS:
        raise HTTPException(status_code=404, detail="Participants disabled")


def _participants_visible():
    """Participant surface (flag-gated). CR4-C (remediation contract §13): the
    `remediation` record is inert — hidden — while AEGIS_FEATURE_REMEDIATE is off."""
    recs = participants_mod.participants()
    if not settings.FEATURE_REMEDIATE:
        recs = [r for r in recs if r.get("id") != "remediation"]
    return recs


def _participant_visible(pid):
    """One participant or None, honoring the same flag-off inertness."""
    rec = participants_mod.get_participant(pid)
    if rec is None:
        return None
    if rec["id"] == "remediation" and not settings.FEATURE_REMEDIATE:
        return None
    return rec


@app.get("/api/participants")
def participants_list():
    """Read-only participant registry surface (flag-gated, additive)."""
    _agents_feature_or_404()
    return {"participants": _participants_visible()}


@app.get("/api/participants/{pid}")
def participant_detail(pid: str):
    """One participant record + its authorized capability set (flag-gated)."""
    _agents_feature_or_404()
    rec = _participant_visible(pid)
    if rec is None:
        raise HTTPException(status_code=404, detail="Participant not found")
    return rec


@app.post("/api/participants/{pid}/delegate")
def delegate(pid: str, req: DelegateRequest, request: Request):
    """D3 user-direct delegation (contract §5): dispatch a turn with author=<pid>.

    Authorization-only endpoint: session + participant + capability-record checks run
    here (out-of-record requests denied before any handler runs, P-A5); the goal is then
    dispatched through the EXISTING router/handler/worker path with author=pid. No
    participant executor, queue, or transport exists here (contract §4). Session-scoped
    and traversal-guarded; 404s with the flag off (P-A16)."""
    _agents_feature_or_404()
    session = _session_or_404(request, req.session_id)
    # PR-SEC-06: scan permission required to delegate
    rbac_mod.require_permission(request, "scan")
    rate_mod.limiter.check_rate("intent", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    rec = _participant_visible(pid)
    if rec is None or rec["role"] == "user":
        raise HTTPException(status_code=404, detail="Participant not found")
    intent, _ = _classify(req.message)
    if intent is None:
        raise HTTPException(status_code=400,
                            detail="Could not resolve a capability from this goal.")
    cap = capabilities_mod.capability_of(intent)
    if cap is None or capabilities_mod.get_capability(cap) is None:
        raise HTTPException(status_code=400, detail="Goal resolves to no capability.")
    if req.capability and req.capability != cap:
        raise HTTPException(status_code=400,
                            detail="Requested capability does not match the goal.")
    if cap not in rec["capabilities"]:
        raise HTTPException(status_code=403,
                            detail=f"{pid} is not authorized for capability '{cap}'.")
    result = _router.route(req.message, session_id=session.sid, author=pid,
                           owner=auth_mod.current_identity(request)
                           if settings.AUTH_ENFORCEMENT else None)
    return {"ok": result.get("ok", True), "queued": result.get("queued", False),
            "participant": pid, "capability": cap, "session_id": session.sid,
            "reply": result.get("reply")}


# ---- CR4 AI planning (docs/specs/planning_contract_v1.md §10/§11) ----
def _plan_feature_or_404():
    if not settings.FEATURE_PLAN:
        raise HTTPException(status_code=404, detail="Planning disabled")


def _plan_response(session):
    plan = plan_mod.public_plan(session)
    if plan is None:
        return {"plan": None, "session_id": session.sid, "target": session.target}
    plan["freshness"] = {"stale": plan_mod.is_stale(session.data.get("plan"), session)}
    return {"plan": plan, "session_id": session.sid, "target": session.target}


def _plan_or_404(request, plan_id):
    """Resolve the session that owns a plan; PR-SEC-02 ownership on it (§5.3)."""
    session = plan_mod.session_for_plan(REGISTRY, plan_id)
    if not session:
        raise HTTPException(status_code=404, detail="Plan not found")
    if settings.AUTH_ENFORCEMENT and not _owns(request, session):
        _log.info("auth.forbidden", "plan ownership denied",
                  {"identity": auth_mod.current_identity(request),
                   "target_owner": auth_mod.effective_owner(session)})
        raise HTTPException(status_code=404, detail="Plan not found")
    return session


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str, request: Request):
    """CR4: current plan record for the session that owns it (feature-gated, additive)."""
    _plan_feature_or_404()
    session = _plan_or_404(request, plan_id)
    return _plan_response(session)


@app.get("/api/sessions/{sid}/plan")
def get_session_plan(sid: str, request: Request):
    """CR4: the current plan for a session (None when none proposed)."""
    _plan_feature_or_404()
    session = _session_or_404(request, sid)
    return _plan_response(session)


@app.post("/api/plans/{plan_id}/decision")
def decide_plan(plan_id: str, req: PlanDecisionRequest, request: Request):
    """Authorization-only decision endpoint (contract §10): approve/reject/cancel a plan.

    Records the consent decision and resolves the R3 gate. No handler, engine or data
    write runs here - execution always flows from the plan runner through the existing
    command/handler path."""
    _plan_feature_or_404()
    session = _plan_or_404(request, plan_id)
    # PR-SEC-06: scan permission required for plan decisions
    rbac_mod.require_permission(request, "scan")
    rate_mod.limiter.check_rate("intent", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    return plan_mod.decide_plan(session, plan_id, req.decision,
                                autopilot=req.autopilot, services=_router.services)


@app.post("/api/plans/{plan_id}/steps/{index}/decision")
def decide_plan_step(plan_id: str, index: str, req: StepDecisionRequest, request: Request):
    """Step-level consent (contract §2.3): one named step of a running plan, scoped to
    its exact index and the plan's current version."""
    _plan_feature_or_404()
    session = _plan_or_404(request, plan_id)
    # PR-SEC-06: scan permission required for step decisions
    rbac_mod.require_permission(request, "scan")
    rate_mod.limiter.check_rate("intent", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    return plan_mod.decide_step(session, plan_id, index, req.decision)


@app.post("/api/plans/{plan_id}/restart")
def restart_plan(plan_id: str, request: Request):
    """D4: history preserved + a fresh 'continue plan' proposal with re-approval.
    Autopilot never survives a restart."""
    _plan_feature_or_404()
    session = _plan_or_404(request, plan_id)
    # PR-SEC-06: scan permission required to restart plans
    rbac_mod.require_permission(request, "scan")
    rate_mod.limiter.check_rate("intent", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    plan = plan_mod.restart_plan(session, _router.services)
    if plan is None:
        raise HTTPException(status_code=400, detail="No assessed data to plan.")
    return {"ok": True, "plan": plan_mod.public_plan(session)}


def _execution_of(session):
    if session is None or session.execution is None:
        return None
    return {"execution_id": session.execution.execution_id,
            "state": session.execution.state,
            "active_stage": session.execution.active_stage,
            "cancel_reason": session.execution.metadata.get("cancel_reason")}


def _modes(session):
    running = session is not None and session.state in ("pending", "running")
    has_findings = bool(session and (session.data.get("findings") or []))
    return [
        {"id": "explore", "label": "Explore", "active": False},
        {"id": "assess", "label": "Assess", "active": running},
        {"id": "investigate", "label": "Investigate",
         "active": bool(settings.FEATURE_INVESTIGATE and has_findings)},
        {"id": "remediate", "label": "Remediate", "active": bool(session and session.data.get("fixes"))},
        {"id": "report", "label": "Report", "active": has_findings},
        {"id": "monitor", "label": "Monitor", "active": False},
    ]


@app.get("/api/sessions/{sid}/events")
def session_events(sid: str, since: int = 0, request: Request = None):
    session = _session_or_404(request, sid)
    snap = session.snapshot(since)
    if snap["state"] == "done":
        if not snap["report"]:
            snap["report"] = _latest_report()
    return snap


@app.get("/api/sessions/{sid}/events/stream")
def stream_events(sid: str, since: int = 0, request: Request = None):
    """SSE transport over the event bus. Honors ?since and Last-Event-ID (EventSource
    auto-reconnect). Feature-gated: 404 when AEGIS_FEATURE_SSE is off. PR-SEC-02 (§5.3,
    R-02): ownership is enforced at connect; a reconnect re-authenticates."""
    if not settings.FEATURE_SSE:
        raise HTTPException(status_code=404, detail="Streaming disabled")
    session = _session_or_404(request, sid)
    # PR-SEC-04 §4.6.1: a per-connection stream slot (global + per-identity caps),
    # released in _sse_gen's finally (disconnect-safe). 503 when a cap is full.
    slot = rate_mod.limiter.stream_slot(auth_mod.current_identity(request))
    return StreamingResponse(
        _sse_gen(session, max(0, since), on_close=slot.release),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _sse_gen(session, cursor, on_close=None):
    """Yield aegis.events.v1 envelopes, keepalive pings, then a terminal frame and close.

    A done/error session stays watchable for settings.SSE_DONE_IDLE_S of quiet so a later
    turn (composer/explain) or a control emit streams live; only after that quiet does the
    terminal frame end the stream (the client transport resumes from the last sequence).
    """
    stream_id = bus.metrics.record_stream_start(session.sid)
    last_send = time.time()
    try:
        while True:
            envelopes, next_index = bus.next(session, cursor)
            for env in envelopes:
                line = json.dumps(env, ensure_ascii=False, separators=(",", ":"))
                yield f"id: {env['sequence']}\nevent: aegis.events.v1\ndata: {line}\n\n"
                bus.metrics.record_latency(env["payload"].get("ts"))
                last_send = time.time()
            cursor = next_index
            if session.state in ("done", "error"):
                if time.time() - last_send >= settings.SSE_DONE_IDLE_S:
                    term = "done" if session.state == "done" else "failed"
                    yield (f"event: stream.{term}\n"
                           f"data: {json.dumps({'session_id': session.sid, 'state': session.state})}\n\n")
                    break
            elif time.time() - last_send >= 15:
                yield ": ping\n\n"
                last_send = time.time()
            # D-09: check for graceful shutdown signal
            if bus.is_shutting_down():
                yield (f"event: stream.shutdown\n"
                       f"data: {json.dumps({'session_id': session.sid, 'reason': 'server shutting down'})}\n\n")
                break
            await asyncio.sleep(0.25)
    finally:
        bus.metrics.record_stream_end(stream_id)
        if on_close is not None:
            try:
                on_close()
            except Exception:
                pass


@app.post("/api/sessions/{sid}/answer")
def post_answer(sid: str, req: AnswerRequest, request: Request):
    session = _session_or_404(request, sid)
    # PR-SEC-06: scan permission required to answer gates
    rbac_mod.require_permission(request, "scan")
    session.post_answer(req.answer)
    return {"ok": True}


@app.get("/api/sessions/{sid}/evidence")
def session_evidence(sid: str, request: Request):
    """CR3 §8: the evidence index (read-only, session-scoped, guarded).

    Returns the stored projection, or derives it on read for a pre-CR3 session (marked
    `partially derived` via `envelope.partial_reason = derived_on_read`). Always returns
    the envelope plus the latest snapshot versions so the consumer can compute freshness.
    """
    if not settings.FEATURE_INVESTIGATE:
        raise HTTPException(status_code=404, detail="Investigation disabled")
    session = _session_or_404(request, sid)
    idx = session.data.get("evidence")
    if not isinstance(idx, dict):
        idx = _evidence_projection(session, derived_on_read=True)
    else:
        idx = dict(idx)
    return {**idx, "snapshot_versions": freshness.versions(session)}


@app.get("/api/sessions/{sid}/graph")
def session_graph(sid: str, request: Request):
    """CR3 §8: the attack graph (read-only, session-scoped, guarded).

    Same derived-on-read rule as the evidence endpoint for pre-CR3 sessions; consumers
    must check freshness before rendering (§5.4).
    """
    if not settings.FEATURE_INVESTIGATE:
        raise HTTPException(status_code=404, detail="Investigation disabled")
    session = _session_or_404(request, sid)
    g = session.data.get("attack_graph")
    if not isinstance(g, dict):
        g = _graph_projection(session, derived_on_read=True)
    else:
        g = dict(g)
    return {**g, "snapshot_versions": freshness.versions(session)}


@app.post("/api/sessions/{sid}/graph/rederive")
def rederive_graph(sid: str, request: Request):
    """CR3 §5.3 step 4: re-run the deterministic derivation and re-emit both projections
    so a stale render can return to `current`."""
    if not settings.FEATURE_INVESTIGATE:
        raise HTTPException(status_code=404, detail="Investigation disabled")
    session = _session_or_404(request, sid)
    # PR-SEC-06: scan permission required to rederive graphs
    rbac_mod.require_permission(request, "scan")
    ok = session.rederive()
    return {"ok": ok, "sid": sid}


@app.post("/api/sessions/{sid}/_debug_emit")
def debug_emit(sid: str, req: DebugEmitRequest, request: Request):
    """E2E control channel (settings.E2E_CONTROL=on only; 404 otherwise).

    Drives the REAL `Session.emit_data` pipeline so the CR3 journey can deterministically
    deliver fresh source data (new findings/attack) to a bound session and observe the
    live `updating` -> `current` freshness transition over SSE. It never bypasses the
    derivation: `findings` derives `evidence`, `attack` derives `attack_graph`, exactly as
    a scan would. Never active in production."""
    if not settings.E2E_CONTROL:
        raise HTTPException(status_code=404, detail="E2E control disabled")
    session = _session_or_404(request, sid)
    # PR-SEC-06: admin permission required for debug emit
    rbac_mod.require_permission(request, "admin")
    if req.kind not in freshness.SNAPSHOT_KINDS:
        raise HTTPException(status_code=400,
                            detail="kind must be one of findings/evidence/attack/attack_graph")
    session.emit_data(req.kind, req.payload)
    return {"ok": True, "sid": sid, "kind": req.kind}


@app.post("/api/sessions/{sid}/report")
def generate_report(sid: str, request: Request, fmt: str = "pdf"):
    """Generate (or regenerate) a report in any format from persisted scan data."""
    session = _session_or_404(request, sid)
    # PR-SEC-06: report permission required to generate reports
    rbac_mod.require_permission(request, "report")
    rate_mod.limiter.check_rate("report", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    fmt = (fmt or "pdf").strip().lower()
    if fmt not in ("pdf", "docx", "excel"):
        raise HTTPException(status_code=400, detail="fmt must be pdf, docx or excel")
    data = session.data
    findings = data.get("findings", []) or []
    if not findings:
        raise HTTPException(status_code=400, detail="This session has no findings to report")
    attack = data.get("attack", {}) or {}
    risk = data.get("risk", {}) or {}
    narrative = data.get("narrative")
    narrative = narrative.get("narrative") if isinstance(narrative, dict) else (narrative or "")
    compliance = map_findings(findings)
    fixes = []
    for f in findings:
        cat = classify(f)
        base = FIX_KB.get(cat, FIX_KB["generic"])
        fixes.append({"finding": f, "category": cat, "summary": base["summary"],
                      "steps": base["steps"], "commands": base["commands"],
                      "verify": base["verify"]})
    fingerprint = {"final_url": session.target, "title": None, "products": []}
    path = report_mod.build(session.target, fingerprint, findings, attack, risk,
                            narrative, fmt, compliance=compliance, fixes=fixes,
                            engines=data.get("engines"))
    return {"path": path, "name": Path(path).name, "fmt": fmt, "sid": sid}


@app.post("/api/sessions/{sid}/chat")
def chat(sid: str, req: ChatRequest, request: Request):
    session = _session_or_404(request, sid)
    # PR-SEC-06: scan permission required for chat
    rbac_mod.require_permission(request, "scan")
    # PR-SEC-04: chat is per-identity rate + one in-flight slot per session (covers the
    # LLM call duration; released in finally).
    rate_mod.limiter.check_rate("chat", auth_mod.current_identity(request),
                                rate_mod.source_key(request), keyed_by="identity")
    with rate_mod.limiter.in_flight_slot("chat", session.sid):
        context = _chat_context(session)
        system = (
            "You are AEGIS, an AI security agent that explains findings like a doctor. "
            "Answer the user's question about their security scan clearly and briefly. "
            "Plain English first, then technical detail if useful. Never invent findings."
        )
        user = f"Scan context: {context}\n\nUser question: {req.message}"
        try:
            reply = _llm.chat(system, user, max_tokens=700)
        except Exception as exc:
            # D-04: never leak internal error messages to clients. Log full
            # exception server-side for debugging; return a generic message.
            _log.warning("llm.error_sanitized", "LLM error sanitized for client",
                         {"error": str(exc), "sid": session.sid})
            reply = "The AI model could not be reached. Please try again later."
    return {"reply": reply}


@app.get("/api/reports")
def list_reports(request: Request):
    # PR-SEC-02 (§5.4): under enforcement only reports owned by the caller's sessions
    # are listed; anonymous mode lists all (byte-identical).
    reports = sorted(settings.PATHS["reports"].glob("AEGIS_audit_*.*"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in reports[:30]:
        owner_session = _session_for_report(p.name)
        if settings.AUTH_ENFORCEMENT and (owner_session is None
                                          or not _owns(request, owner_session)):
            continue
        out.append({"name": p.name, "size": p.stat().st_size,
                    "mtime": p.stat().st_mtime, "fmt": p.suffix.lstrip(".")})
    return out


@app.get("/api/reports/{name}")
def download_report(name: str, request: Request):
    path = (settings.PATHS["reports"] / name).resolve()
    if not str(path).startswith(str(settings.PATHS["reports"])) or not path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    # PR-SEC-02 (§5.4): a report is downloadable only by its owning session's identity
    # under enforcement; anonymous mode keeps today's behavior.
    owner_session = _session_for_report(name)
    if settings.AUTH_ENFORCEMENT and (owner_session is None
                                      or not _owns(request, owner_session)):
        _log.info("auth.forbidden", "report ownership denied",
                  {"identity": auth_mod.current_identity(request),
                   "target_owner": auth_mod.effective_owner(owner_session)
                   if owner_session else None})
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(path, filename=name)


def _latest_report():
    reports = sorted(settings.PATHS["reports"].glob("AEGIS_audit_*.*"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    return str(reports[0]) if reports else None


def _chat_context(session):
    findings = session.data.get("findings")
    if not findings:
        return "No findings yet."
    lines = []
    for f in findings[:10]:
        lines.append(f"- [{f.get('severity','?')}] {f.get('name')} at {f.get('matched_at','')}: {f.get('info','')}")
    return "\n".join(lines)


app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")
