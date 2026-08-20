# CR1 — Live Intelligence Streaming

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved.
> Product Bible refs: `22` CR1, `10` §6a/§6b, `16` §3, `23` §2 M4, `25` §3 (latency).

---

## 0. Binding amendments (approved with the proposal)

The proposal is approved with **five mandatory engineering amendments** and one additional
architecture requirement. They are not feature additions — they are constraints. The
protocol specification lives in `docs/specs/event_protocol_v1.md`.

1. **Event Protocol v1 (`aegis.events.v1`)** — never stream anonymous payloads. Every
   streamed message follows the versioned envelope `{protocol, event_id, session_id,
   timestamp, sequence, type, stage, payload}`. Future `aegis.events.v2` must not break
   v1 clients.
2. **Event Taxonomy registry** — event names are never invented during implementation.
   A documented registry (the seed taxonomy from the amendment + CR1-deliverable types)
   is the nervous system of AEGIS; future agents subscribe to it.
3. **Event Recording readiness** — every envelope is self-contained so events can be
   persisted later (timeline playback, audit logs, report reconstruction, debugging,
   multi-agent sync) **without a protocol change**. Journal format is specified in the
   protocol doc; persistence is not implemented in CR1.
4. **Observability** — developer metrics (event latency, dropped events, reconnect count,
   fallback count, average stream duration, events per assessment, average event size)
   exposed via an additive `/api/metrics` + client beacon. If we can't measure it, we
   can't optimize it.
5. **Never-fake streaming (engineering rule)** — streaming must never pretend. If nothing
   is happening, nothing streams. No fabricated `Thinking... / Analyzing... /
   Processing...` frames. The bus projects only real session events; taxonomy types like
   `llm.*`/`thinking.*` are registered but **not emitted** until real work produces them.

**Architecture requirement:** introduce the internal concept
`Event Producer → Event Bus → Transport → Client` (instead of `driver.py → SSE`). The
transport becomes replaceable (future WebSockets, browser extension, desktop, mobile,
CLI all subscribe to the same bus). CR1 implements the bus with SSE as its first transport.

**CR1 deliverable expectations** — users notice exactly three things: (1) assessments feel
*alive*, not faster; (2) the interface updates continuously — never refreshes, jumps, or
reloads; (3) nothing else changes. If users notice anything beyond the streaming
experience, we changed too much.

**CR1 exit criteria** — complete only when all of these hold: existing users use AEGIS
exactly as before · SSE disabled with one configuration flag · polling remains a reliable
fallback · protocol versioned and documented · taxonomy documented · transport abstracted
behind an event bus · events persistable in the future without protocol changes ·
developer metrics available · all existing functionality passes regression · minimal
pytest scaffolding in place · Product Bible updated with final decisions and justified
deviations.

**Engineering philosophy for every release:** *Build for CR4 while implementing CR1* —
every decision today makes future capabilities (conversation, artifacts, multi-agent,
extension, cloud) easier, not harder. No rewrites; carefully layered capabilities.

---

## 1. Capability Name

**CR1 — Live Intelligence Streaming.** Server-Sent Events (SSE) as an additive transport
that makes assessment progress stream live, behind a feature flag, over a versioned event
protocol on an event bus.

> Users should feel: **"This product is alive."**

## 2. Purpose

Introduce SSE as an additive, flag-gated transport for session events, replacing the
650 ms polling loop as the *preferred* path while keeping polling as the automatic
fallback — delivered as **Event Producer → Event Bus → Transport → Client**. This is the
substrate of the conversation engine (`16` §3) and retires debt **D-16** (polling → SSE)
without touching the session engine.

## 3. User Value

- Assessment progress appears **live** — no up-to-650 ms lag, no refresh, no constant
  requests. The moment an engine finishes a stage, the line appears.
- The conversation stays **responsive** under load; the browser stops hammering the API.
- **Nothing changes visually** and **nothing breaks**: the same events, the same
  rendering, the same terminal handling — and if the stream ever fails, the dashboard
  silently returns to today's polling behavior.
- Experience invariant #2 (`23` §9): "waiting is watching" — live streaming is the
  mechanism that makes watching real.

## 4. Current Architecture

- **Server run:** `web.py` → `uvicorn.run("aegis.web.server:app", 127.0.0.1:8000)`,
  single worker, FastAPI with **synchronous** handlers.
- **Event source (producer seam):** the agent emits via the `ui` module
  (`aegis/ui.py` → `_emit/_emit_data/_ask`), which the web driver hooks with
  `ui.attach(self.emit, self.ask, self.emit_data)`. Emits land in
  `aegis/web/driver.py` `Session._append()` as `{kind, text, ts}` (plus `prompt` with
  `default`/`answered`, and `data:{kind}` variants), under a `threading.Condition`
  (`cond.notify_all`). Kinds in the wild: `header, info, ok, warn, fail, promo, banner,
  prompt, done, error, data:findings, data:attack, data:risk, data:narrative,
  data:report`. Events capped at 4000 (trimmed to last 2000).
- **Polling endpoint:** `GET /api/sessions/{sid}/events?since=N`
  (`aegis/web/server.py:104`) → `Session.snapshot(since)` →
  `{state, error, report, data (minus findings_raw), events[since:], next}`.
- **Frontend transport:** `poll()` in `aegis/web/static/index.html:854-890` — every
  650 ms while running; `state.since = snap.next`; `handleEvent(ev, snap.data)` renders
  (stages via `header`, lines via `info/ok/warn/fail/promo`, prompts, and `data:*` panels
  guarded by `state.rendered.*`); terminal on `done`/`error`; `pollFails > 20` → "Lost
  connection to the AEGIS backend while scanning." A `state.gen` guard discards stale
  responses after session switch.
- **Config:** `config/settings.py` is env-driven (`os.getenv`, loaded via `.env`). No
  feature-flag precedent exists yet — `AEGIS_FEATURE_SSE` introduces the pattern.
- **Persistence:** JSON files `data/sessions/{sid}.json`; no database.

## 5. Proposed Architecture

**Event Producer → Event Bus → Transport → Client** (the amendment's required shape):

- **Producer:** the existing `ui.attach` seam is the producer boundary. The agent's
  `ui.*` calls remain the sole source of events (no engine changes). The bus **projects**
  the session's event log into protocol envelopes.
- **Event Bus** (`aegis/web/bus.py`): the transport-agnostic middle layer. It
  - maintains the **taxonomy registry** (`type` names, `stage` vocabulary, `kind → type`
    mapping) and the envelope builder (`protocol: "aegis.events.v1"`),
  - exposes `bus.next(sid, after_index) -> (envelopes, next_index)` — projects
    `session.events[after_index:]` into v1 envelopes (1:1, sequence == event index),
    reflecting current state (e.g. `prompt.answered`),
  - records **developer metrics** (event counts, sizes, sequence gaps, latency samples,
    stream lifecycle),
  - is transport-agnostic: SSE today; WebSocket/extension/CLI read the same `bus.next`
    later (Build for CR4).
- **Transport:** `GET /api/sessions/{sid}/events/stream` (SSE). A thin
  `StreamingResponse` generator loops `bus.next(...)` every 0.25 s, emits frames
  (`id:` = sequence, `event:`/`data:` JSON envelope), sends `: ping` keepalives after
  15 s idle, and closes on terminal with a final `done`/`error` named frame. Honors
  `since` query and `Last-Event-ID` (EventSource auto-reconnect). **Feature-gated:** 404
  when `AEGIS_FEATURE_SSE` is off.
- **Client:** the dashboard's new `stream()` transport (EventSource) selects when
  `features.sse` and `EventSource` exist and `?sse=1`/not `?sse=0`; translates envelopes
  back to the legacy `{kind,...}` shape and reuses the **existing** `handleEvent` +
  `state.rendered.*` guards (identical rendering); dedupes by sequence; falls back to the
  **untouched** `poll()` automatically on hard failure/timeout. `poll()` stays as the
  fallback path and for session resume replay.
- **Observability:** `GET /api/metrics` (server/bus) + `POST /api/metrics/client`
  (fire-and-forget beacon for fallback counts).

```
Agent (ui.*) ──Producer seam──► Session events ──► Event Bus (project → envelope v1, metrics)
                                                       │
                          Transport ──SSE today──► Browser stream() ──► handleEvent (shared)
                          (WebSocket/extension/CLI = same bus.next later)
```

### Amendment compliance mapping

| Amendment | Where satisfied |
|---|---|
| 1 Protocol v1 envelope | `bus.py` envelope builder; `docs/specs/event_protocol_v1.md` |
| 2 Taxonomy registry | `bus.py` registry; spec §3; emitted types limited to the registry |
| 3 Recording readiness | self-contained envelopes; spec §4 journal format (not implemented in CR1) |
| 4 Observability | bus metrics + `/api/metrics` + client beacon |
| 5 Never-fake streaming | projection maps only real events; `llm.*`/`thinking.*` registered, not emitted |
| Bus architecture | `aegis/web/bus.py`; SSE is one transport |

## 6. Files Added

| File | Purpose |
|---|---|
| `aegis/web/bus.py` | Event bus: taxonomy registry, envelope builder/projection, metrics |
| `docs/specs/event_protocol_v1.md` | Versioned protocol + taxonomy + journal format + rules |
| `tests/conftest.py` | pytest scaffolding (in-process app + TestClient) — R1 precursor sub-step |
| `tests/test_bus.py` | envelope/projection/taxonomy/metrics tests |
| `tests/test_sse.py` | SSE route unit + integration tests |
| `tests/test_health.py` | additive `features` field present |

## 7. Files Modified

| File | Change |
|---|---|
| `aegis/web/server.py` | Add stream route + `/api/metrics` + `/api/metrics/client` + `features` on `/api/health` |
| `aegis/web/static/index.html` | Add `stream()` transport; select/fallback logic + client beacon; `poll()` untouched |
| `config/settings.py` | Add `FEATURE_SSE` |
| `.env.example` | Document `AEGIS_FEATURE_SSE` |
| `requirements.txt` | Add `pytest`, `httpx` (test-only deps, R1 precursor) |
| `J:\AEGIS\.tmp\e2e\e2e.mjs` | **Additive** SSE-path checks after classic checks (see §17) |

## 8. Files Unchanged

`aegis/web/driver.py` (Session/Registry — the backbone; the bus reads it, nothing rewrites
it), `aegis/agent.py`, `aegis/ui.py`, all of `aegis/intel/`, `aegis/reasoning/`,
`aegis/reporting/`, `aegis/compliance/`, `aegis/fixes/`, `aegis/promo/`, `phishguard/`,
`main.py`, `web.py`, `data/`, `reports/` format generation, and **all 11 existing routes
and their payloads**.

## 9. API Changes

- **Add:** `GET /api/sessions/{sid}/events/stream` — `text/event-stream`, v1 envelopes;
  404 when the flag is off. Same data the polling endpoint already serves.
- **Add:** `GET /api/metrics` — developer metrics (bus + streams).
- **Add:** `POST /api/metrics/client` — fire-and-forget client beacon (fallback counts).
- **Add:** `features.sse` on `GET /api/health` (additive; existing fields intact).
- **No existing route or payload changes** (route manifest diff in acceptance).

## 10. Database Changes

**None.** Persistence is JSON files (`data/sessions/*.json`), written only by
`driver.py` on terminal state — untouched. No schema change. Event **recording** (event
sourcing journal) is designed for (spec §4) but intentionally not implemented in CR1.

## 11. Migration Strategy

- Additive and invisible: the transport swaps behind the scenes; there is no UI change, so
  there is no user migration step.
- Flag default **on** — users immediately experience live streaming.
- **Replace, Don't Accumulate** (`10` §6c): the 650 ms polling *loop* is the flow being
  replaced. Polling is **not** kept as a competing path — it survives only as the
  designated resilience fallback (the documented reason, not a duplicate entry point). No
  UI entry points are added or duplicated.

## 12. Rollback Strategy

- **Single configuration change:** set `AEGIS_FEATURE_SSE=false` in `.env` → the stream
  route returns 404 and the frontend uses `poll()` exclusively. Exact prior behavior.
- Per-session escape hatch for testing: `?sse=0` forces polling for that page load.
- No deploy, no code revert; E2E re-runs green on the flag-off path to prove rollback.

## 13. Feature Flags

- `AEGIS_FEATURE_SSE` (env, default `true`). Off → stream route 404s; frontend polls.
- URL overrides for testing/E2E: `?sse=1` (force stream) and `?sse=0` (force polling).
- Frontend also feature-detects `window.EventSource` before selecting the stream.

## 14. Performance Impact

Measured **before and after** (charter + amendment 4; method per `25` §3 latency metrics):

- **Before:** ~92 polling requests/min per active session (1 per 650 ms) + HTTP/JSON
  overhead; worst-case event latency up to 650 ms.
- **After:** one connection; push latency ≈ network + projection time (target p50
  event-to-DOM < 200 ms locally); request churn ≈ 0 while streaming.
- Document: p50/p95 time-to-first-event and time-from-emit-to-DOM, before vs after;
  request count per scan; plus bus metrics: events per assessment, average event size,
  sequence gaps, average stream duration. Non-blocking generator (uvicorn async) —
  negligible memory; stream ends at terminal state.
- Uvicorn single-worker already assumed (in-memory registry) — unchanged.

## 15. Accessibility Impact

- Transport-only change: **no DOM/semantic change**; status pill, timer, and
  announcements behave exactly as today.
- Reconnects must not spam screen readers: status text changes only on real terminal
  state (as polling does today); stream dedupes by sequence so no duplicate announcements.
- E2E a11y checks and the P2/P3 persona walkthrough (`23` §9 invariants) pass unchanged.

## 16. Security Impact

- Same-origin, localhost-bound (127.0.0.1:8000); no new exposure beyond what
  `/api/sessions/{sid}/events` already exposes. Route takes only `sid` + `since`.
- `Cache-Control: no-cache`; `X-Accel-Buffering: no`; no secrets in frames (same scan
  data the polling endpoint serves).
- Envelope payloads are the same scan data; `event_id`/`sequence` are derived, never
  attacker-controlled beyond the existing `since` clamp.
- Frontend continues to escape event text via the existing `handleEvent`/`escapeHtml`
  path (verified for every event kind before DOM insertion).
- No CORS change; no new auth surface (single-user localhost, unchanged).

## 17. Testing Strategy

- **Unit** (`tests/test_bus.py`): envelope schema (all 8 fields + `protocol`); 1:1
  projection (sequence == index, byte-identical content vs `snapshot().events`);
  `kind → type`/`stage` mapping uses only registry types; `prompt.answered` reflected;
  metrics counters (events, size, gaps, latency).
- **Integration** (`tests/test_sse.py`, pytest + FastAPI TestClient, in-process): 404 when
  flag off; correct content-type; against a live in-process `Session` — emit a scripted
  event sequence, read the stream, assert all envelopes arrive **in order, sequence
  contiguous, types from the registry**, and the stream closes with a terminal frame.
- **Health** (`tests/test_health.py`): additive `features.sse` present; existing fields
  intact.
- **E2E** (`J:\AEGIS\.tmp\e2e\e2e.mjs`, additive): flag-off run → the 28 classic checks
  green **unchanged**; flag-on run → dashboard renders identically, devtools shows a single
  `EventSource` and **zero** `/events` polling calls; forced-failure run (`?sse=1` +
  blocked EventSource) → automatic fallback to `poll()` keeps the scan visible.
- **Manual:** persona P2 — start an assessment, watch live lines appear without refresh;
  kill the backend mid-scan → "Lost connection" path identical to today.

## 18. Acceptance Criteria

- [ ] Flag on: running assessment lines appear live with **no** polling requests (one
      `EventSource` connection observed).
- [ ] Streamed envelopes follow `aegis.events.v1` (schema + registry; no anonymous
      payloads).
- [ ] Streamed event content is **identical** to `/api/sessions/{sid}/events?since=N`
      for the same cursor (1:1 projection).
- [ ] Terminal state (`done`/`error`) closes the stream and renders exactly as polling.
- [ ] `AEGIS_FEATURE_SSE=false` → exact current polling behavior; 28 E2E checks green.
- [ ] EventSource failure/timeout → automatic fallback to `poll()`; session continues,
      no data lost.
- [ ] `?sse=1` / `?sse=0` overrides work.
- [ ] Latency before/after documented (p50 event-to-DOM improved vs 650 ms polling).
- [ ] Developer metrics available at `/api/metrics` (latency, dropped/gaps, reconnect,
      fallback, stream duration, events per assessment, avg event size).
- [ ] Events are persistable in the future without protocol changes (self-contained
      envelopes; journal format specified).
- [ ] Route manifest diff: the existing 11 routes and payloads unchanged.
- [ ] Sessions, reports, extension unaffected (E2E Parts A + B green).
- [ ] Rollback via single config change demonstrated.
- [ ] Minimal pytest scaffolding in place for future capability releases.
- [ ] Product Bible updated with final implementation decisions and any justified
      deviations (see `22`).

## 19. Risks

| Risk | Mitigation |
|---|---|
| Proxy/server buffering of SSE | Local uvicorn has no per-request timeout; set `Cache-Control`/`X-Accel-Buffering`; automatic fallback covers any environment issue |
| EventSource auto-reconnect re-delivers events | `id:` = sequence + `Last-Event-ID` resync + client dedupe by sequence |
| Multiple tabs each open a stream | Additive; no shared state; each tab tracks its own `since` |
| Frontend regression via new path | Transport selects into the **same** `handleEvent`; E2E covers both paths |
| Flag default wrong for some environment | Fallback triggers automatically; flag flips in one config change |
| Bus projection drifts from legacy cursor | 1:1 projection invariant unit-tested; sequence == event index |
| pytest scaffolding touches repo root | Scoped, test-only deps, non-behavioral, reversible |

## 20. Alternatives Considered

| Option | Verdict |
|---|---|
| **SSE over a versioned event bus** (chosen) | Unidirectional server→client (all we need); HTTP-native; auto-reconnect with `Last-Event-ID`; trivial in FastAPI via `StreamingResponse`; mirrors the cursor exactly; additive + flag-gated; transport replaceable for future WebSocket/extension/CLI |
| **SSE reading driver directly** | Simpler but bakes in `driver.py → SSE`; not transport-replaceable; rejected by the amendment's bus requirement |
| **WebSockets** | Bidirectional (unneeded — events are one-way); async handler refactor; manual reconnect; more moving parts. Deferred unless a bidirectional need appears |
| **Long-polling** | Reduces latency but keeps one request per event burst; still a polling-shaped pattern; no real push. Rejected |
| **Status quo (polling only)** | Zero work but keeps 650 ms latency, constant request churn, and leaves D-16 open; fails the experience (`23` M4). Rejected |

## 21. Apple Rule

1. **Why does this exist?** — Live streaming is the substrate of the conversation engine
   (`16` §3) and of the "intelligence unfolding" experience (`23` §2 M4). D-16 exists
   because 650 ms polling makes AEGIS feel like a batch tool, not a live agent.
2. **What user problem does it solve?** — Users watching an assessment see events up to
   650 ms late and generate ~92 requests/min of churn; the product does not feel alive.
   SSE makes progress feel live and keeps the conversation responsive — with **zero**
   visible UI change.
3. **How does it advance the AEGIS vision?** — It is the first foundation stone of the
   AI workspace: every later release (CR2 conversation, CR3 investigation, CR4 copilot)
   streams over this bus and protocol. It retires D-16 without touching the session engine.
   The event bus makes transports replaceable — WebSocket, extension, desktop, mobile,
   and CLI can subscribe to the same stream (**Build for CR4 while implementing CR1**).
4. **Why is this implementation the best option?** — A versioned envelope + taxonomy +
   bus projection mirrors the existing cursor semantics exactly (sequence == index,
   identical content), is additive (new route, flag-gated), needs no async refactor, no
   driver/engine changes, auto-reconnects, and falls back to today's `poll()`. It also
   hardens the protocol now so CR2–CR4 and event recording never require a redesign.
   WebSockets/long-polling add complexity without a user-visible gain for a server→client
   event feed.
5. **How does it reduce complexity instead of increasing it?** — One live connection
   replaces the polling loop; the frontend keeps a **single** event-handling path
   (`handleEvent`) shared by both transports; the polling endpoint survives only as the
   designated resilience fallback (Replace, Don't Accumulate — replaced, not multiplied);
   the flag makes the entire change reversible with one configuration switch; the bus
   prevents a future proliferation of bespoke transports.

