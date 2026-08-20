# CR4-B — Multi-Agent Collaboration

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved. **Proposal only — no code and no companion spec are written by this document.**
>
> Product Bible refs: `22` §3 (CR4 visible outcome), `08` Phase 2 (CR4), `10` §1 (golden
> rule) / §6 (review gate) / §6a (Apple Rule) / §6d (capability-release discipline),
> `14` §7 (multi-agent readiness — participant with role + tool access, attributable
> messages, artifacts with authors), `16` §8/§9 (thinking layers, author seam —
> "engine does not need to change when a new participant is added"), `17` (context),
> `18` (workspace), `19` (artifacts — author on the manifest), `23` (M2/M3/M6),
> `24` §7.4 item 10 (autonomous action refusal), `26` §8 (CR4 extension points —
> message schema `author` becomes real; capability registry is where specialist agents
> register as providers; the turn worker is where multi-agent turns compose) / §7 (golden
> rules, additive only).
> Binding protocols: `docs/specs/event_protocol_v1.md` (v1.0 — additive-fields rule,
> §1), `docs/specs/conversation_contract_v1.md` (v1.0 — R3 gate, response contract),
> `docs/specs/planning_contract_v1.md` (v1.0 — CR4 planning, **frozen**: only P0/P1 ·
> security · regression changes per `CR4_RELEASE_CANDIDATE.md` §5). Companion spec created
> by this proposal at approval time: `docs/specs/participant_contract_v1.md` (not yet
> written).
> Grounding: research brief (this session) — the composition seam is the existing
> `TurnWorker` + `HANDLERS` + capability-registry path; `author` today exists only on plan
> surfaces; chat-payload `author` is the deferred CR4 D5.
> Predecessors: CR1 (approved, implemented, verified), CR2 (RC-APPROVED / STATUS LOCKED),
> CR3 (RC-APPROVED / STATUS LOCKED), CR4 planning + step execution (RC-APPROVED / CR4
> PLANNING STATUS LOCKED 2026-08-09 — freeze rules §5 of `CR4_RELEASE_CANDIDATE.md`). This
> proposal **preserves** that freeze boundary (Appendix C): the locked planning surface is
> not modified by this release.

---

## Review Gate Record (2026-08-10)

**Status: PROPOSAL-APPROVED FOR CONTRACT DRAFTING.** The review gate (§6, step 3) passed
with D1–D8 resolved (below). This approval authorizes drafting the companion contract
`docs/specs/participant_contract_v1.md` and **nothing else** — no implementation. The
companion spec is **not** approved until its own contract audit (Appendix B of this
proposal, §3.3 of the spec) passes; implementation remains blocked until then.

**Contract audit (Appendix B):** to be run against the companion spec at its draft; every
point (1–12) must be explicitly answered in the spec text. Results recorded in Appendix A of
`docs/specs/participant_contract_v1.md` (audit index, same pattern as the planning
contract).

**D1–D8 resolutions (approved):**

| Decision | Resolution |
|---|---|
| **D1** Renderer shape | Author chip only when `author != aegis`; default render byte-identical to CR4 (progressive disclosure). |
| **D2** Plan-step attribution | **Defer.** `plan.py`, plan API, `plan.*` events, `data["plan"]` stay untouched; plan steps remain `author: aegis`; T17 stays green (Appendix C). |
| **D3** Delegation boundary | Both: user-direct (`/delegate <agent> <goal>`) + `aegis` orchestrator sub-delegation; both enforce the participant capability record. |
| **D4** Tool access | Static registry `capabilities[]`, validated at startup, fail-closed; per-goal runtime resolution is a later refinement. |
| **D5** Participant timeout | Reuse existing turn/timeout semantics this release; participant-specific timeout is a refinement. |
| **D6** Artifact author origin | The producing turn's `author` (end-to-end attribution), not the provider module id. |
| **D7** Registry config | Code-registered built-ins `user`/`aegis` + starter specialists (recon/analysis/compliance); config-file extensibility later. |
| **D8** Autopilot relationship | None: no participant path extends, reads, or writes `plan.autopilot` or `prefs.autopilot`. |

**Explicitly not approved here:** implementation, the remediation thread, and any change to
CR3/CR4 frozen surfaces (Appendix C).

---

## 0. Binding amendments (approved with the proposal)

CR4-B Multi-Agent Collaboration builds **on** the CR4 planning substrate (plans are
proposals, consent invariant, autopilot bounds, provenance tiers, submit-only executor,
10-event taxonomy) and the CR3 substrate (bus is the conversation, artifacts append-only,
response contract, cooperative interruption). It adds the following **binding amendments**.
They are constraints, not feature additions. The participant contract lives in
`docs/specs/participant_contract_v1.md` (created at approval time, per Appendix A); the
event protocol is extended additively (additive-fields rule, protocol §1) in the same
change that introduces each producer.

1. **A participant is an identity, not a pipeline.** A participant (specialist agent) is a
   registered `{id, role, label, provider?}` that **attributes** turns, steps, and artifacts
   on the existing conversation/plan surfaces. There is **no second execution system**: no
   participant runs its own thread, engine, scanner, or scheduler. Every participant turn
   and every participant step dispatches through the existing
   `HANDLERS` + `TurnWorker.submit` path exactly as `aegis` does today (amendment 5 reuse).
2. **`author` becomes real on the conversation surface (the deferred CR4 D5).** The chat
   payload (`ai.response`) and the `user.message` / `intent.recognized` events carry an
   `author` field (participant id). The default is **`aegis`**; without delegation the
   stream is byte-identical to CR4. `data["plan"]` and every `plan.*` event **keep** their
   existing `author` semantics (default `aegis`) — the locked planning surface is unchanged
   (§22, Appendix C).
3. **Attribution is additive and never fabricated.** `author` is produced by the real
   producer of the event, never invented by the bus, the response builder, or the renderer.
   An event with no delegated participant carries `author: aegis`. Protocol v1 additive
   fields only; no existing kind, payload, route, or `data` slice changes; flag-off
   reproduces the CR4 workspace exactly (proposal gate "Flag-off behavior").
4. **Every artifact has an author (provenance).** Artifact manifests gain an additive
   `author` field (participant id, default `aegis`) set at creation from the turn that
   produced the artifact. Artifact provenance tiers (observed/derived/hypothesis) are
   **unchanged**: `author` is attribution, never a tier. An agent-authored claim stays
   `hypothesis` unless it cites a real artifact (golden rule — no agent emits a finding it
   cannot evidence, `22` §3).
5. **No consent transfer to participants.** Participants can never authorize anything.
   Plan approval, step approval, and `plan.autopilot` remain **user-only** consent acts with
   their existing bounds (§0.2/§0.3 of CR4). Assigning a turn or step to a participant does
   not create, widen, or carry consent; target-changing activity by any participant still
   requires explicit per-step approval, and autopilot never covers it.
6. **Participant tool access is registry-authorized and fail-closed.** A participant's
   authorized capabilities come from the participant registry (additive record), validated
   at startup like `validate_capabilities`. An unknown participant, or a participant
   requesting a capability outside its record, is **denied** — never defaulted to granted.
   `user` and `aegis` are built-in participants (`user` keeps the human's capabilities;
   `aegis` keeps today's).
7. **Failure/timeout/interrupt reuse the cooperative machinery.** A participant turn fails
   like any turn (`llm.error`); a participant step failure aborts the plan at the step
   boundary (`plan:step:aborted`, R5 checkpoint, R6 drain, R8 honest summary). No parallel
   cancel, retry loop, or timeout regime.
8. **Compatibility with existing CR4 plans.** Plan schema, plan events, consent record,
   autopilot, versioning, and stale rules are unchanged; existing plans (all `author: aegis`)
   render byte-identical. `participant_contract_v1.md` §13 guarantees `author` present and
   never null (T17 stays green).
9. **Security boundary (prohibitions).** CR4-B does **not** implement autonomous target
   mutation, privilege escalation, credential handling, remediation execution, or
   autonomous agent-initiated plan composition that bypasses the consent invariant. It does
   not add new engines, new transports, new network egress, or auth changes.
10. **A participant surface is inert until delegated.** With the flag on but no delegation,
    the workspace is unchanged; participants surface only where the user (or the approved
    orchestrator flow) invokes them. Nothing a participant "could do" runs unattended.

**Architecture requirement:** introduce the **participant seam** as thin additive layers —
a participant registry (`aegis/participants/`), an additive `author` field threaded through
`worker.submit` → turn events → bus projection → artifact manifests, and provider
registration for specialist-owned capabilities in the existing registry. The locked CR4
planning surface (`aegis/conversation/plan.py`, plan API, `plan.*` events) is **untouched**
by this release (Appendix C).

**CR4-B deliverable expectations** — users notice exactly these transitions: (1) the thread
can say which participant produced which answer, with every artifact attributable; (2) a
user can delegate a question/goal to a registered specialist and the specialist's grounded
answer arrives in the same thread, authored, never fabricating findings; (3) nothing any
participant does runs without the exact same consent discipline as today; (4) with the
feature off, nothing changes at all.

**CR4-B exit criteria** — complete only when all of these hold: chat-payload `author`
activation is additive, default `aegis`, and byte-identical when not delegated · the
participant registry is validated, fail-closed, and exposes the authorized capability set ·
participants compose exclusively through `HANDLERS` + `TurnWorker.submit` (unit-tested: no
second execution system) · artifact manifests carry `author` set from the producing turn ·
no participant can authorize, widen, or carry consent; target-changing steps keep per-step
consent · participant attribution never upgrades a provenance tier · flag off == byte-
identical CR4 workspace; CR4 plan tests (210) + CR3 journey 23/23 + CR2 journey 11/11 stay
green · `pytest` green · Product Bible updated (`22`, `08`, `26` §9 conformance).

---

## 1. Capability Name

**CR4-B — Multi-Agent Collaboration.** The release that activates the multi-agent seam:
`author` becomes real on the conversation surface, a participant registry gives
specialist agents an identity with registry-authorized tool access, and composition stays a
thin attribution layer over the existing turn-worker/handler path — **not** a second
execution system.

---

## 2. Purpose

CR4 proved the user can *delegate a multi-step goal* to a plan that executes only with
consent. CR4-B proves the user can *collaborate with named specialists* — "have the
pentester analyze finding 0", "have the compliance agent map this stack" — where every
answer and artifact is attributable to the participant that produced it, grounded in real
evidence, and subject to the exact consent discipline of the platform. Today the message
schema carries no `author`; every AI answer is anonymous-`aegis`. The seam was designed for
this (`14` §7, `16` §9, `26` §8) and CR4 deliberately deferred it (CR4 D5).

The central question the release answers:

> **How does a user collaborate with named specialist agents in one thread — with every
> message attributable, every artifact authored, and no participant able to act, escalate,
> or invent evidence — without a second execution system?**

---

## 3. User Value

- **"The AI is working with me."** (`22` §3 visible outcome). Answers become attributable:
  the user can tell who analyzed what and why a claim is (or is not) grounded.
- **Delegation with control.** A user can hand a well-scoped question to a specialist and
  still approve everything that touches the target (amendment 5).
- **No fabrication, provably.** A specialist's claim is labeled `hypothesis` unless it cites
  a real artifact — the golden rule extended to named participants (`22` §3).
- **Additive and reversible.** With `AEGIS_FEATURE_AGENTS` off (default), the CR4 workspace
  is byte-identical. No participant surface is forced on anyone.

---

## 4. Current Architecture

- **`author` today:** exists **only** on plan surfaces — `aegis/conversation/plan.py`
  (`AUTHOR` constant on plan, steps, `plan.*` events), `bus._build` plan branch. The
  `chat` branch projects `layers/artifacts/hypothesis/intent/offline`; `user`/`intent`/
  `chat` carry no author. Artifact manifests carry no `author` (fields: `id, type,
  version, title, summary, origin, status, references`).
- **The single producer seam:** `TurnWorker.submit(session, message, intent, slots,
  grounding, recommendations, artifacts, handler_text, finding_index, force_hypothesis)`
  → `_process` (R3 gate wait → R6 cancel → `intent` event → `llm.started` →
  `ResponseBuilder.build` → `chat` event → `llm.completed`). Attribution threads naturally
  through here as an additive `author` kwarg.
- **The handler seam:** `IntentRouter._route_path` calls `HANDLERS[name](slots, ctx,
  services)` and routes the handler-shaped result to `worker.submit`. The plan executor
  mirrors this exactly (`plan.py:_execute`). `Services = {registry, resolver, artifacts,
  worker}`.
- **The capability seam:** `CAPABILITIES` + `PROVIDER_MODULES` (intent → provider →
  module) with fail-closed `target_changing` classification. `26` §8 names this as the
  specialist registration seam.
- **Consent/interrupt:** R3 gate (blocking, never displaced), R5 checkpoint, R6 drain, R8
  honest summary — all participant activity inherits these unchanged.

## 5. Proposed Architecture — the participant surface

### 5.0 The architectural questions — index

| # | Question |
|---|---|
| Q1 | What is a participant, and how is it registered? |
| Q2 | How does `author` become real on the conversation surface? |
| Q3 | How do specialists compose without a second execution system? |
| Q4 | How does a participant own capabilities (provider registration)? |
| Q5 | How do provenance and artifact authorship work? |
| Q6 | How is consent preserved under delegation? |
| Q7 | How do failure/timeout/interrupt behave for participant turns? |
| Q8 | How do events/data project with `author` (additive, byte-identical default)? |
| Q9 | What is the offline/performance/dependency budget? |
| Q10 | What does CR4-B deliberately NOT do? |

### 5.1 Q1 — Participant identity and registry

- **Participant registry** (additive `aegis/participants/`, flag-gated): a participant is
  `{id, role, label, provider_module?, capabilities[]}`. `user` and `aegis` are built-in.
  Registry is validated at startup (integrity test like `validate_capabilities`);
  unknown/missing records fail closed.
- **Capabilities:** each participant lists the intents/capabilities it may be delegated.
  Enforcement happens at the delegation boundary (see D3); default-deny for anything not
  listed.

### 5.2 Q2 — Chat-payload `author` activation

- **Producer:** `worker.submit(..., author=<participant_id>)` (additive kwarg, default
  `aegis`). `TurnWorker._process` records `author` on the `user`/`intent`/`chat` events it
  appends.
- **Bus:** `_build` projects `author` on `user`, `intent`, and `chat` payloads (additive
  fields; protocol §1 additive rule — no version bump, no existing field changes).
- **Default:** absent delegation → `author: aegis` → byte-identical to CR4. Renderer shows
  an author chip only when `author != aegis` (D1).

### 5.3 Q3 — Composition through the existing path (no second system)

- A **delegated turn** is a normal turn: `author` is set at submit; the handler runs via
  `HANDLERS[name](slots, ctx, services)` exactly as today; the worker streams the answer
  with attribution. No participant thread, no scheduler, no separate queue.
- **Delegation flow:** a user request routed to a participant (or an `aegis` orchestrator
  turn that sub-delegates) results in a `worker.submit(..., author=<participant>)`. The
  turn is attributed to the participant; the *intent echo* names the participant; nothing
  else changes.
- **Enforcement test:** a participant provider must return handler-shaped
  `action`/`conversation` results and must never create a thread, spawn an engine, or
  bypass `worker.submit` (T-series, §18).

### 5.4 Q4 — Specialist capability ownership

- A participant may register as the `provider` of a capability in the existing registry
  (additive record; `26` §8). Its provider module returns handler-shaped results consumed
  by the turn worker. Capability ownership changes **who is credited**, never **how it
  executes**. A specialist-owned capability still respects the registry's
  `target_changing` classification and the legal gate.

### 5.5 Q5 — Provenance and artifact authorship

- Artifact manifests gain additive `author` (set from the producing turn's participant;
  default `aegis`). Tiers are untouched: `author` is attribution, never a tier.
- Participant-authored text stays `hypothesis: true` unless it cites real artifacts/refs —
  the golden rule extended to participants.

### 5.6 Q6 — Consent under delegation

- No new consent acts. Assigning a turn/step to a participant changes nothing about what
  that turn is allowed to do (amendment 5). Target-changing activity by any participant
  requires explicit per-step approval; autopilot bounds unchanged.

### 5.7 Q7 — Failure/timeout/interrupt

- Participant turns: same queue, same R3/R6 checks, same `llm.error` failure path. No new
  timeout regime (decision D5 on a participant-specific timeout stays open).
- Participant plan-step failure (if plan-step delegation is approved, D2) aborts at the
  step boundary per CR4 §8 semantics.

### 5.8 Q8 — Events and data with `author`

- Additive `author` on `user.message`, `intent.recognized`, `ai.response`, `artifact.created`
  payloads. `plan.*` payloads unchanged. Projection stays 1:1; replay side-effect-free.
- No new event kinds are emitted in this release (registered-not-emitted reserve list for
  `participant.*`/`agent.*` kinds unless a real producer exists — protocol §3.2 rule).

### 5.9 Q9 — Performance and offline budget

- Author threading is O(1) per turn; participant registry is a small static dict. No new
  dependencies, no CDN, no new egress. Offline LLM fallback applies to participant prose
  exactly as to `aegis` prose.

### 5.10 Q10 — What CR4-B deliberately does NOT do

See §22. Headline: no remediation execution, no autonomous target mutation, no privilege
escalation, no plan-surface modification, no specialist-initiated plans without consent,
no new engines/transports, no auth.

### 5.11 Open design decisions (explicitly open — reviewer input required)

| # | Decision | Recommendation (flagged for review) | Rejected-for-now option |
|---|---|---|---|
| **D1** | Renderer shape: author chip only for non-`aegis`, vs. always-visible participant label | Chip only when `author != aegis` (byte-identical CR4 default; progressive disclosure). | Always-visible label (changes default render — violates byte-identity). |
| **D2** | Plan-step participant attribution: requires touching the frozen `plan.py` — deferred, or approved freeze exception | **Defer plan-step attribution to a follow-on thread.** This release activates chat-payload author + participant registry + provider registration; `plan.py` stays untouched and `plan.*` steps stay `author: aegis`. | Modifying `plan.py:_execute` to pass a participant `author` through submit (recorded freeze exception per `CR4_RELEASE_CANDIDATE.md` §5) — overlaps the locked surface. |
| **D3** | Delegation boundary: user-direct (`/delegate <agent> <goal>`) vs. `aegis` orchestrator sub-delegation vs. both | Both: user-direct invocation of a registered participant + an `aegis` orchestrator turn that may sub-delegate grounded sub-questions; both enforce the participant capability record. | A participant initiating anything un-invoked (violates amendment 10 — inert until delegated). |
| **D4** | How a participant gains tool access: static registry `capabilities[]` vs. per-goal resolution | Static registry record, validated at startup, fail-closed; per-goal resolution is a later refinement. | A participant asking for capabilities at runtime (requires dynamic authorization — new machinery). |
| **D5** | Participant turn timeout: reuse turn worker defaults vs. participant-specific timeout | Reuse existing turn/timeout semantics in this release (amendment 7); a participant-specific timeout is a refinement. | New timeout regime (second system creep). |
| **D6** | Artifact `author` origin: producing turn's participant vs. handler's provider module | The producing turn's `author` (end-to-end attribution: who ran the turn that created the artifact). | The provider module id (attributes the module, not the acting participant). |
| **D7** | Participant registry config: code-registered built-ins vs. config-file-defined | Code-registered `user`/`aegis` + code-registered starter specialists (recon/analysis/compliance), config-file extensibility later. | Config-file-only (needs a config schema + validation before the registry contract exists). |
| **D8** | Relationship to `plan.autopilot` and `prefs.autopilot` | No relationship: neither is extended, read, or written by any participant path. | Extending autopilot to cover participant-delegated target activity (violates §0.5). |

---

## 6. Files Added

| File | Purpose |
|---|---|
| `aegis/participants/__init__.py` | Participant registry: `{id, role, label, provider_module?, capabilities[]}`, built-ins `user`/`aegis`, fail-closed lookup + startup validation. |
| `docs/specs/participant_contract_v1.md` | Binding companion spec (created at approval): participant schema, `author` semantics, delegation rules, capability-authorization record, provenance/artifact authorship, failure semantics, flag-off guarantee. |
| `tests/test_participants.py` | Registry integrity, fail-closed lookup, delegation-boundary enforcement, no-second-execution-system lock. |
| `tests/test_author.py` | `author` additive contract: default `aegis`, present and never null on user/intent/chat/artifact events, byte-identity when not delegated. |
| `J:\AEGIS\.tmp\e2e\cr4b_agents_journey.mjs` | E2E journey additions (P1–P6, §17/§18). |

## 7. Files Modified

| File | Change (additive) |
|---|---|
| `aegis/conversation/__init__.py` | `worker.submit(..., author=...)` additive kwarg; `_process` records `author` on user/intent/chat events. |
| `aegis/artifacts/__init__.py` | Manifest gains additive `author` field set from the producing turn (default `aegis`). |
| `aegis/web/bus.py` | `_build` projects additive `author` on `user`/`intent`/`chat`/`artifact` payloads. |
| `aegis/web/static/js/renderer.js` | Author chip on non-`aegis` events (D1). |
| `aegis/web/static/js/store.js` | `participants` slice (registry surface, read-only). |
| `aegis/commands/registry.py` | Optional `delegate` intent (D3) + registry affordances; keyword rules additive. |
| `aegis/capabilities/__init__.py` | Participant provider registration records (additive); integrity check extended. |
| `docs/specs/event_protocol_v1.md` | §3.1 payload columns: additive `author` on `user.message`/`intent.recognized`/`ai.response`/`artifact.created`. |
| `docs/product/08_PRODUCT_ROADMAP.md`, `docs/product/22_MIGRATION_PLAN.md`, `docs/product/26_PLATFORM_ARCHITECTURE.md` | CR4-B status, extension points, conformance additions. |

## 8. Files Unchanged

- `aegis/conversation/plan.py` (**frozen — not modified**, Appendix C), plan API
  (`aegis/web/server.py` plan endpoints), `plan.*` event payloads, `data["plan"]` schema,
  `tests/test_planning.py` (T1–T18 unchanged and green).
- `aegis/agent.py`, `aegis/intel/*`, `aegis/reasoning/*`, `aegis/reporting/*`, `aegis/fixes`,
  `aegis/compliance`, `aegis/monitor`, `web.py`, `aegis/execution/*`.
- All CR1/CR2/CR3 verified contracts, classic `index.html`, extension, existing `data`
  slices, event kinds, routes, and payloads — untouched.

## 9. API Changes

Additive only — no existing route or payload changes:

- `GET /api/participants` → read-only registry surface (flag-gated, additive).
- `GET /api/participants/{id}` → one participant record + authorized capability set.
- `POST /api/participants/{id}/delegate` (D3) → submit a delegated turn with
  `author=<id>` (flag-gated, session-scoped, capability-record enforced) — or via the
  existing `/api/intent` `delegate` classification (decision at implementation; additive
  either way).
- `author` appears as an additive field in existing event payloads (no route change).

## 10. Database Changes

None. Attribution rides existing events/artifacts; the participant registry is
code/config, not a new store. `data/sessions/{sid}.json` unchanged.

## 11. Migration Strategy

1. Flag-gated additive surface (`AEGIS_FEATURE_AGENTS`, default off) — CR4 workspace
   byte-identical with it off.
2. Parity + regression checks: CR4 plan suite (210) + CR3 journey 23/23 + CR2 journey 11/11
   under default flags; participant flows exercised only with the flag on.
3. Default flip after the acceptance gates (§18) pass.
4. Old sessions (pre-CR4-B) have no participant attribution — honest-empty; nothing
   backfills an author.
5. Replace, Don't Accumulate: delegation is a coordinator over existing intents; no new
   competing entry point for single-step actions. No flow retires because none is
   duplicated.
6. Rollback: config change restores the exact pre-CR4-B behavior (§12).

## 12. Rollback Strategy

`AEGIS_FEATURE_AGENTS=false` (or removal) restores the exact pre-CR4-B behavior. Because
CR4-B only adds `author` fields (default `aegis`) and a registry, rollback is lossless:
existing data remains readable; participant events are inert on rollback; no existing
route or payload changes to unwind.

## 13. Feature Flags

| Flag | Default | Scope |
|---|---|---|
| `AEGIS_FEATURE_WORKSPACE` | on (CR2) | unchanged |
| `AEGIS_FEATURE_INVESTIGATE` | on (CR3) | unchanged |
| `AEGIS_FEATURE_PLAN` | on (CR4) | unchanged (frozen) |
| `AEGIS_FEATURE_AGENTS` | off → on after gates | participant registry, `author` threading, delegation endpoint, author chip |
| `AEGIS_FEATURE_SSE` | on | unchanged (polling fallback inherits additive fields) |

## 14. Performance Impact

- Author threading: O(1) per turn; registry is a static dict; no new egress.
- Delegated turns: identical cost to the same intent run by `aegis` — attribution is
  metadata, not workload.
- Bounds: participant records are small; `author` fields are one short string; no new
  stores. `25` §3 budget met.

## 15. Accessibility Impact

- Author chip is text + glyph, never color-only (`13`); keyboard-navigable; respects
  `12`/`prefers-reduced-motion`. a11y checks join the E2E journey (`09`).

## 16. Security Impact

- **Prohibited by amendment 9:** autonomous target mutation, privilege escalation,
  credential handling, remediation execution, participant-initiated plans without consent.
- Participants are identities, not permissions: delegation enforces the participant's
  registry `capabilities[]` (fail-closed); target-changing steps keep the legal gate and
  per-step consent (amendment 5).
- No new network egress; no auth changes (single-user local, unchanged); participant
  registry validated at startup.

## 17. Testing Strategy

- **Unit/contract (`test_participants.py`):** registry integrity (valid ids/roles, known
  capabilities); fail-closed lookup (unknown participant → denied, never granted);
  delegation-boundary enforcement (a participant can only be invoked within its
  `capabilities[]`); **no-second-execution-system lock** (a participant provider must return
  handler-shaped results and never spawn a thread/engine or bypass `worker.submit`).
- **Unit/contract (`test_author.py`):** `author` default `aegis` and never null on `user`/
  `intent`/`chat`/`artifact` events; delegation sets `author` on the producing turn and its
  artifact; byte-identity when flag off or not delegated (protocol §5 invariants hold);
  artifact manifest `author` from producing turn (D6).
- **Consent/provenance:** target-changing delegated step still requires per-step approval;
  autopilot never covers it; participant-authored text stays `hypothesis` unless it cites
  real artifacts (golden rule); `author` never alters a tier.
- **API (`test_participant_api.py`):** `/api/participants*` guarded/scoped; 404 with flag
  off; delegation endpoint enforces the capability record.
- **Bus:** additive `author` projects 1:1; `plan.*` payloads byte-unchanged; replay
  side-effect-free.
- **E2E (`cr4b_agents_journey.mjs`):** P1 registry surface renders; P2 user delegates a
  grounded question to a specialist → authored answer in-thread, hypothesis labeling; P3
  artifact carries the producing participant's author; P4 target-changing delegated step
  still hits the consent gate; P5 failure path honest (`llm.error`), no ghost state; P6
  flag-off (CR4 workspace byte-identical). Re-run full CR4 plan suite (210), CR3 23/23,
  CR2 11/11 under default flags.

## 18. Acceptance Criteria (CR4-B gates)

- [x] **Author activation:** `author` present (default `aegis`, never null) on
  `user.message`/`intent.recognized`/`ai.response`/`artifact.created`; delegation sets the
  real producing participant; byte-identical when not delegated (amendment 2/3).
- [x] **No second execution system:** every participant turn dispatches through
  `HANDLERS` + `TurnWorker.submit`; no participant thread/engine/scheduler; unit-locked
  (amendment 1).
- [x] **Registry:** fail-closed participant registry validated at startup; built-ins
  `user`/`aegis`; unknown/out-of-scope requests denied (amendment 6).
- [x] **Provenance:** artifact `author` set from producing turn; `author` never changes a
  tier; participant text `hypothesis` unless it cites real artifacts (amendment 4).
- [x] **Consent:** no participant authorizes anything; target-changing delegated steps keep
  explicit per-step approval; autopilot bounds unchanged (amendment 5).
- [x] **Failure/timeout/interrupt:** participant turns fail via existing `llm.error`; no new
  timeout/cancel regime (amendment 7, D5).
- [x] **Compatibility:** CR4 plan surfaces untouched; existing plans render byte-identical;
  T17 green (amendment 8, D2).
- [x] **Flag-off:** `AEGIS_FEATURE_AGENTS=false` → byte-identical CR4 workspace; plan suite
  210 + CR3 23/23 + CR2 11/11 green under default flags.
- [x] **Suite:** `pytest` green (210 + additions); `cr4b_agents_journey` green; JS
  `node --check` clean; docs updated (`22`/`08`/`26`); conformance log records CR4-B status;
  CR4 freeze intact (Appendix C).

**All CR4-B gates PASSED (2026-08-11)** — `pytest tests -q` **263/263**, CR4-B journey P1–P6
**46/46**, CR4 plan smoke 10/10, CR3 23/23 + CR2 11/11 under default flags, `node --check`
clean, flag-off byte-identical to CR4. Formal acceptance record:
`docs/proposals/CR4B_RELEASE_CANDIDATE.md` (RC-APPROVED; surface frozen per its §5).

## 19. Risks

| Risk | Mitigation |
|---|---|
| A second execution system creeps in (participant threads/engines) | Amendment 1 + unit lock: participants return handler-shaped results consumed by `worker.submit` only (T-series) |
| `author` fabrication (bus/renderer invents attribution) | Amendment 3: produced by the real producer; default `aegis`; test_author locks |
| Participant outruns its consent | Amendment 5: participants authorize nothing; target-changing per-step consent + registry capability enforcement |
| Participant fabricates findings | Amendment 4: hypothesis labeling + golden-rule tests |
| Reopening the frozen CR4 plan surface | D2 (defer plan-step attribution); Appendix C freeze boundary + regression lock |
| CR4/CR3 regression | Additive `author` fields defaulted `aegis`; 210-suite + 23/23 + 11/11 re-run before any flip |
| Scope creep into remediation/multi-agent-as-pipeline | Freeze: this proposal is attribution + registry; remediation/fix-KB stays a separate thread (§22) |

## 20. Alternatives Considered

- **A bespoke agent runtime / participant scheduler**: duplicates the turn worker and
  creates a second execution system. Rejected — amendment 1 (identity + attribution over
  the existing path).
- **Repurposing `plan.autopilot` or `prefs.autopilot` for delegation**: silently changes
  consent semantics. Rejected (D8).
- **Participants as full plan composers in this release**: requires touching the frozen
  `plan.py`. Deferred (D2); plan-level specialist composition is a follow-on thread.
- **Dynamic runtime capability requests**: needs new authorization machinery. Rejected —
  static registry record, fail-closed (D4).
- **A separate participant event taxonomy now**: no producer exists yet. Rejected —
  registered-not-emitted (protocol §3.2 rule).

## 21. Apple Rule

1. **Why does this exist?** The message schema was designed to carry `author` (`14` §7,
   `16` §9) and CR4 deferred activating it (D5); specialists cannot collaborate credibly
   while every answer is anonymous.
2. **What user problem does it solve?** "Which specialist analyzed this?" is unanswerable
   today; delegation without attribution is untrustworthy. CR4-B makes collaboration
   attributable and provable.
3. **How does it fit the long-term vision?** It is the CR4 deliverable (`22` §3) and the
   seam later CR4 threads (remediation composition, specialist registration) hang off.
4. **Why is this better than the alternatives?** Attribution over the existing path keeps
   parity, honesty, consent, and the golden rule; a bespoke agent runtime was rejected (§20).
5. **How can we remove complexity instead of adding it?** A participant is an identity and
   a registry record — no new pipeline, no new transport, no new store; `author` is one
   additive field defaulted to `aegis`.

## 22. Scope boundary (what CR4-B deliberately does NOT do)

- **No modification to the locked CR4 planning surface** — `aegis/conversation/plan.py`,
  plan API, `plan.*` events, `data["plan"]` schema are untouched; plan-step specialist
   attribution defers to a follow-on thread (D2, Appendix C).
- **No remediation execution, no fix-KB activation, no target mutation, no privilege
  escalation, no credential handling** — prohibited (amendment 9); remediation/fix-KB stays
   the separate CR4-C thread.
- **No new engines, engine binary changes, scan-flow changes, or new transports** —
  everything rides `aegis.events.v1` and the existing turn path.
- **No participant-initiated plans, no autonomous action** — participants are invoked by
  the user (or an approved `aegis` orchestrator turn) and are inert until delegated
  (amendment 10).
- **No report-generator changes; no auth/RBAC/tenancy/cloud; no extension changes.**
- **No visual redesign** — author chips are additive; the default render is unchanged.
- **No changes to CR2/CR3/CR4 events, payloads, routes, or `data` slices** beyond additive
  `author` fields.

---

## Appendix A — Binding contracts created by this proposal

1. `docs/specs/participant_contract_v1.md` (created at approval, not before): participant
   schema (`id`, `role`, `label`, `provider_module?`, `capabilities[]`), built-ins
   `user`/`aegis`, `author` semantics (default `aegis`, never null, produced not invented),
   delegation rules (user-direct + orchestrator sub-delegation; capability-record
   enforcement; inert-until-delegated), provenance (artifact `author` from producing turn;
   `author` never a tier), consent preservation (no participant authorizes anything;
   target-changing per-step approval; autopilot bounds unchanged), failure/timeout/interrupt
   (existing turn semantics; `llm.error`; no new regime), flag-off guarantee (byte-identical
   CR4 workspace), compatibility with `planning_contract_v1.md` §13 (T17 green).
2. `docs/specs/event_protocol_v1.md` §3.1 — additive `author` on `user.message` /
   `intent.recognized` / `ai.response` / `artifact.created` payloads (additive-fields rule,
   protocol §1); registered-not-emitted reserve for `participant.*`/`agent.*` kinds.
3. `docs/specs/conversation_contract_v1.md` — `delegate` intent resolution (D3); R3 gate and
   response contract unchanged.

## Appendix B — Contract review checklist (binding at companion-spec approval)

The companion spec `participant_contract_v1.md` is **not approved until every point below
is explicitly answered in its text**. Approval of the spec = approval of these answers;
nothing is "assumed" or deferred to code review.

1. **Participant schema** — exact fields, built-ins, validation rule, fail-closed lookup
   (unknown participant denied, never granted).
2. **`author` semantics** — default `aegis`; never null; produced by the real producer;
   the additive-fields rule; byte-identity when not delegated.
3. **No-second-execution-system** — the exhaustive statement of how a participant turn
   executes (only via `HANDLERS` + `TurnWorker.submit`); the prohibited patterns (threads,
   engines, bypasses); the unit lock.
4. **Delegation rules** — user-direct vs orchestrator sub-delegation; capability-record
   enforcement; inert-until-delegated; what a delegated turn may and may not do.
5. **Capability ownership** — how a participant registers as a provider; that ownership is
   attribution, not execution change; `target_changing` classification and the legal gate
   apply to every specialist-owned capability.
6. **Provenance** — artifact `author` origin (producing turn); `author` never a tier;
   participant text `hypothesis` unless citing real artifacts.
7. **Consent** — proof that no participant authorizes anything; target-changing delegated
   steps require explicit per-step approval; autopilot bounds unchanged; no consent
   transfer.
8. **Failure/timeout/interrupt** — participant turns use existing turn semantics; the
   `llm.error` path; R5/R6/R8 unchanged; no new timeout/cancel regime.
9. **Compatibility** — CR4 plan surfaces untouched; existing plans byte-identical; T17
   green; the D2 deferral of plan-step attribution.
10. **Security boundary** — the prohibited actions list; registry validation; delegation
    endpoint scoping and traversal guards.
11. **Bounds/offline** — no new deps, no egress, registry size, per-turn O(1) attribution.
12. **Flag-off** — `AEGIS_FEATURE_AGENTS=false` → byte-identical CR4 workspace; 210-suite +
    23/23 + 11/11 green under default flags.

## Appendix C — CR4 freeze boundary (preserved)

- CR4 planning is `RC-APPROVED / CR4 PLANNING STATUS LOCKED` (`CR4_RELEASE_CANDIDATE.md`
  §5): only P0/P1 · security · regression changes are permitted to the planning surface;
  everything else defers. This proposal **defers** — it adds new seams beside the plan
  surface; it does **not** modify `aegis/conversation/plan.py`, plan API, `plan.*` events,
  or `data["plan"]` (D2 keeps plan-step attribution out of this release).
- Additive-only golden rules (`26` §7): no existing route/payload/report/extension/
  session-schema changes beyond additive `author` fields; conversations stay in the
  existing session log (new fields, same kinds); artifacts append-only and versioned.
- Flag-off equivalence: with `AEGIS_FEATURE_AGENTS=false`, the workspace is byte-identical
  to CR4; CR4 plan suite (210) + CR3 journey 23/23 + CR2 journey 11/11 must stay green
  under default flags before any agent feature is flipped (§18, §11).
- If implementation discovers an unavoidable additive seam that touches a CR3/CR4 frozen
  file, it is recorded as an approved exception here (with rationale) per the freeze rules —
  it never changes frozen behavior, only extends it additively.
