# AEGIS Platform Architecture

> Product Bible — Document 26
> Status: Approved — Architectural Correction #1 (AC#1) of CR2 (Conversational Security
> Workspace), accepted without a new review gate on top of the approved
> `docs/proposals/CR2_Conversational_Security_Workspace.md`.
> How the AEGIS platform is built today and how the workspace, orchestration, registries,
> execution, and extension points fit together — the architecture picture every capability
> release (CR1–CR4) works against.
>
> **Framing:** this document records the *implemented* platform structure. It does not
> propose new features; it describes what the code is, why each seam exists, and the
> contracts that keep additive growth safe. Where a rule is binding, it is marked
> **must**; preferences are marked *should*.

---

## 1. System Context

AEGIS is a single-user, localhost-bound security audit product. One process hosts a
FastAPI web server, an event bus, an orchestration layer, the existing agent pipeline,
and local persistence (JSON files + reports). Clients are the browser workspace (classic
or flag-gated workspace shell), the PhishGuard browser extension, and the CLI (`main.py`).

```
                 ┌────────────────────────── BROWSER (offline ES modules) ──────────────────────────┐
                 │  workspace.html (flag on)      │   index.html (classic, flag off)                │
                 │  store · renderer · panels ·   │   (monolith, byte-for-byte)                     │
                 │  palette · composer · transport│                                               │
                 └───────────────┬────────────────┴────────────────────────────────────────────────┘
                                 │ HTTP/SSE (aegis.events.v1)
                                 ▼
   ┌────────────────────────────── WEB SERVER (FastAPI, aegis/web/server.py) ──────────────────────┐
   │  /api/* additive routes · /turn · /stop · /api/intent · /api/context · /api/capabilities ·     │
   │  /api/artifacts · SSE /events/stream · static serving (feature-flagged shell)                  │
   └───────────────┬──────────────────────────────────────────────┬─────────────────────────────────┘
                   │                                              │
   ┌───────────────▼────────────────┐              ┌──────────────▼────────────────────────────────┐
   │ ORCHESTRATION LAYER (additive) │              │ EVENT BUS (aegis/web/bus.py)                  │
   │ commands (intent router)       │              │ projects Session.events → aegis.events.v1     │
   │ context (resolver)             │────events───▶│ envelopes (1:1, sequence == index)            │
   │ conversation (turn worker,     │              │ transport-agnostic: SSE · poll · future WS    │
   │   memory, interruption)        │              └────────────────────────────────────────────────┘
   │ artifacts (registry + manifest)│
   │ execution (ExecutionContext +  │
   │   ExecutionController)         │
   └───────────────┬────────────────┘
                   │ invokes existing workflows; Session is the single runtime record
                   ▼
   ┌─────────────── EXISTING PIPELINE (untouched) ─────────────────────────────────────────────────┐
   │ agent.py · aegis/intel engines · aegis/reasoning (risk, attack_path, personas) ·               │
   │ aegis/reporting · aegis/compliance · aegis/fixes · aegis/ui (producer seam)                    │
   │ Session (aegis/web/driver.py) — events · data · state · execution context                      │
   └───────────────────────────────┬───────────────────────────────────────────────────────────────┘
                                   ▼
   PERSISTENCE: data/sessions/{sid}.json · data/artifacts/ · data/metrics/ · reports/
   CLI: main.py + aegis/agent.py (shares the pipeline, no web coupling)
```

**Data ownership matrix** (who owns what — the "single owner per fact" rule):

| Fact | Owner | Consumers |
|---|---|---|
| Session event log (`Session.events`) | `aegis/web/driver.py` | bus (projection), persistence, resume |
| Findings / risk / attack / narrative / report (`Session.data`) | pipeline (`aegis/agent.py` + engines) | context resolver, renderers, report builder |
| Session/thread lifecycle state | `aegis/web/driver.py` | UI, turn worker, interruption |
| **Execution state** (execution_id, cancel token, stages, checkpoints) | `aegis/execution` (`ExecutionContext`) | interruption, turn worker, `/stop`, context panel |
| Conversation turns / response contract | `aegis/conversation` | bus (as events), UI renderer |
| Intent table / capability mapping | `aegis/commands/registry.py` + `aegis/capabilities` | router, palette, `/api/capabilities` |
| Context stack resolution | `aegis/context` | every AI response, `/api/context` |
| Artifact metadata + versions | `aegis/artifacts` (registry + manifest) | sidebar, deep links, retention |
| Reports (payloads) | `aegis/reporting` | artifacts (indexed by reference) |
| Preferences / pins | `aegis/context` (resolver) | `/api/context/prefs` |

---

## 2. Component Diagram

```
                                ┌──────────────────────────────┐
   Transport layer              │ server.py (FastAPI routes)   │
   EventSource/poll/HTTP ──────▶│  + StaticFiles at "/"        │
                                └──────┬───────────────────────┘
                                       │
              ┌────────────────────────┼───────────────────────────┐
              ▼                        ▼                           ▼
   ┌──────────────────┐    ┌──────────────────┐        ┌─────────────────────┐
   │ event bus        │    │ orchestration    │        │ static frontend     │
   │ aegis/web/bus.py │    │ layer            │        │ aegis/web/static/   │
   │ (projection,     │    │ commands ·       │        │  js/store.js        │
   │  metrics)        │    │ conversation ·   │        │  js/renderer.js     │
   └──────────────────┘    │ context ·        │        │  js/api.js          │
              ▲            │ artifacts ·      │        │  js/transport.js    │
              │            │ execution ·      │        │  js/palette.js      │
              │            │ capabilities     │        │  js/panels.js       │
              │            └──────────────────┘        │  js/main.js         │
              │                                        │  workspace.html/css │
              │                                        └─────────────────────┘
              │
   ┌──────────┴───────────────────────────────┐
   │ Session (aegis/web/driver.py)            │
   │  events · data · state · execution       │
   │  Registry (dedupe, resume, persist)      │
   └──────────────────────────────────────────┘
```

Module responsibilities (additive CR2 modules — see `docs/proposals/CR2` §5.11):

| Module | Responsibility | Public contract |
|---|---|---|
| `aegis/execution/__init__.py` | `ExecutionContext` (AC#1 core) + thread-safe `CancellationToken` + `ExecutionController` (`EXECUTIONS`) | `attach/begin/cancel/checkpoint/complete/from_dict`; lifecycle `pending→running→cancel_requested→canceled\|done\|error` |
| `aegis/capabilities/__init__.py` | Capability registry: capability → `{provider, mode}`; provider modules; intent→capability map | `CAPABILITIES`, `PROVIDER_MODULES`, `get_capability`, `provider_of`, `capability_of`, `validate_capabilities` |
| `aegis/commands/` | Intent router: registry, classify, authorize, dispatch | `POST /api/intent`; handlers call existing functions/routes |
| `aegis/conversation/` | Turn worker (queue), response builder (AI Response Contract), memory, interruption | `POST /turn` → `user.message` → `ai.response` on the bus |
| `aegis/context/` | Context resolver (`17`) | `GET /api/context`, `POST /api/context/prefs` |
| `aegis/artifacts/__init__.py` | Artifact registry + manifest + serving | `start/ready/create`, `manifest(aid)`, `manifests(sids)`, `GET /api/artifacts` |
| `aegis/web/bus.py` | Projection of `Session.events` into envelopes | `next(session, after)` → `(envelopes, next_index)` |
| `aegis/web/driver.py` | Session/Registry/persistence/stop | unchanged plus execution attach |
| `aegis/web/server.py` | All HTTP routes + static + flags | additive routes only |

---

## 3. The Event Flow

The CR1 architecture requirement (Event Producer → Event Bus → Transport → Client) is the
backbone; conversation rides the same bus (CR2 amendment 1 — *the bus is the
conversation*).

```
 PRODUCER                    BUS                            TRANSPORT        CLIENT
 ─────────                   ───                            ─────────        ──────
 agent.ui.emit(header)   ─▶  Session.events.append  ─▶     SSE (EventSource) ─▶ store.dispatch(env)
 turn worker (llm)       ─▶  (append-only log)      ─▶     /events/stream    ─▶ renderEnvelope(env)
 user message            ─▶  bus.next(since)              or poll fallback   ─▶ view (DOM)
 artifact registry       ─▶  projects 1:1 into            (flag-off classic  ▶ (conversation log,
                            aegis.events.v1                path unchanged)     context panel, …)
```

Invariants (`docs/specs/event_protocol_v1.md` §5):
- 1:1 projection — every event becomes exactly one envelope; `sequence == index`.
- Contiguous — replay from `since` yields identical content to a fresh snapshot.
- Self-contained — each envelope carries `event_id`, `session_id`, `timestamp`, `type`,
  `stage`, `payload`; events can be recorded later (journal readiness, CR1 amendment 3).
- Types come only from the taxonomy registry (`TYPE_BY_KIND`); `REGISTERED_NOT_EMITTED`
  reserves types until a real producer exists (never fake, CR2 amendment 7).

**Conversation flow on the bus** (CR2 §5.4):

```
 user text ──▶ POST /api/sessions/{sid}/turn ──▶ user.message
 intent     ──▶ POST /api/intent ────────────▶ intent.recognized {intent, slots, capability}
 turn worker ──▶ llm.started ──▶ ai.response {text, layers[5], refs, artifacts, hypothesis, offline}
 artifacts  ──▶ artifact.created {payload.sid, payload.artifact} (manifests on the sidebar)
 memory     ──▶ memory.compacted (bounded summary, never silent drop)
 lifecycle  ──▶ session.resumed / session.closed
 interruption ─▶ assessment.interrupted (cancel at checkpoint, partials preserved)
```

---

## 4. The Execution Flow (AC#1)

AC#1 replaces the single-purpose `stop_requested` flag with a first-class
**ExecutionContext** — one per session run, owned by `Session.execution`, attached via
`EXECUTIONS.attach(session)` on `Session.start()`.

```
 Session.start()
   └─ EXECUTIONS.attach(self)      # controller is the control surface
        └─ ExecutionContext(session_id=sid)  state=pending, token=CancellationToken()
 Agent pipeline runs stages
   └─ Session.emit("header", …)    # stage boundary
        ├─ execution.checkpoint("header")   # checkpoint recorded (name→epoch)
        ├─ token.cancel_request_active()?   # cooperative stop honored ONLY here
        │     └─ append header + "assessment interrupted" · data["interrupted"]=true
        │        · execution.mark_canceled(reason) · raise StopRequested
        └─ else append header, advance execution.active_stage
 Turn worker / queue
   └─ checks session.execution.cancel_request_active() before appending ai.response
 /stop route
   └─ session.execution.cancel(reason=…)    # sets cancel_requested, signals token
 _run completion
   └─ execution.complete("done"|"canceled"|"error")
```

**Token semantics (binding):** `CancellationToken` is a thread-safe primitive, **not** an
exception-based flag. `cancel()` requests the stop (one-shot consume); `mark_canceled()`
consumes it (`token.clear()`) so a later conversation turn on the same session is **not**
retroactively canceled. `is_canceled()` reports history; `cancel_request_active()` is the
live un-consumed check used by cooperative paths.

Lifecycle states: `pending → running → cancel_requested → canceled | done | error`.
`from_dict` maps live states to terminal history for restored sessions and accepts legacy
`stop_requested` payloads (migration path).

**Honesty rule (CR2 R9):** `pause()`, `resume()`, `retry()` exist on the controller and
answer honestly that the capability is not wired yet — never a fake no-op pretending to
work.

---

## 5. The Workspace Kernel (frontend)

`aegis/web/static/` is served by FastAPI's `StaticFiles` mount at `/` (no CDN, no build
step, offline ES modules). Feature flag `AEGIS_FEATURE_WORKSPACE` (config default on after
AC#1) selects the shell:

- **flag on** → `GET /` returns `workspace.html` (module shell);
- **flag off** → `GET /` returns the classic `index.html` byte-for-byte.

**The store is the single source of truth.** `js/store.js` (WorkspaceStore) slices:
`conversation`, `context`, `sessions`, `capabilities`, `mode`, `artifacts`, `assessment`,
`selection`, `notifications`, `transport`. Components subscribe to the slices they render
and write back through `set/patch/dispatch`; nothing mutates state directly.

**The renderer is the only mapper.** `js/renderer.js` (Conversation Renderer) is a pure
function of one envelope → `HTMLElement`. It never injects server HTML or streamed
markdown; it renders structured payloads, escaping every string. Frames: `user.message`,
`intent.recognized`, `ai.response` (five layers + refs + artifacts), `stage.*`,
`prompt.*`, `artifact.created`, `assessment.*`, `memory.compacted`, `session.*`.

**The transport forwards structure only.** `js/transport.js` opens one `EventSource` per
session over `/api/sessions/{sid}/events/stream`, tracks `since`, and hands envelopes to
the sink; keepalive/`stream.done`/`stream.failed` handled inside. No rendering, no state.

**Wiring** (`js/main.js`): bootstrap fetches health/capabilities/context/sessions/
artifacts, subscribes panels, wires composer + ⌘K palette + stop, opens the transport, and
routes every envelope to `store.dispatch` + `renderEnvelope`.

**Reusable everywhere:** the same store/renderer/transport modules can back a web,
desktop, mobile, or extension frontend — no view logic is coupled to the shell.

---

## 6. Registries (three, with one rule)

AEGIS keeps three registries. The rule they all obey: **a registry is metadata + a
validator — never behavior.**

1. **Event taxonomy** (`aegis/web/bus.py`): `TYPE_BY_KIND`, `STAGE_TABLE`,
   `TERMINAL_HEADERS`, `REGISTERED_NOT_EMITTED`. New event types are promoted to *emitted*
   only in the same change that adds their real producer (spec §3.2).
2. **Capability registry** (`aegis/capabilities/__init__.py`, AC#1): maps capability →
   `{provider, mode}` (`scan→driver:assess`, `fix/verify→fixes:generate/verify`,
   `report→reporting:generate`, `attack_path→attack_path:compute`, `compliance→compliance:map`,
   `ceo→personas:summarize`, …), plus `PROVIDER_MODULES` and helpers
   (`get_capability`, `provider_of`, `capability_of`, `validate_capabilities`). Intent
   recognition resolves to a capability (`get_intent` → `"capability"`); intent echoes and
   bus envelopes carry it. `GET /api/capabilities` exposes registry + providers + the
   intent→capability map to the palette.
3. **Artifact manifest registry** (`aegis/artifacts/__init__.py`, AC#1): `ARTIFACT_META`
   (default title/summary/origin/render per type) + manifest fields on `start/ready/create`
   (`title`, `summary`, `origin`, `references`) + `manifest(aid)`/`manifests(sids=…)`
   (newest-first) + `_preview_of(payload)`. `GET /api/artifacts` returns manifests; legacy
   records receive defaults. Reports stay in `reports/` and are **indexed by reference**.

**Intent → capability path:** `POST /api/intent` → router classifies → `get_intent`
returns the capability name → handler executes via the mapped provider/mode → work emits
events over the bus. The palette consumes `/api/capabilities` so the offered command set is
the same data the server enforces.

---

## 7. Data Ownership & Persistence

| Store | Path | Written by | Read by | Retention |
|---|---|---|---|---|
| Session log + data + execution | `data/sessions/{sid}.json` | `driver.py` (`persist`) | bus, context, UI | registry prunes to 12 sessions |
| Artifact manifests + payloads | `data/artifacts/` (registry.json + `{sid}/{type}/v{n}.{ext}`) | `aegis/artifacts` | `/api/artifacts`, deep links | last 5 per (session,type) + pinned |
| Reports | `reports/AEGIS_audit_*` | `aegis/reporting` | artifacts (by reference), `/api/reports` | unchanged |
| Metrics (instrumentation) | `data/metrics/` JSONL | bus + client beacon | `/api/metrics` | local, gitignored |
| Preferences / pins | derived from resolver (in-memory + persisted per machine) | `aegis/context` | `/api/context`, `/api/context/prefs` | per-machine |

**Golden rules (binding):** additive only — no existing route/payload/report/extension/
session-schema changes (CR2 §8). Conversations live inside the existing session log (new
event *kinds*, same log). Artifacts are append-only and versioned (CR2 amendment 5). No
training memory and no cross-session raw data in prompts (CR2 §5.7).

---

## 8. Extension Points (CR3–CR6 interfaces)

Every future capability release plugs in **additively** at a named seam:

- **CR3 — Interactive Investigation**: context panel + artifact panel already render from
  `Session.data` + manifests (`panels.js` `ContextPanel`/`ArtifactPanel`/`AssessmentPanel`);
  attack graph renders the chained attack path artifact; evidence explorer deep-links
  per-finding via `refs`; explain-on-demand = `explain` intent over the same response
  contract. Artifact serving (`/api/artifacts/{aid}`) is the CR3 deep-link contract.
- **CR4 — Security Copilot**: the message schema's `author` field becomes real; the
  capability registry (`provider`/`mode`) is the seam where specialist agents register as
  providers; `aegis/conversation` turn worker is where multi-agent turns compose; the ES
  module split (`D-01` remainder) is already done in `static/js/`.
- **CR5 — remediation/verification** (precursor in CR2 §5.10 Remediate mode): `fix`/`verify`
  intents → `fixes:generate`/`fixes:verify` providers → Fix Plan + Verification Certificate
  artifacts (already manifest types).
- **CR6 — compliance/continuous monitoring**: `compliance`/`monitor` intents →
  `compliance:map` + posture artifacts; Monitor mode derives risk evolution from past
  sessions.

**New transport, same bus:** any future transport (WebSocket, extension, CLI) subscribes
via `bus.next()` and speaks `aegis.events.v1`; it needs no new routing logic — this is the
CR1 architecture requirement paying off.

---

## 9. Conformance Checklist (AC#1 / CR2 exit criteria)

- [x] `ExecutionContext` replaces `stop_requested`; `Session` always owns an execution.
- [x] Cancellation is cooperative at checkpoints; partials preserved and labeled.
- [x] Bus is the only conversation transport (`user.message`, `intent.recognized`,
      `ai.response`, `artifact.created`, …).
- [x] AI Response Contract enforced (5 layers + `refs`, `hypothesis` labeling, `offline`).
- [x] Capability registry live; intents resolve to capabilities; `/api/capabilities` exposed.
- [x] Artifact manifest registry live; `/api/artifacts` returns manifests.
- [x] Workspace shell feature-flagged; flag off == classic `index.html` byte-for-byte.
- [x] Frontend split into offline ES modules (store/renderer/transport/panels/palette).
- [x] `pytest` green (107 passed, incl. `test_execution.py`, `test_capabilities.py`,
      `test_artifact_manifest.py`, `test_engines.py` regression lock).
- [x] E2E Part D (workspace conversation flow) — `J:\AEGIS\.tmp\e2e\cr2_journey.mjs` drives a real
      Chrome tab against a real local target (smoke_target :8090) and the live server: greeting →
      natural request → intent → permission gate → 5-layer AI response → context bind → SSE stage
      stream → follow-up → interrupt (checkpoint, partials preserved) → reload reconstruction.
      11/11 passed (2026-08-08). Earlier failure (httpx engine hanging its full timeout on a
      first-run network update / inherited-stdin block under piped-stdio parents) fixed in
       `aegis/intel/engines.py` (`-duc -auth=false -cdn=false`, `stdin=DEVNULL`) and
       `aegis/intel/scanner.py`; `/favicon.ico` served to keep the workspace free of 404s.
- [x] **CR2 release-candidate gate** — `docs/proposals/CR2_RELEASE_CANDIDATE.md` defines the
      three check blocks (functional flows, conversation integrity, honesty matrix) plus the
      regression lock. Honesty matrix row C6 adds the engine-outcome distinction:
      `ENGINE_UNAVAILABLE` vs `ENGINE_COMPLETED` (missing `tools/nuclei/nuclei.exe` is
      surfaced as *unavailable* in the session and in the report — never as an executed
      engine). Implemented in `aegis/intel/engines.py` (`_record_status`),
      `aegis/web/driver.py` (per-engine status merge), `aegis/reporting/report.py`
      (§2.1 "Engines executed" + "Engines not executed" callout), `aegis/web/server.py`
      (engines map passed to report build); locked by `tests/test_engines.py`.
- [x] **CR2 STATUS LOCKED (2026-08-08)** — RC gate approved (`CR2_RELEASE_CANDIDATE.md`):
      `pytest tests -q` 107/107, journey 11/11 on fresh state, honesty matrix C1–C6 green
      (incl. ENGINE_UNAVAILABLE vs ENGINE_COMPLETED), report no longer lists unavailable
      engines as executed, httpx stdin/network fix regression-locked. CR2 frozen: only
      **P0/P1 · security · regression** changes permitted; all other work defers to CR3
      (`08` Phase 2 → Interactive Investigation).
- [x] **CR3 — Interactive Investigation** — Investigate mode for a bound finished session:
      evidence index and derived attack graph (engine-pipeline-only, honest tiers), deep
      links (`?node=`/`?evid=`/`?finding=`), Explain-on-demand through the real intent
      pipeline, and the freshness lifecycle (current → updating → new projection →
      current; an earlier/partially-derived projection is never shown as current).
      Binding spec: `docs/specs/investigation_contract_v1.md`. Driven by
      `J:\AEGIS\.tmp\e2e\cr3_investigation_journey.mjs` (checks D9–D13 + D14 hygiene).
- [x] **CR3 STATUS LOCKED (2026-08-09)** — RC gate approved (`CR3_RELEASE_CANDIDATE.md`):
      `pytest tests -q` 174/174, CR3 journey 23/23, CR2 journey 11/11 under default flags
      (investigate off), CR3 endpoints 404 with flags off, JS syntax clean. Corrections
      sealed in the gate: done sessions stay live on SSE (`SSE_DONE_IDLE_S` +
      transport resume-after-terminal), finding deep links wait for the findings replay,
      sidebar renders the sessions store slice. CR3 frozen: only **P0/P1 · security ·
      regression** changes permitted; all other work defers to CR4.
- [x] **CR4 — AI Planning + Step Execution** — additive, `AEGIS_FEATURE_PLAN`-gated planning
      surface: deterministic registry-grounded proposal (`hypothesis: true`, `author: aegis`)
      from stored assessment data, per-step consent (consent invariant: plan approval never
      authorizes step execution; target-changing steps fail closed under autopilot), the
      step executor as an orchestrator over the existing turn-worker path (no second
      execution system, no `ExecutionContext` attach), 10-event `plan.*` taxonomy, render-only
      replay, restart/stale/stop per contract. Binding spec:
      `docs/specs/planning_contract_v1.md`. Driven by `tests/test_planning.py` (T1–T18) +
      `tests/test_plan_api.py` and the CR4 browser smoke
      `J:\AEGIS\.tmp\e2e\cr4_plan_smoke.mjs` (P1–P7 + hygiene).
- [x] **CR4 PLANNING STATUS LOCKED (2026-08-09)** — acceptance audit passed
      (`CR4_RELEASE_CANDIDATE.md`): `pytest tests -q` 210/210, CR4 smoke 10/10 (feature on),
      CR3 journey 23/23 + CR2 journey 11/11 under default flags, 10-event taxonomy exact,
      §7 submit-only invariant, consent boundaries, render-only replay, content-based
      no-contamination scan clean (CR3 core files carry zero plan references). Accepted
      scope is **planning + step execution only**; multi-agent author activation,
      specialist-agent registration/composition, and remediation/fix-KB remain separate,
      open CR4 threads. Planning frozen: only **P0/P1 · security · regression** changes
      permitted.
- [x] **CR4-B — Multi-Agent Collaboration** — participant registry (`user`/`aegis` +
      starter specialists `recon`/`analysis`/`compliance`; fail-closed, metadata-only, no
      execution imports), real `author` on the conversation/artifact surface (default
      `aegis`, never null, produced not invented), user-direct delegation (`/delegate
      <agent> <goal>` intent + `POST /api/participants/{pid}/delegate`) and the orchestrator
      route seam, all capability-record enforced and inert-until-delegated; delegation
      executes only via `HANDLERS` + `TurnWorker.submit(..., author=<id>)` (no second
      execution system); capability authority P-A15 (classification always from the
      authoritative registry, record-only/overridden capabilities unreachable); consent
      inherited (target-changing still requires explicit approval; autopilot bounds
      unchanged); failure via the existing `llm.error` path; flag-off byte-identical to CR4.
      Binding spec: `docs/specs/participant_contract_v1.md`. Driven by
      `tests/test_participants.py`, `tests/test_author.py`, `tests/test_participant_api.py`
      and the CR4-B browser journey `J:\AEGIS\.tmp\e2e\cr4b_agents_journey.mjs` (P1–P6,
      46 checks).
- [x] **CR4-B STATUS LOCKED (2026-08-11)** — RC gate approved
      (`CR4B_RELEASE_CANDIDATE.md`): `pytest tests -q` 263/263, CR4-B journey 46/46, CR4
      plan smoke 10/10, CR3 journey 23/23 + CR2 journey 11/11 under default flags, JS syntax
      clean, flag-off byte-identical to CR4. CR4-B frozen: only **P0/P1 · security ·
      regression** changes permitted; remediation/fix-KB (CR4-C), plan-step attribution
      (D2), and config-file extensibility (D7 refinement) remain open threads.
- [x] **CR4-C — Remediation Workflow** — additive, `AEGIS_FEATURE_REMEDIATE`-gated tracked
      fix-it → prove-it: per-finding work-items (`open → in_progress → fixed → verified`) in
      the additive `session.data["remediation"]` slice (absent for pre-CR4-C sessions),
      exact-match Fix-KB provenance (`steps`/`commands` verbatim; `llm_note` additive
      honest-empty prose), proof-only `verified` (only a real re-scan certificate whose
      per-item diff resolves the finding), `remediation_board` artifact + render-only board/
      certificate frontend (no new REST endpoints, no new event kinds), the `remediation`
      specialist (the one approved CR4-B registry growth; capability-record enforced,
      fail-closed, inert-until-delegated), consent inherited (verify keeps its R3 gate incl.
      delegated; autopilot untouched), and flag-off byte-identical `fix`/`verify`. Binding
      spec: `docs/specs/remediation_contract_v1.md`. Driven by `tests/test_remediation.py`
      (R-A1–R-A12, 28) + CR4-C additions to `test_participants.py`/`test_participant_api.py`/
      `test_author.py` and the CR4-C browser journey
      `J:\AEGIS\.tmp\e2e\cr4c_remediation_journey.mjs` (P1–P6, 19 checks).
- [x] **CR4-C STATUS LOCKED (2026-08-11)** — RC gate approved
      (`CR4C_RELEASE_CANDIDATE.md`): `pytest tests -q` 299/299, CR4-C journey 19/19, CR4-B
      journey 46/46, CR4 plan smoke 10/10, CR3 journey 23/23 + CR2 journey 11/11 under
      default flags, JS syntax clean, flag-off byte-identical `fix`/`verify` (no slice/board/
      cert-field changes, deterministic), proof-only `verified` + exact-match provenance +
      no-second-execution-system + P-A15 + render-only board locks green. CR4-C frozen: only
      **P0/P1 · security · regression** changes permitted; Phase 9 full remediation scope
      (30-minute checklist, team integrations, D-14) and auto-remediation remain out of scope.
      Recorded additive seam: `Registry.persist(sid)` on `aegis/web/driver.py` (additive
      method + docstring; no existing behavior changed).

## 10. Cross-references

- Architecture docs: `14` AI workspace, `15` command system, `16` conversation engine,
  `17` context engine, `18` workspace layout, `19` artifact architecture, `20` navigation,
  `21` interaction principles.
- Specs: `docs/specs/event_protocol_v1.md`, `docs/specs/conversation_contract_v1.md`.
- Proposal (binding base): `docs/proposals/CR2_Conversational_Security_Workspace.md`
  (amendments 1–9 + architecture requirement).
- Migration/roadmap/debt: `22` (CR1/CR2 status), `08` Phase 2, `06` (D-01, D-04, D-12,
  D-02), `07` refactor roadmap.
- Experience/metrics: `23` experience spec, `25` north-star metrics (latency §3,
  workspace instrumentation §4).
