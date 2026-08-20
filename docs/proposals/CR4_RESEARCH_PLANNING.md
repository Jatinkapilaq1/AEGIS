# CR4 Research Brief — AI Planning + Step Execution

Status: research brief (pre-proposal). No CR3 implementation changes.
CR3 baseline: frozen/locked (`CR3_RELEASE_CANDIDATE.md`). Everything here is **additive** —
new event kinds, new registry entries, new `data` slices — riding existing seams. Nothing
below modifies an existing route payload, session schema, engine, or report generator.

Thread scope (user-selected, 2026-08-09): **AI planning + step execution** first.
Multi-agent `author` field activation and automated remediation suggestions are adjacent
CR4 threads; this brief only touches them where a seam overlaps (noted inline).

---

## 1. What the product docs require CR4 planning to be

- `22_MIGRATION_PLAN.md` §3 CR4: "AEGIS proposes a plan for a multi-step goal (e.g.,
  'investigate X and report') and executes it step-by-step with **user review** — never
  autonomous action without consent (`24` §7.4 item 10)."
- `24_COMPETITIVE_POSITIONING.md` §7.4 item 10 (refuse-pattern): "Autonomous action without
  consent or verification... AEGIS never mutates target or workspace without consent."
- `26_PLATFORM_ARCHITECTURE.md` §8: `aegis/conversation` turn worker is where turns
  compose; capability registry `provider`/`mode` is the registration seam.
- `14_AI_WORKSPACE_ARCHITECTURE.md` §7 / `16_CONVERSATION_ENGINE.md` §9: a participant is
  "a role and tool access on the same thread"; every message is attributable.
- Validate (22 §3): "planning steps reviewable/cancellable; fix suggestions match the fix
  KB exactly; E2E + a11y passes."

In one sentence: a plan is a **proposal** the AI composes from existing capabilities; every
step is an **existing intent**; nothing executes until the user approves, and a stop between
steps preserves the partial trail.

## 2. Existing machinery inventory (what is already there to ride)

| Machinery | Location | What CR4 planning reuses |
|---|---|---|
| Turn worker (FIFO, per-session consumer) | `aegis/conversation/__init__.py` | Every plan step is a turn; the worker already appends `user`/`intent` → `llm.started` → `ai.response` → `llm.completed`. Composition seam per `26` §8. |
| Prompt gate (R3) | `aegis/web/driver.py` `ask`/`post_answer`; `interrupt.py` `has_open_gate` | The consent primitive. An open `prompt` blocks the queue (never displaced, bounded 300 s), thread state derives `asking`, answer resolves the gate. Approve/reject/continue can ride this exactly. |
| Response contract | `aegis/conversation/response.py` | 5 layers + real `refs`, `hypothesis` labeling, `offline` fallback. A plan proposal and each step message honor it unchanged. No `author` in payload yet (seam below). |
| Capability registry | `aegis/capabilities/__init__.py` | `provider`/`mode` registry + intent→capability map. Additive entries: `plan` intent → `planning` provider. Specialist agents are the separate multi-agent thread. |
| Intent registry + router | `aegis/commands/registry.py`, `aegis/commands/__init__.py` | classify → authorize → dispatch. Additive: a `plan` intent with keyword rules + handler; steps call the **same** handlers/endpoints the buttons call (parity). |
| Execution plane | `aegis/execution/__init__.py` | `ExecutionContext.parent_execution`, `checkpoints`, `active_stage`, `metadata` were built for exactly this. A plan run = a parent execution; each scan-bearing step = a child execution; cooperative cancel at checkpoints = plan abort preserving partials (R5). |
| Bus projection | `aegis/web/bus.py` `_build`/`next`/`TYPE_BY_KIND` | Additive event kinds (`plan.*`) need a `_build` + type mapping; projection stays 1:1 and stateless. |
| Cooperative interruption | `aegis/conversation/interrupt.py` | R5 stop at checkpoint, R6 queued-turn drain, R8 honest interruption summary, R9 honest pause. Plan abort must reuse these — never invent a parallel cancel. |
| Session `data` slices | `aegis/web/driver.py` | Plan state lives in `data["plan"]` (additive slice, versioned via snapshot/emit pattern, like `evidence`/`attack_graph`). |

## 3. The consent/review foundation CR2/CR3 already enforces (must not bypass)

These are sealed semantics; a plan step is just a new client of them:

- **R3 gate** — an approval prompt blocks all subsequent turns until answered; the gate is
  never displaced. This is the "user review" mechanism.
- **R5 cooperative stop** — cancellation is honored only at a named checkpoint; partials
  before the checkpoint survive and are labeled. A stop mid-plan aborts the current step,
  never silently deletes completed steps.
- **R6/R8/R9** — queued turns drain on cancel, interruption summaries are honest
  (`stopped`/`preserved`/`next`), and unsupported pause/resume answers honestly instead of
  pretending.
- **Derived thread state** — `asking`/`interrupted`/`complete` are derived from the log,
  never stored; plan lifecycle events must keep deriving cleanly (an open plan-approval
  prompt must present as `asking`).

## 4. Additive seams CR4 planning must introduce

All additive; none alters CR3 contracts.

1. **`author` on chat payload** (16 §9 / 26 §8 "becomes real"). Thread through
   `TurnWorker.submit` payload → `ResponseBuilder.build` → chat event → bus `_build` +
   `TYPE_BY_KIND`. For planning alone this is optional; it is included because the CR4
   definition names it and the multi-agent thread needs the same seam. Default value `aegis`
   keeps existing renderers byte-compatible.
2. **`plan` intent + `planning` capability provider.** Registry entries only
   (`KEYWORD_RULES`, `SLASH_ALIASES`, `CAPABILITIES`, `PROVIDER_MODULES`,
   `CONVERSATIONAL_KINDS`). Slots: a goal description; optional depth/format. Router
   dispatch reuses the conversational path; the handler composes a plan.
3. **Plan lifecycle event kinds** (additive to the same session log + bus): `plan.proposed`,
   `plan.approved`, `plan.rejected`, `plan.step.started`, `plan.step.completed`,
   `plan.step.aborted`, `plan.completed`, `plan.canceled`. `_build` + `TYPE_BY_KIND` gain
   mappings; `next()` stays 1:1.
4. **`data["plan"]` slice** — `{plan_id, goal, status, steps[], approved, created_at}`,
   steps = `{step_id, intent, slots, rationale, refs[], expected_artifact, status, output_ref}`.
   Refs point at real artifacts (report path, findings, evidence index) per the golden rule.
   A proposed step is a `hypothesis`-labeled proposal until it executes; an executed step's
   output refs are real.
5. **Plan executor** (lives in `aegis/conversation`, composes at the turn worker — 26 §8).
   Proposes the plan (grounded in context + capability registry), then runs steps one at a
   time: step = turn submitted to the worker; between steps an approval prompt opens
   (reuse R3 gate) for continue/abort (and per-step approve/reject/modify). Honors
   cooperative stop at step boundaries.
6. **Frontend plan card + step controls** in `static/js/` (ES module split is pre-done):
   render `plan.proposed`/`plan.step.*` events and the approval gate. Additive to the
   renderer/panels modules.

## 5. Open design decisions the CR4 proposal must resolve

1. **Consent UX**: reuse the R3 prompt gate (an answer string: approve/cancel/continue) vs.
   structured `plan.step.*` events. Recommendation: reuse the gate for consent (keeps
   thread-state + queue semantics provably intact) and add `plan.*` events for lifecycle
   visibility only.
2. **`autopilot` semantics** (`prefs` already carries the flag; today it only controls
   report format). Must be explicitly scoped so it cannot become autonomous action without
   consent (24 item 10). Candidate: default off = approve every step; on = approve the plan
   then run all steps, still **no mutation** and still abortable at any checkpoint. Needs
   explicit copy in the proposal.
3. **Nesting**: a step that is a scan should create a child `ExecutionContext`
   (`parent_execution` seam); conversational steps (explain/status/report) run as plain
   turns. The executor must not create a second scan execution on an already-running
   session (reuse the existing dedupe/reuse path).
4. **Persistence**: plan lives in `data["plan"]`; a crash mid-plan resumes like today's
   session resume (replay history, offer "continue plan"). The proposal must state what a
   resumed plan can and cannot do after restart (a restart resolves executions to history —
   `ExecutionContext.from_dict`).
5. **Honesty labeling**: the plan proposal itself is `hypothesis: true` (a recommendation
   about how to proceed, not a finding); each executed step cites real artifacts. The
   proposal must pin this down per the 5-layer contract.

## 6. What stays frozen (CR3 baseline — not to be touched)

- 11-stage agent pipeline (`aegis/agent.py`), `/api/*` routes and payloads, findings/
  session/report data models, report generators, PhishGuard, session engine
  (`14` §8 invariant; `26` §7 golden rules "additive only").
- Existing event kinds and their payload shapes; existing `_build` branches for
  `chat`/`intent`/`prompt`/`llm` (extended only by additive keys/conditions).
- All CR3 conformance records and the CR3 release gate.

## 7. Test surface (for the proposal's validate section)

- Unit: plan proposal is grounded (every step refs a registered capability; no invented
  artifacts); approval gate blocks the queue (R3); stop mid-plan aborts at a checkpoint
  with partials preserved and labeled (R5); plan lifecycle events project 1:1 via `next()`;
  registry integrity with new intent/capability; offline determinism; `author` default is
  `aegis` and never null.
- E2E (journey, mirroring CR2/CR3 harness style): `/plan investigate X and report` →
  `plan.proposed` → approve step 1 → `plan.step.completed` with real refs → reject step 2 →
  `plan.rejected`/partials labeled → reload reconstruction → resume plan.

## 8. Cross-references

- Baseline definitions: `22` §3 CR4; `26` §8; `24` §7.4 item 10; `16` §9; `14` §7.
- Seams used: `aegis/conversation/__init__.py`, `interrupt.py`, `response.py`;
  `aegis/commands/{__init__,registry}.py`; `aegis/capabilities/__init__.py`;
  `aegis/execution/__init__.py`; `aegis/web/{driver,bus}.py`.
- Freeze rules: `CR3_RELEASE_CANDIDATE.md`.
