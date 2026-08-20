# Planning Contract v1 — AI Planning and Step Execution (CR4)

> **Binding companion specification** for CR4 AI Planning, per the approved proposal
> `docs/proposals/CR4_AI_Planning_and_Step_Execution.md` (Review Gate Record, D1–D5,
> amendments 1–10, Appendix A/B). The planning surface
> (`aegis/conversation/plan.py`, the `plan` intent + `planning` capability, `plan.*`
> events, `data["plan"]`, the consent control, and the frontend `plan.js` module) **must**
> conform to this document. The event transport remains `docs/specs/event_protocol_v1.md`
> (v1.0); the conversation contract remains `docs/specs/conversation_contract_v1.md`
> (v1.0); the investigation contract remains `docs/specs/investigation_contract_v1.md`
> (v1.0). Plan events ride that bus — there is **no second transport**.
>
> Version: **1.0** · Status: **APPROVED — 2026-08-09 second full audit, 0 gaps / 0
> blockers** (audit result and sign-off in the Appendix A below) · Owner: AEGIS engineering
> · Product Bible refs: `22` §3, `10` §1/§6, `14` §7, `16` §8/§9,
> `17`, `19`, `21`, `23` M2/M3, `24` §7.4 item 10, `25` §3, `26` §7/§8.
>
> **Approval gate (proposal Appendix B):** this spec is not approved merely because it
> exists. Every item in the proposal's Appendix B audit is answered explicitly in §2–§13;
> the six gap closures (G1–G6, proposal Review Gate Record) are answered in §2–§10; the
> conformance tests (§14) lock those answers. The spec is approved only when a reviewer
> signs the audit index (Appendix A).

---

## 1. Purpose and rules

CR4 AI Planning lets the user delegate a multi-step goal — "investigate X and report" —
and AEGIS proposes a grounded, reviewable plan of **existing capabilities**, executing it
only with explicit consent, step by step, with every result attributable and provable. This
spec pins the three things that make that safe: the **consent invariant** (§2), the
**autopilot bound** (§3), and the **lifecycle state machine** (§4) — plus the provenance
(§5), reuse (§7), and stale/replay rules (§9–§10) that keep planning honest and additive.

Absolute rules (from the proposal amendments):

1. **Plans are proposals, never actions.** The plan lifecycle is fixed:
   **propose → review/consent → execute step-by-step → verify → complete/abort**. Nothing a
   plan proposes executes without consent; a plan never runs unattended by default; a plan
   never invents a step that was not shown to the user.
2. **The consent invariant is non-negotiable.** A step capable of changing a target
   executes **only after an explicit, per-step, in-scope user approval**. Plan-level
   approval and autopilot can never substitute (§2).
3. **Reuse, don't re-implement.** Steps dispatch through the existing command/handler path
   and the existing turn worker; there is no second execution system; the decision endpoint
   is authorization-only (§7).
4. **Plan claims are hypothesis forever; artifacts carry their own tiers.** Execution never
   upgrades a plan step's own claim; only the output artifact inherits the CR3
   observed/derived/hypothesis rules (§5).
5. **A plan is never stale-while-authoritative.** A superseded plan is `stale`,
   non-executable, and never replayed as current (§9); replay is render-only (§10).
6. **Additive only.** New `plan.*` event kinds and the `data["plan"]` slice extend
   `aegis.events.v1` and the workspace additively. No existing event kind, payload, route,
   or `data` slice changes; flag-off reproduces the CR3 workspace exactly (proposal gate
   "Flag-off behavior", proposal Appendix C).
7. **Security boundary.** CR4 planning does not implement autonomous target mutation,
   privilege escalation, credential handling, or remediation execution (§11).

---

## 2. Consent invariant (the hard requirement)

### 2.1 Two distinct consent acts

| Act | What it authorizes | What it never authorizes |
|---|---|---|
| **Plan approval** | Reviewing the proposed step sequence as a candidate; starting the step loop. | Executing any step. |
| **Step approval** | Executing the single named step (scoped per §2.3). | Any other step, any future step, any step inserted later. |

The two acts have **separate records** in `data["plan"].consent`
(`plan_approved_at` vs `step_approvals[step_id]`). No code path may treat the presence of a
plan approval as satisfying a step-approval requirement.

### 2.2 Target-changing classification (deterministic, fail-closed)

A step is **target-changing** if and only if its capability's registry record declares it
so. The classification:

- Is decided **at registry definition time** by the capability's provider (the same code
  that registers the capability) — **never** by the plan executor, the LLM, or the user.
- Is stored as `target_changing: bool` on the capability record (additive field in
  `aegis/capabilities`), exposed via `/api/capabilities`.
- **Fail-closed default:** any capability without an explicit `target_changing` record, and
  any future/unknown capability, **defaults to `target_changing: true`**. The plan executor
  rejects a plan whose step references an unclassified capability.
- A capability that performs **live activity against the target** (network probe, scan,
  re-scan, verify, monitor contact) is `target_changing: true` (e.g. `scan`, `verify`,
  `rescan`). A capability that only derives from stored session data is `target_changing:
  false` (e.g. `explain`, `status`, `attack_path` recompute, `report`, `help`, `prefs`).
- The proposal amendment 2 list is **illustrative and conservative**; the registry record
  is authoritative, and the fail-closed default is the binding safety net.

### 2.3 Step-approval scoping and "un-expired"

A step approval is **in scope** (valid) only when **all** hold:

1. It names the exact `step_id` and the exact `data["plan"].version` at the moment of
   approval.
2. The plan's envelope is **not stale** (§9) — any supersession invalidates all step
   approvals.
3. The session is the same session; the approval did not survive a restart (§10).
4. The step's `intent`, `slots`, and `target_changing` classification are **unchanged**
   since approval. Any modification (including reorder, slot edit, or reclassification)
   invalidates the approval and re-opens consent.

"Un-expired" (amendment 2) therefore means: **scoped to plan version + step identity +
non-stale envelope + no plan change since approval.** There is no separate time-based
expiry; version/staleness scoping is the expiry, and it is checked at execution time, not
stored.

**Versioning rule (binding):** `data["plan"].version` is **monotonic** (a positive
integer, starts at 1) and **bumps by 1 on every plan mutation** — any edit, reorder, slot
change, reclassification, or step insert/remove, recorded before any affected step may run
again. **Re-proposal creates a new `plan_id`** (version restarts at 1) and inherits no
approvals and no autopilot from the superseded plan. Because approval item 1 captures the
exact version at the moment of approval and item 4 requires the step definition to be
unchanged, a version bump on any mutation is what makes a stale approval *provably*
invalid: a step approved under version N is in scope only while the plan is still version
N with an unchanged step definition and a non-stale envelope.

### 2.4 The forbidden equivalences

The spec forbids these equivalences explicitly (each is unit-tested):

1. **Plan approval ≡ step approval.** `plan_approved_at` set must never make a
   target-changing step runnable.
2. **autopilot ≡ consent for target-changing steps.** Autopilot never satisfies a step
   approval (§3).
3. **AI says it planned it ⇒ it is observed.** A step's proposal is hypothesis forever
   (§5.3); execution never retro-upgrades the plan's own claim.

---

## 3. autopilot scope (the bound)

### 3.1 Definition

`plan.autopilot` is a **per-plan, per-execution batch-consent flag** (default **off**),
set by the user at plan approval time, for that plan instance only. It is a consent
shortcut for the step sequence already approved at the plan level. It is **not** a global
preference, **not** derived from `prefs.autopilot`, and **not** a permission upgrade.

### 3.2 Exhaustive allow/forbid list

**May authorize** (and only these):

- Running the approved, **non-target-changing** steps of the approved plan to completion
  without a per-step gate.

**May never authorize** (each is independently unit-tested):

1. Any step with `target_changing: true` — those require explicit per-step approval under
   all circumstances (§2.1).
2. Inserting, inventing, reordering, or editing steps not in the approved plan.
3. Target mutation, workspace mutation, or workspace destruction (see §3.3 for the
   mutation definition).
4. Remediation execution (§11).
5. Privilege escalation or credential handling (§11).
6. Anything across a restart (§10) or after a stop (§3.4).

### 3.3 "Mutation" is destructive, not additive

For the purpose of the forbid list, workspace writes are split into two categories:

- **Allowed under autopilot — *additive creation* and *benign preference writes*:**
  - A `report` step **generating a new** report artifact (additive — it never deletes or
    overwrites an existing artifact).
  - An `explain`/`status`/`help` step reading stored data and replying.
  - A `prefs` step writing a **user preference**. A preference write is a user-settings
    write, not assessment-data mutation: it may create or update the value of the user's
    own preference (the user's own settings, matching today's behavior), and it is the
    **only** permitted write-under-autopilot that updates a setting.
- **Forbidden under autopilot (and generally) — *destructive or modifying* changes:**
  - **Target-side writes** of any kind.
  - Deleting, overwriting, or reordering existing **assessment data**: artifacts, sessions,
    findings, evidence, or their stored records.
  - Overwriting settings **other than the user's own preference value** via a `prefs`-style
    write; the "settings" prohibition therefore means assessment/configuration state that is
    not the user's own preference, and any attempt to overwrite it is forbidden.

The permitted preference-write case is deliberately narrow: `prefs` steps may write the
user's own preference; they may never touch any other setting or any assessment data. A
step that would write anything else is outside the allowed list and, if not explicitly
consented as target-changing-safe by the registry, is rejected.

### 3.4 Invalidation and revocation

`plan.autopilot` is invalidated (becomes inert until the user re-arms it explicitly with
consent) when **any** of the following occurs:

- A plan change: step edit, reorder, slot change, reclassification, re-proposal.
- A stop/cancel at a checkpoint (§8).
- A restart (§10).
- The plan becomes `stale` (§9) — a stale plan is non-executable in **every** autopilot
  state.

When autopilot is armed, the thread states exactly what the batch covers and what it does
not, before execution begins.

---

## 4. Plan lifecycle state machine

### 4.1 Plan states

`proposed` → `approved` → `running` → `completed` | `aborted`; plus `rejected` (from
`proposed`/`approved`) and `stale` (from any non-terminal state, then terminal). A plan is
immutable once terminal.

**Event/state naming (binding):** a user stop/cancel of the whole plan produces the event
`plan.canceled` and lands the plan in the terminal state **`aborted`**. A user reject of
the whole plan produces the event `plan.rejected`; from `proposed`/`approved` it lands the
terminal state **`rejected`**, but **while `running` it lands the terminal state `aborted`**
(the plan had already begun executing, so the stop-state is `aborted` regardless of whether
the trigger was stop or reject). The state machine has **one** terminal stop-state —
`aborted` — and `plan.canceled` is the event name for a user-initiated stop that reaches
it (distinct from `plan.step.aborted`, which is a single step's event). `plan.canceled` is
never a plan state and never a second terminal; consumers map `plan.canceled` → plan state
`aborted`, and `plan.rejected` → plan state `rejected` (from `proposed`/`approved`) or
`aborted` (from `running`).

### 4.2 Transition table (binding)

| From | To | Required condition | Never through |
|---|---|---|---|
| `proposed` | `approved` | User plan-approval recorded; envelope non-stale. | — |
| `proposed` | `rejected` | User plan-reject recorded. | — |
| `proposed` | `stale` | Envelope superseded (§9). | — |
| `approved` | `running` | Explicit user start (or per-step consent begins); envelope non-stale. | — |
| `approved` | `rejected` | User plan-reject recorded. | — |
| `approved` | `stale` | Envelope superseded (§9). | — |
| `running` | `running` | Step transitions per §4.3. | — |
| `running` | `completed` | Every approved step is `completed` or explicitly `aborted`; no target-changing step ran without per-step approval. | Direct jump from `proposed` or `approved`. |
| `running` | `aborted` | User stop/reject at a checkpoint (§8). | — |
| `running` | `stale` | Envelope superseded (§9) — execution **blocks**; pending steps are not run. | — |
| any non-terminal | terminal (`completed`/`aborted`/`rejected`/`stale`) | Immutable thereafter. | — |

### 4.3 Step states

`pending` → `awaiting_consent` → `running` → `completed` | `aborted`. A step may also skip
`awaiting_consent` only when **non-target-changing** and covered by autopilot or an explicit
step approval.

| Step transition | Required condition |
|---|---|
| `pending` → `awaiting_consent` | Plan approved; step is `target_changing: true`. |
| `pending` → `running` | Plan approved; step is `target_changing: false` **and** (explicit step approval **or** autopilot armed for this plan). |
| `pending` → `aborted` | Plan rejected, plan aborted, or plan-level stop before the step began (§8) — the step never ran. |
| `awaiting_consent` → `running` | Explicit step approval recorded (per §2.3); **autopilot does not satisfy this**. |
| `awaiting_consent` → `aborted` | User rejects the step, or the plan is stopped/rejected while the step awaits consent (§8). |
| `running` → `completed` | Step's handler returned; `output_ref` set and validated (§5.4). |
| `running` → `aborted` | Stop at checkpoint, or user reject, or exception after partial work (§8). |
| `completed` → anything | **Forbidden** (immutable). |

### 4.4 Forbidden transitions (explicitly never allowed)

- `proposed`/`approved` → `completed` (no execution without `running`).
- Any transition that runs a target-changing step without an in-scope step approval.
- `stale` → anything executable (a stale plan only transitions to terminal).
- `completed`/`aborted` → `pending`/`running` (no rollback of a terminal step/plan; a new
  goal is a **new** `plan_id`).

---

## 5. Provenance

### 5.1 Two separate provenance domains

- **Plan metadata provenance** — the plan's own claims (proposal, rationale,
  `expected_artifact`, ordering). These are **`hypothesis` by construction, permanently**.
- **Artifact provenance** — the CR3 tiers (`observed`/`derived`/`hypothesis`) carried by
  the real artifacts a step produced. These are whatever the CR3 rules say they are.

The plan **never re-tiers anything**: it cannot promote its own claim, and it cannot change
an artifact's tier.

### 5.2 Tier of plan data

| Plan element | Tier | Why |
|---|---|---|
| `plan.proposed`, goal, rationale, `expected_artifact`, step ordering | `hypothesis` | AI-composed recommendations, not findings. |
| `output_ref` after a `completed` step | **no tier of its own** — it *resolves to* an artifact whose tier is the artifact's own | The plan inherits and labels; it does not grade. |
| `plan.completed` | `hypothesis: false` for *completion as a fact* (the steps did run), while every step's *claims* remain `hypothesis` | Completion is a log fact; claims are proposals. |

### 5.3 Execution never upgrades plan claims (G3)

- Writing `output_ref` on a completed step **does not** change the step's proposal tier. The
  step's `rationale`/`expected_artifact` stay `hypothesis` forever.
- The only way a real finding attaches to a plan is via the step's executed output
  artifact, under the CR3 rules. The plan cannot turn "AI proposed to scan" into "the scan
  was observed" — the scan's findings are observed because the **engine** produced them,
  not because the plan ran.

### 5.4 `output_ref` validation

A step completes **only** if `output_ref` is set and resolves to a real, addressable
artifact within the session (report path, findings slice, evidence record, artifact id —
per the existing ref grammar). Unresolvable `output_ref` → the step does **not** complete
as success.

### 5.5 Honest-empty completion

A step that ran but produced nothing real (empty evidence, `ENGINE_UNAVAILABLE`, no
artifact) completes with an explicit **honest-empty** marker — never implied success, never
a fabricated ref (mirrors `investigation_contract_v1.md` §3.4 and CR3 C6).

---

## 6. Event taxonomy additions

New protocol types, registered in `docs/specs/event_protocol_v1.md` §3.2 **in the same
change** that introduces the producers (never invented during implementation):

| Type | Producer kind | Payload (additional to envelope) |
|---|---|---|
| `plan.proposed` | `plan:proposed` | `plan_id`, `version`, `goal`, `steps_summary` (`[{index, intent, target_changing}]`), `author`, `hypothesis: true` |
| `plan.approved` | `plan:approved` | `plan_id`, `version`, `approved_at`, `author` |
| `plan.rejected` | `plan:rejected` | `plan_id`, `version`, `rejected_at`, `reason?`, `author` |
| `plan.step.consent` | `plan:step:consent` | `plan_id`, `version`, `step_id`, `intent`, `requires_approval`, `author` |
| `plan.step.started` | `plan:step:started` | `plan_id`, `version`, `step_id`, `intent`, `execution_id?` |
| `plan.step.completed` | `plan:step:completed` | `plan_id`, `version`, `step_id`, `output_ref`, `refs`, `honest_empty: bool`, `author` |
| `plan.step.aborted` | `plan:step:aborted` | `plan_id`, `version`, `step_id`, `reason` |
| `plan.completed` | `plan:completed` | `plan_id`, `version`, `output_refs`, `author` |
| `plan.canceled` | `plan:canceled` | `plan_id`, `version`, `reason` |
| `plan.stale` | `plan:stale` | `plan_id`, `version`, `superseded_by` |

- Every `plan.*` envelope carries `author` (default `aegis`), `plan_id`, and `version`.
- `bus.py` gains a `plan` branch in `_build` and `TYPE_BY_KIND` entries **in the same
  change** as the producer; projection stays 1:1, `sequence == index`, contiguous, and
  identical to `snapshot().events` (protocol §5 invariants unchanged). An unmapped
  `plan.*` kind is a hard failure — the bus never drops silently.
- `plan.*` events ride the existing SSE/poll transport. No second transport.

---

## 7. Reuse guarantee (no parallel execution plane)

1. **The executor's only action primitive is the existing turn-worker `submit` path.** A
   step executes by submitting `{intent, slots}` through the same path the router uses
   (`aegis/commands` handlers + capability registry). The executor never calls engines,
   scanner functions, or report generators directly, and it registers no new action
   primitive.
2. **Consent is an R3 prompt event; the decision endpoint is authorization-only.** When a
   plan or a target-changing step requires consent, the executor opens a `prompt` event
   (the existing R3 gate, `conversation_contract_v1.md` R3): it **blocks the FIFO turn
   queue** (bounded, never displaced), the thread derives state `asking`, and nothing else
   in the session runs until the gate is resolved. The **decision endpoint records the
   consent decision** (approve/reject/modify) and **resolves the R3 gate**; it **cannot**
   start or run a step, and it is not a second path to execution. Execution always flows
   from the turn worker after the consent record exists. A unit test asserts the endpoint's
   only effect is writing consent + resolving the gate, and that the gate blocks the queue
   (R3) while open.
3. **Scan-bearing steps reuse `/scan` dedupe; the child execution is created by the
   existing scan path, not the executor.** A target-changing step that scans dispatches
   through the same handler the `/scan` intent uses, including its session dedupe/reuse
   logic — no second scan on a running session, no new scan pipeline. When that step runs,
   the **existing scan/driver path** creates the child `ExecutionContext` via the existing
   `parent_execution` seam (the scan handler owns execution creation exactly as it does
   today); the **plan executor never creates or attaches an `ExecutionContext` itself** — it
   remains submit-only (§7.1). Conversational steps run as plain turns on the session.
4. **`plan.autopilot` has no shared code path with `prefs.autopilot`.** They are distinct
   settings with distinct names; the plan executor reads only `plan.autopilot`. A unit test
   asserts no plan behavior depends on `prefs.autopilot`.
5. **No new capability invented by a plan.** A plan can only reference capabilities that
   exist in the registry at proposal time (validated by `validate_capabilities`).

---

## 8. Interrupt, cancel, and reject

- Plan abort reuses the existing **cooperative checkpoint** machinery (`ExecutionContext.
  checkpoint`, R5). Cancellation is honored only at a step boundary; the in-flight step is
  the only casualty.
- **Partial preservation:** completed steps keep their real `output_ref`/`refs`; remaining
  steps are labeled `pending`/`aborted`; nothing is rolled back silently. Queued turns drain
  per R6. The interruption summary (R8) reports `stopped`/`preserved`/`next` honestly.
- **Reject:** rejecting a plan (`plan.rejected`) or a step (`plan.step.aborted`) stops the
  sequence; completed work before the reject is preserved and labeled.
- **Thread state integrity:** an open plan-consent prompt presents as `asking` (derived,
  never stored); a stopped plan as `interrupted`; a finished plan as `complete`.

---

## 9. Stale semantics (G5)

- A plan is **`stale`** when its envelope (the session snapshot sequence it was proposed
  against) is **superseded** — a re-scan, interruption, or new evidence bumps a source
  version past the envelope (the CR3 freshness rule applied to plans).
- **Stale ⇒ non-executable.** A stale plan does **not** run in any autopilot state, does
  **not** accept step approvals, and invalidates all prior approvals (§2.3). The executor
  refuses any execution request on a stale plan.
- The UI labels the plan `stale` and offers **re-proposal** (a new `plan_id` + version with
  fresh consent). The old plan is never replayed as current, never auto-re-executed, and
  never mutated to look fresh.

---

## 10. Resume and replay (G5)

- **Replay is render-only.** Replaying `data["plan"]` and `plan.*` events through
  `snapshot()`/`next()` reconstructs the **view**; it never triggers execution. No plan
  event handler can start a step. A unit test asserts replay has zero side effects on
  execution state.
- **Restart = history + re-consent (D4).** A plan in `running`/`approved` after a restart
  is reconstructed as **history** (live states resolve to terminal-equivalent, mirroring
  `ExecutionContext.from_dict`); the thread offers **"continue plan"**, which creates a
  **fresh proposal** requiring full re-consent: every target-changing step re-approves, and
  `autopilot` does **not** survive the restart (§3.4).
- A plan must be **live, non-stale, and consented** for execution to begin, and execution
  begins only from an **explicit user action** (§4.2 `approved → running`).

---

## 11. Security boundary

CR4 planning **does not implement**:

- Autonomous target mutation of any kind.
- Privilege escalation (no step gains permissions beyond today's `15` §9 legal gate and
  empty-target block).
- Credential handling (no new credential storage, retrieval, or use).
- Remediation execution (fixes remain suggestions — fix KB `aegis.fixes` + verify steps,
  no target writes; that is the separate CR4 remediation thread).

Enforcement:

- Steps only invoke registered capabilities that already exist (§7.5); no step introduces a
  new write path.
- The consent gate is the authorization boundary; the decision endpoint is session-scoped
  and traversal-guarded (mirrors `/api/artifacts/{aid}` and CR3 deep-link guards).
- No new network egress; no auth changes (single-user local, unchanged).

---

## 12. Bounds and offline

- **Plans:** ≤ 8 steps per proposal; beyond → split-and-continue is offered, never a
  truncated fake plan.
- **Events/data:** `plan.*` events are small; `data["plan"]` is a single JSON slice,
  versioned; no unbounded growth beyond the session log rules.
- **Offline:** zero new dependencies, zero CDN; `plan.js` is a vanilla ES2020 module behind
  the existing static serving; offline LLM fallback applies to plan prose exactly as to
  other AI text (`response.py` `offline` flag honored); `25` §3 latency budget respected.
- **Execution cost:** identical to running the intents manually — planning adds
  orchestration, not workload.

---

## 13. Multi-agent readiness

- Every `plan.*` event and `data["plan"]` record carries `author` (participant id, default
  `aegis`), and every step carries `author` — the seam where future specialist agents
  (recon/analysis/compliance/remediation) attach as participants per `14` §7 / `16` §9 /
  `26` §8.
- **No multi-agent behavior is implemented by this release** (D5): no new participants, no
  agent routing, no chat-payload `author` activation (that defers to the CR4 multi-agent
  thread). The `author` field on plan surfaces is additive and defaulted; renderers that
  do not read it are unaffected.

---

## 14. Conformance (required tests)

The following lock the answers in §2–§13. Each maps to the proposal acceptance gates (§18).

| # | Test | Locks |
|---|---|---|
| T1 | Plan approval recorded but no step approval → a `target_changing: true` step never executes (attempts rejected). | §2.1, §2.4, proposal gate "Consent" |
| T2 | `target_changing` classification is registry-driven: unclassified capability defaults `true`; a plan referencing an unclassified capability is rejected at proposal. | §2.2 (G1) |
| T3 | Step approval is scoped: plan edit, reorder, reclassification, or stale envelope invalidates it; `data["plan"].version` is monotonic and bumps on every mutation; re-proposal creates a new `plan_id` inheriting no approvals/autopilot; stale plan refuses execution in every autopilot state. | §2.3, §3.4, §9 (G1/G2/G5, A2) |
| T4 | autopilot never satisfies a target-changing step; autopilot does not authorize insertion/workspace mutation/remediation execution; a `prefs` preference write is the only write-under-autopilot that updates a setting, and any other setting or assessment-data write is forbidden; autopilot does not survive stop or restart. | §3.2, §3.3, §3.4 (G2, A1) |
| T5 | Plan metadata provenance is immutable `hypothesis`; completed step writes `output_ref` but never upgrades the step's proposal tier. | §5.1–§5.3 (G3) |
| T6 | `output_ref` must resolve to a real session artifact; unresolvable → not success; honest-empty completion when nothing real was produced. | §5.4, §5.5 |
| T7 | Executor's only action primitive is the turn-worker `submit` path; the plan executor never creates or attaches an `ExecutionContext` (a scan step's child execution is created by the existing scan/driver path); consent is an R3 prompt that blocks the FIFO queue while open; the decision endpoint writes consent + resolves the gate only (never starts a step). | §7.1, §7.2, §7.3 (G4, A4, A5) |
| T8 | `plan.autopilot` has no shared code path with `prefs.autopilot`; no plan behavior depends on `prefs.autopilot`. | §7.4 (G4) |
| T9 | Stop mid-plan aborts at a checkpoint; completed steps keep real refs; remaining are `pending`/`aborted`; R8 summary honest. | §8, proposal gate "Cancellation" / "Partial execution" |
| T10 | `data["plan"]` + `plan.*` events replay 1:1 via `snapshot()`/`next()`; replay has zero execution side effects. | §10 (G5), proposal gate "Replay/resume" |
| T11 | Restart reconstructs plan as history; "continue plan" creates a fresh proposal; every target-changing step re-approves; autopilot does not survive. | §10 (G5/G6), D4 |
| T12 | Stale plan is labeled, non-executable, re-proposal offered; never replayed as current. | §9 (G5), proposal gate "Stale plans" |
| T13 | Full lifecycle transition table: every permitted transition requires its condition; every forbidden transition (e.g. `proposed → completed`, step `completed → pending`) is rejected; `pending → aborted` and `awaiting_consent → aborted` are valid on reject; `plan.canceled` is an event that maps to the terminal plan state `aborted` — never a second terminal. | §4 (G6, A3, A7) |
| T14 | Security boundary: no plan path reaches target mutation / privilege escalation / credential handling / remediation execution. | §11 |
| T15 | Flag-off: `AEGIS_FEATURE_PLAN=false` → byte-identical CR3 workspace; plan endpoints 404; CR3 journey 23/23 + CR2 journey 11/11 green under default flags. | Proposal gate "Flag-off behavior", Appendix C |
| T16 | `plan.*` kinds registered in protocol spec + `bus.py` in the same change; projection 1:1; unmapped kind is a hard failure. | §6, proposal gate "Event/data contracts" |
| T17 | `author` present (default `aegis`, never null) on plan events + `data["plan"]`; no multi-agent behavior implemented. | §13, proposal gate "Multi-agent readiness" |
| T18 | Offline: plan proposal prose honors the offline fallback; no new dependencies/CDN. | §12 |

---

## Appendix A — Audit index (Appendix B of the proposal)

Sign-off required for approval (Appendix A below). Every proposal Appendix B item and every
gap closure (G1–G6) is answered by a section + tests above; no item is "assumed".

| Proposal Appendix B item | Answered in | Conformance |
|---|---|---|
| 1 Consent invariant (G1) | §2 (2.1–2.4) | T1, T2, T3 |
| 2 autopilot scope (G2) | §3 (3.1–3.4) | T3, T4 |
| 3 Lifecycle state machine (G6) | §4 (4.1–4.4) | T13 |
| 4 Provenance (G3) | §5 (5.1–5.5) | T5, T6 |
| 5 Event taxonomy | §6 | T16 |
| 6 Reuse guarantee (G4) | §7 (7.1–7.5) | T7, T8 |
| 7 Interrupt/cancel | §8 | T9 |
| 8 Stale semantics (G5) | §9 | T3, T12 |
| 9 Resume/replay (G5) | §10 | T10, T11 |
| 10 Security boundary | §11 | T14 |
| 11 Bounds/offline | §12 | T18 |
| 12 Multi-agent readiness | §13 | T17 |
| Proposal gates: Consent / Cancellation / Replay–resume / Provenance / Stale / Partial execution / Reuse / autopilot / Security / Event–data / Multi-agent / Flag-off | §2–§11 + §14 | T1–T18 |

**Sign-off:**

| Item | Result |
|---|---|
| Contract audit (Appendix A) — every item answered | **PASS** — 0 gaps, 0 blockers (2026-08-09) |
| Conformance tests (§14) — defined and mapped | **PASS** — T1–T18 defined, each mapped to a gate and to §2–§13 (2026-08-09) |
| `planning_contract_v1.md` approved for implementation | **APPROVED** — implementation may proceed only on explicit user authorization (2026-08-09) |
