# CR4 — Release Candidate Gate (AI Planning + Step Execution)

> **Status: RC-APPROVED / CR4 PLANNING STATUS LOCKED** (2026-08-09). The formal acceptance
> audit passed on all 8 checkpoints: `pytest tests -q` 210/210, CR4 browser smoke 10/10
> (feature on), CR3 journey 23/23 + CR2 journey 11/11 under **default flags**, 10-event
> taxonomy exact, §7 submit-only invariant, consent boundaries, render-only replay, and a
> content-based no-contamination scan. Per §5, the accepted CR4 **planning** surface is now
> frozen — only **P0/P1 · security · regression** changes are permitted. Companion to
> `CR4_AI_Planning_and_Step_Execution.md` (§18 Acceptance Criteria, §22 scope boundary) and
> the binding `docs/specs/planning_contract_v1.md`. This is a **gate**, not a design
> document — every line maps to a verifiable artifact, not an aspiration.
>
> Product Bible refs: `10` §1 (golden rule), `14` §7 (multi-agent readiness),
> `16` §8/§9 (author seam), `22` §3 (CR4 visible outcome), `24` §7.4 item 10 (autonomous
> action refusal), `26` §8/§9 (CR4 extension points, conformance). Binding specs:
> `docs/specs/planning_contract_v1.md`, `docs/specs/event_protocol_v1.md` (v1.0, §3.1).

---

## 0. What this gate is

CR4 planning is accepted when the **planning + step-execution surface** is exactly the
approved contract: proposal is deterministic and registry-grounded (`hypothesis: true`,
`author: aegis`), approval never authorizes step execution (the consent invariant),
target-changing steps fail closed under autopilot, steps dispatch only through the existing
turn-worker path (§7 submit-only), the 10-event taxonomy is exact, plans are replayable
render-only, restart/stale/stop combinations behave per contract, and the feature-flag-off
path is byte-identical to the CR3 release.

Verification is external and repeatable: the unit suite (`pytest tests -q` from the repo
root), the CR4 browser smoke (`J:\AEGIS\.tmp\e2e\cr4_plan_smoke.mjs`, P1–P7 + hygiene), and
the CR3/CR2 journeys (`cr3_investigation_journey.mjs` D9–D14, `cr2_journey.mjs` D1–D8) run
under **default flags**.

---

## 1. Block A — Consent and security boundaries

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| A1 | Plan approval does not authorize step execution | Plan-level and step-level consent are separate records; the step gate opens only while the plan is `running` | `tests/test_planning.py` T1 (`awaiting_consent`, nothing dispatched), T7 |
| A2 | A target-changing step never executes without explicit per-step approval | Deterministic registry classification, fail-closed default (`is_target_changing` unknown → true); autopilot is zeroed for `target_changing` | T1, T2, T4 |
| A3 | Step approval is scoped to plan id + exact index + non-stale envelope | `decide_step` validates plan match, `status == running`, `is_stale` check, exact index | T3 (`stale_envelope_invalidates_step_approval`) |
| A4 | Decision endpoints are authorization-only | `POST /api/plans/{id}/decision`, `.../steps/{index}/decision` route to `plan_mod.decide_*` only — no handler, engine, or data write in the request path | `aegis/web/server.py` §10 docstrings; `test_plan_api.py`; T7 (`decision_endpoint_writes_consent_and_resolves_gate_only`) |
| A5 | Consent gate never auto-resolves | `_open_gate` posts a prompt; `post_answer` is the sole resolver; nothing approves a gate implicitly | `aegis/conversation/plan.py` + `aegis/web/driver.py:158`; T1/T7 (`has_open_gate`) |
| A6 | `plan.autopilot` has no shared code path with `prefs.autopilot` | Distinct field, recorded at approval, never reads/writes the preference | T8 |
| A7 | No plan path reaches target mutation, remediation execution, or credentials | Composed plans are derive-only (status/explain/attack_path/compliance/fix/report); running plans write no findings/fixes/remediation; no new scan session | T14; `test_t14_*` |

---

## 2. Block B — Lifecycle, taxonomy and provenance

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| B1 | Exactly 10 `plan.*` kinds; `plan:started`/`plan:aborted` do not exist | `bus.TYPE_BY_KIND` 10 plan keys, all emittable; producers only in `aegis/conversation/plan.py` | T16; protocol-spec table (`event_protocol_v1.md` §3.1) |
| B2 | Step lifecycle events emitted with exact payloads | `plan:step:consent/started/completed/aborted` carry `step_id` (+`intent`, `reason`, `output_ref`, `refs`, `honest_empty`, `author`) | T16 (`step_lifecycle_events_emitted`) |
| B3 | Provenance immutable; `hypothesis` never upgrades | Proposal and pending steps `hypothesis: true`; completed `output_ref` resolves to a real artifact or is honest-empty | T5, T6 |
| B4 | Single terminal stop-state `aborted` | `PLAN_STATUSES` has one stop-state; `canceled` is an event, never a status; running→reject lands `aborted` + `plan:rejected` | T13 |
| B5 | `author: aegis` on every plan event and `data["plan"]` | Envelope + record constant `AUTHOR` | T17 |
| B6 | Offline-safe, deterministic, JSON-serializable, no new deps | `public_plan` never leaks services/worker refs; `json.dumps` clean | T18 |

---

## 3. Block C — Freshness, replay, restart, stop

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| C1 | Stale plans labeled and non-executable; re-proposal offered | CR3 envelope supersession → `stale` + `plan:stale`; approve/step-approve refused | T3, T12 |
| C2 | Replay is 1:1 and side-effect free | `bus.next`/`snapshot()` projection is render-only; no writes on read | T10 |
| C3 | Stop mid-plan aborts at a checkpoint; completed steps keep refs | `_abort` labels remaining pending/awaiting_consent/running as `aborted`; completed step refs preserved; `plan:canceled` event | T9 |
| C4 | Restart = fresh proposal + re-approval; autopilot does not survive | `restart_plan` composes a new `plan_id`, `status: proposed`, `autopilot: false`, steps `pending` | T11; `test_plan_api.py` restart |
| C5 | Lifecycle transitions exact (forbidden ones refused) | `decide_plan` guards per status: rejected/complete are terminal; cancel only approved/running | T13 (`forbidden_and_allowed_transitions`) |
| C6 | Flag-off is byte-identical to CR3 | `FEATURE_PLAN` off strips `plan` from capabilities/intents + `target_changing` field; all plan endpoints 404 | `test_plan_api.py` T15; CR3 23/23 + CR2 11/11 under default flags |

---

## 4. Acceptance audit — evidence (2026-08-09)

| # | Checkpoint | Evidence | Result |
|---|-----------|----------|--------|
| 1 | T1–T18 individually | `tests/test_planning.py` (T1–14, 16–18) + `tests/test_plan_api.py` (T15 partial, gate/404s); each test cites its contract clause | PASS |
| 2 | §7 submit-only invariant | `plan.py` imports only config/commands/capabilities/freshness/interrupt; `_execute` = `HANDLERS[intent](slots, ctx, services)` → `worker.submit` → `_wait_for_step_done`; no engine/scanner/LLM/ResponseBuilder; no `ExecutionContext` attach (`s.execution.state == "pending"`) | PASS |
| 3 | 10-event taxonomy exactness | `bus.TYPE_BY_KIND` == the ten kinds, all emittable; no `plan:started`/`plan:aborted`; producers only in `plan.py` | PASS |
| 4 | Consent security | `decide_*` authorization-only; gate never auto-resolves; autopilot fail-closed on target-changing; `plan.autopilot` independent of `prefs.autopilot` | PASS |
| 5 | Replay safety | `bus.next`/`_build` render-only; zero side effects on replay; no `subscribe`/`dispatch` anywhere in `aegis` | PASS |
| 6 | Restart/stale/stop combos | T4/T9/T11/T12/T13 + restart API test | PASS |
| 7 | Flag-off regression | pytest 210/210; CR3 23/23; CR2 11/11 (default flags); byte-identity strip at `server.py` | PASS |
| 8 | No CR3 contamination | content-based scan: `aegis/context/`, `reasoning/freshness.py`, `reasoning/llm.py`, `web/driver.py`, `conversation/response.py`, `conversation/interrupt.py` carry zero `plan`/`FEATURE_PLAN` references; only additive/gated files touched | PASS |

---

## 5. Freeze rules (post-approval)

Once this gate is `RC-APPROVED`, the accepted CR4 **planning + step-execution** surface
(`planning_contract_v1.md`, plan schema/API, `plan.*` events, step executor, plan frontend)
is **frozen**. The only changes permitted are:

- **P0/P1** defect fixes;
- **Security** fixes;
- **Regression fixes** — anything covered by the regression lock (§6) or a red row in
  Blocks A–C.

Everything else — cosmetic improvements and new flows — defers to the remaining CR4
threads. Approved exceptions are recorded here, with rationale.

## 6. Remaining CR4 threads (explicitly untouched by this acceptance)

The accepted scope is **AI Planning + Step Execution only**. The following stay open and
are **not** part of this lock:

- **Multi-agent author activation** (general chat-payload `author`; `14` §7, D5).
- **Specialist-agent registration/composition** (participants composing the same steps).
- **Remediation / fix-KB execution and suggestions** (`aegis.fixes`, verify steps —
  `22` §3 precursor, `CR4_AI_Planning_and_Step_Execution.md` §22).
- **Unrelated CR3 changes** (CR3 remains frozen per `CR3_RELEASE_CANDIDATE.md` §5).

No code changes happen in the planning thread unless a regression/P0/P1/security issue is
discovered.

---

## 7. Regression lock

- `tests/test_planning.py` T1–T18: consent invariant, fail-closed classification,
  versioning/scoped step approval, autopilot bounds, provenance/immutability, honest-empty
  output, submit-only executor + FIFO-gate blocking, plan-autopilot independence, checkpoint
  stop, replay 1:1 + side-effect free, restart, stale, lifecycle transitions, security
  boundary, taxonomy + projection 1:1, author, offline/serializable.
- `tests/test_plan_api.py`: feature-gate 404s, flag-off byte-identical capabilities and
  classification, unknown-plan 404, propose/reject/approve/step/restart endpoints, bus
  streaming.
- The CR3 journey (D9–D14, 23/23) and CR2 journey (D1–D8, 11/11) must stay green under
  **default flags** — the flag-off path is byte-identical to the CR3/CR2 release.
- `FEATURE_PLAN` defaults **off**; all plan endpoints 404 with the flag off.

---

## 8. Sign-off

| Item | Result |
|------|--------|
| Block A — consent and security boundaries (A1–A7) | PASS — T1/T2/T4/T7/T8/T14 + API tests |
| Block B — lifecycle, taxonomy and provenance (B1–B6) | PASS — T5/T6/T13/T16/T17/T18 |
| Block C — freshness, replay, restart, stop (C1–C6) | PASS — T3/T9/T10/T11/T12/T13 + API tests |
| Acceptance audit — 8 checkpoints (§4) | PASS |
| Unit suite — `pytest tests -q` green | PASS (210 passed) |
| CR4 browser smoke — `cr4_plan_smoke.mjs` 10/10 (feature on) | PASS |
| CR3 journey — `cr3_investigation_journey.mjs` 23/23 (default flags) | PASS |
| CR2 journey — `cr2_journey.mjs` 11/11 (default flags) | PASS |
| Feature gating — all plan endpoints 404 with flags off | PASS (verified) |
| Conformance log updated (`26_PLATFORM_ARCHITECTURE.md` §9) | PASS |

**Gate status: RC-APPROVED / CR4 PLANNING STATUS LOCKED (2026-08-09).** All check blocks
pass and the planning surface is locked per §5; remaining CR4 threads per §6. Environment/
test-hygiene note (retained in the record, not a product failure): gates were verified
against a fresh server state in offline-mock mode; the workspace binds a persisted session
on page load, so clear `data/sessions` (or restart the server) before a clean journey run.
