# Event Protocol v1 — `aegis.events.v1`

> **Binding protocol specification** for CR1 (Live Intelligence Streaming), per the
> approved proposal `docs/proposals/CR1_live_intelligence_streaming.md` §0 (Amendments 1–3).
> The implementation (the event bus in `aegis/web/bus.py` and its SSE transport) **must**
> conform to this document. This is the contract future transports (WebSocket, extension,
> desktop, mobile, CLI) and future capabilities (CR2–CR4) subscribe to.
>
> Version: **1.0** · Status: **binding** (CR1) · Owner: AEGIS engineering · Product Bible
> refs: `22` CR1, `10` §6, `16` §3.

---

## 1. Purpose and rules

AEGIS assessments produce a linear, append-only event log (`Session.events`). This
protocol wraps every event in a **versioned, self-contained envelope** so that any
consumer — a browser, a future agent, an audit journal, an extension — can interpret it
without out-of-band knowledge and without guessing.

Three rules are absolute (from the amendments):

1. **Never stream anonymous payloads.** Every streamed message is a `aegis.events.v1`
   envelope. There is no "raw" frame; a payload that is only `{"kind": "ok", "text": "…"}`
   is still anonymous until wrapped.
2. **Never fake.** If nothing is happening, nothing streams. Types like `llm.*` and
   `thinking.*` are *registered* in this registry but **not emitted** in CR1 — they are
   reserved until real work produces them. No fabricated `Thinking... / Analyzing... /
   Processing...` frames, ever.
3. **Never invent names during implementation.** Event `type`s and `stage`s used by the
   bus are limited to this registry. New types are added to this spec and to
   `bus.py`'s registry **before** they are emitted. The registry is the nervous system of
   AEGIS; future agents subscribe to it.

Versioning obligation: a future `aegis.events.v2` **must not break v1 clients**. Additive
fields are allowed; renaming/removing fields or changing the envelope shape requires a
new protocol version.

## 2. Envelope schema

Every envelope is a single JSON object with exactly these eight fields:

| Field | Type | Description |
|---|---|---|
| `protocol` | `string` | Constant `"aegis.events.v1"`. |
| `event_id` | `string` | Deterministic, unique within a session: `"{session_id}:{sequence}"`. Reconnect-safe: the same logical event always yields the same `event_id`, so consumers can dedupe idempotently. |
| `session_id` | `string` | The assessment session id (`Session.sid`). |
| `timestamp` | `string` | ISO 8601 UTC with milliseconds, e.g. `"2026-08-07T12:34:56.123Z"`. Recording-friendly ordering key; independent of `sequence` (sequence is the log index). |
| `sequence` | `integer` | Non-negative index of the event in `Session.events` (0-based, monotonically increasing, contiguous). See §5. |
| `type` | `string` | Event type, **from the registry** (§3). |
| `stage` | `string \| null` | Stage vocabulary value the event belongs to, or `null` when no stage has begun. From the registry (§3). Never invented. |
| `payload` | `object` | Event content. Never `null`, never absent, never `{}`. Always carries at least `{kind, text, ts}` — the original producer kind, the renderable text, and the original epoch timestamp — plus type-specific fields (§3). |

Example:

```json
{
  "protocol": "aegis.events.v1",
  "event_id": "ab12cd34ef56:14",
  "session_id": "ab12cd34ef56",
  "timestamp": "2026-08-07T12:34:56.123Z",
  "sequence": 14,
  "type": "stage.progress",
  "stage": "scan",
  "payload": { "kind": "info", "text": "Engine 2/5: Passive analysis...", "ts": 1783449296.123 }
}
```

**Self-containment (Amendment 3).** Each envelope carries everything needed to render,
replay, audit, or debug it later with **no** out-of-band state: `payload.text` for the
line, `payload.kind` for rendering class, `payload.ts` for timing, and — for `data:*`
events — the **full embedded data payload** (see `finding.discovered`/`artifact.updated`/
`report.completed`). A consumer that only ever saw the envelope can reconstruct the exact
DOM/UI behavior and the exact server-side data snapshot entry.

## 3. Event taxonomy registry

### 3.1 Event types (emitted in CR1)

Every type is produced by projecting exactly one kind of legacy event (1:1 — see §5).
`payload` columns list the type-specific fields **in addition to** the common
`{kind, text, ts}`.

| `type` | Producer kind | Meaning | Type-specific payload |
|---|---|---|---|
| `assessment.started` | `banner` | Assessment begins (the opening banner). | — |
| `assessment.completed` | `done` | Terminal success. | — |
| `assessment.failed` | `error` | Terminal failure. | — |
| `stage.started` | `header` (non-terminal) | A stage begins. | — |
| `stage.completed` | `header` (`"Scan complete"`) | The final stage ends. | — |
| `stage.progress` | `info`, `ok`, `warn`, `fail`, `promo` | A line within the current stage. | — |
| `prompt.asked` | `prompt`, `answered` falsy | A gate awaiting an answer. | `default`, `answered: false` |
| `prompt.answered` | `prompt`, `answered` truthy | A gate resolved. | `default`, `answered: true`, `answer` |
| `finding.discovered` | `data:findings` | The findings artifact is replaced (a full snapshot). | `data`: the findings list |
| `artifact.updated` | `data:attack`, `data:risk`, `data:narrative` | A structured artifact is replaced (a full snapshot of that artifact). | `data`: the artifact object (e.g. `{steps,…}`, `{probability,…}`, `{narrative}`) |
| `report.completed` | `data:report` | The audit report artifact is available. | `data`: `{path, fmt}` |
| `evidence.updated` | `data:evidence` | The CR3 evidence index is replaced (full snapshot of evidence records + `capped` + `envelope`). | `data`: the evidence index (CR3 investigation contract §3.3) |
| `attack_graph.updated` | `data:attack_graph` | The CR3 attack graph is replaced (full snapshot of `nodes`/`edges`/`root` + `provenance` + `envelope`). | `data`: the graph (CR3 investigation contract §4.2/§4.3) |
| `user.message` | `user` | A user message enters the conversation thread (CR2 turn orchestration). | — |
| `intent.recognized` | `intent` | An intent was classified and echoed before acting (CR2, binding amendment). | `intent`, `slots`, `capability` (AC#1: resolved capability via `get_intent`) |
| `llm.started` | `llm` `{state:"started"}` | The LLM turn begins (CR2 producer). | `state` |
| `llm.completed` | `llm` `{state:"completed"}` | The LLM turn finished. | `state` |
| `llm.error` | `llm` `{state:"error"}` | The LLM turn failed or was canceled. | `state`, `error` |
| `ai.response` | `chat` | A conversational answer conforming to the five-layer response contract (CR2). | `layers`, `artifacts`, `hypothesis`, `intent`, `offline` |
| `artifact.created` | `artifact` | A new versioned artifact was created (CR2 artifact registry). Payload is structured (AC#1): `{kind, text, ts, sid, artifact}` where `artifact` carries the manifest fields (`id`, `type`, `version`, `title`, `summary`, `origin`, `status`, `references`). | `sid`, `artifact` |
| `memory.compacted` | `compacted` | Older turns were folded into a deterministic summary (CR2). | `compacted_until` |
| `session.resumed` | `resumed` | A past session was resumed into the workspace (CR2). | — |
| `session.closed` | `closed` | The conversation thread was explicitly closed (CR2). | — |
| `assessment.interrupted` | `interrupted` | Cooperative stop at a stage boundary; partials preserved (CR2 R5). | — |
| `plan.proposed` | `plan:proposed` | A plan proposal was composed over the session's stored data (CR4). Plans stay hypothesis forever; the producer records `author: aegis` (D5). | `plan_id`, `version`, `goal`, `steps_summary` (`[{index, intent, target_changing}]`), `author`, `hypothesis: true`, `plan` (additive `data["plan"]` projection) |
| `plan.approved` | `plan:approved` | A user approved the plan (authorization-only decision endpoint); execution begins from that explicit user action. | `plan_id`, `version`, `approved_at`, `author`, `plan` |
| `plan.rejected` | `plan:rejected` | A user rejected the plan. From `proposed`/`approved` it lands terminal `rejected`; **while running** it lands the single terminal stop-state `aborted` (§4.1). | `plan_id`, `version`, `rejected_at`, `reason?`, `author`, `plan` |
| `plan.step.consent` | `plan:step:consent` | The runner opened the R3 gate for one step; it awaits explicit step approval (`requires_approval`), which autopilot never satisfies. | `plan_id`, `version`, `step_id`, `intent`, `requires_approval`, `author`, `plan` |
| `plan.step.started` | `plan:step:started` | The step began executing through the existing command/handler path (turn-worker submit). | `plan_id`, `version`, `step_id`, `intent`, `execution_id?`, `plan` |
| `plan.step.completed` | `plan:step:completed` | One step completed through the turn worker; `output_ref` resolves to a real artifact or the step is marked `honest_empty` (never fabricated). | `plan_id`, `version`, `step_id`, `output_ref`, `refs`, `honest_empty`, `author`, `plan` |
| `plan.step.aborted` | `plan:step:aborted` | A step stopped (rejected by the user, failed, or the plan stopped at a checkpoint); the plan then lands the terminal stop-state `aborted`. | `plan_id`, `version`, `step_id`, `reason`, `plan` |
| `plan.completed` | `plan:completed` | All steps completed; `data["plan"].output_ref` points at the last produced artifact (honest `None` when none). | `plan_id`, `version`, `output_refs`, `author`, `plan` |
| `plan.canceled` | `plan:canceled` | A user-initiated stop reached the plan; the plan's terminal state is `aborted` (A8). `plan.canceled` is never a plan state and never a second terminal. | `plan_id`, `version`, `reason`, `plan` |
| `plan.stale` | `plan:stale` | Data moved past the plan's freshness envelope (CR3 rule, §9/G5) or a newer proposal superseded it; the plan is non-executable. | `plan_id`, `version`, `superseded_by`, `plan` |

Notes:

- `emit_data` **replaces** the whole artifact (`Session.data[kind] = payload`), so the
  projected type is `artifact.updated` — never `artifact.created` in CR1 (registered, see
  §3.2). This matches the "replace, don't accumulate" principle.
- The client reconstruction (§6) rebuilds the legacy shape from `payload` alone, so
  `prompt` gates and `data:*` panels behave exactly as they do under polling.

### 3.2 Event types (registered, NOT emitted)

Documented now so the names are never invented later and future work is additive. The bus
**must not** emit these until a real producer exists.

- `fingerprint.started` / `fingerprint.progress` / `fingerprint.completed`
- `passive.started` / `passive.progress` / `passive.completed`
- `nuclei.started` / `nuclei.progress` / `nuclei.completed`
- `report.started` / `report.failed`
- `thinking.started` / `thinking.progress` / `thinking.completed` (`thinking.*`)

These correspond to real producer seams that do not exist yet (structured engine stage
events, token-level reasoning streaming). The CR2 conversational producers (`llm.*`,
`user.message`, `intent.recognized`, `ai.response`, `artifact.created`, `memory.compacted`,
`session.resumed`, `session.closed`, `assessment.interrupted`) moved to §3.1 in the same
change that introduced their producers. The CR4 planning producers (`plan.proposed`,
`plan.approved`, `plan.rejected`, `plan.step.consent`, `plan.step.started`,
`plan.step.completed`, `plan.step.aborted`, `plan.completed`, `plan.canceled`,
`plan.stale`) moved to §3.1 in the change that introduced
`aegis.conversation.plan`. When new types are introduced, they are added to
this spec + the bus registry in the same change that introduces the producer.

### 3.3 Stage vocabulary

| `stage` | Meaning |
|---|---|
| `recon` | Stage 1 — Reconnaissance & fingerprinting |
| `scan` | Stage 2 — Live multi-engine scan |
| `deepscan` | Stage 2b — Deep authentication scan (DeepScan) |
| `attack_path` | Stage 3 — Attack path reasoning |
| `risk` | Risk assessment |
| `fix_loop` | Fix-it loop ("fix it, then prove it") |
| `verification` | Verification re-scan / certificate |
| `compliance` | Compliance evidence |
| `remediation` | Compliance & remediation prepared |
| `summary` | Persona summaries (`"{persona} summary"`) |
| `null` | No stage has begun (pre-first-header), or after the terminal header |

### 3.4 Stage assignment (deterministic, never guessed)

The bus maintains the **current stage** while projecting a session's events by walking the
log from index 0. A `header` event sets the current stage via **exact match** on this
table; anything that does not match leaves the current stage unchanged.

| Header text (exact) | Stage set |
|---|---|
| `Stage 1 - Reconnaissance & fingerprinting` | `recon` |
| `Stage 2 - Live multi-engine scan` | `scan` |
| `Stage 2b - Deep authentication scan (AEGIS DeepScan)` | `deepscan` |
| `Stage 3 - Attack path reasoning` | `attack_path` |
| `Risk assessment` | `risk` |
| `Fix-it loop: 'fix it, then prove it'` | `fix_loop` |
| `Verification certificate` | `verification` |
| `Verification re-scan` | `verification` |
| `Compliance evidence` | `compliance` |
| `Compliance & remediation prepared` | `remediation` |
| `*ends with " summary"*` (persona summaries) | `summary` |
| `Scan complete` | terminal — envelope is `stage.completed`; current stage resets to `null` |

Rules:

- Only `header` events can change the current stage. Non-header lines never do.
- Unknown `header` text (e.g. a promotional header, or a new agent line): stage is
  unchanged; the header is still projected as `stage.started` (with the current stage). It
  is **never** invented or dropped.
- If an agent adds or renames a stage header, the table above and the header-list fixture
  in `tests/test_bus.py` must be updated in the same change (a test enforces that every
  known agent header resolves).
- The `stage` value on each envelope is the current stage **at that event** in log order.

## 4. Journal format (recording readiness — Amendment 3)

Not implemented in CR1. The bus emits only the envelope shape; this section fixes the
future journal so recording never requires a protocol change.

- **Format:** NDJSON — one envelope per line, UTF-8, `\n`-terminated. JSON encoding makes
  embedded newlines safe.
- **Naming:** `data/sessions/{session_id}.events.ndjson` (path is a convention; the bus
  never writes journals in CR1).
- **Append-only**, single writer (the bus is the only write path). `sequence` is the
  append order; `event_id` is idempotent; `timestamp` is the wall-clock ordering key.
- **Replay:** reading the file top-to-bottom reproduces the session timeline exactly;
  each line is self-contained (§2), so no additional state is needed.
- **Rotation/trim:** follows the same cap as the in-memory log (the bus projects the
  current `Session.events`; trimming is a storage concern, documented in `driver.py`).

## 5. Projection semantics (the bus)

`bus.next(session, after_index) -> (envelopes, next_index)` projects
`session.events[after_index:]` into envelopes with these **invariants**:

1. **1:1 and in order.** Exactly one envelope per event, in log order;
   `sequence == index in session.events`; the projected sequence run is contiguous.
2. **Content identical to the polling cursor.** For the same event, `payload.kind`,
   `payload.text`, `payload.ts`, `payload.default`, `payload.answered`, and `payload.data`
   are **identical** to what `/api/sessions/{sid}/events?since=N` returns in its
   `events` / `data` fields. (Unit-tested.)
3. **Live reflection.** Projection reads the live log, so a `prompt` event whose
   `answered` was set after it was first streamed projects as `prompt.asked` early and
   `prompt.answered` later — the same event, same `event_id`, same content, different
   `type`. Clients are type-agnostic (they reconstruct from `payload`, §6).
4. **Cursors are client-held.** The caller passes `after_index`; the bus is stateless
   (it recomputes the current stage by walking from index 0 — O(n), n ≤ 2000, trivial).
5. **Trimming matches polling.** If the log was trimmed (cap 4000 → last 2000), an old
   `after_index` simply projects from the trim boundary onward — identical to `events[since:]`
   in `Session.snapshot`. No data loss beyond what polling already has.

## 6. Client contract

The browser (and any consumer) maps envelopes back to the legacy event shape and reuses
the existing renderer (`handleEvent`). The reconstruction is **exact**:

| Legacy event | Reconstructed from |
|---|---|
| `{kind, text, ts}` | `payload.kind`, `payload.text`, `payload.ts` |
| `{kind:"prompt", text, default, answered}` (+`answer`) | `payload` fields; `answered` drives one-time gate rendering |
| `{kind:"data:X", text, ts}` + snapshot data entry | `payload.data` — the consumer maintains its local data map as `snapData[kind] = payload.data` and passes it to `handleEvent(ev, snapData)` |

Rules for consumers:

- Dedupe by `event_id` (or `sequence`); identical redeliveries must be no-ops.
- Never re-render an already-rendered gate or panel (`state.rendered.*` guards apply).
- `type`/`stage` are metadata for subscribers; rendering keys off `payload`.

## 7. Transport binding: SSE (CR1's first transport)

The envelope is transport-agnostic; SSE is the first binding. The transport is
`GET /api/sessions/{sid}/events/stream`:

- `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.
- Each envelope is a named event frame:
  `id: {sequence}\nevent: aegis.events.v1\ndata: {envelope-json}\n\n`.
- Resume: honors `?since=N` query and the `Last-Event-ID` header (EventSource
  auto-reconnect) — replay begins at that index. `event_id` idempotence makes replay safe.
- Keepalive: a `: ping` comment frame after 15 s of idle.
- Terminal: the final envelope is emitted, followed by a named `event: stream.done` (or
  `event: stream.failed`) frame carrying `{"session_id", "state"}`, then the stream closes.
  *Deviation note:* the proposal (§5) said `done`/`error`; the implementation uses
  `stream.done`/`stream.failed` because the SSE `error` event name collides with the
  browser's connection-error event on `EventSource` (`onerror`), which would make a
  terminal frame indistinguishable from a network failure. This is a framing detail only —
  the envelope protocol is unchanged.
- Feature-gated: 404 when `AEGIS_FEATURE_SSE` is off (frontend falls back to polling).
- Forced-failure rollback: if `EventSource` errors mid-session (network loss, proxy
  `Content-Type` mangling, or a 404 the client only discovers after connecting), the
  client falls back to `poll()` with resume semantics and POSTs a client beacon to
  `/api/metrics/client` (`{"session_id", "fallback": 1}`). Verified behavior for the
  feature gate (no stream attempt) and the forced-failure case (attempt then rollback).
- The stream carries the same scan data as the polling endpoint — nothing more.

## 8. Conformance (required tests)

The bus implementation must satisfy, via `tests/test_bus.py`, `tests/test_sse.py`:

1. Every emitted envelope has exactly the 8 fields; `protocol == "aegis.events.v1"`.
2. Projection is 1:1: sequence contiguous, content identical to `snapshot().events`
   (kind/text/ts/default/answered/data).
3. Every emitted `type` is in the registry; every legacy kind in the wild maps via the
   registry (no unmapped kinds silently dropped).
4. `prompt` reflection: an unanswered prompt projects `prompt.asked`; after
   `post_answer`, the same index projects `prompt.answered` with `answer`.
5. Stage table: walking every known agent header resolves the documented stage, unknown
   headers leave the stage unchanged, terminal header resets to `null`.
6. SSE framing: named `aegis.events.v1` frames with correct `id:`, keepalive after idle,
   and terminal close; `?since`/`Last-Event-ID` resume; 404 when the flag is off.
7. Self-containment: a `data:*` envelope alone contains the full artifact (`payload.data`).
