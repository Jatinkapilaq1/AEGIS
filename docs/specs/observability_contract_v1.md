# Observability Contract v1 — Structured logging, correlation, health, redaction & alerting (PR-6)

> **Binding companion spec** for the Product Readiness gate **PR-6 (Observability, logging &
> alerting)**, per the approved `docs/proposals/PR6_Observability_Logging_Alerting.md` (proposal
> review PASS 2026-08-12, §21 Review Gate Record) and `docs/proposals/PRODUCT_READINESS.md`
> (Review Gate Record, 2026-08-11 — gate ordering: PR-4 → PR-6 → …). PR-6 retires debt item
> **D-15** (`06_TECHNICAL_DEBT.md`). The guarantees it pins — structured machine-readable logs
> (OBS-1), request/session correlation (OBS-2), health separation (OBS-3), error telemetry via
> existing semantics (OBS-4), deduplicated alert routing (OBS-5), non-blocking logging (OBS-6),
> no second execution/persistence system (OBS-7), scoped production config (OBS-8),
> compatibility + floor (OBS-9), and deterministic redaction (R-1, R-2) — **must** conform to
> this document.
>
> The existing contracts are untouched: `event_protocol_v1.md` (v1.0), `conversation_contract_v1.md`
> (v1.0), `investigation_contract_v1.md` (v1.0), `planning_contract_v1.md` (v1.0, frozen),
> `participant_contract_v1.md` (v1.0, frozen), `remediation_contract_v1.md` (v1.0, frozen),
> `storage_contract_v1.md` (v1.0, **frozen 2026-08-12**). PR-6 adds observability only; the
> CR4/CR4-B/CR4-C frozen surfaces are untouched.
>
> Version: **1.0** · Status: **CONTRACT AUDITED — 0 gaps / 0 blockers (2026-08-12); pending
> explicit implementation authorization** · Owner: AEGIS engineering · Product Bible refs:
> `10` §6b/§7 (perf budget), `26` §9 (conformance log), `06` D-15, `08` Phase 6 (data strategy),
> `21`/`23` (interaction principles — the product surface is untouched).

---

## 1. Purpose and rules

PR-6 exists because AEGIS is not yet operable/diagnosable: there is no structured, correlated,
durable log stream; no request logging; no engine/turn timing; health is process-liveness only;
and there is no provable redaction boundary (which becomes critical the moment logging exists,
because secrets such as `LLM_API_KEY` and `DVWA_PASS` live in process memory).

Absolute rules (approved with the PR-6 proposal, §20/§21):

1. **Observability only.** No new product capabilities, no user-facing feature, no changes to
   the frontend.
2. **Frozen surfaces untouched.** CR4 planning, CR4-B participants/delegation, CR4-C
   remediation, the event taxonomy (`aegis/web/bus.py` `TYPE_BY_KIND`/`REGISTERED_NOT_EMITTED`),
   `aegis/web/driver.py` `persist` semantics, `aegis/storage/**`, and `aegis/artifacts/**` are
   not modified. Observability is additive wiring in files listed in §14.
3. **No behavioral changes merely to generate telemetry.** Existing error/event semantics
   remain authoritative: `error` → `assessment.failed`, `llm {state:"error"}` → `llm.error`,
   `session.emit("error")`. Log records are a **projection** of those same events, never an
   independent trigger, never a second execution path.
4. **No second persistence/execution system.** Observability never mutates session state,
   never runs its own execution, never writes to the product data dirs, never adds event kinds.
5. **Secrets never enter logs.** Redaction is deterministic, applied at the logging boundary,
   and drill-locked (R-1/R-2).
6. **Default behavior is byte-identical.** With no PR-6 env config set, the UI surface and
   existing output are unchanged; `AEGIS_LOG_FORMAT=text` matches today's terminal style;
   alerting is off by default.
7. **Stdlib only.** `logging`, `contextvars`, `json`, `queue`, `threading`, `pathlib` —
   no new dependencies, no new transports, no new stores.

---

## 2. Current observability architecture (verified facts, 2026-08-12)

- **No `logging` usage anywhere in `aegis/`** (verified by grep). All text output goes through
  `aegis/ui.py` (`info`/`ok`/`warn`/`fail`/`promo`) → `print()` (ANSI, only when stdout is a
  TTY) + optional web-bus re-emit via `_web_emit`. No durable/machine-readable stream.
- **No request logging / no middleware.** `web.py` runs uvicorn with `log_level="warning"`
  (access logs off). `aegis/web/server.py` has no middleware, no `contextvars`, no
  `threading.local` (verified by grep). All REST endpoints are sync `def` (FastAPI threadpool).
- **Existing telemetry to build on (not duplicate):**
  - `aegis/web/bus.py` `Metrics` — in-memory counters (`events_projected`, `projected_bytes`,
    `sequence_gaps`, stream latency, SSE fallbacks, `turns_started`/`turns_completed`/
    `turns_errored`, turn latency, `compactions`) → `GET /api/metrics` (`bus.metrics.snapshot()`).
    Locked by `tests/test_bus.py`, `tests/test_sse.py::test_metrics_routes`,
    `tests/test_conversation.py::test_metrics_record_turns`.
  - `GET /api/health` — **process-liveness only**: `{ok: True, llm: provider, model,
    features{…}}`; never reflects dependency/storage state. Locked additive by
    `tests/test_health.py::test_health_features_additive`, `tests/test_workspace_api.py`,
    `tests/test_plan_api.py`, `tests/test_participants.py`.
  - Error semantics: TurnWorker `_process` (`aegis/conversation/__init__.py`) catches
    exceptions → `session.emit("error", …)` + `llm {state:"error"}` + `record_turn_error()`.
  - Engine failures (`aegis/intel/engines.py` `_run`) → `ui.warn` only; **no timing, no
    structured failure record**. LLM failures (`aegis/reasoning/llm.py`) → `ui.warn` + mock.
- **Seams that exist and are verified (audit, §16):** `aegis.storage.live_owner(data_root)`
  (read-only lock-owner probe), `settings.PATHS` engine binaries + `_tool()` existence checks,
  `llm._server_reachable` probe, `settings.*` env parsing (`os.getenv("AEGIS_*")` + `load_dotenv`),
  SSE stream endpoint is a `StreamingResponse` (middleware must not buffer), Python 3.12 venv
  (stdlib `contextvars`; Starlette threadpool propagates context via `anyio.to_thread`).

---

## 3. OBS-1 — Structured logging (machine-readable, consistently correlated)

- **Guarantee:** every record emitted by the `aegis` logging subsystem is machine-readable
  (one JSON object per line) and uses a fixed schema with stable event names.
- **Mechanism:** stdlib `logging`; a single formatter per format. `AEGIS_LOG_FORMAT=json`
  → JSON formatter; `text` (default) → the same fields as a flat `key=value` line (readable,
  still parseable, still correlated). All records flow through a `logging.handlers.QueueHandler`
  (non-blocking, OBS-6) to a worker thread that writes to stderr (default) or `AEGIS_LOG_FILE`.
- **Exact JSON schema** (one object per line; every key present on every record):
  ```
  {
    "ts":         "2026-08-12T10:00:00.123Z",   // ISO-8601 UTC, milliseconds
    "level":      "INFO",                        // DEBUG|INFO|WARNING|ERROR|CRITICAL
    "logger":     "aegis.intel.engines",         // __name__ of the emitting module
    "msg":        "engine completed",            // STATIC template; never interpolated
    "request_id": "req-9f3c…",                   // present on request-scoped records (OBS-2)
    "session_id": "cr4bagents",                  // present when a session is in scope (OBS-2)
    "event":      "engine.completed",            // stable taxonomy name (below)
    "fields":     { … }                          // dynamic values only (flat or shallow-nested)
  }
  ```
- **Event taxonomy** (the `event` values PR-6 may emit — a closed set):
  `server.started`, `server.stopped`, `storage.lock.acquired`, `storage.lock.released`,
  `storage.lock.refused`, `request.started`, `request.completed`, `engine.started`,
  `engine.completed`, `engine.failed`, `turn.started`, `turn.completed`, `turn.error`,
  `llm.failed`, `config.invalid` (config fallback, OBS-8), `alert.fired` (OBS-5).
  Adding an event is a contract amendment — never an implementation decision.
- **Discipline:** `msg` is a static template; all dynamic values live in `fields`. No freeform
  string concatenation into `msg`. `fields` is redacted (R-1) at the formatter boundary.
- **Drill OBS-D1:** with `AEGIS_LOG_FORMAT=json`, emit ≥1 record per taxonomy event; assert each
  parses as exactly one JSON object, has every schema key, `msg` matches the static template,
  and dynamic values appear only in `fields`.

## 4. OBS-2 — Correlation / trace context

- **Guarantee:** every request-scoped record carries the same `request_id`; every record with a
  session in scope carries `session_id`; records of one logical operation are linkable.
- **Mechanism:** `aegis/observability/trace.py` using **stdlib `contextvars`** (thread-safe and
  propagated into FastAPI's sync-handler threadpool by Starlette's `anyio.to_thread`, which
  copies the current context). A **pure-ASGI middleware** (custom class, not
  `BaseHTTPMiddleware`, so the SSE `StreamingResponse` body is never buffered or consumed):
  at request start assigns `request_id = "req-" + uuid4().hex`, sets it into the context, emits
  `request.started`; after the response is sent emits `request.completed` with `status` and
  `duration_ms`. Route handlers resolving a `{sid}` path parameter (e.g.
  `/api/sessions/{sid}/events`) set `session_id` in the context so downstream records carry it.
- **Rules:** `request_id` — one per HTTP request, regenerated per request; `session_id` — set
  wherever a `Session` object or `{sid}` route param is in scope (TurnWorker records always
  carry it). Records without a session or request keep `""` (key still present, schema fixed).
- **Drill OBS-D2:** fire one HTTP request; assert exactly one `request.completed` per request
  and that every record emitted during the request shares its `request_id`. Drive one turn;
  assert `turn.started`/`turn.completed`/`turn.error` all carry the correct `session_id`.

## 5. OBS-3 — Health separation (process vs dependency/storage)

- **Guarantee:** `GET /api/health` remains **process-liveness and additive** — `ok: True` with
  every existing key intact (`llm`, `model`, `features{…}`). Dependency/storage state is
  reported on a **separate read-only surface** and **never gates `ok`**.
- **Mechanism:** `GET /api/health` unchanged (no new keys required; none added unless an
  amendment approves it). New `GET /api/health/dependencies`:
  ```
  {
    "process":  {"ok": true, "uptime_s": 123.4, "pid": 12345},
    "storage":  {"writable": true, "lock_owner": {"pid":…, "host":…, "started_at":…} | null,
                 "sessions_ok": true, "artifacts_ok": true},
    "llm":      {"provider": "ollama", "reachable": true, "model_ok": true},
    "engines":  {"httpx": true, "ffuf": true, "sqlmap": true, "nuclei": false},
    "reported_at": "2026-08-12T10:00:00.123Z"
  }
  ```
  - `storage.writable`: the data dir is writable (probe) and `live_owner(settings.DATA_DIR)`
    (read-only, `aegis/storage/__init__.py`) reflects the current owner or None.
  - `llm`: `llm._server_reachable` probe (read-only, existing seam); passive — a false value is
    **reported**, never fatal, and never changes `/api/health` `ok`.
  - `engines`: `settings.PATHS["httpx"/"ffuf"/"sqlmap"/"nuclei"].exists()` (existing check in
    `engines.py`). Missing binaries are reported `false` — this is the E2E offline reality.
  - No body capture, no secret material (R-1/R-2). The endpoint is read-only.
- **Drill OBS-D3:** `tests/test_health.py::test_health_features_additive` passes unchanged;
  `GET /api/health/dependencies` returns the schema; a deliberately missing engine binary is
  reported `false` while `/api/health` still returns `ok: True`.

## 6. OBS-4 — Error telemetry + timing records (existing semantics)

- **Guarantee:** engine/scanner failures and turn-worker failures produce structured records
  attributable to the **existing** `assessment.failed` / `llm.error` / `session.emit("error")`
  semantics. No new event kinds; no new execution path.
- **Mechanism:**
  - `aegis/intel/engines.py` `_run`: record start/end around each engine invocation.
    `engine.started` fields `{engine, cmd}` (binary basename only). `engine.completed` fields
    `{engine, exit_code, duration_ms, findings}` (`findings` = count, never contents).
    `engine.failed` fields `{engine, exit_code|null, duration_ms, error}` (error = redacted
    exception message) on `TimeoutExpired`/`OSError`/non-zero exit. The existing `ui.warn` and
    `_record_status` behavior is **unchanged**.
  - `aegis/conversation/__init__.py` TurnWorker `_process`: `turn.started` fields
    `{session_id, intent, author}` after the gate wait; `turn.completed` fields
    `{session_id, duration_ms}` on success; `turn.error` fields `{session_id, error}` in the
    existing `except Exception` block and on cancel — mirroring the existing `llm.error` event
    and `record_turn_error()` counter (OBS-1 taxonomy; `session_id` per OBS-2).
  - `aegis/reasoning/llm.py`: `llm.failed` on the existing LLM fallback path (fields
    `{provider, model}`; never the error body's request content).
- **Drill OBS-D4:** seed an engine failure (missing/pointed-to-nonexistent binary) → exactly one
  `engine.failed` with the schema; seed a turn exception → exactly one `turn.error`; assert
  `TYPE_BY_KIND`/`REGISTERED_NOT_EMITTED` in `aegis/web/bus.py` are byte-identical and the
  session log still carries the authoritative `error`/`llm.error` events.

## 7. OBS-5 — Alert routing (actionable, deduplicated, default-off)

- **Guarantee:** alerting fires only on defined conditions, deduplicated and rate-limited; it
  never forwards every error; it is **disabled unless configured**.
- **Mechanism:** `aegis/observability/alert.py` subscribes to the **structured log stream**
  (a dedicated handler feeding an in-process evaluator) — the same records as OBS-4, never a
  second execution path. Conditions (closed set): `engine.failed`, `turn.error`,
  `storage.lock.refused`, `health.dependency_down` (a dependency reported down on two
  consecutive probes).
- **Precise dedup/rate-limit:** dedup key `= condition | session_id | engine` (empty segments
  collapse). Within the rate-limit window (default `AEGIS_ALERT_WINDOW_S=60`, env), repeat
  occurrences of the same key increment `count` and are **not** re-fired. On first occurrence
  after the window, an alert fires and a new window starts. Window `0` disables the window
  (each occurrence fires).
- **Alert record schema** (emitted as an `alert.fired` log record and to sinks):
  ```
  { "ts": ISO, "alert": "engine.failed", "dedup_key": "engine.failed|cr4bagents|sqlmap",
    "count": 3, "window_s": 60, "session_id": "cr4bagents", "request_id": "…", "fields": {…} }
  ```
- **Sinks:** `console` always available. `AEGIS_ALERT_ROUTES` (comma-separated sink names;
  unset → alerting disabled) extends sinks; an unknown sink name is a `config.invalid` record
  and is ignored — it never crashes or blocks the process. Sinks never echo request payloads,
  finding bodies, evidence, chat/LLM content, or secret material (R-1/R-2).
- **Drill OBS-D5:** 3 identical engine failures inside one window → exactly 1 `alert.fired`
  (count 3); 2 turn errors on different sessions → 2 alerts; window `0` → every occurrence
  fires; `AEGIS_ALERT_ROUTES` unset → zero alerts despite failures.

## 8. OBS-6 — Non-blocking (measurable)

- **Guarantee (measurable):** logging must not materially block request/turn execution.
- **Mechanism:** every `logger.*` call in the hot path only **enqueues** into an unbounded
  in-process queue (`queue.SimpleQueue` via `logging.handlers.QueueHandler`); the sink worker
  thread performs all I/O. No call site flushes, syncs, opens a file, or formats to a blocking
  sink. `request_id`/`session_id` read via `contextvars` (O(1), no locks).
- **Budget:** with the sink worker thread **suspended**, a thread emitting 1,000 records
  completes (enqueue-only) in **< 100 ms**; a synthetic turn instrumented with 1,000 log
  records completes within **5 ms** total added wall-time vs. a no-logging control. Budgets are
  per-operation and measured in-process with generous CI headroom.
- **Drill OBS-D6:** the two budget measurements above pass on this machine; the queue handler
  never raises/blocked under saturation during the drill.

## 9. OBS-7 — No parallel execution / not another persistence system

- **Guarantee:** observability consumes existing events/session state and is read-only w.r.t.
  product state; it never adds a second execution system or a second store.
- **Mechanism:** the module never mutates `Session`, `REGISTRY`, `artifact_registry`, or bus
  state; never spawns execution; never adds event kinds; never writes under `DATA_DIR`
  (sessions/artifacts/reports untouched). The only durable artifacts are an optional log file
  (`AEGIS_LOG_FILE`, located outside `DATA_DIR` by contract) and configured alert sinks. With
  no log file configured, logging creates **no durable artifacts at all**.
- **Drill OBS-D7:** a full request + turn under logging — (a) snapshot `DATA_DIR` tree before
  and after with no session activity → identical; (b) bus taxonomy byte-identical (static
  check); (c) session event log gains only the pre-existing `error`/`llm.error`/conversation
  semantics, never `obs.*`/`telemetry.*`.

## 10. OBS-8 — Production configuration (explicit, scoped, documented)

- **Guarantee:** all PR-6 configuration is env-scoped, additive, default-compatible, validated
  leniently (invalid → `config.invalid` warning + safe default; the process still starts), and
  documented here and in `config/settings.py`.
- **Env surface** (all optional):
  | Env | Default | Effect |
  |---|---|---|
  | `AEGIS_LOG_LEVEL` | `INFO` | `DEBUG\|INFO\|WARNING\|ERROR`; filters emitted records |
  | `AEGIS_LOG_FORMAT` | `text` | `text` (today's terminal style) \| `json` (OBS-1 schema) |
  | `AEGIS_LOG_FILE` | unset → stderr | path outside `DATA_DIR` for the sink |
  | `AEGIS_ALERT_ROUTES` | unset → alerting off | comma-separated sink names (OBS-5) |
  | `AEGIS_ALERT_WINDOW_S` | `60` | rate-limit window (OBS-5); `0` disables |
  | `AEGIS_HEALTH_DEPS` | unset → passive | opt-in: dependency surface still separate; never gates `ok` |
- **Drill OBS-D8:** each env var is honored (`json` emits JSON; `file` sinks to the file; bad
  value → `config.invalid` record + default used + process starts); no unset config changes
  any observable behavior beyond today.

## 11. OBS-9 — Compatibility, flag-off, floor

- **Guarantee:** PR-6 lands with the default behavior byte-identical and the full regression
  floor green.
- **Regression gates (exact):** `pytest tests -q` **308/308**; CR4-C journey **19/19**;
  CR4-B journey **46/46**; CR4 plan smoke **10/10**; CR3 journey **23/23**; CR2 journey **11/11**;
  `node --check` clean across `.tmp/e2e/*.mjs`. Additionally green and unchanged:
  `tests/test_health.py`, `tests/test_workspace_api.py`, `tests/test_sse.py::test_metrics_routes`,
  `tests/test_bus.py`, `tests/test_conversation.py::test_metrics_record_turns`,
  `tests/test_plan_api.py`, `tests/test_participants.py`.
- **Frozen-surface static checks:** zero diff in `aegis/conversation/plan.py`, the participants
  surface, the remediation surface, `aegis/web/bus.py` (taxonomy + Metrics), `aegis/web/driver.py`
  `persist`, `aegis/storage/**`, `aegis/artifacts/**`, and `aegis/web/static/**`.
- **Default behavior:** with no PR-6 env set, `AEGIS_LOG_FORMAT=text` and alerting off — the
  product UI, session events, `/api/health`, `/api/metrics`, and the E2E journeys behave
  exactly as today. `ui.*` behavior is unchanged; new structured records are additive output
  that does not alter the UI surface.

## 12. R-1 — Redaction (secrets, credentials, tokens)

- **Guarantee:** secrets, credentials, tokens, and other protected values **never appear** in
  any log record, `msg`, `fields`, alert, or exception text.
- **Deterministic mechanism:** a `Redactor` applied to every record at the formatter boundary
  and to every alert/`error` string (including `str(exc)` from OBS-4, which may embed request
  data). Fixed mask `"***"`; redaction is **idempotent**.
  - **Deny-list of field keys** (masked regardless of value, case-insensitive): `authorization`,
    `api_key`, `apikey`, `token`, `access_token`, `secret`, `password`, `pass`, `passwd`,
    `pwd`, `cookie`, `session_key`, `x_api_key`, `x_auth_token`.
  - **Value patterns** (masked wherever they appear, in `msg` and `fields`, nested to depth 8):
    `Bearer <value>`, `Authorization: <value>`, `sk-…` provider keys, `AEGIS_LLM_API_KEY=…`,
    `AEGIS_DVWA_PASS=…` env-dump strings.
  - Recursion depth limit 8 for nested `fields`; anything deeper is masked wholesale.
- **Drill R-D1 (deterministic):** set in-process `settings.LLM_API_KEY="sk-SECRETVALUE123"`,
  `settings.DVWA_PASS="password"`; emit records whose `fields` contain them directly and
  nested (`{"config": {"LLM_API_KEY": "sk-SECRETVALUE123", "dvwa": {"pass": "password"}}}`)
  and whose `msg`/`error` contains `Authorization: Bearer sk-SECRETVALUE123`; assert the
  emitted record contains `"***"` and **does not contain the raw secret bytes**. Run twice —
  identical output (idempotent).

## 13. R-2 — Session-sensitive data

- **Guarantee:** session-sensitive content is not logged by default — only identifiers and
  non-sensitive summaries.
- **Allowed fields:** `session_id`, `target_host` (hostname only, **no path/query**),
  `findings_count`, `engine` (basename), `duration_ms`, `exit_code`, `intent`, `author`,
  `status`. **Never logged:** full target URLs with query strings, finding `name`/`evidence`/
  `info` bodies, evidence payloads, attack-graph data, chat/LLM prompt or response content,
  artifact payloads, participant registry internals, remediation work-item content.
- Content logging is a **future contract amendment only** — never an implementation decision.
- **Drill R-D2:** run a seeded session with findings/evidence; assert no log record contains a
  finding `name`/`evidence` string or a target URL with query — only `target_host`/
  `findings_count`.

## 14. Conformance (required tests) — locked by the drills

| Requirement | Locked by |
|---|---|
| OBS-1 structured logging + schema + taxonomy | OBS-D1 |
| OBS-2 correlation (`request_id`, `session_id`) | OBS-D2 |
| OBS-3 health separation (process vs dependency/storage) | OBS-D3 + `tests/test_health.py` |
| OBS-4 error telemetry via existing semantics + timing records | OBS-D4 |
| OBS-5 alert dedup / rate limit / default-off | OBS-D5 |
| OBS-6 non-blocking (measurable budgets) | OBS-D6 |
| OBS-7 no parallel execution / no second persistence | OBS-D7 |
| OBS-8 scoped config + lenient validation | OBS-D8 |
| OBS-9 compatibility, flag-off, floor | full regression floor + static frozen-surface checks |
| R-1 deterministic secret redaction | R-D1 |
| R-2 session-sensitive data policy | R-D2 |

Drills live in `tests/test_observability.py`. The existing health/metrics/floor tests are the
compatibility lock.

## 15. Non-goals and bounds

- **No frontend or product-surface change** (no UI telemetry channel; the client "clean page"
  checks remain read-only E2E assertions).
- **No new event kinds** (event protocol v1 taxonomy is authoritative).
- **No new stores, no DB, no transport** — logging is stdlib, single-process, one optional log
  file; `/api/metrics` and bus `Metrics` remain the counters.
- **No distributed tracing / spans** — D-15 scopes to per-session context; no cross-process
  runtime is justified.
- **No alert delivery integrations** (webhook/email/etc.) in PR-6 — sinks are in-process
  (`console`), configured routes are an extension point for a later amendment.
- **No hard config validation** (that is PR-3) — invalid PR-6 config falls back safely.
- **State/performance cost:** O(1) enqueue per record; redaction O(fields); middleware O(1);
  an optional log file when configured. No per-turn overhead beyond existing atomic writes and
  counters.

## 16. Contract audit (2026-08-12) — seam verification, 0 gaps / 0 blockers

Every seam the contract requires was verified against the current source:

| # | Contract assumption | Verified seam in source | Result |
|---|---|---|---|
| 1 | `aegis` has no `logging`/middleware today (clean additive seams) | grep: no `logging`, `middleware`, `contextvars`, `threading.local` in `aegis/` | PASS |
| 2 | `config/settings.py` reads `AEGIS_*` env via `os.getenv` + `load_dotenv`; `DATA_DIR` from PR-4 | `settings.py` lines 7, 32–50, 58–85 | PASS |
| 3 | FastAPI app + lifespan + sync `def` endpoints (threadpool) + SSE `StreamingResponse` | `server.py` `_lifespan` (35–44), `app` (47), sync `def` endpoints, `/events/stream` returns `StreamingResponse` | PASS |
| 4 | `/api/health` additive contract; tests exist | `server.py` 161–169; `tests/test_health.py`, `test_workspace_api.py`, `test_plan_api.py`, `test_participants.py` | PASS |
| 5 | `/api/metrics` + bus `Metrics` exist (reuse, don't duplicate) | `bus.py` `Metrics`/`snapshot()` (93–196), `server.py` 172–181; tests in `test_bus.py`, `test_sse.py`, `test_conversation.py` | PASS |
| 6 | TurnWorker error path is the authoritative `error`/`llm.error` seam | `conversation/__init__.py` `_process` except block (136–140), cancel (122–127, 153–157); `record_turn_*` counters | PASS |
| 7 | Engine `_run` seam for timing records (start/end/duration/exit) | `intel/engines.py` `_run` (15–24) wraps each engine; `_record_status`; `_tool()` + `settings.PATHS` | PASS |
| 8 | LLM dependency probe + redaction source exists | `reasoning/llm.py` `_server_reachable` (49–61), `LLM._probe`, `Authorization: Bearer` (26) | PASS |
| 9 | Storage health readable without mutating (lock owner) | `storage/__init__.py` `live_owner(data_root)` (83–88), `lock_path` (72) | PASS |
| 10 | `contextvars` available and propagated into sync handlers | Python 3.12 venv (stdlib); Starlette sync-handler threadpool runs via `anyio.to_thread` which copies the current context | PASS |
| 11 | No contract assumption the architecture cannot support | none found — the two subtle points (SSE streaming middleware, threadpool context) are explicitly designed for in §4; everything else is additive | PASS |
| 12 | Floor tests exist and are the compatibility lock | 308/308 current pytest floor; journeys 19/19/46/46/10/10/23/23/11/11; `node --check` | PASS |

**Contract audit result: 0 gaps / 0 blockers (2026-08-12).** Every proposed seam exists; no
unsupported assumption; the SSE-buffering and threadpool-context constraints are handled by
the contract (pure-ASGI middleware, stdlib `contextvars`), not designed around.

---

## Appendix A — Audit index (PR-6 proposal → contract)

| Proposal requirement | Answered in | Conformance |
|---|---|---|
| Structured logging (D-15) | §3 (OBS-1) | OBS-D1 |
| Request/session tracing | §4 (OBS-2) | OBS-D2 |
| Health distinguishes process vs dependency/storage | §5 (OBS-3) | OBS-D3 |
| Error telemetry (engine/scanner + turn-worker) | §6 (OBS-4) | OBS-D4 |
| Alerting actionable, deduplicated, seeded-failure fired | §7 (OBS-5) | OBS-D5 |
| Non-blocking logging | §8 (OBS-6) | OBS-D6 |
| Not another persistence/execution system | §9 (OBS-7) | OBS-D7 |
| Production config explicit, scoped, documented | §10 (OBS-8) | OBS-D8 |
| Compatibility + floor + frozen surfaces | §11 (OBS-9) | floor + static checks |
| Redaction (LLM_API_KEY, DVWA_USER/PASS, session-sensitive) | §12/§13 (R-1/R-2) | R-D1, R-D2 |
| Stdlib only, no new deps/endpoints/event kinds | §1 rule 7, §15 | audit |

**Sign-off:**

| Item | Result |
|---|---|
| Proposal review (`PR6_Observability_Logging_Alerting.md`, §21) | **PASS (2026-08-12)** — approved by owner |
| Contract audit (§16 + Appendix A) — every item answered | **PASS — 0 gaps / 0 blockers (2026-08-12)** — seams verified against source; SSE/threadpool constraints designed into the contract |
| Explicit implementation authorization (scoped to this contract) | **PASS (2026-08-12)** — authorized; `aegis/observability/` and the §14 wiring landed |
| Acceptance audit after implementation (drills + floor) | **PASS (2026-08-13)** — OBS-1…OBS-9 + R-1/R-2 verified against evidence: 23 drills green; pytest **331/331** (308 accepted floor — byte-identical file set — + 23 drills); §11 named tests 59/59; OBS-D6 turn budget **1.7 ms added < 5 ms**; node --check clean; frozen surfaces untouched (timestamps predate PR-6); two non-blocking observations — `health.dependency_down` firing path (2 consecutive probes) verified in source, its passive/off default drill-locked by OBS-D3 and the window-bucket mechanism by OBS-D5; `alert.fired` in OBS-D1 is emitted via the manual emit path (schema-only), the real alerting path is OBS-D5-locked |
| PR-6 gate freeze (`PRODUCT_READINESS.md` Appendix A) | **FROZEN (2026-08-13)** |
