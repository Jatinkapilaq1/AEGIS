# CR2 — Conversational Security Workspace

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved.
>
> Product Bible refs: `22` CR2, `10` §6a–§6d, `14`, `15`, `16`, `17`, `18`, `19`, `20`,
> `21`, `23` (M2/M3/M6/M11), `24` (Cursor §6.2, Claude §5.2, Perplexity §6.3), `25`
> (§1 ARD, §3, §4), `08` Phase 2.
> Binding protocol: `docs/specs/event_protocol_v1.md` (v1.0). Companion spec created by
> this proposal: `docs/specs/conversation_contract_v1.md`.
> Predecessor: CR1 (approved, implemented, verified — `22` CR1 status).

---

## 0. Binding amendments (approved with the proposal)

The proposal is approved with **nine mandatory engineering amendments** plus one
architecture requirement. They are not feature additions — they are constraints. The
conversation contract lives in `docs/specs/conversation_contract_v1.md` (created in this
release); the event protocol remains `event_protocol_v1.md`, extended in the same change
that introduces each producer (spec §3.2).

1. **The bus is the conversation.** No second transport, ever. Every user utterance and
   every AI response rides `aegis.events.v1` through the existing event bus. AI responses
   stream to the client through the **same** SSE/poll transport as scan events. The only
   sanctioned exception is the pre-session greeting Q&A (no session exists yet); it is
   transient and never persisted to a session.
2. **One stream, typed messages.** Conversation messages are session events (`user`,
   `chat`, `artifact`, `intent`, `llm.*` kinds) appended to the **same** `Session.events`
   log and projected 1:1 by the bus. There is no parallel transcript store. The thread *is*
   the session log.
3. **The AI Response Contract is mandatory.** Every AI-generated message follows
   Observation → Evidence → Reasoning → Conclusion → Recommendation layers with `refs[]`
   (per `16` §8). Any claim that cannot reference a real finding/engine/artifact/feed is
   emitted with `hypothesis: true`. No layer invents.
4. **The golden rule extends to conversation.** The AI explains, reports, recommends — it
   never *emits* a finding. An LLM turn may append `ai.response`; it never appends
   `finding.discovered`. Findings come only from live engines (`10` §1).
5. **Artifacts are append-only and versioned.** Regenerating an artifact creates a new
   version (never overwrites); retention keeps the last 5 per (session, type) plus any
   version a conversation message explicitly references (`19` §6).
6. **Memory is small, visible, correctable — and forgets on purpose.** LLM prompts never
   receive the raw transcript; they receive the resolved context stack (`17`), a bounded
   findings digest, a rolling summary, and the last N turns. Old turns are compacted into
   summary events, never silently dropped. Pinned context and pinned artifacts are exempt
   from compaction and retention pruning.
7. **Never fake.** `llm.*`/`thinking.*`/`artifact.created`/`session.*` become *emitted*
   types only because CR2 introduces real producers — and only when real work happens. No
   fabricated "Thinking…" frames. Token-level layer streaming is deferred; thinking layers
   ship embedded in `ai.response` until a real token-streaming producer exists.
8. **Modes are context, not pages.** Workspace modes change the offered intent set, the
   context panel content, and the suggestion chips **within the same workspace shell**.
   They never create a new navigation surface (`20` §2). The conversation column never
   changes.
9. **Classic parity gate.** The classic UI continues to work byte-for-byte (flag off)
   until the workspace passes the feature-parity checklist (§11). Only then does the
   default flip and the classic entry point retire (**Replace, Don't Accumulate**, `10` §6c).

**Architecture requirement:** introduce the **orchestration layer** (`14` §3) as a thin
additive seam *in front of* the existing agent — `aegis/commands/` (intent router) +
`aegis/conversation/` (turn orchestration, memory, interruption) + `aegis/context/`
(resolution) + `aegis/artifacts/` (registry) — with the existing pipeline, 11 routes,
session engine, reports, and extension untouched except the single sanctioned additive stop
capability (§7, §19 risk "session-engine coupling"). The frontend monolith (`D-04`) splits
into offline ES modules behind the existing static serving.

**CR2 deliverable expectations** — users notice exactly these transitions: (1) the
assessment runs *inside a conversation* — URL input still starts it, but after it the user
is talking to a security engineer, not watching a dashboard; (2) every classic action is
reachable as a follow-up question, a slash command, or ⌘K — and produces the **same**
result the old button did; (3) artifacts live beside the thread, versioned and reopenable;
(4) nothing else changes until parity is proven. If users can no longer do anything they
could do before, we moved too fast.

**CR2 exit criteria** — complete only when all of these hold: classic UI green with the
workspace flag off (exact prior behavior) · workspace feature-parity checklist all
green · conversation consumes the bus (no second transport) · AI response contract
enforced (hypothesis labeling) · interruption rules implemented and unit-tested ·
context stack live (`GET /api/context`) and correctable · artifacts versioned and
reopenable · memory compacts without data loss beyond policy · palette/slash intents
produce results identical to the old buttons · E2E classic + additive workspace checks
green · `pytest` green · Product Bible updated (debt D-04/D-12/D-02 closed, `22` CR2
marked) · metrics from `25` §4 instrumented (palette usage, conversation depth, explain
usage, artifact creation).

**Engineering philosophy for every release:** *Build for CR4 while implementing CR2* —
every decision today makes multi-agent (`14` §7), artifact investigation (CR3), and the
copilot (CR4) easier, not harder. No rewrites; carefully layered capabilities.

---

## 1. Capability Name

**CR2 — Conversational Security Workspace.** The release that turns AEGIS from a scanner
into an AI security engineer: conversation becomes the primary interface over the existing
engines, driven by an intent router, a live context stack, a conversation state model,
first-class artifacts, bounded memory, and defined interruption semantics — delivered as
the additive workspace shell with a classic parity gate.

> Users should feel: **"I'm collaborating with a security engineer."**

## 2. Purpose

Implement the workspace defined in `14`–`21` as CR2 of `22`: an additive, flag-gated
conversation layer *in front of* the untouched scanner pipeline. CR2 makes every existing
capability (scan, audit, report, explain, attack path, compliance, verify) expressible as
a message, a slash command, or a ⌘K palette action — all funneling through one intent
router (`15`) — while the assessment itself streams over the CR1 event bus (`16` §3). It
is the release where the interaction model stops being "paste URL → scan → report → done"
and becomes "conversation → AI orchestrates tools → artifacts appear → conversation
continues" (`14` §1).

## 3. User Value

- **The scanner explains itself.** Every finding already carries evidence; now a user can
  *ask* "what should I fix first?" and get an answer grounded in that evidence, in the
  doctor's voice (`23` §6), with reasoning they can expand.
- **No more menu hunting.** Any action is a message, `/slash`, or ⌘K. Palette rows resolve
  context before they run — "Audit [microsoft.com]" — so nothing surprises.
- **Context is never re-explained.** "Explain finding 3" knows which finding, which
  session, which asset (`17`). The context strip shows exactly what AEGIS thinks it is
  talking about, and one click corrects it.
- **Artifacts become keepers.** The risk dashboard, attack path, report, fix plan, and
  certificate are typed, versioned, and live *beside* the conversation — reopenable days
  later via deep link, never lost in a modal.
- **The assessment is interruptible without losing the thread.** Follow-up questions run
  in parallel with a live scan; a cancel stops at a checkpoint and preserves partial
  results; the conversation is never a broken modal (`21` §4).
- **Migration is honest.** The classic dashboard keeps working until the workspace proves
  equal — then the obsolete entry point retires instead of accumulating (`10` §6c).

## 4. Current Architecture

What CR2 builds on (verified against the CR1 codebase):

- **Session engine** (`aegis/web/driver.py`): `Session` with `events` (append-only,
  capped 4000→2000), `data` (artifacts: findings, attack, risk, narrative, report),
  `state` (pending|running|done|error), `answers` queue, persistence to
  `data/sessions/{sid}.json`, registry with per-target dedupe. The agent's `ui.*` calls
  (`aegis/ui.py`) are the producer seam.
- **Event bus** (`aegis/web/bus.py`): projects `Session.events[after_index:]` into
  `aegis.events.v1` envelopes (8 fields, 1:1, sequence == index); `TYPE_BY_KIND` +
  `STAGE_TABLE` + `REGISTERED_NOT_EMITTED` (reserves `llm.*`, `thinking.*`,
  `artifact.created`, `session.resumed/closed`); metrics singleton. SSE transport
  (`server.py` `/events/stream`) streams envelopes, resumes via `since`/`Last-Event-ID`,
  404s when `AEGIS_FEATURE_SSE` is off.
- **Conversation surface today**: `POST /api/sessions/{sid}/chat` is **stateless** — a
  single-shot LLM call returning `{reply}`, no history, no streaming, no persistence. Two
  consumers: the composer (`sendChat`) and the per-finding Explain button. Gates are the
  only stateful interaction (`prompt` events + `post_answer`, bus projects
  `prompt.asked → prompt.answered`).
- **Frontend** (`aegis/web/static/index.html`, ~1,210 lines, single file): `state`
  object, `poll()`/`stream()`/`useStream()` transports into one `handleEvent`, `#welcome`
  with `#targetInput`, sidebar `#sessions`, composer `#composer`, reports modal `#overlay`,
  status pill, `#auto` autopilot. No modules, no CDN, offline.
- **Config** (`config/settings.py`): env-driven; `FEATURE_SSE` is the first flag.
- **LLM** (`aegis/reasoning/llm.py`): synchronous OpenAI-compatible `chat()`; `MockReasoner`
  fallback when offline. **No cancellation** of running scans (web "stop" is absent).
- **Routes**: 11 stable routes (+ CR1's additive `events/stream`, `/api/metrics`,
  `/api/metrics/client`). Extension (PhishGuard) uses `/api/lookup`, `/api/health`,
  `/api/sessions`, `/api/sessions/{sid}/report`. CLI (`main.py`) shares the agent.

Gaps CR2 closes: no conversation history/memory · no context awareness beyond a 10-line
findings digest · no intent routing · no artifacts as first-class objects · no
interruption model · no palette/slash · no workspace shell.

## 5. Proposed Architecture — the conversational workspace

CR2 is **interaction architecture**, not visual polish (`23` §10 governs feel; `11`/`12`
tokens are reused, not redesigned). Every component below emerges from the conversation
state model (§5.3) and the workspace modes (§5.10).

The four new layers from `14` §4 become code:

```
        WORKSPACE SHELL (frontend ES modules, offline)
  sidebar · conversation column · context panel · composer · ⌘K palette
                │ intents / turns
        ORCHESTRATION LAYER (NEW, additive)
  aegis/commands (intent router) ─ aegis/context (stack) ─ aegis/conversation
  (turn worker · memory · interruption) ─ aegis/artifacts (registry)
                │ invokes existing workflows; events flow back through the bus
        EXISTING PIPELINE (untouched): agent.py · engines · reasoning ·
        reporting · compliance · fixes · Session (additive stop flag only)
        PERSISTENCE: data/sessions/*.json · data/artifacts/ · reports/
```

### 5.0 The ten architectural questions — index

| Q | Question | Section |
|---|---|---|
| 1 | How conversation coexists with the existing interface | §5.1 |
| 2 | URL input → Assessment → Conversation without breaking muscle memory | §5.2 |
| 3 | Conversation State Model (state diagram) | §5.3 |
| 4 | Streaming integration with CR1 (no duplicated logic) | §5.4 |
| 5 | Artifacts as first-class citizens | §5.5 |
| 6 | Command Palette architecture | §5.6 |
| 7 | Conversation Memory | §5.7 |
| 8 | Interruptions (queue/parallel/pause/cancel/resume) | §5.8 |
| 9 | AI Response Contract | §5.9 |
| 10 | Migration Strategy (Replace, Don't Accumulate) | §11 |
| — | Workspace Modes (Explore/Assess/Investigate/Remediate/Report/Monitor) | §5.10 |

### 5.1 Coexistence — conversation *beside* the interface (Q1)

- The workspace is an **additive shell over the existing `index.html`**, not a rewrite.
  `AEGIS_FEATURE_WORKSPACE` off → the exact current UI, byte-for-byte (same DOM, same
  functions, same polling/streaming). On → the workspace layout: sidebar regrouped
  (`18` §3), greeting (`18` §2), context strip, context panel, palette, conversation
  renderer. Both modes share the **same** data, endpoints, and transport.
- Incremental rollout: the flag ships **off** while workspace checks are added to E2E
  (Part D); the feature-parity checklist (§11) must pass before the default flips.
- Replace, Don't Accumulate (`10` §6c): classic flows are *not* duplicated forever. The
  reports modal, the format picker, the sidebar "Scan" affordance, and the stateless
  `/chat` are the flows being replaced; they survive only as flag-gated compat paths until
  parity is proven, then they retire (logged in `06`, executed in §11).

### 5.2 The transition without breaking muscle memory (Q2)

The existing muscle memory is: *paste a URL → watch the assessment → get the report.* CR2
preserves step one exactly and makes the next two conversational:

```
 URL input (unchanged #welcome → POST /api/sessions)
      │
      ▼
 Assessment streams into the conversation thread (stages, findings — same events,
 same handleEvent rendering, now in-thread; CR1 transport unchanged)
      │
      ▼
 "Security Assessment Completed" (terminal)
      │
      ▼
 The thread holds the results AS conversation (findings, risk dashboard, attack path
 as artifacts) and the composer invites follow-up: "Explain the top finding",
 "Generate the board report", "What should I fix first?" — each is an intent that
 calls the SAME endpoint the old button called.
```

- The URL field stays the primary CTA in the greeting (the fastest path to a scan).
  Typing a URL + Enter = `scan` intent (`15` §3) with `target` already filled — no dialog.
- The format picker becomes a chip-choice *inside the report intent* (one question, `15`
  §5), not a modal.
- Every old button has a named intent twin (the parity table, §11); until parity is
  proven the old buttons remain and produce identical results.
- The transition is therefore: **input unchanged, middle becomes a thread, end becomes a
  conversation.** Nothing a user could do in classic mode is unreachable in workspace mode.

### 5.3 The conversation state model (Q3)

Two orthogonal machines: the **thread** (the conversation lifecycle) and the **assessment**
(the existing `pending|running|done|error`). The mode (§5.10) is a derived third
dimension.

**Thread states** (the conversation lifecycle):

```
        ┌──────────────────────────────────────────────────────────┐
        │                  WORKSPACE SHELL (1)                     │
        │      mode · context stack · thread · composer · ⌘K       │
        └──────────────────────────────────────────────────────────┘
                                     │ intent (scan/audit/open …)
                                     ▼
        greeting ─────────────► bound ──► echoed ──► running ──► complete
        (no session)   (create/   (session   (work streams:  (terminal;
         Explore mode   open      attached;  stages/findings/  follow-ups
                        session)  idle)      artifacts)        continue)
                                     ▲        │   │      ▲
                                     │        │   ▼      │ cancel
                                     │        └──► asking ◄──┘
                                     │             (gate prompt
                                     │              awaiting answer
                                     │              / skip / auto)
                                     ▼
                                   interrupted ──resume/continue──► running
                                   (partial results preserved,
                                    labeled "assessment interrupted")

   concurrent overlay states (may co-occur with the above):
     answering      — an LLM turn in flight (llm.started → ai.response)
     interrupt_req  — a cancel/redirect requested, honored at the next checkpoint
```

Transition table (the contract the interruption manager enforces — §5.8):

| From | To | Trigger | Notes |
|---|---|---|---|
| `greeting` | `bound` | Intent that creates/opens a session | Pre-session Q&A stays in greeting (transient) |
| `bound` | `echoed` | Intent submitted | Router echo rendered in-thread (`15` §4) |
| `echoed` | `running` | Workflow accepted | One clarification max, then runs |
| `running` | `asking` | A `prompt` gate needs an answer | Widget rendered; workflow blocked |
| `asking` | `running` | Answered / skipped / autopilot | Existing `post_answer` path |
| `running` | `interrupted` | Cancel/redirect | Cooperative stop at stage boundary (§5.8 R5) |
| `interrupted` | `running` | Continue / new intent | Partial results preserved |
| `running` | `complete` | Terminal `done`/`error` | Thread stays open; follow-ups continue |

**Conversation = the session log.** Each message is an event with its own lifecycle:

```
 user ─► intent.recognized (echo) ─► [work: stage/finding/artifact events]
                                        ─► [gate: prompt.asked → prompt.answered]
                                        ─► llm.started ─► ai.response (layers)
                                        ─► artifact.created / artifact.updated
                                        ─► (optional) memory.compacted
```

**Thread state includes:** the bound session id, the message cursor (`since`), the
context stack (§5.7), **pinned findings/artifacts** (exempt from compaction/retention),
and **active commands** (in-flight intents + the turn queue — §5.8). The frontend store
(`state.store`) formalizes this; `driver.py` already persists the log, so the thread
resumes on reload with zero schema change.

### 5.4 Streaming integration with CR1 — the bus *is* the conversation (Q4)

No duplicated logic. The CR1 pipeline — `Event Producer → Event Bus → Transport → Client`
— is extended, not forked:

- **User message** → `POST /api/sessions/{sid}/turn` appends a `{kind:"user"}` event to
  `Session.events` (bus projects `user.message`), spawns a turn worker.
- **Turn worker** (real producer) appends `{kind:"llm", ...}` (`llm.started`),
  runs the response builder (§5.9), appends `{kind:"chat", layers, hypothesis, artifacts}`
  (`ai.response`). The bus projects these 1:1 like every other event.
- **Client receives the answer through the same stream it already has open.** The SSE
  transport (or the polling fallback) delivers `ai.response`; the frontend renders it with
  the same `handleEvent`→renderer path. The POST returns `{accepted: true}` immediately —
  no blocking request, no second channel.
- **New event types** promoted/added to the registry in the same change as their
  producers (spec §3.2 rule): `user.message`, `intent.recognized` (echo), `llm.started` /
  `llm.completed` / `llm.error` (promoted), `ai.response`, `artifact.created` (promoted),
  `session.resumed` / `session.closed` (promoted), `memory.compacted`. `ai.thinking` is
  registered but **not emitted** until token-level layer streaming exists (never-fake).
- Replay/resume/multi-tab all work unchanged because the conversation lives in the same
  cursor. The existing `poll()` remains the automatic fallback exactly as in CR1.
- The **pre-session greeting Q&A** (`POST /api/assistant`) is the single exception — no
  session exists, so there is no stream to ride. It returns a response-contract JSON,
  rendered transiently in the greeting thread, never persisted.

### 5.5 Artifacts as first-class citizens (Q5)

- **Registry + storage** (`19` §4): `data/artifacts/registry.json` (metadata index) +
  `data/artifacts/{sid}/{type}/v{version}.{ext}`. Reports stay in `reports/` and are
  **indexed by reference** (never duplicated, never regenerated by the registry).
- **CR2 artifact set (v1):** Risk Dashboard, Attack Path, Compliance Matrix, Executive
  Summary, Report (pdf/docx/xlsx, referenced), Fix Plan, Verification Certificate. Each is
  derived from existing data (`session.data`, `compliance.map_findings`,
  `fixes.generate_fix`, report files) — **no new engines, no new generation logic** beyond
  the registry lifecycle.
- **Lifecycle** (`19` §3): `proposed → generating → ready → (versioned | archived)`.
  `generating` = a stage chip in the thread; `ready` = an `artifact.created` message with
  an inline preview card and "Open in panel". Never a popup (`18` §6).
- **Versioning** (`19` §6): monotonic per (session, type), append-only, retention 5,
  message-referenced versions pinned. A regenerated report for the same session is `v2`;
  the thread links to the latest.
- **Reopening:** `GET /api/artifacts/{id}` serves the payload (traversal-guarded, same
  pattern as `/api/reports/{name}`); deep link `?art=<id>` restores the thread and loads
  the artifact in the context panel (`19` §7, `20` §5). `?sid=` and `?target=` deep links
  continue to work.
- **Beside, not instead of:** the conversation remains the index (`16` §5) — selecting an
  artifact scrolls to its generating message.

### 5.6 Command Palette architecture (Q6)

Every input — natural language, `/slash`, ⌘K — converges on one pipeline (the
orchestration layer):

```
Intent Recognition ─► Context Resolution ─► Permission Check ─► Command Execution
      │                     │                    │                   │
   slash match → keyword    slots filled from    legal gate +        handler calls the
   rules → LLM fallback,    context stack (17):  authorized-target   SAME endpoint the
   constrained to the       target/finding/report notice; destructive old button called
   intent registry (15 §4)  omitted → 1 question intents gated;      (15 §3 route table)
                                 ──────────────────────────────────────┴─────────────►
   Conversation Update ◄───────── Artifact Generation ◄──────────────────────────────┘
   echo + every step        workflows emit artifact.     (unchanged agent / report /
   streams into the         created/updated (19)          compliance / fixes)
   thread via the bus
```

- **Server router is canonical** (`aegis/commands/`): `registry.py` (intent table:
  name, aliases, slot schema, handler, gate — `15` §3), `router.py`
  (classify → resolve → authorize → dispatch), `handlers.py` (one thin handler per intent,
  each calling existing functions/routes). `POST /api/intent` is the single choke point —
  the browser palette, slash, the composer, and (later) the extension and CLI all use it.
  *Justified deviation from `22` M3 ("first cut runs in the browser"):* the *palette UI*
  is browser-side, but the *router* is server-side so routing + permissions are one source
  of truth and reusable by other surfaces (Build for CR4). Old buttons are untouched and
  still work during validation.
- **Classification** (`15` §4): slash exact match (instant) → keyword/pattern rules
  (deterministic, offline) → LLM fallback constrained to the registry. Every classified
  intent is echoed in-thread before acting (`21` §2, transparency).
- **Ambiguity** (`15` §5): never six questions. Prefer context; one chip-question at most
  (target, report format, audience inferred from wording).
- **Palette** (`15` §6, `18` §7): ⌘K/Ctrl+K; sections Actions / Sessions / Reports /
  Assets / Settings / Findings / Agents (placeholder) / Extensions; search-first;
  each row resolves context before display ("Audit [microsoft.com]"); Enter runs, Esc
  closes, focus returns to the composer. Slash (`/`) in the composer opens the inline
  completion list.

### 5.7 Conversation memory (Q7)

What AEGIS **remembers** (and deliberately forgets) — a hierarchy with explicit lifetime:

| Tier | Stores | Lifetime / persistence | Used by the AI for |
|---|---|---|---|
| **Transient** | resolved slots, echo, in-flight turn state | end of turn; in-memory | the current turn only |
| **Thread (complete record)** | full session event log (scan + conversation) | persisted `data/sessions/{sid}.json`; registry prunes to 12 sessions | nothing directly — the record of record |
| **Context stack** | current asset/session/report/finding + last-activity | persisted (localStorage + derived from registry); correctable, pinnable (`17` §5) | **every** AI response's subject ("explain finding 3") |
| **Long-term knowledge** | pinned assets/findings, preferences (default format, auto-approve, depth) | persisted per-machine; correctable | honoring defaults and pins |
| **Rolling summary** | compacted memory of turns beyond the context window | persisted in the log as `memory.compacted` events | the LLM's picture of the conversation |
| **Artifact versions** | last 5 per (session, type) + pinned | `data/artifacts/` | reopening, audit story |

What AEGIS **deliberately forgets**:

- **Raw transcript tokens beyond the context window** — replaced by the rolling summary,
  never fed to the LLM wholesale.
- **Old artifact versions** beyond retention (unless pinned by a message).
- **No training memory** — the model never injects prior sessions into a new session's
  findings (golden rule).
- **No cross-session raw data** in a prompt; the context stack is the only cross-session
  input, and it is explicitly echoed so the user can correct it.

**Context-window management (compaction rule):** an LLM prompt is built from (1) the
resolved context stack, (2) a bounded findings digest (the existing `_chat_context`
pattern, capped), (3) the rolling summary, (4) the last N raw turns (default 12), and (5)
the specific artifact/report being discussed — **never** the full log. When the thread
exceeds the budget, older turns are appended to a `memory.compacted` summary event by the
worker (deterministic, offline — the summary lists topics/decisions, no fabrication).
Pinned findings/artifacts are excluded from compaction and pruning (`17` §5).

**Memory is visible and correctable:** the context strip (asset › session › report ›
finding) renders exactly what the AI will assume; each scope is a correctable select
(`17` §5). Preferences live in the same block so "Generate the PDF" honors the default
format.

### 5.8 Interruptions (Q8)

The rule set the interruption manager (`aegis/conversation/interrupt.py`) enforces:

**R1 — Follow-up questions during a running assessment are PARALLEL.** The composer never
locks while a scan streams (`21` §3). "Explain finding #4" mid-scan spawns a turn worker
that reads the **current** context and evidence; the scan is never paused. Events
interleave in the log by timestamp; the thread reads top-to-bottom as a live operation
(`16` §3).

**R2 — Turns are QUEUED, not dropped.** If a second question arrives while one is
answering, it enters the session turn queue (FIFO, bounded at 5). Each turn is a distinct
`user`/`ai.response` pair. Overflow → a gentle in-thread notice, not a silent loss.

**R3 — Gate prompts always interrupt (blocking), and are never displaced.** A `prompt`
widget waits for answer / skip / autopilot. A user question sent while a gate is open is
queued behind the gate; the gate stays on screen until resolved.

**R4 — REDIRECT.** A new intent mid-flow ("actually, compare with last week") interrupts
the current workflow at its next checkpoint, records the state, and starts the new intent
in the same thread; the old thread's messages are history (`21` §4.3).

**R5 — CANCEL (cooperative stop at stage boundaries).** "Stop this assessment" sets a
`stop_requested` flag on the `Session` (additive; `Session.request_stop()`). The web emit
path honors it **at stage boundaries only** (`kind == "header"`) — never mid-write (`21`
§4.2). Partial findings already produced are preserved and labeled "assessment interrupted
— partial results". The thread transitions to `interrupted`; resume/continue re-runs the
assessment preserving the interrupted one as history. *(Hard mid-engine stop is deferred
to Phase 4's engine runner — D-08 — where cancellation is a first-class deliverable; CR2
delivers the interaction contract and the checkpoint stop.)*

**R6 — Cancel applies to queued and LLM work too.** An in-flight turn checks the flag
before appending `ai.response`; canceled turns append `session.closed`-style closure or are
marked canceled, never half-rendered. Queued turns are drained and marked canceled on
explicit cancel of the *thread*.

**R7 — Cancel the workflow, not the thread** (`21` §4.1). Interrupting the assessment
leaves the conversation, history, and partial results intact. Other threads (other
sessions) are unaffected — sessions run independently (`16` §10).

**R8 — Every interruption is surfaced honestly.** The thread states what was stopped,
what is safe, and the next action (resume / continue / new intent) — the `23` §4 error
shape, applied to interruptions.

**R9 — Pause.** Explicit pause is NOT in CR2 (no mid-engine suspension); if asked, AEGIS
says so honestly and offers cancel-at-checkpoint or "continue in the background" instead
(`21` §5, never pretending).

### 5.9 The AI response contract (Q9)

The canonical response model (`aegis/conversation/response.py`), emitted as `ai.response`:

```json
{
  "event_id": "ab12cd34ef56:41",
  "type": "ai.response",
  "stage": "attack_path",
  "payload": {
    "kind": "chat",
    "text": "L1: your login form is exposed to SQL injection... Recommend: parameterize queries and re-verify.",
    "ts": 1783449400.0,
    "layers": [
      { "level": "observation",    "text": "The login form at /login is probed by the active engines.",
        "refs": ["finding:7", "engine:AEGIS Passive"] },
      { "level": "evidence",       "text": "Engine output reproduces the injection vector; matched URL /login.",
        "refs": ["finding:7", "evidence:7-1"] },
      { "level": "reasoning",      "text": "The finding chains into the attack path as step 2.",
        "refs": ["attack_path:v1"] },
      { "level": "conclusion",     "text": "This is a high-severity, reachable issue.",
        "refs": ["risk:v1"] },
      { "level": "recommendation", "text": "Parameterize queries, then re-run verification.",
        "refs": ["fix_plan:v1", "control:2.1"] }
    ],
    "artifacts": ["artifact:fix_plan:v1"],
    "hypothesis": false
  }
}
```

Rules:

- `text` is the L1 default (conclusion + recommendation in plain English, doctor's voice —
  `13`, `23` §6). `layers` are L2; evidence/raw refs are L3 (progressive disclosure,
  `03`/`13`).
- Every layer carries `refs` to **real** objects (finding ids, engine names, artifact ids,
  controls, feeds). A response whose claim cannot be referenced is emitted with
  `hypothesis: true` and labeled "hypothesis — general guidance, not from your scan"
  (`10` §1, `24` §5.1 never-copy).
- The response builder wraps the existing LLM (`aegis/reasoning/llm.py`) + `MockReasoner`
  fallback; offline → deterministic layers marked "AI offline — deterministic fallback"
  (`16` §11, `13` §10). It never emits a finding (amendment 4).
- The same contract covers `/api/assistant` (greeting Q&A, transient) and `/turn` (threaded).

### 5.10 Workspace modes — same workspace, different context

Modes are **contextual lenses**, exactly the pattern Cursor's Edit/Chat/Agent made users
expect (`24` §6.2 — borrow the mode pattern, never-copy autonomy). A mode = the offered
intent set + context-panel arrangement + suggestion chips + default artifact focus. Modes
are **derived from the context stack + active intent** (§5.3) and **overridable**
explicitly via palette/slash. They are not pages (`20` §2) — the conversation column is
identical in every mode.

```
                   derived from (context stack + active intent)
   greeting ──► EXPLORE ◄── complete ──► INVESTIGATE ──► (finding) ──► REMEDIATE
                  │                                                       │
        scan/audit intent                                          verify/fix intent
                  ▼                                                       │
                ASSESS ──► (report intent) ──► REPORT ◄───────────────────┘
                  │
        monitor/status intent
                  ▼
                MONITOR (Phase 7 wiring; v1 shows risk evolution from past sessions)
```

| Mode | Purpose | Active when | Intents offered | Context panel | Suggestion chips |
|---|---|---|---|---|---|
| **Explore** | Learning, questions, explanation, education | `greeting` / idle | scan, audit, explain, status, help | Context stack + assets | "Audit <asset>", "Explain top finding", "Open last assessment", "Try the DVWA lab" |
| **Assess** | Running assessments, watching progress, investigating results | session `running`/`asking` | scan (start/continue), report, explain, stop | Live engine progress + stage status | "What's happening now?", "Explain finding N", "Generate the report" |
| **Investigate** | Evidence, attack graph, timeline, artifacts | session done + finding/artifact selected | explain, attack-path, compare, compliance, open | Findings list, risk dashboard, attack path, evidence viewer | "Explain finding N", "Show attack path", "Compliance matrix" |
| **Remediate** | Fixes, verification, patch planning | fix workflow started / fix plan ready | fix, verify, cert | Fix plan artifact, verification certificate | "Fix plan", "Verify remediation" |
| **Report** | Executive / technical / compliance / export | report intent run / report ready | report (all audiences + formats), ceo | Report preview + download, format chips | "Board summary", "PDF / DOCX / Excel" |
| **Monitor** | Continuous monitoring, history, risk evolution | status/monitor intent (Phase 7 placeholder) | status, open, monitor (placeholder) | Risk evolution chart from past sessions | "How's my posture?", "What changed since last scan?" |

Mode rules:

1. **Mode is thread state** — persisted with the thread, correctable (a `/report` or ⌘K
   mode row switches it explicitly).
2. **Transitions are proposed, not forced.** On terminal, AEGIS proposes "Assessment
   complete — entering Investigate. Open the attack graph?" (a chip, never an auto-navigate).
3. **Modes gate the composer** — the intent registry is filtered per mode; an intent from
   outside the mode's set is either offered as a transition or answered with the correct
   path (no dead ends).
4. **Modes never change the thread's data** — same session, same events; only attention
   and affordances change.

### 5.11 Orchestration layer & frontend architecture

- **Backend** (all additive): `aegis/commands/`, `aegis/context/`, `aegis/conversation/`,
  `aegis/artifacts/`. The existing `agent.py` pipeline, engines, reasoning, reporting,
  compliance, fixes, and 11 routes are untouched. `driver.py` gains only the sanctioned
  additive stop flag (§7).
- **Frontend**: `index.html` becomes the workspace host; the monolith splits into offline
  ES modules behind the existing static serving (`aegis/web/static/js/`): `store.js`
  (formalized state + modes), `api.js`, `transport.js` (existing stream/poll selection),
  `conversation.js` (renderer — the same `handleEvent` logic, extended for new kinds),
  `palette.js`, `context-panel.js`, `artifacts.js`, `modes.js`, `composer.js`, `main.js`.
  Classic layout is one flag-gated render mode of the same modules — the DOM classes E2E
  targets remain present in classic mode (`22` §8). No CDN, no build step, offline.

### 5.12 Visual scope — interaction architecture, not visual polish

CR2 **does not** redesign visuals: `11` tokens and `12` motion are reused as-is; the
workspace reuses existing components (stage chips, finding cards, risk gauge, attack-path
cards) in the conversation column. The only new *visual* elements are structural — the
context strip, the palette overlay, and the artifact inline-preview card — and they are
specified here only as layout/behavior, with their exact styling deferred until
implementation against the existing design system. A design review that starts "prettier
components" without a behavioral justification fails this release's gate.

---

## 6. Files Added

| File | Purpose |
|---|---|
| `docs/specs/conversation_contract_v1.md` | CR2's companion spec: message model, state machine, response contract, interruption rules, modes, memory policy |
| `aegis/context/__init__.py` | Context resolver (`17` §3/§4): resolution order, stack shaping, `GET /api/context` |
| `aegis/commands/__init__.py` | Intent router package |
| `aegis/commands/registry.py` | Intent table (`15` §3): names, aliases, slot schemas, handlers, gates |
| `aegis/commands/router.py` | Classify → resolve → authorize → dispatch (`15` §4/§9) |
| `aegis/commands/handlers.py` | One thin handler per intent, calling existing functions/routes |
| `aegis/conversation/__init__.py` | Turn orchestration: `/turn` worker, queue, cancellation |
| `aegis/conversation/response.py` | AI Response Contract builder + schema + hypothesis labeling |
| `aegis/conversation/memory.py` | Context digest, rolling summary (`memory.compacted`), prompt budgeting |
| `aegis/conversation/interrupt.py` | Interruption manager: state machine + rules R1–R9 |
| `aegis/artifacts/__init__.py` | Artifact registry, lifecycle, versioning, retention, serving |
| `aegis/web/static/js/store.js` | Formalized thread/mode/queue state |
| `aegis/web/static/js/api.js` | API client (existing + new routes) |
| `aegis/web/static/js/transport.js` | Existing stream/poll selection, lifted from index.html |
| `aegis/web/static/js/conversation.js` | Renderer: legacy kinds + `user`/`chat`/`artifact`/`intent`/`llm` |
| `aegis/web/static/js/palette.js` | ⌘K palette + slash completion |
| `aegis/web/static/js/context-panel.js` | Context strip + artifact panel |
| `aegis/web/static/js/artifacts.js` | Inline previews, version list, deep links |
| `aegis/web/static/js/modes.js` | Mode derivation + transitions |
| `aegis/web/static/js/composer.js` | Composer (slash, ⌘K affordance, chips) |
| `aegis/web/static/js/main.js` | Bootstrap: mode selection, transport, palette wiring |
| `tests/test_context.py` | Resolution order, stack shaping, correctability |
| `tests/test_commands.py` | Registry integrity, classification, echo, ambiguity |
| `tests/test_conversation.py` | Response contract, hypothesis labeling, turn → bus mapping |
| `tests/test_turn.py` | `/turn` end-to-end: `user` → `llm.started` → `ai.response` on the stream + under poll |
| `tests/test_memory.py` | Compaction, prompt budget, pinned exemption, retention |
| `tests/test_artifacts.py` | Lifecycle, version monotonicity, registry integrity, deep link |
| `tests/test_interrupt.py` | R1–R9: parallel, queue, redirect, cancel-at-checkpoint, gate rules |
| `tests/test_modes.py` | Mode derivation, transitions, intent-set gating |

## 7. Files Modified

| File | Change |
|---|---|
| `aegis/web/server.py` | Add `/api/context`, `/api/intent`, `/api/sessions/{sid}/turn`, `/api/sessions/{sid}/stop`, `/api/sessions/{sid}/artifacts`, `/api/artifacts/{id}`, `/api/assistant`; `features.workspace` on `/api/health`; metrics additions |
| `aegis/web/bus.py` | Add type mappings for new kinds (`user`, `chat`, `artifact`, `intent`, `llm`, `resumed`, `closed`, `compacted`); promote reserved types (§5.4); metrics (turn latency, conversation depth) |
| `aegis/web/driver.py` | **Sanctioned additive only:** `Session.request_stop()` + stop flag honored at `kind == "header"` emit; `data["interrupted"]` marker; interrupted persist path. No state-schema change |
| `aegis/web/static/index.html` | Host page: load ES modules; flag-gated classic vs workspace render |
| `config/settings.py` | Add `FEATURE_WORKSPACE` |
| `.env.example` | Document `AEGIS_FEATURE_WORKSPACE` |
| `docs/specs/event_protocol_v1.md` | §3 registry additions for CR2 producers (spec-§3.2 rule: same change as producer); §5 note on conversation events |
| `tests/conftest.py` | Extend fixtures (in-process session + turn worker) |
| `J:\AEGIS\.tmp\e2e\e2e.mjs` | Additive Part D: workspace checks after classic checks |
| `docs/product/22_MIGRATION_PLAN.md` | Mark CR2 implemented; record deviations |
| `docs/product/06_TECHNICAL_DEBT.md` | Close D-04, D-12, D-02 (frontend split, requirements, tests scaffolding) — partial per §11 |
| `docs/product/08_PRODUCT_ROADMAP.md` | Phase 2 CR2 status |
| `docs/product/09_UI_UX_AUDIT.md` | Refresh if UI changed (per `10` §11) |

## 8. Files Unchanged

`aegis/agent.py`, `aegis/ui.py` (the producer seam stays the producer seam), all of
`aegis/intel/`, `aegis/reasoning/`, `aegis/reporting/`, `aegis/compliance/`,
`aegis/fixes/`, `aegis/promo/`, `phishguard/`, `main.py`, `web.py`, report generators,
`data/sessions/*.json` schema, `reports/`, **and all 11 existing routes and their
payloads** (the stateless `/chat` survives as the classic compat path, untouched, until
§11 retires it). No engine, finding-schema, or session-schema change.

## 9. API Changes

- **Add `GET /api/context`** — read-only resolved stack `{asset?, session?, report?,
  finding?}` + defaults; `?asset=` variant (`17` §4). No side effects.
- **Add `POST /api/intent`** — canonical intent route `{message?|intent?|source}` →
  `{echo, intent, slots, confidence, accepted}`; executes the workflow. Permission-gated
  per §5.6.
- **Add `POST /api/sessions/{sid}/turn`** — `{message}` → `{accepted: true, event_id}`;
  appends `user`; worker emits `llm.started`/`ai.response` through the bus. Queue +
  cancellation honored.
- **Add `POST /api/sessions/{sid}/stop`** — cooperative stop request (checkpoint cancel).
- **Add `GET /api/sessions/{sid}/artifacts`** — artifact list for the thread.
- **Add `GET /api/artifacts/{id}`** — serve artifact payload; path-traversal guarded
  (same pattern as `/api/reports/{name}`).
- **Add `POST /api/assistant`** — pre-session greeting Q&A; response-contract JSON;
  transient, never persisted.
- **Add `features.workspace`** on `/api/health` (additive; existing fields intact).
- **No existing route or payload changes.** `/chat` stays byte-identical for classic mode.

## 10. Database Changes

**No database.** Persistence stays JSON files. Additions, all additive:
`data/artifacts/registry.json` + payloads (artifact registry, `19` §4); conversation events
live inside the existing session JSON (no schema change — new event *kinds*, same log);
`data/metrics/` JSONL for `25` §4 instrumentation (local, gitignored). No session-schema
or report change.

## 11. Migration Strategy (Q10)

- **Phase 1 — build behind the flag.** `AEGIS_FEATURE_WORKSPACE=false` (default) during
  implementation; E2E Part D (workspace) added alongside classic Parts A/B/C.
- **Phase 2 — parity checklist.** The workspace flips default **only** when every row
  below is green (each intent's result equals the old button's):

| Classic flow | Workspace twin (intent) | Same endpoint/result |
|---|---|---|
| Welcome URL input → scan | composer URL / `scan` intent | `POST /api/sessions` ✓ |
| Stage/finding streaming | in-thread streaming | CR1 bus ✓ |
| Explain button | `explain` intent | findings digest + `ai.response` ✓ |
| Report format picker modal | `report` intent chips | `POST /api/sessions/{sid}/report` ✓ |
| Reports modal / download | report artifact + `?art=` deep link | `/api/reports/{name}` ✓ |
| Session list sidebar | Assessments thread list | `GET /api/sessions` ✓ |
| Autopilot `#auto` | `autopilot` preference (context) | gate auto-answer ✓ |
| Gate widgets | gate widgets in-thread | `/answer` ✓ |
| Extension handoff | unchanged | `/api/lookup` ✓ |
| CLI | unchanged | `main.py` ✓ |

- **Phase 3 — flip default.** `?workspace=1` becomes default; `?classic=1` preserves the
  exact classic UI for **one release** as the rollback hatch.
- **Phase 4 — retire (Replace, Don't Accumulate).** After the grace release: the classic
  entry point, the reports modal, the stateless `/chat` compat path, and the sidebar
  "Scan" affordance are retired (logged in `06` as closed debt; `/chat`'s job moves to
  `/turn`). Classic-mode rendering code is removed, not hidden.
- The dashboard therefore keeps working **until the workspace reaches parity** — exactly
  Q10's requirement.

## 12. Rollback Strategy

- **One config change:** `AEGIS_FEATURE_WORKSPACE=false` → exact classic UI, byte-for-byte.
- **Post-flip hatch:** `?classic=1` for the one grace release.
- **Per-surface overrides** for testing: `?workspace=1/0`; `?sse=1/0` unchanged.
- **Data safety:** conversation events are append-only log entries — disabling the
  workspace never loses a session; artifacts remain readable via the registry and deep
  links.
- E2E re-runs green on the classic path after every workspace change.

## 13. Feature Flags

- `AEGIS_FEATURE_WORKSPACE` (env, default **false** during build → flipped per §11).
  Off → exact current UI.
- `AEGIS_FEATURE_SSE` (existing) — orthogonal; workspace conversation rides whichever
  transport the flag allows.
- URL overrides: `?workspace=1/0`, `?classic=1`, `?sse=1/0`, `?sid=`, `?target=`,
  `?art=` (new).
- Frontend feature-detects `EventSource` (unchanged) and modes capability.

## 14. Performance Impact

- **Latency** (`25` §3): AI response measured p50 first-substantive-layer and p95 full
  response; targets p50 first-token < 1.5 s local (Ollama), p95 full response < 20 s for
  assessment narrative. Documented before/after.
- **Prompt cost** is bounded by construction (§5.7) — never the full transcript; compaction
  keeps prompt size flat as threads grow.
- **Bus**: conversation events are 2–4 envelopes per turn (`user`, `llm.started`,
  `ai.response`); negligible against scan volume. The SSE connection is shared — no new
  connection per turn.
- **Workers**: one short-lived daemon thread per active turn per session (bounded queue
  of 5); independent sessions parallelize freely. No new global mutable state (`10` §12).
- **Artifacts**: registry is small metadata; payloads are JSON/file references; retention
  bounds disk growth.
- Metrics added to `/api/metrics`: turn latency, conversation depth (messages/thread),
  palette usage, artifact creation rate, compaction count (`25` §4 landing order).

## 15. Accessibility Impact

- **Keyboard-first** (`21` §6): palette (⌘K), slash, arrow nav, Enter/Esc; focus returns
  to the composer; palette and context panel use focus traps (`18` §10).
- **Reduced motion**: mode/panel transitions respect `prefers-reduced-motion` (`12`).
- **Severity** stays color + icon + text (`09` UX-08, `11` §8).
- **Streaming announcements** must not spam screen readers: new `ai.response` messages are
  announced once; thinking layers are keyboard-expandable, not auto-announced.
- **Honest loading** (`12` §2): typing indicator is a wait state, never fake work; layers
  expand on request (L1→L3).
- E2E a11y checks + P2/P3 persona walkthrough (`23` §9 invariants) pass in both modes.

## 16. Security Impact

- **Same-origin, localhost-bound** (`127.0.0.1:8000`); no CORS change; no new auth surface
  (single-user, unchanged from CR1).
- **New routes are read-only or gated**: `/api/context`, `/api/artifacts/{id}` are
  read-only; `/api/intent` and `/turn` go through the permission check (§5.6) — legal gate,
  authorized-target notice, destructive intents gated (`15` §9). Artifact serving is
  path-traversal-guarded.
- **No new data egress** (`10` §8): LLM calls stay local by default; the context digest is
  bounded and contains no secrets; conversation content is never sent anywhere but the
  configured LLM endpoint.
- **No secrets in events**: turns echo user text and AI responses; nothing reads env
  secrets into envelopes. User text is escaped through the existing `handleEvent`/
  `escapeHtml` path before DOM insertion.
- **Memory is local and correctable**; nothing is persisted beyond the machine (§5.7).

## 17. Testing Strategy

- **Unit** — `test_context.py` (resolution order: explicit > recent > pinned > default >
  empty; narrow-over-wide; echo); `test_commands.py` (registry integrity, classification
  passes, echo, ambiguity → suggestions); `test_conversation.py` (response schema, refs
  required, `hypothesis` labeling); `test_memory.py` (compaction correctness, prompt
  budget, pinned exemption, no data loss beyond policy); `test_artifacts.py` (lifecycle,
  version monotonicity, retention pruning, no dangling refs); `test_interrupt.py`
  (R1–R9 state machine); `test_modes.py` (derivation, transitions, intent gating).
- **Integration** — `test_turn.py`: against a live in-process `Session`, POST `/turn` →
  stream delivers `user.message`, `llm.started`, `ai.response` (in order, contiguous
  sequence, types from the registry) and the same under polling (flag off); gate + turn
  interleave; cancel behavior. `/api/context` correct across session switches; artifact
  deep link resolves; `/api/intent` equals the old button's endpoint result.
- **E2E** (`e2e.mjs`): classic Parts A/B/C stay green with the flag off. Part D (additive,
  workspace): greeting renders posture stats; palette/slash run an intent with a result
  identical to the old button; context strip correctable and reflected in-thread; chat
  response streams in-thread while a scan runs (parallel); artifact appears beside the
  conversation and reopens via `?art=`; cancel-at-checkpoint preserves partials; rollback
  via flag off restores classic byte-for-byte.
- **Manual**: persona P2 — paste a URL, watch the scan stream in-thread, then ask "what
  should I fix first?" mid-scan and see a grounded answer; persona P3 — generate the board
  report via ⌘K. Experience invariants `23` §9 walkthrough.

## 18. Acceptance Criteria

- [ ] `AEGIS_FEATURE_WORKSPACE=false` → byte-for-byte classic UI; E2E Parts A/B/C green.
- [ ] Workspace feature-parity checklist (§11) fully green before the default flips.
- [ ] Conversation rides the bus: `/turn` responses arrive via the existing SSE/poll
      transport; no second transport exists in code.
- [ ] Every AI response conforms to the Response Contract; unreferenced claims are
      `hypothesis: true` (unit-tested).
- [ ] Interruption rules R1–R9 implemented and tested (parallel follow-up during a scan;
      FIFO queue bounded at 5; gate never displaced; redirect; cancel at checkpoint with
      partial results; thread not killed; honest surfacing).
- [ ] Context stack live (`GET /api/context`), correctable, echoed in-thread; "explain
      finding 3" resolves without re-asking.
- [ ] Palette/slash/NL intents produce results identical to the old buttons (E2E
      equivalence).
- [ ] Artifacts: versioned (regeneration → v2, append-only), retention 5 + pinned,
      reopenable via `?art=` deep link, traversal-guarded serving.
- [ ] Memory compacts; prompt budget bounded; nothing fabricated into findings; pinned
      items exempt.
- [ ] Greeting (M2) computes from context; sidebar regrouped; "Scan" affordance gone in
      workspace mode (still present in classic).
- [ ] Workspace modes: all six derive correctly; explicit override works; transitions are
      proposed, never forced.
- [ ] Metrics from `25` §4 instrumented (palette usage, conversation depth, explain usage,
      artifact creation) with no new egress.
- [ ] Route manifest diff: existing 11 routes and payloads unchanged (`/chat` intact for
      classic).
- [ ] Sessions, reports, extension unaffected (E2E); `pytest` green; docs updated
      (`22`/`06`/`08`/`09`); debt D-04/D-12/D-02 closed per §11.
- [ ] Rollback via single config change demonstrated; `?classic=1` hatch works post-flip.

## 19. Risks

| Risk | Mitigation |
|---|---|
| Scope creep into visual redesign | §5.12: CR2 is interaction architecture; any "prettier component" without behavioral justification fails review |
| Conversation regresses the scanner | Workspace is additive + flag-gated; E2E Parts A/B/C green at every step; parity checklist gates the flip |
| LLM latency/offline breaks the "engineer" feel | Response contract + deterministic fallback, honest "AI offline" chip; latency measured per `25` §3 |
| Session-engine coupling (the sanctioned driver change) | Only the additive stop flag + interrupted marker; no state-schema change; unit-tested; reversible; hard stop stays Phase 4 |
| Frontend split (D-04) breaks the DOM E2E targets | Classic mode reuses the same modules flag-gated; DOM classes preserved in classic; harness extended only additively |
| Memory/context drift ("AI remembers wrong thing") | Context strip is visible + correctable; resolution is deterministic, never guessed (`17` §6); echoes in-thread |
| Compaction loses something user wanted | Pinned items exempt; compaction appends summary events (no silent drops); retention pins message-referenced artifacts |
| Artifact disk growth | Version retention 5 + prune; registry is small metadata; reports indexed by reference |
| Turn worker/queue misbehavior | Bounded FIFO (5), cancellation at checkpoint, per-session isolation; unit + integration tests |
| `/turn` streaming latency under polling fallback | Poll picks up events on the same cursor; response still arrives; latency budget measured |
| Feature-parity proof is weak | E2E equivalence table (§11) run green before the flip; old buttons kept until proven |

## 20. Alternatives Considered

| Option | Verdict |
|---|---|
| **Conversation = session log on the bus** (chosen) | Zero new machinery: bus projects 1:1, cursor replay/resume/multi-tab/persistence all already exist; responses stream over the CR1 transport with no duplication. Interleaving scan + chat in one chronological thread is the product's thesis (`16` §2) |
| **Separate transcript store** (messages table) | Parallel persistence, parallel transport, parallel renderer, sync between two stores, new replay logic — violates amendment 2 and adds complexity. Rejected |
| **Synchronous chat (blocking `{reply}`)** | Keeps today's stateless dead end: no streaming, no history, no interruption; fails Q4 and the CR1 bus requirement. Rejected |
| **WebSocket for conversation** | Second transport = duplicated logic, async refactor, manual reconnect; SSE already streams server→client. Bidirectional need (cancel) is a thin POST, not a socket. Rejected |
| **Browser-only intent router** (`22` M3 letter) | Works, but routing + permissions split across surfaces; extension/CLI could not reuse. Canonical server `/api/intent` + browser palette is one source of truth (documented deviation, §5.6) |
| **React/Vue rewrite of the shell** | Violates no-CDN/offline (`10` §3), adds a build step, risks the DOM E2E net; vanilla ES modules satisfy D-04 and stay offline. Rejected |
| **Modes as pages/tabs** | Anti-pattern `20` §7; modes-as-context keeps one shell and no navigation regression. Rejected |
| **Full scan cancellation (mid-engine) in CR2** | Belongs to Phase 4's engine runner (D-08). CR2 ships the interaction contract + checkpoint stop; anything more rewrites the session engine now. Deferred, not dropped |

## 21. Apple Rule

1. **Why does this exist?** — AEGIS's stated vision is an AI workspace where every
   workflow begins in conversation (`14` §1); today it is a scanner with a stateless chat
   box — an anti-experience (`23` §8, "a chat bot bolted on"). CR2 is the release that
   makes the Product Bible's contract real: the interaction model is the product.
2. **What user problem does it solve?** — Users must hunt through a dashboard to act,
   re-type context AEGIS already has ("explain finding 3" needs no re-explaining), cannot
   ask a question while a scan runs, cannot reopen results as objects, and lose every
   conversation the moment the page changes. CR2 makes every existing capability reachable
   by language, keeps context implicitly, keeps work interruptible without losing it, and
   makes results durable, versioned artifacts.
3. **How does it fit the long-term AEGIS vision?** — It is the interaction substrate
   CR3 (investigation) and CR4 (multi-agent copilot) build on: the bus it extends already
   reserves `llm.*`/`thinking.*`/`artifact.created`; the modes and response contract give
   future participants (`14` §7) a shared schema; artifacts become the reusable results
   (`19`). Nothing here needs to be redesigned for CR4.
4. **Why is this implementation the best option?** — It adds an orchestration layer in
   front of the untouched pipeline and lets the conversation *be* the existing event log
   projected by the existing bus: no second transport, no second store, no new
   persistence, replay/resume/fallback all inherited from CR1. Router, context, memory,
   artifacts, and interruption are each small, testable modules with documented contracts
   (`14` §9 modularity) rather than a monolithic chat feature.
5. **How does it reduce complexity instead of increasing it?** — One conversation =
   one log = one bus = one transport = one renderer. Replace, Don't Accumulate retires the
   reports modal, the format picker, the "Scan" affordance, and the stateless `/chat` once
   parity is proven instead of piling entry points. Bounded memory and versioned artifacts
   prevent unbounded growth. The flag makes the whole transformation reversible with one
   configuration change.

## 22. Scope boundary (what CR2 deliberately does NOT do)

| Deferred | Where it lands |
|---|---|
| Interactive attack-graph *rendering*, evidence explorer, panel parity vs classic renderings | CR3 (`22` CR3) |
| Pydantic output schemas + groundedness enforcement as a hard gate | Phase 3 (reasoning contracts) |
| Engine runner: per-engine budgets, parallelism, mid-engine cancellation | Phase 4 (D-08) |
| Continuous monitoring engine, drift detection, scheduled scans | Phase 7 |
| Tenants, RBAC, audit trail, authorized-target enforcement | Phase 6 |
| Token-level streaming of thinking layers | CR4/Phase 3 (real producer first) |
| Compliance workspace productization | Phase 8 |
| Frontend decomposition of *report* renderers | CR3 (alongside artifacts) |

Nothing in CR2 requires a rewrite; every deferral is a named boundary, not an accident.

---

## Appendix A — Binding contracts created by this proposal

- `docs/specs/conversation_contract_v1.md` — the CR2 companion spec: thread state
  machine (§5.3), message kinds (`user`, `chat`/`ai.response`, `artifact`, `intent`,
  `llm.*`, `compacted`), response contract schema (§5.9), interruption rules R1–R9 (§5.8),
  memory policy (§5.7), mode definitions (§5.10), conformance tests.
- `docs/specs/event_protocol_v1.md` §3 — registry additions for CR2 producers, in the
  same change as each producer (spec §3.2 obligation).
