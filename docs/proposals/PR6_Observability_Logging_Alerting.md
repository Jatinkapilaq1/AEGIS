# PR-6 — Observability, Logging & Alerting (proposal)

> Product-readiness gate **PR-6** per the approved `docs/proposals/PRODUCT_READINESS.md`
> (Review Gate Record, 2026-08-11; gate ordering §4, row §3 "PR-6 — Observability, logging &
> alerting"). Companion contract: **`docs/specs/observability_contract_v1.md`** — created and
> audited **after** this proposal passes review (per the PR-4 gate precedent: the contract is
> the scoped deliverable audited before any implementation). This proposal is the `approval`
> step (§6, step 3 of `10_ENGINEERING_STANDARDS.md` §6b template, adapted for a readiness gate).
>
> Version: **0.1 (draft)** · Status: **PROPOSAL — AWAITING REVIEW** · Owner: AEGIS engineering
> · Product Bible refs: `10` §6/§6b, `26` §9 (conformance log), `08` Phase 6 (data strategy),
> `06` D-15 (observability debt), `21`/`23` (interaction principles — observability must not
> change the product surface).

---

## 1. Capability Name

**PR-6 — Observability, logging & alerting** (product-readiness work; retires debt item
**D-15 — No observability / logging discipline**). Not a product capability; no new
user-facing feature.

## 2. Purpose

Retire D-15 and make AEGIS **deployable, operable, and diagnosable**:

1. **Structured, machine-readable logging** — replace ad-hoc `print`-only output with
   stdlib `logging` emitting consistently-correlated records (D-15 fix: "stdlib `logging` →
   JSON").
2. **Request/session tracing** — every HTTP request gets a correlation id; every log record
   that has a session in scope carries `session_id` (D-15 fix: "a per-session trace context
   (reuse Session as the context)").
3. **Error telemetry** — engine/scanner and turn-worker failures are recorded as structured
   errors attributable to the **existing** error/event semantics (never a parallel execution
   path).
4. **Health separation** — process liveness is distinguished from dependency/storage health.
5. **Redaction** — secrets, credentials, tokens, and session-sensitive data never enter logs.
6. **Actionable alerting** — a rate-limited, deduplicated alert route fires on seeded failure
   conditions (engine/scanner failure, turn-worker failure, storage-lock refusal,
   dependency-down) instead of forwarding every error.

## 3. User Value

- **Operators** can answer "why did this finding appear" and "is the server healthy" from
  correlated, parseable logs without digging through ANSI-colored stdout.
- **Engineers** can see per-engine timing + failure at a glance (D-15: "engine timings
  recorded per scan").
- **Security** is preserved: protected values are provably absent from the log stream
  (redaction tests), and health endpoints reveal only process/dependency state, never
  internals.
- **Freeze discipline** is preserved: PR-6 adds observability only; the CR4/CR4-B/CR4-C
  surfaces and the regression floor stay untouched.

## 4. Current Architecture (verified research, 2026-08-12)

Verified against the current source:

- **No `logging` module anywhere in `aegis/`.** All text output goes through
  `aegis/ui.py` (`info`/`ok`/`warn`/`fail`/`promo`), which `print()`s (ANSI color, only when
  stdout is a TTY) and optionally re-emits to the web bus via `_web_emit`. There is **no
  durable, machine-readable log stream**.
- **No request logging.** `web.py` runs uvicorn with `log_level="warning"` (access logs off);
  `aegis/web/server.py` has no middleware. No per-request trace id.
- **Existing telemetry to build on (not duplicate):**
  - `aegis/web/bus.py` `Metrics` — in-memory counters (projections, bytes, sequence gaps,
    stream latency, SSE fallbacks, turns started/completed/errored, turn latency,
    compactions) exposed at `GET /api/metrics`. Locked by `tests/test_bus.py`,
    `tests/test_sse.py::test_metrics_routes`, `tests/test_conversation.py::test_metrics_record_turns`.
  - `GET /api/health` — **process-liveness only**: always `ok: True` plus `llm` provider/
    model and `features{}`. It does **not** distinguish process from dependency/storage
    health. Locked additive by `tests/test_health.py::test_health_features_additive`,
    `tests/test_workspace_api.py`, `tests/test_plan_api.py`, `tests/test_participants.py`.
  - Error/event semantics (`docs/specs/event_protocol_v1.md`): `error` → `assessment.failed`
    (bus `TYPE_BY_KIND`); `llm {state:"error"}` → `llm.error`; the TurnWorker
    (`aegis/conversation/__init__.py` `_process`) catches exceptions →
    `session.emit("error", ...)` + `llm.error` event + `bus.metrics.record_turn_error()`.
    SSE terminal frames `stream.done`/`stream.failed`; `/api/metrics/client` fallback beacon.
  - Subprocess/engine failures (`aegis/intel/engines.py` `_run`) → `ui.warn` only, **no
    timing, no structured failure record**. LLM failures (`aegis/reasoning/llm.py`) →
    `ui.warn` + mock fallback.
- **Secrets exist in-process** (`config/settings.py`): `LLM_API_KEY` (sent as
  `Authorization: Bearer ...` in `llm.py`), `DVWA_USER`/`DVWA_PASS`. None are ever logged
  today (nothing is logged), but the redaction contract must **prove** they stay out once
  logging exists.
- **Config surface** (`config/settings.py`): all `AEGIS_*` env vars, `PATHS`, `DATA_DIR` +
  `AEGIS_DATA_DIR` (PR-4 SR-2). No logging/alert config exists.
- **Client-side signals:** E2E journeys already assert "clean page" (no page errors / HTTP
  ≥400) — a read-only health signal; PR-6 does not introduce a client telemetry channel.

## 5. Proposed Architecture

### 5.1 New module `aegis/observability/`

| File | Responsibility |
|---|---|
| `__init__.py` | Facade; `setup()` configures the root `aegis` logger once per process; exposes `get_logger(name)`. |
| `redact.py` | `Redactor` applied at the logging boundary: masks keys/patterns (`authorization`, `api_key`, `token`, `password`, `pass`, `secret`, bearer values, `LLM_API_KEY`, `DVWA_PASS`, …). Deterministic; unit-drilled. |
| `trace.py` | Correlation context (thread-local): `request_id` per HTTP request, `session_id` propagated when a session is in scope; merged into every emitted record. |
| `alert.py` | Alert router: registered conditions (engine failure, turn-worker failure, storage-lock refusal, dependency-down), dedup + rate-limit window, pluggable sinks (console by default; file/route only when configured). **Default disabled** unless `AEGIS_ALERT_ROUTES` is set. |
| `log.py` | JSON `Formatter` (stdlib `logging`) — one record per line with fixed top-level keys (`ts`, `level`, `logger`, `msg`, `request_id`, `session_id`, `event`, extra fields); text fallback for TTY parity. Non-blocking (worker-thread/`QueueHandler` at INFO+; fire-and-forget at the call sites) so logging never materially blocks a request or turn. |

### 5.2 Wiring (additive, flag-off byte-identical)

- `config/settings.py` (additive, **all default = today's behavior**):
  `AEGIS_LOG_LEVEL` (default `info`), `AEGIS_LOG_FORMAT` (`text` default — matches today's
  terminal output; `json` opt-in), `AEGIS_LOG_FILE` (optional; unset = stderr),
  `AEGIS_ALERT_ROUTES` (optional; unset = alerting off), `AEGIS_HEALTH_DEPS` (optional;
  unset = dependency checks passive/reported, never gating).
- `aegis/web/server.py`: a lightweight ASGI/Starlette middleware emitting one structured
  request record per response (`request_id`, method, route template, status, `duration_ms`,
  `session_id` when bound); no query-string payloads, no bodies. `_lifespan` logs
  startup/shutdown and the PR-4 storage-lock acquire/release. Health split (§5.3).
- `aegis/intel/engines.py` `_run`: record engine start/end with `duration_ms` + exit outcome,
  additively (existing `ui.warn`/`_record_status` unchanged) — retires the "no engine
  timings" half of D-15.
- `aegis/conversation/__init__.py` TurnWorker `_process`: structured turn-start/end/error
  records carrying `session_id`, correlated with the existing `bus.metrics.record_turn*`
  counters — no new events, no new execution path.
- `web.py`: replace `log_level="warning"` with a uvicorn access-log formatter matching the
  JSON/text discipline (or disable uvicorn's access log and rely on the middleware record —
  decided at implementation, both conform to OBS-1).

### 5.3 Health separation (OBS-3)

- `GET /api/health` stays **additive and process-liveness-only** (`ok: True` + existing
  fields intact → `test_health_features_additive` stays green; every E2E journey that waits
  on `ok === true` stays green).
- A **dependency/storage surface** reports each dependency's state without gating process
  liveness: storage writability + lock owner, sessions/artifacts dir presence, LLM
  reachability (probe), engine binary presence. Passive by default (reported, not failing)
  unless the operator opts in via `AEGIS_HEALTH_DEPS`.

### 5.4 Alert routing (OBS-5)

- Conditions subscribe to the same failure points the structured logs record (engine
  failure, turn-worker error, storage-lock refusal, dependency-down), via **log-record
  inspection**, not a second execution system.
- Dedup key + rate-limit window (default e.g. one alert per condition per 60 s, configurable).
- Sink `console` always available; configured routes are the only way to extend.
- **Drill-locked:** a seeded engine failure and a seeded turn-worker failure each fire exactly
  one deduplicated alert.

## 6. Files Added

- `aegis/observability/__init__.py`, `aegis/observability/log.py`,
  `aegis/observability/redact.py`, `aegis/observability/trace.py`,
  `aegis/observability/alert.py`
- `tests/test_observability.py` (drills OBS-D1…Dn, R-D1…Dn)
- `docs/specs/observability_contract_v1.md` (created after this proposal passes review)

## 7. Files Modified

- `config/settings.py` — logging/alert/health env (additive; defaults = today)
- `aegis/web/server.py` — request-log middleware, lifespan logs, health split (additive)
- `aegis/intel/engines.py` — structured engine timing records (additive)
- `aegis/conversation/__init__.py` — structured turn start/end/error records (additive)
- `web.py` — uvicorn log configuration (formatter only)

## 8. Files Unchanged

- **All frozen CR4 / CR4-B / CR4-C surfaces:** `aegis/conversation/plan.py`, plan API,
  `participants` surface, `remediation` surface, `aegis/web/driver.py` `persist` semantics,
  event taxonomy (`aegis/web/bus.py` `TYPE_BY_KIND` / `REGISTERED_NOT_EMITTED`),
  frontend (`aegis/web/static/**`), `aegis/artifacts/**`, `aegis/storage/**` (read-only
  consumption of lock state for health).
- `aegis/web/bus.py` `Metrics` — unchanged; `/api/metrics` already exists.

## 9. API Changes

- `GET /api/health`: **additive only** — existing keys intact (locked by existing tests).
- New: dependency/storage health surface (path decided at implementation; e.g.
  `GET /api/health/dependencies`) — passive/reported by default.
- **No new event kinds**, no new SSE types, no new REST endpoints that mutate state.

## 10. Database Changes

None. Observability is **not** another persistence system (OBS-7): no new stores, no session
event pollution, no changes to `data/`; the only optional durable artifact is a log file
(`AEGIS_LOG_FILE`) and optional alert-sink configuration.

## 11. Migration Strategy

No migration. Logging is added behind additive env config; default output is the existing
stdout/stderr stream with today's text formatting. Nothing to convert, no competing flow is
created (OBS-9).

## 12. Rollback Strategy

Set `AEGIS_LOG_FORMAT=text` (or unset), `AEGIS_ALERT_ROUTES=` (unset), `AEGIS_LOG_FILE=`
(unset) → prior behavior byte-identical (ui.* prints + bus metrics, no request logs beyond
today). Removing the middleware/module is a delete-only rollback.

## 13. Feature Flags

No product feature flags. Observability is configured via env (`AEGIS_LOG_*`,
`AEGIS_ALERT_*`, `AEGIS_HEALTH_*`); all default to today's behavior. No
`AEGIS_FEATURE_*` changes; flag-off/frozen behavior unchanged.

## 14. Performance Impact

- Non-blocking logging: `QueueHandler` + worker thread at INFO+; call sites fire-and-forget.
- Redaction is O(fields) per record; no network calls in the hot path.
- Request middleware adds O(1) per request; no body capture.
- No per-turn overhead beyond the existing atomic writes and counters.

## 15. Accessibility Impact

None — server-side observability only; the product UI is untouched.

## 16. Security Impact

- **Redaction is the security core** (R-1/R-2): secrets, credentials, tokens,
  `Authorization` headers, API keys, passwords, and session-sensitive payloads never enter
  logs; enforced at the logging boundary and drill-locked with seeded values.
- Health surfaces reveal only process/dependency state (storage lock ownership is already
  readable via the lock file; LLM reachability is already probed at boot); no internal
  config dump.
- Alert sinks never echo request payloads, finding bodies, or secret material.
- Log file permissions follow the process; default = stderr (no new file).

## 17. Testing Strategy

- **Conformance drills** (in `tests/test_observability.py`, locked in the contract): OBS-1
  machine-readable + correlated records; OBS-2 correlation propagation; OBS-3 health
  separation; OBS-4 error telemetry via existing semantics; OBS-5 alert dedup on seeded
  engine/turn-worker failures; OBS-6 non-blocking (log flood does not materially delay a
  request/turn); R-1/R-2 redaction (seeded secrets and session payloads provably absent).
- **Existing tests stay green** (additive health; bus metrics; feature-flag 404s; full
  pytest floor).
- **E2E/floor**: CR4-C 19/19, CR4-B 46/46, CR4 10/10, CR3 23/23, CR2 11/11, `node --check`
  clean — re-run after implementation.

## 18. Acceptance Criteria

Every requirement in `observability_contract_v1.md` (OBS-1…OBS-9, R-1…R-2) is locked by a
passing drill, the full regression floor is green, and the contract's acceptance audit +
gate freeze is recorded (PR-6 → FROZEN in `PRODUCT_READINESS.md` Appendix A).

## 19. Risks

| Risk | Mitigation |
|---|---|
| Redaction gap leaks a secret | Default-off logging + seeded-secret redaction drills + no body/payload capture |
| Log volume / alert storms | Dedup + rate-limit windows; alerting disabled unless configured |
| Logging slows requests/turns | Non-blocking handler; O(1) middleware; no capture of bodies/queries |
| Scope creep into frozen surfaces | Proposal boundaries + contract OBS-9; additive-only wiring; audit |
| Health becomes a flaky gate | Passive/reported dependency health by default; never gates `ok` |
| "Another persistence system" | OBS-7: no new stores; optional single log file only |

## 20. Alternatives Considered

- **Third-party logging/observability (structlog, OpenTelemetry, Sentry).** Rejected — the
  PR-4 precedent (stdlib-only, no new dependencies) holds; stdlib `logging` + a JSON formatter
  satisfies D-15.
- **Log to a database / add metric stores.** Rejected — OBS-7; observability must not become
  another persistence system; `/api/metrics` + bus counters already exist.
- **Full distributed tracing.** Rejected — D-15 scopes it to per-session trace context
  (reuse `Session`); no cross-process spans exist to justify a trace runtime.
- **Duplicate error reporting via new event kinds / a new execution path.** Rejected — errors
  must stay attributable to existing `assessment.failed` / `llm.error` semantics (OBS-4,
  OBS-7).
- **Health that fails when dependencies are down.** Rejected — would break offline-mock
  journeys and conflate process vs dependency health (OBS-3).

## 21. Apple Rule

1. **Why does this exist?** D-15 is the last P2 productionizer in the observability slice:
   today an operator cannot parse, correlate, or alert on AEGIS output, and secrets must be
   provably excluded once logging exists.
2. **What user problem does it solve?** Deployers/operators cannot diagnose engine or turn
   failures ("why did this finding appear") and cannot distinguish "server dead" from
   "dependency down".
3. **How does it fit the long-term vision?** It is the D-15 slice of Phase 6/7 product
   readiness on the road to private beta — observability before deployment (PR-8/PR-9).
4. **Why is this better than the alternatives?** Stdlib-only, additive, drill-locked,
   default-off-safe; the freeze discipline and floor are preserved (alternatives §20).
5. **How can we remove complexity instead of adding it?** Reuses the existing bus metrics,
   session context, event semantics, and PR-4 lock/health facts; adds one small module and
   additive wiring; no new stores, transports, or execution paths.

---

## Review Gate Record (PR-6)

**Status: PROPOSAL — AWAITING REVIEW (owner).** Per `10` §6 step 3, approval of this proposal
is the `approval` step; it does **not** authorize code changes. If approved, the scoped
deliverable **`docs/specs/observability_contract_v1.md`** is authored and audited
(0 gaps / 0 blockers) and **explicit implementation authorization** is recorded before any
code changes, following the PR-4 gate precedent.

| Decision | Status |
|---|---|
| Proposal review (§6b structure, §2–§21) | PENDING |
| Scope boundaries (no new capabilities, frozen surfaces untouched, additive-only, stdlib-only, default-off) | PENDING |
| Conformance requirement sketch (OBS-1…OBS-9, R-1…R-2) | PENDING |
| Contract authoring + audit (`observability_contract_v1.md`) | PENDING |
| Explicit implementation authorization | PENDING |
