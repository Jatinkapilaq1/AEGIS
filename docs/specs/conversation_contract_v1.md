# Conversation Contract v1 — the AEGIS conversational workspace

> **Binding companion specification** for CR2 (Conversational Security Workspace), per the
> approved proposal `docs/proposals/CR2_Conversational_Security_Workspace.md` §0 and
> Appendix A. The conversation layer (`aegis/context/`, `aegis/commands/`,
> `aegis/conversation/`, `aegis/artifacts/`) and the frontend workspace shell **must**
> conform to this document. The event transport remains `docs/specs/event_protocol_v1.md`
> (v1.0); conversation events ride that protocol — there is **no second transport**.
>
> Version: **1.0** · Status: **binding** (CR2) · Owner: AEGIS engineering · Product Bible
> refs: `14`–`21`, `22` CR2, `10` §1/§6.

---

## 1. Purpose and rules

CR2 turns the scanner into a conversational workspace: the user talks to an AI security
engineer, every classic action is reachable as a message / slash command / ⌘K palette
action, and the assessment itself streams into the conversation thread over the CR1 event
bus. This spec pins down the contracts so future capabilities (CR3 investigation, CR4
multi-agent copilot) build on a stable, tested substrate.

Absolute rules (from the proposal amendments):

1. **The bus is the conversation.** Every user utterance and every AI response rides
   `aegis.events.v1` through the existing event bus and the existing SSE/poll transport.
   The only exception is the pre-session greeting Q&A (`POST /api/assistant`), which is
   transient and never persisted to a session.
2. **The thread is the session log.** There is no parallel transcript store. Conversation
   events are appended to the same `Session.events` log and projected 1:1 by the bus
   (protocol spec §5). Replay, resume, multi-tab, and polling fallback are inherited.
3. **The golden rule extends to conversation.** AI turns explain, report, and recommend —
   they **never emit findings**. An LLM turn may append `ai.response`; it never appends
   `finding.discovered`. Findings come only from live engines (`10` §1).
4. **Never fake.** `llm.*` types are emitted only by the turn worker when real work
   happens. There are no fabricated "Thinking…" frames, no fake progress, no auto-answered
   gates. A response that cannot reference real objects is labeled `hypothesis`.
5. **Memory is small, visible, correctable, and forgets on purpose.** LLM prompts never
   receive the raw transcript; they receive the resolved context stack, a bounded findings
   digest, a rolling summary, and the last N raw turns (§6). Old turns compact into
   `memory.compacted` events — never silently dropped. Pinned context and pinned artifacts
   are exempt from compaction and pruning.
6. **Replace, Don't Accumulate.** The workspace is flag-gated; the classic UI stays
   byte-for-byte until the parity checklist (`22`/proposal §11) passes, then obsolete flows
   retire.

## 2. Message model

Conversation messages are session events. Each kind maps to exactly one protocol type
(registry additions land in `event_protocol_v1.md` §3 in the same change as the producer —
protocol spec §3.2):

| Kind (in `Session.events`) | Protocol type | Meaning | Type-specific payload |
|---|---|---|---|
| `user` | `user.message` | A user utterance appended by `/turn` or `/api/intent` | `text` |
| `intent` | `intent.recognized` | A classified intent, echoed in-thread before acting | `name`, `slots`, `text` (the echo) |
| `llm` (`state: "started"`) | `llm.started` | A turn worker began an LLM answer | `state` |
| `llm` (`state: "completed"`) | `llm.completed` | The turn worker finished | `state` |
| `llm` (`state: "error"`) | `llm.error` | The turn worker failed | `state`, `error` |
| `chat` | `ai.response` | A completed AI answer, layered per §4 | `text`, `layers`, `hypothesis`, `artifacts`, `intent`, `offline` |
| `artifact` | `artifact.created` | An artifact became ready; carries the record + preview | `artifact` (registry record), `text` |
| `compacted` | `memory.compacted` | Older turns were compacted into a summary | `compacted_until`, `text` |
| `resumed` | `session.resumed` | A session was reopened in this process (once per process) | `text` |
| `closed` | `session.closed` | The thread was explicitly closed | `text` |
| `warn` | `stage.progress` | Stop/interruption surfacing (R8) | `text` |

`ai.thinking` and `thinking.*` remain **registered, never emitted** until token-level
layer streaming exists (amendment 4).

### Echo rule

Every classified intent is echoed in-thread before acting (`21` §2). The echo is the
`intent` event carrying the resolved slots, e.g. `/api/intent` message `"explain finding 3"`
echoes `{kind:"intent", name:"explain", slots:{finding_index:3}, text:"Explain finding 3 …"}`.
The client renders the echo as the user's message with a small "intent: explain" tag.

## 3. Thread state machine

Two orthogonal machines: the **thread** (conversation lifecycle) and the **assessment**
(the existing `pending | running | done | error`). The workspace **mode** (§5) is a
derived third dimension. Thread state is **derived from the log** — it is never stored
separately, so it resumes on reload with zero schema change.

Allowed transitions (the table `aegis/conversation/interrupt.py` enforces):

| From | To | Trigger |
|---|---|---|
| `greeting` | `bound` | Intent that creates/opens a session |
| `bound` | `echoed` | Intent submitted |
| `echoed` | `running` | Workflow accepted |
| `running` | `asking` | A `prompt` gate needs an answer |
| `asking` | `running` | Answered / skipped / autopilot (`post_answer`) |
| `running` | `interrupted` | Cooperative stop at a stage boundary (R5) |
| `interrupted` | `running` | Continue / new intent |
| `running` | `complete` | Terminal `done`/`error` |
| any | `closed` | Explicit `close` intent (thread closed) |

Derivation rules (`derive_thread_state`):

1. No session → `greeting`.
2. An unanswered `prompt` event in the log → `asking`.
3. `data["interrupted"]` set → `interrupted`.
4. Session `running`/`pending` → `running`.
5. Last turn-kind event is `user`/`intent` without a following `chat` → `echoed`.
6. Otherwise (session done/error, thread open) → `complete`.

Concurrent overlay states: `answering` (an LLM turn in flight — `llm.started` without a
matching `llm.completed`/`llm.error`) and `interrupt_req` (a stop/redirect requested, to be
honored at the next checkpoint).

## 4. AI Response Contract

Every `ai.response` (and every `/api/assistant` reply) conforms to this shape:

```json
{
  "kind": "chat",
  "text": "L1: the plain-English answer (conclusion + recommendation, doctor's voice).",
  "ts": 1783449400.0,
  "layers": [
    { "level": "observation",    "text": "…", "refs": ["session:<sid>", "asset:<target>"] },
    { "level": "evidence",       "text": "…", "refs": ["finding:<sid>:<idx>"] },
    { "level": "reasoning",      "text": "…", "refs": ["finding:<sid>:<idx>", "attack_path:v1"] },
    { "level": "conclusion",     "text": "…", "refs": ["risk:v1"] },
    { "level": "recommendation", "text": "…", "refs": ["fix_plan:v1", "control:<framework>:<id>"] }
  ],
  "artifacts": ["artifact:<sid>:<type>:v<version>"],
  "hypothesis": false,
  "intent": "explain",
  "offline": false
}
```

Rules:

1. **Five layers, in order** — `observation`, `evidence`, `reasoning`, `conclusion`,
   `recommendation`. Every layer carries `refs` to **real** objects: finding ids
   (`finding:<sid>:<index>`), engine names, artifact ids
   (`artifact:<sid>:<type>:v<n>`), control ids (`control:<framework>:<id>`), or asset/session
   references. No layer invents.
2. **`text` is the L1 default** — conclusion + recommendation in plain English, doctor's
   voice (`13`, `23` §6). `layers` are L2; evidence/raw refs are L3 (progressive
   disclosure).
3. **Hypothesis labeling.** A response whose claims cannot reference a real finding,
   engine output, artifact, or feed is emitted with `hypothesis: true` and labeled
   "hypothesis — general guidance, not from your scan" (`10` §1, `24` §5.1). This is the
   default when no session is bound.
4. **Offline honesty.** When the LLM is unreachable, `text` begins with
   "(AI offline — deterministic fallback) " and `offline: true` (`16` §11, `13` §10).
   The deterministic fallback is built from the same grounded data — it never invents.
5. **The contract covers both `/api/assistant` (greeting, transient) and `/turn`
   (threaded).** The greeting reply has no session refs and is therefore `hypothesis: true`
   unless it cites persisted posture data (`/api/lookup` matches).

Ref resolution: refs of the form `finding:<sid>:<idx>` resolve against
`Session.data["findings"][idx]`; `artifact:<sid>:<type>:v<n>` against the artifact registry;
`control:<framework>:<id>` against the compliance control library.

## 5. Workspace modes

Modes are **contextual lenses** — the offered intent set, the context-panel arrangement,
suggestion chips, and default artifact focus — within the **same workspace shell**. They
are never pages/tabs (`20` §2). The conversation column is identical in every mode.

| Mode | Purpose | Active when | Intents offered |
|---|---|---|---|
| `Explore` | Learning, questions, explanation | `greeting` / idle | scan, audit, explain, status, help, monitor |
| `Assess` | Running assessments, progress | session running/asking | scan, report, explain, stop |
| `Investigate` | Evidence, artifacts | session done + finding/artifact selected | explain, attack_path, compliance, open, report |
| `Remediate` | Fixes, verification | fix flow started / fix plan ready | fix, verify, stop |
| `Report` | Executive/technical/compliance/export | report intent run / report ready | report, ceo |
| `Monitor` | History, risk evolution (Phase 7 placeholder) | status/monitor intent | status, open, monitor |

Mode rules:

1. **Derived, not chosen.** `derive_mode(context, thread_state)` computes the mode from
   the context stack + thread state (§3). Explicit override via palette/slash
   (`/mode report`) sets it for the thread.
2. **Transitions are proposed, never forced.** On terminal, AEGIS proposes
   "Assessment complete — entering Investigate. Open the attack graph?" as a chip; it never
   auto-navigates.
3. **Modes gate the composer.** An intent outside the mode's set is either offered as a
   transition or answered with the correct path. No dead ends.
4. **Modes never change the thread's data.** Same session, same events; only attention and
   affordances change.

## 6. Memory policy

What the AI **remembers** (and deliberately forgets), by tier:

| Tier | Stores | Lifetime / persistence | Used for |
|---|---|---|---|
| Transient | resolved slots, echo, in-flight turn state | end of turn; in-memory | current turn only |
| Thread | full session event log | persisted `data/sessions/{sid}.json`; registry prunes to 12 | the record of record |
| Context stack | asset/session/report/finding + last activity | persisted (localStorage) + derived from registry; correctable, pinnable | every AI response's subject |
| Long-term | pinned assets/findings, preferences | persisted per-machine; correctable | honoring defaults and pins |
| Rolling summary | compacted turns | `memory.compacted` events in the log | the LLM's picture of the conversation |
| Artifact versions | last 5 per (session, type) + pinned | `data/artifacts/` | reopening, audit story |

**Prompt construction (bounded by construction):** an LLM prompt is built from (1) the
resolved context stack, (2) a bounded findings digest (cap 10 lines), (3) the rolling
summary (latest `memory.compacted` text), and (4) the last `N` raw turns (default 12) —
**never** the full log.

**Compaction rule:** when the number of turn-kind events (`user`, `intent`, `chat`,
`llm`) exceeds `2 * N`, the worker appends a `memory.compacted` event summarizing all but
the last `N` turns. The summary is **deterministic and offline**: it lists, per compacted
turn, the role and the first 80 characters of text — topics/decisions, no fabrication.
Turn events that reference a **pinned artifact** are exempt and stay raw. Compaction never
deletes events from the log; it only changes what a prompt includes (append-only).

**Forgetting policy:** raw transcript tokens beyond the window are never fed to the LLM
wholesale; old artifact versions beyond retention are pruned unless pinned; prior sessions
never inject findings into a new session (golden rule); the context stack is the only
cross-session input and it is always echoed for correction.

**Prompt budget:** the builder measures the approximate token count of the assembled
prompt (chars / 4); if it exceeds `MAX_PROMPT_TOKENS` (default 3200), it first drops the
oldest raw turns (never the digest or summary), then raises a `PromptBudgetExceeded`
warning event rather than silently truncating pinned context.

## 7. Interruption rules (R1–R9)

Enforced by `aegis/conversation/interrupt.py`.

- **R1 — Follow-up questions during a running assessment are PARALLEL.** The composer
  never locks while a scan streams. A question mid-scan spawns a turn worker that reads the
  current context and evidence; the scan is never paused. Events interleave by timestamp.
- **R2 — Turns are QUEUED, not dropped.** A second question while one is answering enters
  the session turn queue (FIFO, bounded at 5). Each turn is a distinct `user`/`ai.response`
  pair. Overflow → a gentle in-thread notice, never silent loss.
- **R3 — Gate prompts always interrupt (blocking), and are never displaced.** A `prompt`
  widget waits for answer/skip/autopilot. A user question sent while a gate is open is
  queued behind the gate; the gate stays until resolved. The turn worker waits for the gate
  (bounded 300 s) before producing its answer.
- **R4 — REDIRECT.** A new intent mid-flow interrupts the current workflow at its next
  checkpoint, records the state, and starts the new intent in the same thread; the old
  thread's messages are history.
- **R5 — CANCEL (cooperative stop at stage boundaries).** "Stop this assessment" sets
  `Session.stop_requested`. The web emit path honors it **at `header` boundaries only** —
  never mid-write. Partial results are preserved and labeled "assessment interrupted —
  partial results" (`data["interrupted"] = true`). The thread transitions to `interrupted`;
  resume/continue re-runs preserving the interrupted one as history. Hard mid-engine stop
  is deferred to Phase 4 (D-08).
- **R6 — Cancel applies to queued and LLM work too.** An in-flight turn checks the flag
  before appending `ai.response`; canceled turns append a `warn` closure, never a
  half-rendered response. Queued turns are drained and marked canceled on explicit thread
  cancel.
- **R7 — Cancel the workflow, not the thread.** Interrupting the assessment leaves the
  conversation, history, and partial results intact. Sessions run independently.
- **R8 — Every interruption is surfaced honestly.** The thread states what was stopped,
  what is safe, and the next action (resume/continue/new intent) — the `23` §4 error shape
  applied to interruptions.
- **R9 — Pause is NOT in CR2.** If asked, AEGIS says so honestly and offers
  cancel-at-checkpoint or "continue in the background" (`21` §5, never pretending).

## 8. Intent router contract

Every input — natural language, `/slash`, ⌘K — converges on `POST /api/intent`:

```
Intent Recognition → Context Resolution → Permission Check → Command Execution
      (slash match → keyword rules → LLM fallback, constrained to the registry)
```

- **Classification** (`15` §4): slash exact match (instant) → keyword/pattern rules
  (deterministic, offline) → LLM fallback constrained to the registry. Unknown/intended-
  conversation messages classify to `explain`.
- **Slots** are filled from the context stack (`17`): `target`, `session_id`, `finding_index`,
  `format`, `audience`. A missing slot that context can supply is filled silently; a slot
  that cannot be filled from context triggers **one** clarification question max, then a
  graceful no-op with the correct path.
- **Authorization gate** (`15` §9): every intent passes `authorize(intent, slots)`, which
  applies the legal gate (authorized-target notice on scan/verify) and blocks intents whose
  required target is empty. Single-user, localhost-bound — no new auth surface.
- **Dispatch:** the handler calls the **same functions/routes** the old button called
  (parity table, proposal §11). Results that are conversational stream into the thread via
  the turn worker; results that are actions (scan/open/report/stop) return synchronously.

The intent registry (`aegis/commands/registry.py`) is the single source of truth for
names, aliases, slot schemas, handlers, and gates. Names are stable and additive.

## 9. Conformance (required tests)

The implementation must satisfy, via the listed test modules:

1. `test_context.py` — resolution order explicit > recent > pinned > default > empty;
   narrow-over-wide; echo (no silent guessing); `GET /api/context` read-only.
2. `test_commands.py` — registry integrity (unique names/aliases, valid handlers/gates);
   classification (slash instant, keyword deterministic, LLM fallback constrained);
   echo before acting; ambiguity → at most one clarification.
3. `test_conversation.py` — response schema (5 layers in order, `refs` non-empty,
   `hypothesis` bool, `text` present); unreferenced claims → `hypothesis: true`; offline →
   `offline: true` + deterministic layers.
4. `test_turn.py` — `/turn` end-to-end: `user.message` → `llm.started` → `ai.response` in
   order, contiguous sequence, types from the registry, identical under polling and SSE;
   gate + turn interleave (R3); cancel behavior (R6); `/api/intent` result equals the old
   button's endpoint result.
5. `test_memory.py` — prompt budget bounded; compaction appends `memory.compacted` with
   deterministic summary; pinned items exempt; nothing fabricated.
6. `test_artifacts.py` — lifecycle proposed → generating → ready; version monotonicity
   (regenerate → v2); retention 5 + pinned; no dangling refs; deep-link serving is
   traversal-guarded.
7. `test_interrupt.py` — transition legality (§3 table); R1 (parallel turn during scan);
   R2 (FIFO bounded 5, overflow notice); R3 (gate blocks); R4 (redirect at checkpoint);
   R5 (stop at header boundary, partials preserved); R6 (in-flight/queued cancel); R7
   (thread survives); R8 (honest surfacing); R9 (pause refused honestly).
8. `test_modes.py` — derivation from context + thread state; explicit override;
   transitions proposed not forced; intent-set gating.
