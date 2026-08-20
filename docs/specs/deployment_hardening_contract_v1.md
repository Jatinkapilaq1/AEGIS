# PR-SEC-08 — Deployment & Public-Service Hardening (contract v1)

**Status:** CLOSED (2026-08-18 — 694/694 tests pass, all D-01..D-12 implemented, prior gates non-regressed)
**Date:** 2026-08-17
**Close date:** 2026-08-18
**Depends on:** PR-SEC-01 through PR-SEC-06 (all CLOSED)

---

## 1. Problem statement

AEGIS currently runs as a **single-process, single-worker ASGI application** via
`uvicorn.run()` bound to `127.0.0.1:8000`. Every security gate (SEC-01 through SEC-06)
was designed and tested under this assumption. The storage lock (`aegis/storage/`)
enforces single-writer semantics at the process level.

**The gap:** deploying AEGIS as a public-facing service exposes assumptions that are
only true in local demo mode:

1. Host/port are hardcoded - no env-driven binding
2. No TLS - requires reverse proxy or direct TLS config
3. No CORS policy - safe only behind a proxy
4. Production config validation is incomplete - only secrets are validated at startup
5. LLM error messages leak to clients
6. No graceful scan drain on shutdown
7. Filesystem permissions are default umask
8. Trusted-proxy handling is a single boolean, not a policy
9. Health probes do not distinguish liveness from readiness for load balancers
10. Scan temp files use fixed names - concurrent scans clobber each other (even single-process)

**What PR-SEC-08 is NOT:**
- Multi-worker horizontal scaling (documented as a future architectural decision)
- Container orchestration (Kubernetes/Docker specifics)
- CI/CD pipeline design
- Monitoring stack selection (Prometheus/Grafana/etc.)

---

## 2. Current deployment surface (verified 2026-08-17)

### 2.1 Entry point and binding

| Component | File:Line | Current state |
|---|---|---|
| `uvicorn.run()` | `web.py:4` | `host="127.0.0.1"`, `port=8000`, `log_level="warning"` - all hardcoded |
| ASGI app | `server.py:93` | FastAPI with lifespan, 2 middleware layers |
| Worker model | `web.py:4` | Single-process, no `--workers` flag, no Gunicorn |

### 2.2 Storage and locking

| Component | File:Line | Current state |
|---|---|---|
| Storage lock | `storage/__init__.py:91-128` | File-based `O_CREAT|O_EXCL` at `{DATA_DIR}/.writer` |
| Lock holder | `storage/__init__.py:33` | Per-process `_held` dict; reentrant within one process |
| PID liveness | `storage/__init__.py:36-69` | Cross-platform: `os.kill(pid,0)` on POSIX, `OpenProcess` on Windows |
| Stale recovery | `storage/__init__.py:104-126` | Dead-owner lock is unlinked and recreated with warning |

### 2.3 Process-local state (single-process assumptions)

| Component | Risk if multi-worker | Current mitigation |
|---|---|---|
| Session Registry (`driver.py`) | CRITICAL: sessions invisible cross-worker | None - by design |
| Rate Limiter (`ratelimit.py`) | HIGH: Nx rate budget, Nx concurrency caps | Acknowledged in code comment |
| Scan Temp Files (`engines.py`) | HIGH: fixed filenames clobbered | `scan_global=2` limit (partial) |
| Event Bus / Metrics (`bus.py`) | HIGH: metrics fragmented, SSE worker-local | None |
| EXECUTIONS controller | HIGH: `/stop` cannot reach cross-worker | None |
| Secrets Store (`secrets/__init__.py`) | MEDIUM: rotation race window ~2s | Hot-reload throttle |
| Alert Router (`observability/alert.py`) | MEDIUM: dedup broken, fires N times | None |
| Context Resolver (`context/__init__.py`) | LOW-MED: pins/preferences worker-local | None |
| Feed Cache (`intel/feeds.py`) | LOW-MED: concurrent read/write | Storage lock indirectly limits |
| LLM Client (`reasoning/llm.py`) | LOW: stateless HTTP calls | Fallback to mock |
| ArtifactRegistry (`artifacts/__init__.py`) | MEDIUM: concurrent writes | Atomic tmp+replace |

### 2.4 Network and transport

| Component | Current state |
|---|---|
| CORS | Not configured - no `CORSMiddleware` |
| TLS | Not configured at uvicorn level |
| Trusted proxy | `TRUST_PROXY_HEADERS` boolean, XFF rightmost-value |
| Static files | Catch-all mount at `/`, `StaticFiles(html=True)` |
| SSE | `StreamingResponse` with app-level stream cap (32 global, 8 per-identity) |

### 2.5 Health probes

| Endpoint | Purpose | Auth | What it checks |
|---|---|---|---|
| `/api/health` | Liveness | Exempt | Always `ok: True` + static config |
| `/api/health/dependencies` | Readiness | Exempt | Storage, LLM, engine binaries |

### 2.6 Shutdown

| Component | Current state |
|---|---|
| `_lifespan` | Releases storage lock + shuts down observability |
| Scan threads | `daemon=True` - killed on process exit |
| SSE streams | `finally` block releases stream slots |
| In-flight requests | No drain - uvicorn handles at ASGI level |

### 2.7 Error handling

| Component | Current state |
|---|---|
| Global handler | Only `AbuseDenied` caught; all others use FastAPI default |
| LLM errors | Leak to client: `f"(LLM unavailable: {exc})"` at `server.py:959` |
| Secrets startup | `SecretsStartupError` logged + re-raised (process refuses to start) |

---

## 3. Design decisions (for approval)

### D-01: Deployment model - single-writer, single-worker

AEGIS v1 deployment is explicitly single-worker. The storage lock enforces this.
Multi-worker horizontal scaling is a future architectural decision requiring redesign
of the session registry, rate limiter, and event bus.

**Enforcement:** Startup validation refuses to boot if the operator configures
multiple workers (via `AEGIS_WORKERS` env or Gunicorn `--workers`).

### D-02: Env-driven host/port binding

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_BIND_HOST` | `127.0.0.1` | Uvicorn bind address |
| `AEGIS_BIND_PORT` | `8000` | Uvicorn bind port |

### D-03: Production config validation

On startup with `AEGIS_ENV=production`, validate all deployment-critical settings:

| Rule | Behavior |
|---|---|
| No `AEGIS_API_KEYS` configured | Refuse |
| `AEGIS_AUTH` off in production | Refuse |
| `AEGIS_RBAC` off in production | Refuse |
| `AEGIS_RATE_LIMIT` off in production | Refuse |
| `AEGIS_TARGET_ENFORCEMENT` off in production | Refuse |
| Unknown role values in secrets file | Refuse (SEC-06 R-11) |
| `DVWA_USER`/`DVWA_PASS` are defaults | Warn |
| `AEGIS_BIND_HOST=0.0.0.0` without proxy headers | Warn |

### D-04: LLM error sanitization

Never leak internal error messages to clients. Replace exception details with
a generic message. Log the full exception server-side.

### D-05: Scan temp file isolation

Each scan gets a unique temp directory under `data/scan_tmp/{sid}/`. Engine
input/output files written per-scan. Eliminates file clobbering.

### D-06: CORS policy

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_CORS_ORIGINS` | unset (no CORS) | Comma-separated allowed origins |
| `*` | N/A | Production refuses; development only |

### D-07: Trusted proxy policy

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_TRUST_PROXY_HEADERS` | off | Enable XFF parsing |
| `AEGIS_TRUST_PROXY_COUNT` | `1` | Trusted proxy hop count |

### D-08: Health probe refinement

`/api/health/dependencies` returns HTTP 503 when critical dependencies are down
(currently always returns 200 with degraded fields).

### D-09: Graceful shutdown

| Action | Implementation |
|---|---|
| Cancel running scans | Iterate sessions, cancel active executions |
| Signal SSE clients | Push `event: stream.shutdown` before closing |
| Drain in-flight requests | Let uvicorn ASGI shutdown handle |

### D-10: Filesystem permission guidance

Document recommended permissions (not enforced in code):

| Path | Recommended | Purpose |
|---|---|---|
| `data/sessions/` | `0700` | Session data contains target info |
| `data/artifacts/` | `0700` | Scan artifacts |
| `reports/` | `0750` | Reports may be shared |
| `data/feeds_cache/` | `0755` | Public CVE/KEV data |
| `data/templates/` | `0755` | Read-only reference data |

### D-11: Startup banner

Log deployment mode and security posture on startup for operator visibility.

---

## 4. Acceptance matrix (frozen on approval)

### Core acceptance property

**AEGIS deployed in production mode boots successfully, validates all security
settings, refuses unsafe configurations, and does not leak internal state to
clients. The single-worker constraint is enforced.**

### Claims

| ID | Severity | Assertion | Status |
|---|---|---|---|
| D-01 | HIGH | Production refuses to boot with `AEGIS_WORKERS > 1` | OPEN |
| D-02 | HIGH | Host/port configurable via env vars | OPEN |
| D-03 | HIGH | Production refuses unsafe configs | OPEN |
| D-04 | HIGH | LLM errors never leak to clients | OPEN |
| D-05 | HIGH | Per-scan temp directory, no file clobbering | OPEN |
| D-06 | MEDIUM | CORS configurable; production refuses `*` | OPEN |
| D-07 | MEDIUM | Trusted proxy hop count configurable | OPEN |
| D-08 | MEDIUM | Readiness probe returns 503 when critical deps down | OPEN |
| D-09 | MEDIUM | Graceful shutdown cancels scans + signals SSE | OPEN |
| D-10 | LOW | Filesystem permission guidance documented | OPEN |
| D-11 | -- | Startup banner shows deployment mode | OPEN |
| D-12 | -- | Apple Rule: all deployment code inert in dev mode | OPEN |

---

## 5. Testing strategy

### 5.1 Unit (`tests/test_deployment.py`)

- Production config validation: refuses unsafe configs
- Production config validation: accepts safe configs
- LLM error sanitization: generic message returned
- Scan temp isolation: unique directories per session
- CORS: production refuses `*`
- Worker count: production refuses > 1

### 5.2 API (`tests/test_deployment_api.py`)

- `/api/health` always returns 200
- `/api/health/dependencies` returns 503 when storage not writable
- LLM error in chat: client sees generic message
- Startup banner emitted in structured log

### 5.3 Regression

- All 652+ existing tests pass
- Apple Rule preserved: deployment code inert in dev mode
- Demo PID behavior unchanged

---

## 6. Risk table

| Risk | Mitigation |
|---|---|
| Single-worker limits scalability | Documented as architectural choice; storage lock enforces consistency |
| Production validation too strict | Tiered: refuse vs warn; all rules documented |
| CORS misconfiguration | Default off; production refuses wildcards |
| Graceful shutdown adds complexity | Minimal: cancel + signal; uvicorn handles the rest |
| Filesystem guidance not enforced | Documented as operator responsibility; health probe checks writability |

---

## 7. Resolved decisions (frozen on approval)

| Fork | Resolution |
|---|---|
| D-01: Deployment model | Single-worker, enforced at startup |
| D-02: Host/port | Env-driven, defaults to loopback |
| D-03: Config validation | Production refuses unsafe; warns on risky |
| D-04: LLM errors | Sanitized to clients, logged server-side |
| D-05: Scan temp | Per-session directories |
| D-06: CORS | Configurable, `*` refused in production |
| D-07: Trusted proxy | Hop count configurable |
| D-08: Health probes | Readiness returns 503 when degraded |
| D-09: Shutdown | Cancel scans + signal SSE |
| D-10: Permissions | Documented guidance |
| D-11: Startup banner | Structured log of security posture |
| D-12: Apple Rule | Deployment code inert in dev mode |
