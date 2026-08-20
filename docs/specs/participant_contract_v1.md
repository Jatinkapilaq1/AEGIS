# Participant Contract v1 — Multi-Agent Collaboration (CR4-B)

> **Binding companion specification** for CR4-B Multi-Agent Collaboration, per the approved
> proposal `docs/proposals/CR4B_Multi_Agent_Collaboration.md` (Review Gate Record, D1–D8,
> amendments 1–10, Appendix A/B). The participant surface (`aegis/participants/`, the
> additive `author` field threaded through `worker.submit` → turn events → bus projection →
> artifact manifests, provider registration for specialist-owned capabilities, the
> `delegate` intent/endpoint, and the frontend author chip) **must** conform to this
> document. The event transport remains `docs/specs/event_protocol_v1.md` (v1.0); the
> conversation contract remains `docs/specs/conversation_contract_v1.md` (v1.0); the
> planning contract remains `docs/specs/planning_contract_v1.md` (v1.0, **frozen** — only
> P0/P1 · security · regression changes per `CR4_RELEASE_CANDIDATE.md` §5). Participant
> events ride the existing bus — there is **no second transport**.
>
> Version: **1.0** · Status: **RC-APPROVED — implemented; acceptance audit passed
> (2026-08-11); surface frozen per `CR4B_RELEASE_CANDIDATE.md` §5** · Owner: AEGIS engineering · Product Bible refs: `22` §3, `10` §1/§6/§6d, `14` §7, `16` §8/§9,
> `19` (artifact authorship), `26` §7/§8.
>
> **Approval gate (proposal Appendix B):** this spec is not approved merely because it
> exists. Every item in the proposal's Appendix B audit (1–12) is answered explicitly in
> §2–§13; the approved decisions D1–D8 are answered in those sections; the conformance
> tests (§14) lock those answers. The spec is approved only when a reviewer signs the audit
> index (Appendix A) with **0 gaps / 0 blockers**.

---

## 1. Purpose and rules

CR4-B gives specialist agents an identity and registry-authorized tool access, makes
`author` real on the conversation surface, and lets a user (or the `aegis` orchestrator)
delegate grounded questions to named participants — with every answer attributable, every
artifact authored, and no participant able to act, escalate, or invent evidence. This spec
pins the six things that keep that safe: **participant identity + registry** (§2), the
**`author` semantics** (§3), the **no-second-execution-system guarantee** (§4), the
**delegation boundary** (§5), **capability ownership** (§6), and **provenance** (§7) — plus
consent (§8), failure (§9), compatibility (§10), security (§11), bounds (§12), and flag-off
(§13).

Absolute rules (from the proposal amendments):

1. **A participant is an identity, not a pipeline.** A participant is a registered
   `{id, role, label, provider_module?, capabilities[]}` that attributes turns, steps, and
   artifacts on the existing surfaces. There is **no second execution system**: no
   participant thread, engine, scanner, scheduler, or queue (§4).
2. **`author` is real on the conversation surface (the deferred CR4 D5).** `user.message`,
   `intent.recognized`, `ai.response`, and `artifact.created` carry `author` (default
   `aegis`). `data["plan"]` and every `plan.*` event **keep** their existing `author`
   semantics — the locked planning surface is unchanged (§10, §3).
3. **Attribution is additive and never fabricated.** `author` is produced by the real
   producer of the event, never invented by the bus, the response builder, or the renderer.
   Protocol v1 additive fields only; no existing kind, payload, route, or `data` slice
   changes; flag-off reproduces the CR4 workspace exactly (§13).
4. **Every artifact has an author.** Manifests gain an additive `author` (default `aegis`)
   set at creation from the turn that produced the artifact. Provenance tiers are
   **unchanged**: `author` is attribution, never a tier. Participant-authored text stays
   `hypothesis` unless it cites real artifacts (§7).
5. **No consent transfer to participants.** Participants can never authorize anything.
   Plan approval, step approval, and `plan.autopilot` remain user-only consent acts with
   their existing bounds; assigning a turn/step to a participant neither creates nor widens
   consent; target-changing activity by any participant requires explicit per-step approval
   (§8).
6. **Tool access is registry-authorized and fail-closed.** A participant's authorized
   capabilities come from the participant registry, validated at startup; unknown
   participants or out-of-record capability requests are **denied**, never granted (§2, §5).
7. **Failure/timeout/interrupt reuse the cooperative machinery.** A participant turn fails
   like any turn (`llm.error`); no parallel cancel, retry loop, or timeout regime (D5) (§9).
8. **Compatibility with existing CR4 plans.** Plan schema, events, consent record,
   autopilot, versioning, and stale rules are unchanged; existing plans render
   byte-identical; T17 stays green (§10).
9. **Security boundary (prohibitions).** No autonomous target mutation, privilege
   escalation, credential handling, remediation execution, or autonomous agent-initiated
   plan composition that bypasses the consent invariant; no new engines, transports,
   egress, or auth changes (§11).
10. **A participant surface is inert until delegated.** With the flag on but no delegation,
    the workspace is unchanged; participants surface only where the user (or the approved
    orchestrator flow) invokes them; nothing runs unattended (§5, D8).

---

## 2. Participant identity and registry (Appendix B item 1)

A participant is a registry record:

```
{ id, role, label, provider_module?, capabilities[] }
```

- **`id`** — stable string key (`user`, `aegis`, or a specialist id like `pentester`).
  Pattern: `^[a-z][a-z0-9_-]*$`. Case-sensitive; never empty.
- **`role`** — one of a small controlled vocabulary (`user`, `orchestrator`, `specialist`).
  `user` and `aegis` are built-ins; `aegis` is the orchestrator role.
- **`label`** — human-readable name for the author chip and registry surface.
- **`provider_module?`** — dotted path to the module that supplies the participant's
  provider (D7: code-registered for built-ins and starter specialists; config-file
  extensibility is a later refinement). Absent for `user`.
- **`capabilities[]`** — the list of intent/capability names this participant may be
  delegated (D4). Every name must resolve in the existing capability registry; an unknown
  name fails startup validation.

**Built-ins (D7):** `user` (human; capabilities = the human's existing capabilities,
resolution unchanged) and `aegis` (today's orchestrator; capabilities = today's full set).
Starter specialists registered by code: `recon` (reconnaissance intents), `analysis`
(analysis/evidence intents), `compliance` (compliance-mapping intents). The exact starter
set and its `capabilities[]` is fixed by the same change that registers them, and must not
grow without a proposal change.

**Fail-closed lookup:** `get_participant(id)` returns the record or **denies** —
unknown participant ⇒ denied, never defaulted to granted. Startup validation mirrors
`validate_capabilities` and runs as an integrity test: invalid id, unknown role, unknown
capability name, duplicate id, or a participant without a resolvable provider module is a
hard startup failure.

---

## 3. `author` semantics (Appendix B item 2)

- **Default:** every conversation/artifact event carries `author`, default **`aegis`**.
  With no delegation the value is `aegis` on every event and the stream is **byte-identical**
  to CR4 (same event kinds, same payload fields, additive `author` equal to the existing
  plan-surface default).
- **Never null:** `author` is always a participant id. Absent delegation it is `aegis`;
  there is no null/absent author on any projected event.
- **Produced, not invented:** `author` is set at the producer (`worker.submit(..., author)`
  additive kwarg → recorded on the `user`/`intent`/`chat` events the turn appends). The bus
  projects the value 1:1; the response builder and renderer never synthesize an author, and
  never change one.
- **Producers and payloads (additive):**
  - `user.message` → `author` (the human's participant, default `aegis` until user
    attribution exists — the human side defaults to `aegis` like today).
  - `intent.recognized` → `author` (the participant whose delegation produced the turn).
  - `ai.response` → `author` (the participant whose turn produced the answer).
  - `artifact.created` → `author` in the manifest (the producing turn, D6).
  - `plan.*` payloads → **unchanged** (keep the plan-surface `author` semantics, §10).
- **Registered-not-emitted:** no new `participant.*`/`agent.*` event kinds are emitted by
  this release; the reserve list is updated in `event_protocol_v1.md` §3.2 only, per the
  protocol rule that new kinds are registered before emission, and only when a real producer
  exists.

---

## 4. No-second-execution-system (Appendix B item 3)

- A participant turn **is** a normal turn. Delegation sets `author` at submit; the handler
  runs via `HANDLERS[name](slots, ctx, services)` exactly as today; the worker streams the
  answer with attribution. No participant thread, no scheduler, no separate queue, no new
  execution context.
- **Prohibited patterns (exhaustive):** spawning a thread, subprocess, or scheduler from a
  participant provider; starting a scan/engine outside the existing handler path; writing
  events outside `worker.submit`; opening a second SSE/poll transport; attaching or creating
  an `ExecutionContext` (plan steps create child executions only via the existing
  scan/driver path, unchanged).
- **Unit lock:** `test_participants.py` asserts a participant provider returns handler-shaped
  `action`/`conversation` results consumed by `worker.submit`, and that no participant code
  path can spawn a thread/engine or bypass `worker.submit` (proposal gate "No second
  execution system").

---

## 5. Delegation rules (Appendix B item 4)

- **Two forms (D3), both capability-record enforced:**
  1. **User-direct:** the user delegates a question/goal to a registered participant via the
     `delegate` intent (`/delegate <agent> <goal>`) or `POST
     /api/participants/{id}/delegate`. The delegated turn is submitted with
     `author=<id>`.
  2. **Orchestrator sub-delegation:** an `aegis` turn may sub-delegate a grounded
     sub-question to a registered participant within its own turn, subject to the same
     capability record and the same `author` threading.
- **Inert-until-delegated:** no participant initiates anything un-invoked (amendment 10).
  A participant cannot create a turn, re-route an existing turn, or self-invoke.
- **Capability-record enforcement:** a delegated request must resolve to a capability in the
  participant's registry `capabilities[]`. Out-of-record requests are **denied** before any
  handler runs (default-deny; amendment 6).
- **What a delegated turn may do:** exactly what the same intent run by `aegis` may do —
  no more, no less (amendment 5). Attribution changes who is credited, never what is
  permitted.
- **What a delegated turn may NOT do:** authorize anything, initiate plans without the
  user's plan-level consent flow, bypass per-step approval for target-changing activity,
  touch `plan.autopilot` or `prefs.autopilot` (D8).

---

## 6. Capability ownership (Appendix B item 5)

- A participant may register as the **provider** of a capability in the existing capability
  registry (additive record; `26` §8). Its provider module returns handler-shaped results
  consumed by the turn worker.
- **Ownership is attribution, not execution change.** A specialist-owned capability still
  respects the registry's `target_changing` classification (deterministic, fail-closed) and
  the legal gate (`15` §9); provider registration never relaxes either. Locked by **P-A15**
  (§14) — the registry's `target_changing` classification is computed the same way whether
  or not the capability has a participant provider.
- Integrity check extended: a participant provider module must be importable and resolve to
  valid handler-shaped producers at startup, like `validate_capabilities`.

---

## 7. Provenance (Appendix B item 6)

- **Artifact `author` origin (D6):** an artifact manifest's `author` is set from the
  **producing turn's** participant (the turn that created the artifact), default `aegis`.
  Not the provider module id — attribution is end-to-end: who ran the turn.
- **`author` never a tier:** provenance tiers (observed/derived/hypothesis) are untouched;
  `author` is attribution, orthogonal to tier.
- **Golden rule extended to participants:** participant-authored text stays
  `hypothesis: true` unless it cites real artifacts/refs. No participant emits a finding it
  cannot evidence (`22` §3).
- **Honest-empty:** a delegated turn that produced nothing real reports so; it never
  fabricates an artifact or a finding.

---

## 8. Consent under delegation (Appendix B item 7)

- **No new consent acts** (amendment 5). Assigning a turn to a participant changes nothing
  about what that turn is allowed to do.
- **No participant authorizes anything.** Plan approval, step approval, and autopilot remain
  user-only acts with their CR4 bounds (planning contract §2–§3).
- **Target-changing delegated steps** still require explicit per-step approval
  (registry `target_changing` classification; fail-closed); autopilot never covers them.
- **No consent transfer:** delegation neither creates, widens, nor carries consent to a
  participant. A participant cannot re-approve a plan or re-arm autopilot.
- **Autopilot bounds unchanged (D8):** no participant path extends, reads, or writes
  `plan.autopilot` or `prefs.autopilot`; a unit test asserts a participant provider never
  touches either.

---

## 9. Failure/timeout/interrupt (Appendix B item 8)

- Participant turns use the **existing turn semantics**: same queue, same R3/R6 checks, same
  `llm.error` failure path (conversation contract §7 R1–R9 unchanged).
- **No new timeout/cancel regime** this release (D5). A participant-specific timeout is a
  later refinement; reusing turn-worker defaults is binding now.
- If a future release adds plan-step delegation (D2 defers it), participant plan-step failure
  aborts at the step boundary per CR4 §8 semantics (`plan:step:aborted`, R5 checkpoint, R6
  drain, R8 honest summary). That release must update this spec; it is out of scope today.

---

## 10. Compatibility (Appendix B item 9)

- `aegis/conversation/plan.py`, plan API, `plan.*` events, and `data["plan"]` schema are
  **untouched** (D2; Appendix C of the proposal; `CR4_RELEASE_CANDIDATE.md` §5 freeze).
  Plan steps remain `author: aegis`; existing plans render byte-identical.
- `planning_contract_v1.md` §13 guarantee holds: `author` present (default `aegis`, never
  null) on plan surfaces; **T17 stays green**.
- CR3 surfaces (bus, artifacts, investigation) untouched beyond additive `author` fields;
  CR2/CR3 contracts unchanged.
- Replay stays render-only and side-effect-free with the additive fields (§3 of this spec;
  protocol §5).

---

## 11. Security boundary (Appendix B item 10)

CR4-B **does not implement**:

- Autonomous target mutation of any kind (any participant, any capability).
- Privilege escalation (no participant gains permissions beyond the existing legal gate and
  empty-target block).
- Credential handling (no new credential storage, retrieval, or use).
- Remediation execution (fixes remain suggestions — the separate CR4 remediation thread).
- Autonomous agent-initiated plan composition that bypasses the consent invariant.

**Prohibited actions list (participant providers):** cannot write target state, cannot
create/attach execution contexts, cannot open transports, cannot read or write secrets,
cannot re-route turns, cannot self-invoke, cannot touch autopilot.

**Enforcement:**

- Registry validation at startup; fail-closed lookup (§2).
- Delegation endpoint is session-scoped and traversal-guarded (mirrors `/api/artifacts/{aid}`
  and CR3 deep-link guards); 404s with the flag off. Locked by **P-A16** (§14).
- The capability record is the authorization boundary; out-of-record requests denied before
  any handler runs (§5).
- No new network egress; no auth changes (single-user local, unchanged).

---

## 12. Bounds and offline (Appendix B item 11)

- **No new dependencies**, no CDN, no new egress. `participants.js` (if added) is a vanilla
  ES2020 module behind the existing static serving; offline LLM fallback applies to
  participant prose exactly as to `aegis` prose (`response.py` `offline` flag honored).
- **Registry size:** small static dict (code-registered built-ins + starter specialists);
  bounded by the registered set, not unbounded config.
- **Author threading:** O(1) per turn — one short string set at submit, projected 1:1.
  Delegated turns cost the same as the same intent run by `aegis`; attribution is metadata,
  not workload.
- **No new stores:** attribution rides existing events/artifacts; `data/sessions/{sid}.json`
  unchanged.
- **a11y:** author chip is text + glyph, never color-only (`13`); keyboard-navigable;
  respects `12`/`prefers-reduced-motion`.

---

## 13. Flag-off (Appendix B item 12)

- `AEGIS_FEATURE_AGENTS=false` (default) → **byte-identical CR4 workspace**: participant
  endpoints 404, `author` defaults everywhere (additive field present, value `aegis`), no
  author chip rendered, no delegation paths.
- Under default flags, the CR4 plan suite (**210**), CR3 journey (**23/23**), and CR2
  journey (**11/11**) stay green before any agent feature is flipped.
- Rollback is a config change restoring exact pre-CR4-B behavior; lossless because CR4-B
  only adds defaulted `author` fields and a registry (proposal §12).

---

## 14. Conformance (required tests)

The following lock the answers in §2–§13. Each maps to the proposal acceptance gates (§18).
Unit/contract tests live in `tests/test_participants.py`, `tests/test_author.py`, and
`tests/test_participant_api.py`; the E2E journey is `.tmp/e2e/cr4b_agents_journey.mjs`
(steps P1–P6).

| # | Test | Locks |
|---|---|---|
| P-A1 | `author` present (default `aegis`, never null) on `user.message` / `intent.recognized` / `ai.response` / `artifact.created`; delegation sets the producing participant; byte-identical when not delegated. | §3, proposal gate "Author activation" |
| P-A2 | Bus projects additive `author` 1:1; `plan.*` payloads byte-unchanged; replay side-effect-free. | §3, §10 |
| P-A3 | No participant code path spawns a thread/engine/scheduler or bypasses `worker.submit`; participant providers return handler-shaped results only. | §4, proposal gate "No second execution system" |
| P-A4 | Registry integrity: invalid id/role/capability/duplicate/unresolvable provider fails startup validation; unknown participant lookup denied. | §2, proposal gate "Registry" |
| P-A5 | Delegation-boundary enforcement: out-of-record capability requests denied before any handler runs; inert-until-delegated (no un-invoked participant activity). | §5, amendment 10 |
| P-A6 | Artifact `author` set from the producing turn (D6); `author` never changes a tier; participant text `hypothesis` unless it cites real artifacts. | §7, proposal gate "Provenance" |
| P-A7 | Target-changing delegated step still requires explicit per-step approval; autopilot never covers it; no participant authorizes anything. | §8, amendment 5 |
| P-A8 | Participant turn failure goes through the existing `llm.error` path; no new timeout/cancel regime. | §9, D5 |
| P-A9 | No participant path reads or writes `plan.autopilot` or `prefs.autopilot`. | §8, D8 |
| P-A10 | CR4 plan surfaces untouched; existing plans byte-identical; T17 green. | §10, D2, Appendix C |
| P-A11 | Security boundary: no participant path reaches target mutation / privilege escalation / credential handling / remediation execution. | §11, amendment 9 |
| P-A12 | Flag-off: `AEGIS_FEATURE_AGENTS=false` → byte-identical CR4 workspace; participant endpoints 404; CR4 plan suite 210 + CR3 23/23 + CR2 11/11 green under default flags. | §13, proposal gate "Flag-off" |
| P-A13 | E2E journey P1–P6 green: registry renders; user delegates → authored in-thread hypothesis answer; artifact carries producing author; target-changing step hits consent; failure honest (`llm.error`), no ghost state; flag-off byte-identical. | §14, proposal gates "Suite" |
| P-A14 | `node --check` clean on JS modules; `pytest` green (210 + additions). | proposal gate "Suite" |
| P-A15 | A specialist-owned capability is classified by the **same** registry-driven `target_changing` (deterministic, fail-closed) as any other capability — provider registration never relaxes the classification or the legal gate. | §6 (G1), amendment 9 |
| P-A16 | Delegation endpoint is session-scoped and traversal-guarded (mirrors `/api/artifacts/{aid}` and CR3 deep-link guards); participant endpoints 404 with the flag off. | §11 (G2), proposal gate "Registry" |

---

## Appendix A — Audit index (Appendix B of the proposal)

Sign-off required for approval. Every proposal Appendix B item (1–12) is answered by a
section + tests above; no item is "assumed" or deferred to code review.

| Proposal Appendix B item | Answered in | Conformance |
|---|---|---|
| 1 Participant schema | §2 | P-A4 |
| 2 `author` semantics | §3 | P-A1, P-A2 |
| 3 No-second-execution-system | §4 | P-A3 |
| 4 Delegation rules | §5 | P-A5 |
| 5 Capability ownership | §6 | P-A4, P-A6, P-A15 |
| 6 Provenance | §7 | P-A6 |
| 7 Consent | §8 | P-A7, P-A9 |
| 8 Failure/timeout/interrupt | §9 | P-A8 |
| 9 Compatibility | §10 | P-A2, P-A10 |
| 10 Security boundary | §11 | P-A11, P-A16 |
| 11 Bounds/offline | §12 | P-A14 |
| 12 Flag-off | §13 | P-A12 |
| Proposal gates: Author activation / No second execution / Registry / Provenance / Consent / Failure–timeout / Compatibility / Flag-off / Suite | §2–§13 | P-A1–P-A16 |

**Sign-off:**

| Item | Result |
|---|---|
| Contract audit (Appendix A) — every item answered | **PASS — 0 gaps, 0 blockers (2026-08-10)**. Initial audit found 2 conformance-lock gaps; closed as G1/P-A15 (capability ownership, §6) and G2/P-A16 (security boundary, §11). |
| Conformance tests (§14) — defined and mapped | **PASS — P-A1–P-A16 defined, each mapped to a proposal gate and to §2–§13 (2026-08-10)** |
| `participant_contract_v1.md` approved for implementation | **APPROVED** — implementation authorized on 2026-08-10; proceeds per proposal §6–§7 (additive only), then T-tests/E2E → Acceptance/RC. |
| Conformance tests (§14) — executed | **PASS — P-A1–P-A16 green (2026-08-11)**: `tests/test_participants.py` (19) + `tests/test_author.py` (14) + `tests/test_participant_api.py` (18) + `tests/test_bus.py::test_author_projected_only_when_present`; full floor `pytest tests -q` **263 passed**; CR4-B journey P1–P6 **46/46** (`J:\AEGIS\.tmp\e2e\cr4b_agents_journey_result.json`, 2026-08-11); `node --check` clean. |
| Acceptance gate (release candidate) | **RC-APPROVED (2026-08-11)** — `docs/proposals/CR4B_RELEASE_CANDIDATE.md`; CR4-B surface frozen per its §5 (only P0/P1 · security · regression changes); CR4 planning surface remains frozen per `CR4_RELEASE_CANDIDATE.md` §5. |
