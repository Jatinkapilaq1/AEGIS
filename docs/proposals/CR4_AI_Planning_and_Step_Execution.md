# CR4 — AI Planning and Step Execution

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved. **Proposal only — no code and no companion spec are written by this document.**
>
> Product Bible refs: `22` §3 (CR4 visible outcome), `08` Phase 2 (CR4), `10` §1 (golden
> rule) / §6 (review gate) / §6a (Apple Rule), `14` §7 (multi-agent readiness), `16` §8/§9
> (thinking layers, author seam), `17` (context), `18` (workspace), `19` (artifacts), `20`
> (navigation), `21` (interaction), `23` (M2/M3/M6), `24` §7.4 item 10 (autonomous action
> refusal), `26` §8 (CR4 extension points) / §7 (golden rules, additive only).
> Binding protocols: `docs/specs/event_protocol_v1.md` (v1.0),
> `docs/specs/conversation_contract_v1.md` (v1.0),
> `docs/specs/investigation_contract_v1.md` (v1.0 — CR3). Companion spec created by this
> proposal at approval time: `docs/specs/planning_contract_v1.md` (not yet written).
> Grounding: `docs/proposals/CR4_RESEARCH_PLANNING.md`.
> Predecessors: CR1 (approved, implemented, verified), CR2 (RC-APPROVED / STATUS LOCKED),
> CR3 (RC-APPROVED / CR3 STATUS LOCKED 2026-08-09 — freeze rules §5 of
> `CR3_RELEASE_CANDIDATE.md`). This proposal preserves that freeze boundary; see the
> Review Gate Record below and Appendix C.

---

## Review Gate Record (2026-08-09)

**Status: PROPOSAL-APPROVED FOR CONTRACT DRAFTING.** The review gate (§6, step 3) passed
with D1–D5 resolved (below). This approval authorizes drafting the companion contract
`docs/specs/planning_contract_v1.md` and **nothing else** — no implementation. The
companion spec is **not** approved until its own contract audit (Appendix B of this
proposal, §3.3 of the spec) passes; implementation remains blocked until then.

**Audit result (Appendix B):** 6 of 12 contract points passed as written; 6 were found to
have gaps that the companion spec **must** answer. None were blockers. The six gap
closures (G1–G6), all binding on the companion spec:

- **G1 (item 1 — consent invariant):** "capable of changing a target" is decided by a
  **deterministic registry classification**, never AI judgment; any capability not
  classified target-changing **defaults to target-changing** (fail-closed). Step approval
  is scoped to a specific plan **version** and step identity and is invalidated by any plan
  change; "un-expired" means bound to the plan version and a non-stale envelope.
- **G2 (item 2 — autopilot scope):** "workspace mutation" is defined as **destructive or
  modifying** changes (delete/overwrite/reorder); additive artifact creation (e.g. report
  generation) is allowed under autopilot. A **stale plan is non-executable** under any
  autopilot state, and autopilot does not survive a stop — resume requires re-arming it
  explicitly with consent.
- **G3 (item 4 — provenance):** execution **never upgrades** a plan step's own claim — the
  step's proposal stays `hypothesis` forever; only its output artifact carries the CR3
  tiers. Plan metadata provenance and artifact provenance are separate and immutable once
  written.
- **G4 (item 6 — reuse):** the plan executor's **only action primitive is the existing
  turn-worker `submit` path**; the decision endpoint is **authorization-only** (records
  consent, never triggers execution); `plan.autopilot` has **no shared code path** with
  `prefs.autopilot` (a unit test asserts the executor reads only `plan.autopilot`).
- **G5 (items 8/9 — stale + resume/replay):** replay is **render-only** — replayed
  `plan.*` events and `data["plan"]` reconstruction never trigger execution; execution
  begins only from an explicit user action on a live, non-stale, consented plan. A stale
  plan blocks execution until re-proposal + re-consent.
- **G6 (item 3 — lifecycle):** the companion spec pins the full lifecycle state table
  (propose → review/consent → execute step-by-step → verify → complete/abort) with every
  transition's required condition and the forbidden transitions.

**D1–D5 resolutions (approved):**

| Decision | Resolution |
|---|---|
| **D1** Consent mechanism | Reuse the R3 gate for state/blocking (thread stays derived, queue blocked) + a minimal additive **authorization-only** decision endpoint (approve/reject/modify) that records consent and never executes. |
| **D2** autopilot | Ship per-plan `plan.autopilot` (default off), strictly bounded (§0.3 + G2), fully separate from `prefs.autopilot`. |
| **D3** Step nesting | Scan-bearing steps create a child `ExecutionContext` via `parent_execution` + reuse `/scan` dedupe; conversational steps run as plain turns. |
| **D4** Resume depth | Restart = `data["plan"]` as history + "continue plan" (fresh proposal); every target-changing step re-approves; autopilot does not survive restart. |
| **D5** author scope | `author` (default `aegis`) on plan events + `data["plan"]` only; chat-payload `author` activation defers to the CR4 multi-agent thread. |

**Explicitly not approved here:** implementation, the multi-agent thread, the remediation
thread, and any change to CR3 surfaces (Appendix C).

---

## 0. Binding amendments (approved with the proposal)

CR4 AI Planning builds **on** the CR3 substrate (bus is the conversation, artifacts
append-only, response contract, provenance tiers, freshness envelope, cooperative
interruption). It adds **ten binding amendments** plus one architecture requirement. They
are constraints, not feature additions. The planning contract lives in
`docs/specs/planning_contract_v1.md` (created at approval time, per Appendix A); the event
protocol is extended in the same change that introduces each producer (protocol §3.2).
This proposal is the **AI planning + step execution slice of CR4**; multi-agent activation
and automated remediation suggestions are separate CR4 threads (scope boundary §22).

1. **Plans are proposals, never actions.** A plan is an AI-composed, `hypothesis`-labeled
   proposal of **existing capabilities** (`plan` intent → `planning` capability → steps
   that dispatch through the existing command/handler path). Nothing a plan proposes can
   execute until the user explicitly consents, and the plan lifecycle is fixed:
   **propose → review/consent → execute step-by-step → verify → complete/abort**. A plan
   never mutates a target, never runs unattended by default, and never invents a step that
   was not shown to the user.
2. **Consent invariant (binding, non-negotiable).** A plan step **capable of changing a
   target** (any step that maps to a scan/verify/re-scan/attack-path recompute touching the
   target, or any future write path) executes **only after an explicit, per-step,
   un-expired user approval**. Approving the plan authorizes *reviewing the steps*, not
   executing them. Plan-level approval never implies step-level approval. This is the CR4
   enforcement of `24` §7.4 item 10 and `22` §3 ("never autonomous action without
   consent").
3. **`autopilot` scope is exact and limited.** The existing `prefs.autopilot` (report
   format default) is **untouched and not repurposed**. A new per-plan consent setting,
   `plan.autopilot` (default **off**), is a *batch-consent* mechanism and nothing else:
   when the user explicitly turns it on and approves the plan, the already-approved step
   sequence may run to completion without per-step gates. It **never** authorizes (a) any
   step capable of changing a target (those require per-step consent regardless of
   autopilot), (b) inventing or inserting steps not in the approved plan, (c) mutation of
   target or workspace, (d) remediation execution. Any plan change invalidates autopilot
   authorization — re-consent is required. Autopilot can be revoked at any checkpoint.
4. **Plan provenance inherits the CR3 tier system.** The proposal and every unexecuted
   step are **`hypothesis`** (AI-composed recommendations, never findings). An executed
   step's outputs inherit the **observed / derived / hypothesis** rules end-to-end
   (`investigation_contract_v1.md` §4.4): engine evidence is `observed`, deterministic
   relationships are `derived`, and anything AI-composed stays `hypothesis`. A step's
   `output_ref` must resolve to a **real** artifact/finding/evidence record; a step with
   nothing real to cite is labeled `hypothesis` and its completion is honest-empty. No
   fabricated outputs, no implied completion.
5. **Reuse, don't re-implement.** Plan steps invoke the **existing** command/handler path
   (`aegis/commands` handlers + capability registry) and the existing scan
   dedupe/reuse path. There is **no second execution system** — the plan executor is an
   orchestrator over the turn worker and the existing `ExecutionController`, not a parallel
   pipeline. A step that is a scan uses the same session/reuse logic as `/scan` today.
6. **Interrupt/cancel reuse the cooperative checkpoint machinery.** Plan abort uses the
   existing `ExecutionContext.checkpoint` / R5 semantics: cancellation is honored only at a
   step boundary, completed steps are preserved with their real refs, remaining steps are
   labeled `pending`/`aborted`, queued turns drain (R6), and the interruption summary is
   honest (R8). No parallel cancel mechanism.
7. **Additive event/data contracts only.** New `plan.*` event kinds are registered in the
   protocol spec and `bus.py` **in the same change that introduces the producer**. The
   plan lives in a new `data["plan"]` slice (additive, versioned). No existing event kind,
   payload, route, or `data` slice changes — CR2/CR3 events are byte-for-byte unchanged,
   and flag-off reproduces the CR3 workspace exactly.
8. **Multi-agent readiness without multi-agent behavior.** The plan model is
   participant-attributable-ready: `data["plan"]` and every `plan.*` event carry an
   `author` field (default `aegis`) compatible with the future specialist-agent seam
   (`14` §7, `16` §9, `26` §8). No agents are implemented, no new participants are created,
   and the general chat-payload `author` activation defers to the CR4 multi-agent thread
   (open decision D5).
9. **Security boundary (prohibitions).** CR4 planning **does not implement** autonomous
   target mutation, privilege escalation, credential handling, or remediation execution.
   Steps may only invoke capabilities that already exist; nothing grants a step new
   permissions; no new network egress; authorization scoping stays as today
   (`15` §9 legal gate, empty-target block). Remediation remains suggestions-only in the
   adjacent CR4 thread (fix KB `aegis.fixes`, verify steps, no target writes).
10. **A stale plan is never presented as current.** `data["plan"]` carries an envelope
    (the session snapshot sequence it was proposed against). If the session's evidence has
    since changed (re-scan, interruption, new findings), the plan is labeled **`stale`** —
    re-proposal is offered, the old plan is never replayed as current (freshness analog,
    CR3 amendment 10 / Block C).

**Architecture requirement:** introduce the **planning surface** as thin additive seams in
front of the existing pipeline — `aegis/conversation/plan.py` (plan composition + executor
over the turn worker), a `plan` intent + `planning` capability registered in the existing
registries, `plan.*` event kinds + `data["plan"]` slice + bus mappings, a minimal consent
control on the existing gate machinery, and one frontend ES module
(`aegis/web/static/js/plan.js`). Existing agent, session engine, engine binaries, reports,
extension, and all CR3 surfaces are untouched (flag off = CR3 exactly).

**CR4 deliverable expectations** — users notice exactly these transitions: (1) the user
can say "investigate X and report" and AEGIS proposes a grounded, reviewable step plan
instead of guessing one action; (2) the user reviews each step, approves or rejects it, and
can stop mid-plan with the completed work preserved and labeled; (3) everything the plan
did is attributable to `author: aegis` and every step's output is a real, addressable
artifact; (4) nothing runs without consent and nothing mutates a target — ever. If the
user can still not do anything they could before, we moved too fast.

**CR4 exit criteria** — complete only when all of these hold: the full plan lifecycle
(propose → review/consent → execute step-by-step → verify → complete/abort) works end to
end on a real session · the consent invariant is unit-tested (plan approval ≠ step
approval; a target-changing step without per-step approval never executes) · `autopilot`
is bounded exactly as §0.3 and unit-tested (never authorizes mutation/insertion/remediation
execution) · plan provenance inherits observed/derived/hypothesis and `output_ref` resolves
to real artifacts (unit-tested, no fabrication) · steps dispatch through existing handlers/
capabilities (no second execution system) · abort/reject mid-plan preserves partial results
with real refs (unit-tested) · `plan.*` events ride the bus and project 1:1 (no second
transport) · replay/resume reconstructs `data["plan"]` and offers "continue plan" ·
stale plans are labeled, never replayed as current · flag off == byte-identical CR3
workspace; CR3 journey 23/23 + CR2 journey 11/11 stay green · `pytest` green · Product
Bible updated (`22` CR4, `08` Phase 2, `26` §8) · metrics extended (plan proposed/approved/
steps completed/aborted).

---

## 1. Capability Name

**CR4 — AI Planning and Step Execution.** The release that turns AEGIS from a
conversational scanner and investigation environment into a **collaborative planner**: the
user delegates a multi-step goal and AEGIS proposes a grounded, reviewable plan that it
executes only with consent, step by step, with every result attributable and provable.

---

## 2. Purpose

CR3 proved the user can *investigate*. CR4 AI Planning proves the user can *delegate a
multi-step goal* — "investigate X and report" — without surrendering control. Today, every
multi-step goal means the user manually sequences intents (`/scan`, `/explain`,
`/attack_path`, `/report`) and re-asserts their intent each time. The assistant answers
turns but never *plans work*. CR4 planning makes the assistant propose an ordered,
evidence-grounded plan of **existing capabilities**, and — only with explicit, per-step
consent — execute it, verifying and labeling each result.

The central question the release answers:

> **How does a user delegate a multi-step security goal to AEGIS and retain full, explicit
> control over what actually executes?**

---

## 3. User Value

- **"The AI is working with me, not for me."** (`22` CR4 visible outcome). A multi-step
  goal is proposed as a reviewable plan; the user stays the decision-maker at every step.
- **Consent is the product, not a hurdle.** Every target-changing step is gated on explicit
  approval; autopilot is an exact, bounded opt-in batch-consent — never silent autonomy
  (`24` §7.4 item 10).
- **Every result is provable.** Steps dispatch through the capabilities the user already
  knows; outputs are real artifacts with real refs (`observed`/`derived`), never invented
  (`10` §1).
- **Partial work is preserved, honestly.** Stop mid-plan → completed steps stay with their
  refs, the rest are labeled `pending`/`aborted`, and the thread says exactly what was
  preserved (`21`, CR2 R8).
- **A plan survives a restart.** `data["plan"]` reconstructs on reload and offers
  "continue plan" — the delegated goal is not lost with the process.
- **Calm, composed delegation.** No flashing dashboards, no wizard forms; planning is a
  conversation step (`23` M2/M3).

---

## 4. Current Architecture

What CR4 planning builds on, already implemented and verified:

- **Intent router + registry** (`aegis/commands/__init__.py`, `registry.py`): classify →
  authorize → dispatch; `_ACTIONS` and `CONVERSATIONAL_KINDS` are fixed sets; every intent
  resolves to a capability. `plan` is not registered today.
- **Capability registry** (`aegis/capabilities/__init__.py`): `provider`/`mode` map,
  `CAPABILITY_BY_INTENT` (1:1), `PROVIDER_MODULES`. The CR4 registration seam
  (`26` §8).
- **Turn worker** (`aegis/conversation/__init__.py`): one FIFO consumer per session; each
  turn = `user`/`intent` → `llm.started` → `ai.response` (5 layers) → `llm.completed`;
  R3 gate wait, R6 cancel, compaction honored. The composition seam (`26` §8).
- **Prompt gate** (`aegis/web/driver.py` `ask`/`post_answer`; `interrupt.py` `has_open_gate`):
  an open `prompt` blocks the queue (bounded 300 s), thread state derives `asking`,
  answers resolve. This is the consent primitive CR4 planning reuses.
- **Execution plane** (`aegis/execution/__init__.py`): `ExecutionContext` with
  `parent_execution`, `checkpoints`, `active_stage`, `metadata`; cooperative cancel
  honored at checkpoints (R5); `ExecutionController` registry. Built for nested
  executions and step boundaries.
- **Interruption semantics** (`aegis/conversation/interrupt.py`): R1–R9; thread state
  derived from the log; honest interruption summary (`stopped`/`preserved`/`next`).
- **Handlers** (`aegis/commands/handlers.py`, `Services`): one thin handler per intent
  calling the same functions/routes the classic buttons call (CR2 parity).
- **Response contract** (`aegis/conversation/response.py`): 5 layers + real `refs`,
  `hypothesis`, `offline`; never emits a finding (golden rule).
- **Provenance + freshness** (CR3): `observed`/`derived`/`hypothesis` tiers end-to-end;
  freshness envelope with `current`/`updating`/`partially derived`/`earlier snapshot`.
- **Session `data` slices** (`aegis/web/driver.py`): `findings`, `attack`, `risk`,
  `evidence`, `attack_graph`, `report`, `engines` — additive, snapshot-versioned,
  project to the bus.
- **Artifacts** (`aegis/artifacts/`): append-only, versioned manifests; `report`,
  `fix_plan`, `verification_certificate` already exist (remediation thread's targets).
- **Bus** (`aegis/web/bus.py`): `_build`/`next` project the event log 1:1 into
  `aegis.events.v1`; `TYPE_BY_KIND`; additive kinds registered before produced.
- **Freeze**: CR3 is `RC-APPROVED / STATUS LOCKED` (174/174 pytest, 23/23 journey, 11/11
  CR2 journey under default flags). CR4 planning must be **additive** against that baseline
  (`26` §7 golden rules).

**Gaps CR4 fills:** no intent can express a multi-step goal in one turn; no mechanism
proposes/reviews/executes a step sequence; consent exists only as the scan target gate, not
as per-step plan consent; there is no `author` attribution on plan data; nothing survives
as a resumable plan.

---

## 5. Proposed Architecture — the planning surface

### 5.0 The ten architectural questions — index

| # | Question |
|---|---|
| Q1 | How is a plan proposed, and what grounds it? |
| Q2 | What is the consent model, and how is it enforced? |
| Q3 | How do steps execute through the existing pipeline (no second system)? |
| Q4 | How do plan events stream and `data["plan"]` project? |
| Q5 | What is `autopilot` allowed and forbidden to authorize? |
| Q6 | How do interrupt/cancel/reject preserve partial execution? |
| Q7 | How do replay, resume, and stale plans behave? |
| Q8 | How does provenance flow from proposal (hypothesis) to executed outputs? |
| Q9 | What is the performance and offline budget? |
| Q10 | What does CR4 planning deliberately NOT do? |

### 5.1 Q1 — Plan proposal

- **Producer seam (additive):** the `plan` intent resolves via the capability registry to a
  new `planning` provider (`aegis/conversation/plan.py`). The planner composes a proposal
  from the goal text + the session context + the capability registry (which capabilities
  exist and are legal for this session). It is grounded in real context, never a free
  invention.
- **Composition rules (binding, honesty):** every step references a **registered
  capability** (validation reuses `validate_capabilities`); steps are ordered; each step
  carries `{intent, slots, rationale, refs[], expected_artifact}`. Steps that cannot be
  grounded in a registered capability are rejected at proposal time — a plan cannot
  propose an unknown action.
- **Shape:** proposal writes `data["plan"]` (status `proposed`, `author: aegis`,
  envelope = snapshot sequence proposed against) and emits `plan.proposed`. The proposal
  and all its steps are labeled **`hypothesis`** (recommendations, not findings).
- **Deliberately simple:** the planner composes from existing intents only; it does not
  spawn new engines, new scans beyond what `/scan` already does, or new capabilities.

### 5.2 Q2 — Consent model

- **Two distinct consent acts (binding, amendment 2):**
  1. **Plan approval** — user reviews the proposed plan and accepts it as a candidate
     sequence. This authorizes *reviewing steps*, never executing them.
  2. **Step approval** — the user explicitly approves a specific step before it runs.
     Required for **every step capable of changing a target**. No plan-level approval and
     no autopilot setting can substitute for this.
- **Mechanism:** consent rides the existing R3 prompt-gate machinery (thread state
  `asking`, queue blocked, never displaced) so thread semantics stay provably intact. An
  additive control resolves the gate with a structured decision (approve / reject /
  modify) — see open decision **D1**. The consent record is persisted in
  `data["plan"].consent` (`plan_approved_at`, per-step `approved_at`, `autopilot`,
  decision author) so it is replayable and auditable.
- **Boundary (binding):** nothing a plan proposes runs without one of the two consent acts
  above, and target-changing steps always need the second. Verification (`verify` intent)
  is a first-class result, not implied consent for re-scans.

### 5.3 Q3 — Execution through the existing pipeline

- **Executor as orchestrator, not pipeline:** `aegis/conversation/plan.py` drives steps one
  at a time by submitting each step **through the same path the router uses**
  (`worker.submit(..., intent=step.intent, slots=step.slots)`), so handlers, parity,
  authorization, and the 5-layer response contract are all inherited unchanged
  (amendment 5).
- **Conversational steps** (explain/status/attack_path/report/…) run as plain turns;
  their `output_ref` collects the artifact/finding refs the turn produced.
- **Target-changing steps** (scan/verify re-scan…) use the existing scan handler and its
  dedupe/reuse path — a plan step that scans reuses an in-flight or prior session for the
  same target exactly as `/scan` does today; it never creates a second scan on a running
  session.
- **Step sequencing:** `plan.step.started` → (existing turn/intent events) →
  `plan.step.completed` with `output_ref`. Between steps the executor yields at the
  consent gate (or autopilot batch, §5.5). Cooperative stop is polled at every boundary.

### 5.4 Q4 — Streaming and `data["plan"]` projection

- **New event kinds (additive, registered before produced):** `plan.proposed`,
  `plan.approved`, `plan.rejected`, `plan.step.consent`, `plan.step.started`,
  `plan.step.completed`, `plan.step.aborted`, `plan.completed`, `plan.canceled`,
  `plan.stale`. Each carries `plan_id`, `step_id` where relevant, `author` (default
  `aegis`), and `output_ref`/`refs` where real. Payload schema is pinned in
  `docs/specs/planning_contract_v1.md` (Appendix A).
- **Bus:** `bus.py` gains `TYPE_BY_KIND` entries and a `plan` branch in `_build` **in the
  same change** as the producer (protocol §3.2). Projection stays 1:1, sequence == index,
  content identical to `snapshot().events` (protocol §5 invariants unchanged).
- **Data slice:** `data["plan"]` = `{plan_id, goal, status, author, steps[], consent,
  envelope, created_at, updated_at}`; versioned and re-emitted like other `data:*` slices.
  Old sessions without a plan render nothing (honest-empty); a plan is never fabricated
  for sessions that never had one.
- **No second transport:** `plan.*` events ride the existing SSE/poll bus; the ES module
  `plan.js` renders from the same store pattern as the other panels.

### 5.5 Q5 — `autopilot` scope (exact)

- The existing `prefs.autopilot` (report-format default) is **untouched**. A new per-plan
  setting `plan.autopilot` (default **off**) is a batch-consent flag with this **exact**
  scope:
  - **Can authorize:** running the already-approved step sequence to completion without
    per-step gates, for steps that **cannot** change a target (read/explain/status/report/
    attack_path/…).
  - **Can never authorize (binding):** (a) any step capable of changing a target —
    those require explicit per-step approval regardless of autopilot; (b) inserting or
    inventing steps not in the approved plan; (c) target or workspace mutation;
    (d) remediation execution; (e) privilege escalation or credential handling.
  - **Always revocable:** a stop at any checkpoint aborts the batch; a plan change
    (edit/modify) invalidates autopilot authorization and re-opens consent.
- **Honesty:** when autopilot is on, the thread states exactly what the batch covers and
  what it does not, before execution begins (one consent line, then per-step output).

### 5.6 Q6 — Interrupt / cancel / reject

- **Reuse, exactly (amendment 6):** plan abort uses `ExecutionContext.checkpoint`
  cooperative semantics (R5) — no new cancel mechanism. A stop is honored at the next step
  boundary; the in-flight step is the only casualty, completed steps keep their real refs,
  remaining steps become `pending`/`aborted`.
- **Reject at consent:** rejecting a plan (`plan.rejected`) or a step (`plan.step.aborted`)
  stops the sequence; nothing before the reject is rolled back — it is preserved and
  labeled. Queued turns drain per R6; the interruption summary (R8) reports
  `stopped`/`preserved`/`next` honestly.
- **Thread state integrity:** an open plan-consent prompt presents as `asking` (derived,
  never stored); a stopped plan presents as `interrupted`; a finished plan as `complete`.

### 5.7 Q7 — Replay, resume, stale

- **Replay:** `data["plan"]` + `plan.*` events replay 1:1 through `snapshot()`/`next()` —
  a reload reconstructs the exact plan view.
- **Resume:** a plan in `running`/`approved` state after a restart is reconstructed as
  **history** (mirroring `ExecutionContext.from_dict`: live states resolve to terminal
  equivalents) and the thread offers **"continue plan"** — a fresh proposal is required,
  and target-changing steps re-open per-step consent (amendment 2). Autopilot
  authorization does **not** survive a restart.
- **Stale (binding, amendment 10):** if the session snapshot sequence the plan was proposed
  against is superseded (re-scan, interruption, new findings), the plan is labeled
  **`stale`** and re-proposal is offered; the stale plan is never replayed as current.

### 5.8 Q8 — Provenance

- **Proposal tier:** `plan.proposed` and all pending steps are **`hypothesis`** —
  AI-composed recommendations about how to proceed, explicitly not findings (golden rule).
- **Executed tier:** a completed step's `output_ref` resolves to real artifacts; those
  artifacts carry their own CR3 provenance (`observed` engine evidence, `derived`
  relationships, `hypothesis` anything AI-authored). The plan never re-tiers anything — it
  inherits and labels.
- **Honest completion:** a step that produced nothing real (empty evidence, unavailable
  engine) completes **honest-empty** with the same labels as CR3 C6 — never implied
  success. `plan.completed` requires all approved steps completed or explicitly aborted;
  there is no silent "done."

### 5.9 Q9 — Performance and offline budget

- **Plan composition:** O(steps) over registered capabilities + context; server-side,
  in-process; no new egress.
- **Execution cost:** identical to running the same intents by hand (same handlers, same
  scans) — planning adds orchestration, not workload.
- **Bounds:** plans are bounded (e.g. ≤ 8 steps / proposal; beyond → split-and-continue is
  offered); `data["plan"]` is small JSON; `plan.*` events are tiny.
- **Offline:** zero new dependencies, zero CDN, vanilla ES2020 module `plan.js` behind the
  existing static serving; offline LLM fallback applies to plan prose exactly as to other
  AI text; `25` §3 latency budget respected.

### 5.10 Q10 — What CR4 planning deliberately does NOT do (scope boundary)

See §22. Headline: no multi-agent behavior, no chat-payload `author` activation beyond
plan data, no remediation execution, no autonomous mutation, no privilege escalation, no
credential handling, no new engines/transports, no report-generator changes, no auth.

### 5.11 Open design decisions (explicitly open — reviewer input required, not resolved here)

| # | Decision | Recommendation (flagged for review) | Rejected-for-now option |
|---|---|---|---|
| **D1** | Consent mechanism: reuse the R3 prompt gate as-is (answer string) vs. a structured plan-approval control (buttons → additive endpoint) | Reuse the gate for **state/blocking** (thread derives `asking`, queue blocked, R3 semantics intact) and add a minimal **additive** control endpoint that resolves the gate with a structured decision (approve/reject/modify). The gate stays the source of truth. | Replacing the gate with a separate approval state machine (breaks derived thread state). |
| **D2** | Does `plan.autopilot` ship in this release, or defer to the remediation thread? | Ship it, because plan execution needs a defined non-blocking mode; but bound it **exactly** as §0.3 and gate it behind per-plan opt-in. | Reusing the existing `prefs.autopilot` (rejected — would silently change report-format semantics). |
| **D3** | Nesting of target-changing steps: child `ExecutionContext` (`parent_execution`) vs. sequential turns on the same session | Scan-bearing steps create a **child execution** via the existing `parent_execution` seam and reuse `/scan` dedupe; conversational steps run as plain turns. | A second parallel scan pipeline (rejected — violates amendment 5). |
| **D4** | Resume depth after restart: full automatic continuation vs. reconstruction + re-consent | Reconstruction + re-consent: `data["plan"]` replays as history, "continue plan" offers a fresh proposal, target-changing steps re-approve, autopilot does not survive restart. | Auto-resuming approved steps after restart (rejected — consent must not survive a process boundary). |
| **D5** | `author` scope: plan events/`data["plan"]` only, vs. also activating the chat-payload `author` field | Activate `author` on **plan events + plan data only** in this release (additive, default `aegis`); defer chat-payload `author` to the separate CR4 multi-agent thread. | Activating chat-payload `author` here (overlaps the multi-agent thread's scope). |

---

## 6. Files Added

| File | Purpose |
|---|---|
| `aegis/conversation/plan.py` | Planner + plan executor: compose proposals, drive steps through the turn worker, consent bookkeeping, checkpoint/stop honoring, resume/stale handling. |
| `aegis/web/static/js/plan.js` | ES module: plan card (steps, status, consent controls), progress, stale banner, author chip. |
| `docs/specs/planning_contract_v1.md` | Binding companion spec (created at approval): plan schema, `plan.*` event payloads, consent record, autopilot scope, provenance rules, stale/resume semantics, bounds. |
| `tests/test_planning.py` | Consent invariant, lifecycle, autopilot bounds, provenance, stale, partial execution, resume, flag-off. |
| `tests/test_plan_api.py` | Plan proposal/decision endpoints (guarded, scoped, flag-gated 404). |
| `J:\AEGIS\.tmp\e2e\cr4_planning_journey.mjs` | E2E journey additions (P1–P8, §17/§18). |

## 7. Files Modified

| File | Change (additive) |
|---|---|
| `aegis/commands/registry.py` | Register `plan` intent: keyword rules, `/plan` alias, `CONVERSATIONAL_KINDS`, no required slots (goal comes from message). |
| `aegis/commands/handlers.py` | `plan` handler: compose proposal via planner (returns plan payload; no new execution logic). |
| `aegis/capabilities/__init__.py` | Register `plan` capability: provider `planning`, mode `plan`; `PROVIDER_MODULES["planning"] = "aegis.conversation.plan"`. |
| `aegis/conversation/__init__.py` | Turn worker accepts plan-step turns; consults the planner at composition; honors plan consent/stop. |
| `aegis/web/bus.py` | `TYPE_BY_KIND` + `_build` `plan` branch (author, plan_id, step_id, status, output_ref/refs). |
| `aegis/web/server.py` | Additive control endpoint (D1 decision) + `data["plan"]` snapshot read; no existing route changes. |
| `aegis/web/driver.py` | Persist/re-emit `data["plan"]` like other slices; envelope versioning. |
| `aegis/web/static/js/main.js` | Plan event handling, store wiring, `plan.js` mount. |
| `aegis/web/static/js/store.js` | `assessment.plan` slice; consent state. |
| `aegis/web/static/js/renderer.js` | `plan.*` event frames. |
| `docs/specs/event_protocol_v1.md` | §3.1/§3.2: register `plan.*` types (registered in the same change as producers). |
| `docs/product/08_PRODUCT_ROADMAP.md`, `docs/product/22_MIGRATION_PLAN.md`, `docs/product/26_PLATFORM_ARCHITECTURE.md` | CR4 status, extension points, conformance additions. |

## 8. Files Unchanged

- `aegis/agent.py` (11-stage pipeline), `aegis/intel/*` engine binaries and invocation,
  `web.py`, `aegis/execution/__init__.py` (used as-is — no changes to its semantics),
  `aegis/reasoning/*`, `aegis/reporting/*` generators, `aegis/fixes`, `aegis/compliance`,
  `aegis/promo`, all CR1/CR2/CR3 verified contracts, classic `index.html`, extension.
- Existing `data` slices, event kinds, routes, and their payloads — untouched.

## 9. API Changes

Additive only — no existing route or payload changes:

- `POST /api/plan` (or via the existing `/api/intent` `plan` classification) → proposes a
  plan. If via existing routes, **no new endpoint is needed for proposal**.
- `POST /api/plan/{plan_id}/decision` → structured consent resolution
  (`approve`/`reject`/`modify` step or plan) that resolves the consent gate (D1 decision;
  additive, flag-gated, session-scoped, traversal-guarded).
- `GET /api/sessions/{sid}/plan` → `data["plan"]` snapshot (read-only, guarded) — or the
  existing snapshot path is reused (decision at implementation; additive either way).
- `/api/capabilities` gains `plan` (registry-driven; no route change).

## 10. Database Changes

None. `data["plan"]` persists inside the existing `data/sessions/{sid}.json`; plan events
live in the existing session log; artifacts are referenced, not duplicated. Metrics extend
the existing local JSONL (plan proposed / approved / steps completed / aborted).

## 11. Migration Strategy

1. Flag-gated additive surface (`AEGIS_FEATURE_PLAN`, default off) — CR3 workspace and
   classic UI byte-identical with it off.
2. Parity + regression checks: CR3 journey 23/23, CR2 journey 11/11 under default flags;
   plan flows exercised only with the flag on.
3. Default flip after the acceptance gates (§18) pass; `?classic=1` hatch works post-flip
   (same as CR2/CR3).
4. Old sessions (pre-CR4) have no plan — honest-empty; nothing backfills a plan.
5. Replace, Don't Accumulate: planning composes existing intents; it does not add a
   competing entry point for single-step actions. No flow retires because none is
   duplicated — planning is a coordinator, not a replacement.
6. Rollback: config change restores prior default; plan data is inert on rollback.

## 12. Rollback Strategy

`AEGIS_FEATURE_PLAN=false` (or removal) restores the exact pre-CR4 behavior. Because CR4
planning only *adds* producer kinds, a `data` slice, and an ES module, rollback is
lossless — old data remains readable; `plan.*` events are inert on rollback; no existing
route or payload changes to unwind.

## 13. Feature Flags

| Flag | Default | Scope |
|---|---|---|
| `AEGIS_FEATURE_WORKSPACE` | on (CR2) | unchanged |
| `AEGIS_FEATURE_INVESTIGATE` | on (CR3) | unchanged |
| `AEGIS_FEATURE_PLAN` | off → on after gates | plan intent, planner, `plan.*` events, `plan.js`, decision endpoint |
| `AEGIS_FEATURE_SSE` | on | unchanged (polling fallback inherits new kinds) |
| `plan.autopilot` (per-plan) | off | batch consent, bounded §0.3 |

## 14. Performance Impact

- Plan composition: O(steps) over registered capabilities; server-side; negligible.
- Execution: same cost as running the intents manually — planning adds orchestration only.
- Bounds: ≤ 8 steps/proposal (split-and-continue offered beyond); `data["plan"]` small;
  `plan.*` events tiny; no new egress; `25` §3 budget met.

## 15. Accessibility Impact

- Plan card is standard list semantics; steps keyboard-navigable; consent controls are
  real buttons/links with text labels (approve/reject/modify) — never color-only.
- `author`/status/severity are text + glyph, never color-only (`13`).
- Motion respects `12`/`prefers-reduced-motion`; no auto-playing animation.
- a11y checks join the E2E journey (`09`).

## 16. Security Impact

- **Prohibited by amendment 9:** autonomous target mutation, privilege escalation,
  credential handling, remediation execution. Enforcement: plan steps only invoke
  registered capabilities that already exist; the legal gate and empty-target block
  (`15` §9) apply to every step; no step gains new permissions.
- Consent is the authorization boundary: target-changing steps require explicit per-step
  approval (amendment 2); autopilot is bounded (amendment 3) and never authorizes
  mutation.
- Decision endpoint is session-scoped and traversal-guarded (mirrors `/api/artifacts/{aid}`
  and CR3 deep-link guards).
- No new network egress; no auth changes (single-user local, unchanged).

## 17. Testing Strategy

- **Unit/contract (`test_planning.py`):** consent invariant (plan approval ≠ step
  approval; a target-changing step without per-step approval never executes); lifecycle
  transitions propose → review/consent → execute → verify → complete/abort; autopilot
  bounds (never authorizes mutation/insertion/remediation execution; plan change invalidates
  it); provenance (proposal + pending steps `hypothesis`; completed `output_ref` resolves to
  real artifacts; honest-empty completion; no fabrication); stale (superseded envelope →
  labeled `stale`, never replayed as current); partial execution (abort after N steps →
  completed preserved with refs, remaining `pending`/`aborted`); resume (restart
  reconstructs as history, autopilot does not survive, target-changing steps re-approve);
  registry integrity with new intent/capability; offline determinism; `author` default
  `aegis` and never null.
- **API (`test_plan_api.py`):** decision endpoint guarded/scoped; 404 with flag off;
  proposal via existing `/api/intent`.
- **Bus (`test_bus.py` extension):** `plan.*` kinds map 1:1; never unmapped; `data["plan"]`
  replays identically via `snapshot()` and `next()`.
- **E2E (`cr4_planning_journey.mjs`):** P1 proposal on a real finished session (grounded
  steps, registered capabilities only); P2 plan approval + per-step consent gate; P3
  execute step → real artifact refs; P4 reject step → partial preserved + labeled; P5
  stop mid-plan → checkpoint abort, R8 summary; P6 reload reconstruction (replay); P7
  stale plan after re-scan → labeled, re-proposal offered; P8 flag-off (CR3 workspace
  byte-identical). Re-run full CR3 (23/23) + CR2 (11/11) journeys under default flags;
  full suite stays 174 + additions green.

## 18. Acceptance Criteria (CR4 planning gates)

- [ ] **Consent:** unit + E2E prove plan approval does **not** authorize step execution;
      a target-changing step without explicit per-step approval never executes (amendment 2).
- [ ] **Cancellation:** stop mid-plan aborts at a checkpoint; completed steps preserved
      with real refs; remaining labeled `pending`/`aborted`; R8 summary honest (amendment 6).
- [ ] **Replay/resume:** `data["plan"]` + `plan.*` events replay 1:1 through
      `snapshot()`/`next()`; restart reconstructs as history and offers "continue plan";
      target-changing steps re-approve; autopilot does not survive restart (Q7/D4).
- [ ] **Provenance:** proposal + pending steps `hypothesis`; completed `output_ref`
      resolves to real artifacts inheriting observed/derived/hypothesis; honest-empty
      completion; no fabrication (unit-tested) (amendment 4).
- [ ] **Stale plans:** a plan whose envelope is superseded is labeled `stale` and never
      replayed as current; re-proposal offered (amendment 10).
- [ ] **Partial execution:** abort/reject after N steps preserves completed steps with
      their refs; the rest are `pending`/`aborted`; nothing rolls back silently (Q6).
- [ ] **Reuse:** steps dispatch through existing handlers/capabilities; no second execution
      system; scan steps reuse `/scan` dedupe (amendment 5, Q3).
- [ ] **autopilot:** bounded exactly per §0.3; never authorizes mutation/insertion/
      remediation execution; revocable; plan change invalidates it (unit-tested).
- [ ] **Security boundary:** no target mutation, privilege escalation, credential handling,
      or remediation execution is reachable from any plan path (amendment 9); decision
      endpoint guarded/scoped.
- [ ] **Event/data contracts:** `plan.*` kinds registered in the protocol spec + `bus.py`
      in the same change; CR2/CR3 events byte-for-byte unchanged; projection 1:1 (amendment 7).
- [ ] **Multi-agent readiness:** `author` present on plan events + `data["plan"]` (default
      `aegis`); no agents implemented (amendment 8, D5).
- [ ] **Flag-off behavior:** `AEGIS_FEATURE_PLAN=false` → byte-identical CR3 workspace;
      plan endpoints 404; CR3 journey 23/23 + CR2 journey 11/11 green under default flags.
- [ ] **Suite:** `pytest` green (174 + additions); `cr4_planning_journey` green; JS
      `node --check` clean; docs updated (`22`/`08`/`26`); conformance log records CR4
      planning status; CR3 freeze intact (Appendix C).

## 19. Risks

| Risk | Mitigation |
|---|---|
| Plan approval silently becomes step approval | Consent invariant enforced + unit-tested: separate consent records; target-changing steps always re-approve (amendment 2) |
| autopilot drifts into autonomous action | Bounded exactly (§0.3); unit-tested prohibitions; revocable; plan change invalidates (amendment 3) |
| AI plans invent actions | Composition grounded in the capability registry; unknown capabilities rejected at proposal; steps dispatch only through registered intents (Q1) |
| Plan claims completion without evidence | Provenance + honest-empty: `output_ref` must resolve; `plan.completed` requires approved steps done or explicitly aborted (Q8) |
| A second execution system creeps in | Reuse binding (amendment 5): steps are turn-worker submissions; scan steps reuse `/scan` dedupe |
| Interrupt breaks CR2/CR3 semantics | Reuse cooperative checkpoint + gate machinery; thread state stays derived; CR2/CR3 journeys re-run under default flags (Q6) |
| Stale plan replayed as current | Envelope + `stale` label; re-proposal; never auto-re-executed (amendment 10) |
| Restart auto-resumes approved steps | Resume = reconstruction + re-consent; autopilot does not survive restart (Q7/D4) |
| CR3 regression | Flag-gated additive surface; 174-suite + 23/23 + 11/11 re-run before any flip (Appendix C) |
| Scope creep into multi-agent/remediation | Freeze: this proposal is planning-only; author activation on plan data only; remediation suggestions are a separate CR4 thread (§22) |

## 20. Alternatives Considered

- **Autonomous one-shot execution** (approve plan, run everything): violates `24` §7.4
  item 10 and `22` §3. Rejected — the step-gated model is the product.
- **A bespoke plan executor as a new pipeline**: duplicates the turn worker, handlers,
  authorization, and bus. Rejected — amendment 5 (orchestrator over existing path).
- **Repurposing `prefs.autopilot`**: silently changes report-format semantics. Rejected —
  a distinct per-plan setting (D2).
- **Auto-resume after restart**: consent must not survive a process boundary. Rejected (D4).
- **A separate plan approval state machine replacing the prompt gate**: breaks derived
  thread state. Rejected — the gate stays the source of truth (D1).
- **Deferring planning entirely to the multi-agent thread**: planning is independently
  valuable and the docs define it as a CR4 deliverable. Kept as its own slice.

## 21. Apple Rule

1. **Why does this exist?** Multi-step goals currently require the user to manually
   sequence intents; the assistant answers but never plans. CR4 planning lets the user
   delegate a goal while keeping consent at every step.
2. **What user problem does it solve?** "Investigate X and report" is one sentence, not
   four commands; the user retains control and sees provable results per step.
3. **How does it fit the long-term vision?** It is the CR4 deliverable (`22` §3) and the
   seam the multi-agent thread will hang off (`14` §7, `26` §8) — participants compose the
   same steps later.
4. **Why is this better than the alternatives?** Step-gated reuse of existing capabilities
   keeps parity, honesty, and the golden rule; bespoke autonomy was rejected (§20).
5. **How can we remove complexity instead of adding it?** The executor is an orchestrator,
   not a pipeline; plans are data on the existing session; consent reuses the existing
   gate; no new transports, engines, or stores.

## 22. Scope boundary (what CR4 planning deliberately does NOT do)

- **No multi-agent behavior, no new participants** — the plan model is author-ready only
  (amendment 8); the general chat-payload `author` activation is the separate CR4
  multi-agent thread (D5).
- **No remediation execution, no target mutation, no privilege escalation, no credential
  handling** — prohibited (amendment 9). Automated remediation *suggestions* (fix KB
  `aegis.fixes`, verify steps) are the adjacent CR4 thread, not this proposal.
- **No new engines, engine binary changes, scan-flow changes, or new transports** —
  steps invoke existing capabilities; everything rides `aegis.events.v1`.
- **No report-generator changes; no auth/RBAC/tenancy/cloud; no extension changes.**
- **No visual redesign** — plan surfaces are additive ES modules inside the existing shell.
- **No changes to CR2/CR3 events, payloads, routes, or `data` slices** (amendment 7).

---

## Appendix A — Binding contracts created by this proposal

1. `docs/specs/planning_contract_v1.md` (created at approval, not before): plan schema
   (`plan_id`, `goal`, `status`, `author`, `steps[]`, `consent`, `envelope`), step schema
   (`intent`, `slots`, `rationale`, `refs[]`, `expected_artifact`, `status`, `output_ref`),
   **consent record** (plan-level vs step-level approval; what each authorizes; autopilot
   bounds), the **consent invariant** (§0.2), **autopilot scope** (§0.3), **provenance
   rules** (proposal/steps `hypothesis`; executed outputs inherit observed/derived/
   hypothesis; honest-empty completion), **stale semantics** (envelope supersession,
   `stale` label, re-proposal), **resume semantics** (restart = history + re-consent;
   autopilot does not survive), lifecycle state machine (propose → review/consent →
   execute step-by-step → verify → complete/abort), bounds (≤ 8 steps; plan/event caps),
   `author` semantics (default `aegis`; participant-attributable).
2. `docs/specs/event_protocol_v1.md` §3.1/§3.2 — `plan.*` event types registered and
   produced in the same change as the producers.
3. `docs/specs/conversation_contract_v1.md` — `plan` intent resolution; consent gate
   integration with R3; response contract unchanged.

## Appendix B — Contract review checklist (binding at companion-spec approval)

The companion spec `planning_contract_v1.md` is **not approved until every point below is
explicitly answered in its text**. Approval of the spec = approval of these answers;
nothing is "assumed" or deferred to code review.

1. **Consent invariant** — exact conditions under which a step executes; proof that
   plan-level approval and autopilot cannot authorize a target-changing step; how step
   approval is recorded, scoped to a plan version, and expired.
2. **autopilot scope** — the exhaustive list of what batch consent may and may not
   authorize; the plan-change invalidation rule; revocation; restart behavior.
3. **Lifecycle state machine** — every state and transition of
   propose → review/consent → execute step-by-step → verify → complete/abort; what each
   transition requires; what is forbidden (e.g. completed → pending).
4. **Provenance** — the tier of a proposal, a pending step, a completed step, and an
   honest-empty step; how `output_ref` is validated as a real artifact; the no-fabrication
   rule.
5. **Event taxonomy** — the exact `plan.*` payload schemas, `author` semantics,
   registration-before-production, and the unmapped-kind failure mode (bus never drops
   silently).
6. **Reuse guarantee** — how a step maps to an existing handler/capability; the rule that
   no plan step introduces a new execution path; scan dedupe/reuse behavior.
7. **Interrupt/cancel** — how plan abort maps onto R5 checkpoints, R6 drain, R8 summary;
   what partial preservation means concretely (which steps keep refs, which are labeled).
8. **Stale semantics** — the envelope rule, what triggers `stale`, what re-proposal offers,
   and the explicit prohibition on replaying a stale plan as current.
9. **Resume/replay** — restart behavior (history + re-consent; autopilot not surviving);
   replay identity between `snapshot()` and `next()`.
10. **Security boundary** — the prohibited actions list; how the plan path is prevented
    from reaching mutation/privilege escalation/credential handling/remediation execution;
    endpoint scoping and traversal guards.
11. **Bounds/offline** — plan size, event caps, no-new-egress, no-dependency render
    constraint.
12. **Multi-agent readiness** — `author` on plan events + data, compatible with future
    specialist agents; no multi-agent behavior implemented by this release.

## Appendix C — CR3 freeze boundary (preserved)

- CR3 is `RC-APPROVED / STATUS LOCKED` (`CR3_RELEASE_CANDIDATE.md` §5): only P0/P1 ·
  security · regression changes are permitted to CR3 surfaces; everything else defers to
  CR4. This proposal **defers** — it adds new seams beside CR3; it does not modify CR3
  surfaces.
- Additive-only golden rules (`26` §7): no existing route/payload/report/extension/
  session-schema changes; conversations stay in the existing session log (new event
  *kinds*); artifacts append-only and versioned; no training memory.
- Flag-off equivalence: with `AEGIS_FEATURE_PLAN=false`, the workspace is byte-identical to
  CR3; CR3 journey 23/23 and CR2 journey 11/11 must stay green under default flags before
  any plan feature is flipped (§18, §11).
- If implementation discovers an unavoidable additive seam that touches a CR3 file, it is
  recorded as an approved exception here (with rationale) per the freeze rules — it never
  changes CR3 behavior, only extends it additively.
