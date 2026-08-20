# AEGIS Conversation Engine

> Product Bible — Document 16
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> The substrate every workflow lives in: streaming, context, artifacts, history, memory,
> and the exposed thinking layers. Builds on the existing session/event machinery in
> `aegis/web/driver.py` — it extends, never replaces.

---

## 1. What the conversation engine is

The conversation is the **home screen and the operating substrate** of AEGIS. The engine:

- streams real work as it happens (no fake typing),
- carries context implicitly (current asset, session, report — see `17`),
- attaches artifacts to the thread (see `19`) without replacing it,
- persists history and memory so a conversation resumes like a thread, and
- exposes **thinking layers** so every AI response is transparent.

The existing session engine already gives us: an append-only event stream with a cursor
(`events?since=`), answer queueing for gates, persistence to `data/sessions/*.json`, and
resume. The conversation engine is defined as the **semantic layer** on top: it names the
message kinds, adds thinking layers, and defines how streaming/artifacts/memory behave.

## 2. Message model

One stream, typed messages. Each message has `kind`, a `ts`, and a payload. This is the
contract the frontend renders (and the reason streaming-first is easy — the backend already
emits `kind`-tagged events via `ui.emit`).

| kind | Meaning | Example payload |
|---|---|---|
| `stage` | A workflow stage started | `{stage: "SCAN", label: "Nuclei probing 148 URLs…"}` |
| `finding` | A verified finding arrived | full finding object (common schema) |
| `status` | State change (state=done/error/running) | `{state, risk?}` |
| `artifact` | A generated output to attach | `{artifact_id, type, title}` |
| `thinking` | A reasoning layer | `{level: "observation|evidence|reasoning|conclusion|recommendation", text, refs}` |
| `ask` | A gate/question for the user | `{prompt, options?, default}` |
| `answer` | The user's reply to a gate | `{text}` |
| `chat` | Free-form AI reply (doctor/chat) | `{text, layers?}` |
| `user` | User's own utterance | `{text}` |
| `error` | Something failed (recoverable) | `{message, detail?, action?}` |

Rendering rules: `stage` → animated chip (motion `12` §2.3); `finding` → finding card with
L1/L2/L3; `artifact` → inline artifact preview + right-panel link; `thinking` → collapsible
layer; `ask` → chip/input widget (autopilot-style, already in `index.html`).

## 3. Streaming-first

- The backend already streams via the session event cursor. The conversation engine adds a
  **server-push transport**. CR1 (Live Intelligence Streaming, `22`) delivers this as SSE
  over a versioned event bus: `Event Producer → Event Bus → Transport → Client`, per
  `docs/specs/event_protocol_v1.md` (`aegis.events.v1`). Events arrive the moment they are
  emitted, without polling; the existing cursor stays as the replay/catch-up mechanism
  (resume + multi-tab), and the same bus serves CR2–CR4 subscribers (`llm.*`/`thinking.*`
  and `artifact.*`/`session.*` types are already registered for the conversation engine).
- Streaming is **real work only**: each `stage`/`finding`/`status` message is emitted when
  the underlying engine actually produces it. No fabricated "Thinking…" placeholders (the
  AI thinking indicator is a *wait* state, not fake work — `12` §2.6).
- Every subsystem (engines) streams independently; the frontend composes them in order, in
  the same column, so the conversation reads top-to-bottom like a log of a live operation.

## 4. Context

- The engine always attaches the resolved context to a message: `{ctx: {asset, session,
  report, finding}}` (via `17_CONTEXT_ENGINE.md`).
- AI replies are generated *with* the context already in the prompt (system framing in
  `server.py` chat already does this partially; the engine generalizes it to every AI
  response: attack path, narrative, personas, chat).
- No repeated prompts: "explain finding 3" knows which finding without re-asking.

## 5. Artifacts in the conversation

- Artifacts **live beside** the conversation, never instead of it. A message of kind
  `artifact` embeds a preview and the right panel (`18`) opens the full interactive view.
- Lifecycle follows the artifact architecture (`19`): `generating → ready → versioned →
  shared/archived`. The thread only shows `ready`+ states; `generating` is a stage chip.
- Selecting an artifact scrolls to its generating message; the thread is the index.

## 6. History & resume

- History = the persisted event log (already stored in session JSON). The engine defines:
  - **Thread view**: full conversation for one session.
  - **Resume**: returning to a session shows the last message and, if a gate is pending,
    re-surfaces the question (`09` UX-07 "continue where you left off").
  - **Replay**: `events?since=` gives catch-up for late/multi-tab joins — preserved.
- History is **searchable** (palette `15` §6 "Sessions/Findings"): type to find a session
  or finding and jump into its thread.

## 7. Memory

Memory is the *small* persistent state that makes conversation feel continuous:

| Memory | Stores | Where (today) |
|---|---|---|
| Session state | events, findings, risk, report, answers | `data/sessions/<sid>.json` ✅ |
| Asset registry | known assets (host + best session) | derivable from sessions; `assets` list in `17` |
| Preferences | default report format, auto-approve, depth | `data/sessions` + UI localStorage (today) |
| Org/project (future) | tenancy scoping | Phase 6 |

- Memory is **user-visible and correctable** (show what AEGIS "remembers" in context panel;
  user can change it — context engine `17` §5).
- No training memory is ever fabricated into findings (golden rule — unchanged).

## 8. Thinking layers (expose reasoning)

Every AI-generated message can carry expandable reasoning layers:

```
Observation ──► Evidence ──► Reasoning ──► Conclusion ──► Recommendation
```

- Each layer is a small structured object: `{level, text, refs[]}` where `refs` point at
  findings/engines/feeds/artifacts.
- Default collapsed to the Conclusion + Recommendation (L1). Expanding a layer is L2; a
  "raw" expander is L3 (progressive disclosure `03`).
- **No layer may invent**: Evidence must reference real findings; Observation is what the
  engine saw; Reasoning is the model's interpretation (labeled as such); Recommendation is
  grounded in the fix KB (`FIX_KB`) or the finding's remediation. Unreferenced claims are
  explicitly flagged "hypothesis."
- Backend source of truth: `attack_path.py` already emits structured steps with
  `example/why/impact/fix` — thinking layers are the *streaming* version of that same
  structure, per message.

## 9. Multi-agent readiness (placeholder)

- A conversation has **participants** (role + tool access): today `aegis` (the doctor) and
  `user`. Future agents (Commander, Pentester, Threat Hunter, Compliance, Cloud) are
  participants attached to the same stream.
- Every message records its `author` (participant id). The engine does not need to change
  when a new participant is added — this is the Phase 10 seam (`14` §7).
- No multi-agent behavior is implemented in Phase 2; the schema simply carries `author`.

## 10. Concurrency & multi-tasking

- Multiple sessions run independently (the registry already allows parallel sessions with
  dedupe per target). The conversation engine keeps each thread isolated; the workspace
  shell (`18`) shows running/finished threads as separate items.
- Interruption semantics (`21`): a user can cancel the *active workflow* in a thread without
  affecting other threads; cancellation requests a stop on the session's agent thread.

## 11. Failure & recovery semantics

- `error` messages are always followed by a recoverable action (retry / skip / open in
  classic UI), per `11` error philosophy.
- If the process dies mid-scan, the persisted session resumes: the engine replays history,
  surfaces the last state, and offers "continue assessment" (the driver's resume path).
- If the LLM is unavailable, streaming continues with deterministic fallbacks (the existing
  mock reasoner / derived steps) and a status chip notes "AI offline — deterministic
  fallback active" (`13` §10).

## 12. Testing

- Unit: message schema validation; thinking-layer no-fabrication rule (refs required);
  history replay from persisted JSON.
- Integration: streaming via SSE matches cursor replay (same event set); resume returns
  identical history; concurrent sessions isolated.
- E2E: existing 28-check harness remains green (transport change is additive; polling
  remains as fallback during CR1).

## 13. Cross-references

- Architecture `14`; intent routing `15`; context `17`; artifacts `19`; layout `18`;
  interaction `21`; migration `22`; motion `12`; copy `13` (status-line phrasing).
