# CR2 — Release Candidate Gate

> **Status: RC-APPROVED / CR2 STATUS LOCKED** (2026-08-08). All three check blocks and the
> regression lock verified: `pytest tests -q` 107/107, browser journey 11/11 on a fresh
> server/session state. Per §5, CR2 is now frozen — only **P0/P1 · security · regression**
> changes are permitted; everything else defers to CR3. Companion to
> `CR2_Conversational_Security_Workspace.md` (exit criteria, §18 Acceptance Criteria). This
> is a **gate**, not a design document — every line maps to a verifiable artifact, not an
> aspiration.
>
> Product Bible refs: `10` §1 (golden rule), `16` §8 (AI Response Contract),
> `22` CR2 exit criteria. Binding specs: `docs/specs/conversation_contract_v1.md`,
> `docs/specs/event_protocol_v1.md`.

---

## 0. What this gate is

CR2 is complete when three things are simultaneously true: the **functional flows** a
user can trigger all work end-to-end in the workspace, the **conversation integrity**
chain (user → intent → execution → engine events → AI response → artifacts) reconstructs
a truthful thread, and the system **never claims work it did not do** — including per-engine
outcomes (`ENGINE_UNAVAILABLE` is distinct from `ENGINE_COMPLETED`).

Verification is external and repeatable: the browser journey
(`J:\AEGIS\.tmp\e2e\cr2_journey.mjs`, checks D1–D8), the unit suite
(`pytest tests -q` from the repo root with `PYTHONPATH=J:\AEGIS`), and the regression
lock (`tests/test_engines.py`).

---

## 1. Block A — Functional flows

Every flow a user can drive in the workspace must be green end-to-end.

| # | Flow | Pass evidence |
|---|------|---------------|
| A1 | Natural-language assessment request starts a scan from the thread | Journey D1; live target smoke scan completes |
| A2 | Follow-up questions during/after a scan are answered from session context | Journey D4; `_chat_context` reads bounded findings digest |
| A3 | Context retention across turns (no re-asking) | Journey D4/D5; `tests/test_context.py` |
| A4 | Intent echo — the AI confirms what it understood before acting | Journey D4; `intent` events in session log |
| A5 | Clarification when input is ambiguous | Conversation-contract tests; clarify intent |
| A6 | "Explain finding N" resolves without re-asking | Journey D5/D5b (refs or honest hypothesis) |
| A7 | "Fix / how do I fix" produces remediation | Report `fixes` map; FIX_KB classification |
| A8 | "Verify" re-checks a claim against findings | Response layers with `refs[]` |
| A9 | Compliance mapping reachable as a flow | `map_findings` in report generation |
| A10 | Report generation (PDF/DOCX/XLSX) from the thread | `POST /api/sessions/{sid}/report`; report tests |
| A11 | Stop / interruption mid-scan at a checkpoint, partials preserved | Journey D6; `tests/test_interrupt.py`, `test_execution.py` |
| A12 | Recovery — pause/resume/retry semantics honest | `tests/test_execution.py` (DONE/CANCELED states) |
| A13 | Session reload — thread reconstructs from persisted log | Journey D7; session restore path |

---

## 2. Block B — Conversation integrity

The thread must reconstruct a single truthful chain, 1:1 with the bus
(`CR2` amendment 1 — the bus *is* the conversation).

`user` → `intent` → execution (token/state transitions) → engine events (`header`/`info`/
`ok`/`warn`/`fail`) → `ai.response` (layers + `refs[]`) → `artifact.created` (versioned).

| # | Check | Pass evidence |
|---|-------|---------------|
| B1 | No second transport: `/turn` responses arrive over the same SSE/poll stream as scan events | `aegis/web/bus.py` `TYPE_BY_KIND`; journey D2/D3 |
| B2 | Every event kind in the thread has a producer and a renderer (nothing invented) | `bus.py` kind→SSE-type map; renderer mapping |
| B3 | Execution state transitions are recorded and replayable | `aegis/execution.py` (`PENDING/RUNNING/CANCEL_REQUESTED/CANCELED/DONE/ERROR`); `tests/test_execution.py` |
| B4 | Interrupted scans keep partial results and an explicit `interrupted` marker | `driver.emit()` header checkpoint → `interrupted` + `done`; journey D6 |
| B5 | AI responses reference real objects via `refs[]`; unreferenced claims are `hypothesis: true` | `tests/test_conversation.py` (offline-grounded + hypothesis-no-session) |
| B6 | Findings are emitted by engines only, never by the AI (golden rule) | `10` §1; `test_conversation.py` response contract |
| B7 | Artifact regeneration is append-only and versioned, referenced by the thread | `aegis/artifacts/`; `tests/test_artifacts.py`, `test_artifact_manifest.py` |
| B8 | HTTP layer is clean: no 404s during the journey (favicon excluded), SSE stays open | Journey D8 (`page._net` 404 detector); `tests/test_health.py` |

---

## 3. Block C — Honesty matrix

The system never claims work it did not do. Each row is a *guaranteed behavior* with a
regression test or journey check.

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| C1 | No findings ⇒ the AI says so, marked `hypothesis: true` | Empty digest → hypothesis labeling | `tests/test_conversation.py` |
| C2 | LLM unreachable ⇒ response flagged `offline: true` | Hermetic mode + explicit flag | `tests/test_conversation.py` |
| C3 | No evidence ⇒ no fabricated evidence | Response layers only reference real findings/artifacts | `tests/test_conversation.py` |
| C4 | No artifact ⇒ no `artifact.created` event | Events are *emitted* only by real producers | `bus.py`; journey D5b |
| C5 | Interrupted scan ⇒ partial results explicitly preserved | `driver.emit()` checkpoint semantics | `tests/test_interrupt.py`, journey D6 |
| C6 | **Engine binary missing ⇒ `ENGINE_UNAVAILABLE`, never `ENGINE_COMPLETED`** | Per-engine status recorded in session; report lists only executed engines | `tests/test_engines.py`; report §2.1 |

C6 is the CR2-close addition: `J:\AEGIS\tools\nuclei\nuclei.exe` is currently absent, so
Nuclei must surface as *unavailable* in the session log and in the report — it must never
appear as an executed engine. Same rule applies to any engine binary absent at scan time.

---

## 4. Regression lock (httpx subprocess fix)

The 184s scan stall was caused by (a) outbound TLS/CDN update checks and (b) child
security engines blocking indefinitely on an inherited stdin pipe. These are now contract,
protected by `tests/test_engines.py`:

- Every engine subprocess spawn passes `stdin=subprocess.DEVNULL` — children can never
  block on inherited stdin, regardless of future parent processes.
- The httpx probe command carries `-duc -auth=false -cdn=false` and never a bare `-cdn`.
- A missing engine records `ENGINE_UNAVAILABLE` (distinct from `ENGINE_COMPLETED`) and
  returns an empty result set without pretending the scan phase ran.

Silently reverting any of these reintroduces the stall — that is a regression failure,
not a code-style preference.

---

## 5. Freeze rules (post-approval)

Once this gate is `RC-APPROVED`, **CR2 is frozen**. The only changes permitted to CR2
surfaces (workspace frontend, renderer, SSE/bus, conversation contract, engines/scan
pipeline) are:

- **P0/P1** defect fixes;
- **Security** fixes;
- **Regression fixes** — anything covered by the regression lock (§4) or a red
  honesty-matrix row (§3).

Everything else — including cosmetic improvements and new flows — defers to CR3 and is
tracked in the CR3 proposal. Approved exceptions are recorded here, with rationale.

---

## 6. Sign-off

| Item | Result |
|------|--------|
| Block A — functional flows (A1–A13) | PASS — journey D1–D8 + unit suite |
| Block B — conversation integrity (B1–B8) | PASS — bus/renderer mapping + journey D3/D4/D7 |
| Block C — honesty matrix (C1–C6) | PASS — response-contract tests + `test_engines.py` |
| Regression lock — `tests/test_engines.py` green | PASS |
| Unit suite — `pytest tests -q` green | PASS (107 passed) |
| Browser journey — `cr2_journey.mjs` 11/11 | PASS |
| Conformance log updated (`26_PLATFORM_ARCHITECTURE.md` §9) | PASS |

**Gate status: RC-APPROVED (2026-08-08).** All check blocks pass and the release is locked
per §5. Environment/test-hygiene note (retained in the record, not a product failure):
this gate was verified against a fresh server state. The workspace intentionally binds a
persisted session on page load, so a stale restored session routes natural language to
`/turn` (follow-up) instead of `/api/intent` (new scan) — verified behaviour. Test runs
against a dirty `data/sessions` must expect this; clear persisted sessions (or restart
the server) before a clean journey run.
