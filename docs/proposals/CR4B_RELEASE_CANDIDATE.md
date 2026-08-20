# CR4-B — Release Candidate Gate (Multi-Agent Collaboration)

> **Status: RC-APPROVED / CR4-B MULTI-AGENT COLLABORATION LOCKED (2026-08-11).** The formal
> acceptance audit passed on all P-A1–P-A16 checkpoints and every §18 gate: `pytest tests -q`
> **263/263**, CR4-B browser journey **46/46** (`cr4b_agents_journey.mjs` P1–P6, run
> 2026-08-11), CR4 plan smoke 10/10, CR3 journey 23/23 + CR2 journey 11/11 under **default
> flags**, JS syntax clean (`node --check`), author/provenance/registry surface byte-identical
> with the flag off, no-second-execution-system invariant, capability authority (P-A15),
> consent inheritance (target-changing still gated, autopilot untouched), and no contamination
> of the frozen CR4 planning surface. Per §5, the accepted CR4-B surface is now **frozen** —
> only **P0/P1 · security · regression** changes are permitted. Companion to
> `CR4B_Multi_Agent_Collaboration.md` (§17 test plan, §18 acceptance criteria, Appendix A/B/C)
> and the binding `docs/specs/participant_contract_v1.md` (v1.0). This is a **gate**, not a
> design document — every line maps to a verifiable artifact, not an aspiration.
>
> Product Bible refs: `22` §3 (CR4 visible outcome), `14` §7 (multi-agent readiness),
> `16` §8/§9 (author seam — "engine does not need to change when a new participant is added"),
> `10` §1 (golden rule) / §6d (capability-release discipline), `24` §7.4 item 10 (autonomous
> action refusal), `26` §7/§8 (additive rules, extension points). Binding specs:
> `docs/specs/participant_contract_v1.md` (v1.0, §3.3 audit index), `docs/specs/event_protocol_v1.md`
> (v1.0, additive-fields rule), `docs/specs/conversation_contract_v1.md` (v1.0, R3 gate),
> `docs/specs/planning_contract_v1.md` (v1.0, **frozen** per `CR4_RELEASE_CANDIDATE.md` §5).

---

## 0. What this gate is

CR4-B is accepted when the **participant + `author` surface** is exactly the approved
contract: `author` is real on the conversation and artifact surfaces (default `aegis`, never
null, produced not invented); there is **no second execution system** (every participant turn
is a normal `HANDLERS` + `TurnWorker.submit(..., author=<id>)` turn); the participant registry
is validated, fail-closed, and metadata-only; delegation (user-direct intent + HTTP endpoint,
orchestrator route seam) is capability-record enforced and inert-until-delegated; provenance
holds (artifact `author` from the producing turn, never a tier, `hypothesis` unless cited);
consent is inherited not transferred (no participant authorizes anything, target-changing
delegated steps keep explicit per-step approval, autopilot bounds unchanged); participant
failure goes through the existing `llm.error` path; the frozen CR4 plan surface is untouched;
and flag-off reproduces the CR4 workspace byte-identically.

Verification is external and repeatable: the unit/contract suites (`tests/test_participants.py`,
`tests/test_author.py`, `tests/test_participant_api.py`, `tests/test_bus.py` — 66 tests, part
of the full 263), the CR4-B browser journey (`J:\AEGIS\.tmp\e2e\cr4b_agents_journey.mjs`,
P1–P6, 46 checks), the CR4 plan smoke (`J:\AEGIS\.tmp\e2e\cr4_plan_smoke.mjs`, 10/10, feature
on), and the CR3/CR2 journeys (`cr3_investigation_journey.mjs` 23/23, `cr2_journey.mjs`
11/11) run under **default flags**.

---

## 1. Block A — Author, provenance, taxonomy

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| A1 | `author` present (default `aegis`, never null) on `user.message` / `intent.recognized` / `ai.response` / `artifact.created`; delegation sets the producing participant | additive kwarg `worker.submit(..., author=...)` → recorded on the turn events; bus projects 1:1; renderer chip only when `author != aegis` | `tests/test_author.py` (default/delegation/never-null/plain-chat); E2E P2/P3 |
| A2 | Attribution is produced, never invented | bus, response builder, and renderer never synthesize or change an author | `test_author.py::test_bus_never_synthesizes_author_on_legacy_events`, `test_bus_projects_author_on_user_intent_chat`; E2E P1 (zero chips flag-off) |
| A3 | Bus projection additive + replay side-effect-free; `plan.*` payloads byte-unchanged | additive `payload.author` projection; render-only replay | `test_bus.py::test_author_projected_only_when_present`; `test_author.py::test_bus_replay_side_effect_free_with_author`, `test_plan_events_keep_plan_surface_author_only` |
| A4 | Every artifact has an author; `author` never a tier; participant text `hypothesis` unless it cites real artifacts | manifest `author` from producing turn (D6); tiers untouched; golden rule | `test_author.py::test_artifact_manifest_author_*`, `test_artifact_author_never_a_tier`, `test_handler_artifact_gets_context_author_via_router` |

---

## 2. Block B — Registry, delegation, capability ownership

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| B1 | Fail-closed validated registry; built-ins + starter specialists resolve | startup validation mirrors `validate_capabilities`; unknown participant ⇒ denied, never granted | `tests/test_participants.py` (19 tests) |
| B2 | No second execution system | participant providers return handler-shaped results consumed by `worker.submit`; no thread/engine/scheduler/bus-bypass; no `ExecutionContext` attach | `test_participants.py::test_registry_is_metadata_only`, `test_participants_module_has_no_execution_imports`; E2E P1/P3 (no `participant:`/`agent:`/`specialist:` event kinds) |
| B3 | Delegation boundary enforced before any handler runs | capability record is the authorization boundary; out-of-record / unresolvable / phantom requests denied (default-deny) | `tests/test_participant_api.py` (unknown/user/foreign/out-of-record/unresolvable/mismatch/phantom); E2E P4/P5 |
| B4 | Inert-until-delegated | participants surface only where the user (or the approved orchestrator flow) invokes them; nothing runs un-invoked | E2E P3 (zero chips pre-delegation, panel hidden flag-off, user card never offers delegation) |
| B5 | Capability authority (P-A15) | `target_changing` classification always from `CAPABILITIES`; a record-only capability is unreachable via delegation; smuggled record override ignored | `test_participants.py` classification tests; `test_participant_api.py::test_record_only_phantom_capability_is_unreachable_via_delegation`, `test_delegation_uses_authoritative_target_changing_not_record_override`; E2E P2/P5 |
| B6 | User-direct + orchestrator delegation share the same enforcement | `/delegate <agent> <goal>` intent (handler shim), `POST /api/participants/{pid}/delegate`, and the orchestrator route seam (`_router.route(..., author=pid)`) all enforce the capability record | `test_participant_api.py` (HTTP); `test_author.py` (router-path); E2E P2/P3/P4 |

---

## 3. Block C — Consent, failure, compatibility, flag-off

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| C1 | No participant authorizes anything; target-changing delegated steps keep explicit per-step approval | delegated target-changing still hits the empty-target block + R3 open gate; no consent transfer | `test_participant_api.py::test_delegated_target_changing_needs_explicit_target`, `test_delegated_turn_blocks_on_open_consent_gate`; E2E P5 |
| C2 | Autopilot bounds unchanged (D8) | no participant path extends, reads, or writes `plan.autopilot` or `prefs.autopilot` | `test_participant_api.py::test_delegation_never_touches_autopilot`; E2E P5 |
| C3 | Participant failure uses the existing `llm.error` path; no new timeout/cancel regime | same queue, same R3/R6 checks, same turn semantics | `test_participant_api.py::test_delegated_turn_failure_uses_existing_llm_error_path`; E2E P5 (all gates declined → no engines/findings, honest terminal) |
| C4 | CR4 plan surfaces untouched; existing plans byte-identical; T17 green | `plan.py`, plan API, `plan.*` events, `data["plan"]` unchanged; plan steps stay `author: aegis` (D2) | `test_author.py::test_plan_events_keep_plan_surface_author_only`; CR4 plan smoke 10/10; E2E P1 |
| C5 | Security boundary | no autonomous target mutation / privilege escalation / credentials / remediation execution; delegation endpoint session-scoped + traversal-guarded; participant endpoints 404 with the flag off | `test_participant_api.py::test_delegate_unknown_session_traversal_guard`, `test_participant_endpoints_404_with_flag_off`; E2E P1/P5 |
| C6 | Flag-off byte-identical to CR4 | `AEGIS_FEATURE_AGENTS=false` strips participant endpoints/capabilities/`delegate` intent; `author` defaults `aegis`; no author chip | `test_participants.py::test_agents_flag_*`, `test_participant_api.py::test_participant_endpoints_404_with_flag_off`; E2E P1; CR4 10/10 + CR3 23/23 + CR2 11/11 under default flags |

---

## 4. Acceptance audit — evidence (2026-08-11)

| # | Checkpoint | Evidence | Result |
|---|-----------|----------|--------|
| 1 | P-A1/P-A2 — author activation + bus projection 1:1 | `tests/test_author.py` (14) + `tests/test_bus.py::test_author_projected_only_when_present`; each test cites its contract clause (§3) | PASS |
| 2 | P-A3 — no second execution system | `test_participants.py::test_registry_is_metadata_only`, `test_participants_module_has_no_execution_imports`; E2E P1/P3 event-kind scan | PASS |
| 3 | P-A4 — registry integrity + fail-closed lookup | `tests/test_participants.py` (19); unknown participant ⇒ denied | PASS |
| 4 | P-A5 — delegation boundary + inert-until-delegated | `tests/test_participant_api.py` (denials before any handler); E2E P3/P4/P5 | PASS |
| 5 | P-A15 — capability authority | `test_participants.py` classification tests + `test_participant_api.py` phantom/override tests + E2E P2/P5 | PASS |
| 6 | P-A6 — provenance | `test_author.py` artifact-manifest tests; `author` never a tier; golden-rule/hypothesis lock | PASS |
| 7 | P-A7/P-A9 — consent inherited + no autopilot | target/approval + open-gate + autopilot API tests; E2E P5 | PASS |
| 8 | P-A8 — failure/timeout/interrupt | existing `llm.error` path test; E2E P5 honest terminal, no ghost state | PASS |
| 9 | P-A10 — compatibility (frozen CR4 plan surface) | `test_plan_events_keep_plan_surface_author_only`; CR4 plan smoke 10/10; T17 green | PASS |
| 10 | P-A11/P-A16 — security boundary + endpoint scoping/traversal | traversal guard + 404 flag-off + prohibited-actions lock; E2E P1/P5 (deep-link denied) | PASS |
| 11 | P-A12/P-A14 — flag-off + suite | `pytest tests -q` 263/263; `node --check` clean; CR4 10/10 + CR3 23/23 + CR2 11/11 under default flags; E2E P1/P6 | PASS |
| 12 | P-A13 — E2E journey P1–P6 | `cr4b_agents_journey.mjs` **46/46** (run 2026-08-11); result JSON `J:\AEGIS\.tmp\e2e\cr4b_agents_journey_result.json` (`ok` per check) | PASS |

---

## 5. Freeze rules (post-approval)

Once this gate is `RC-APPROVED`, the accepted CR4-B surface — the participant registry,
`author` semantics, delegation endpoint/intent and the orchestrator route seam, provider
registration, and the frontend author chip — is **frozen**. The only changes permitted are:

- **P0/P1** defect fixes;
- **Security** fixes;
- **Regression fixes** — anything covered by the regression lock (§7) or a red row in
  Blocks A–C.

Everything else — cosmetic improvements and new flows — defers to the remaining threads (§6).
Approved exceptions are recorded here, with rationale. The CR4 planning surface stays frozen
per `CR4_RELEASE_CANDIDATE.md` §5; CR3/CR2 stay frozen per their RC records.

## 6. Remaining threads (explicitly untouched by this acceptance)

The accepted scope is the CR4-B participant + `author` surface only. The following stay open
and are **not** part of this lock:

- **Remediation / fix-KB execution** (the separate CR4-C thread; fixes remain suggestions).
- **Plan-step specialist attribution** (D2 deferral — `plan.py` stays untouched).
- **Participant config-file extensibility** (D7 refinement — the code-registered set is
  binding now).
- **Per-goal runtime capability resolution** (D4 refinement — the static registry record is
  binding now).
- **Participant-specific timeout/cancel regime** (D5 refinement — turn-worker defaults are
  binding now).
- **Participant-initiated plans / autonomous composition** (amendment 10 — prohibited now).

No code changes happen in the CR4-B thread unless a regression/P0/P1/security issue is
discovered.

---

## 7. Regression lock

- `tests/test_participants.py` (19): registry integrity, fail-closed lookup, metadata-only,
  no-execution-imports, capability authority (P-A15), flag default-off / independence /
  flag-off byte-identity.
- `tests/test_author.py` (14): default `aegis`, never null, delegation attribution, bus
  projection 1:1, replay side-effect-free, plan-surface author-only, artifact manifest
  authorship.
- `tests/test_participant_api.py` (18): 404 flag-off, traversal guard, fail-closed delegation
  (unknown/user/foreign/out-of-record/unresolvable/mismatch/phantom), authoritative
  classification, target/approval, open-gate block, autopilot untouched, `llm.error` path,
  intent success.
- `tests/test_bus.py::test_author_projected_only_when_present`: additive 1:1 projection.
- The CR4-B journey (P1–P6, 46/46), CR4 plan smoke (10/10), CR3 journey (23/23), and CR2
  journey (11/11) must stay green; CR3/CR2/CR4 run under **default flags**.
- `AEGIS_FEATURE_AGENTS` defaults **off**; with it off the workspace is byte-identical to CR4
  (participant endpoints 404, `author` defaults, no chips, no delegation paths).

---

## 8. Sign-off

| Item | Result |
|------|--------|
| Block A — author/provenance/taxonomy (A1–A4) | PASS — test_author.py + test_bus.py |
| Block B — registry/delegation/capability ownership (B1–B6) | PASS — test_participants.py + test_participant_api.py |
| Block C — consent/failure/compatibility/flag-off (C1–C6) | PASS — API tests + journeys |
| Acceptance audit — 12 checkpoints (§4) | PASS |
| Unit suite — `pytest tests -q` green | PASS (263 passed, run 2026-08-10) |
| CR4-B journey — `cr4b_agents_journey.mjs` 46/46 | PASS (run 2026-08-11) |
| CR4 plan smoke — `cr4_plan_smoke.mjs` 10/10 (feature on) | PASS |
| CR3 journey — 23/23 / CR2 journey — 11/11 (default flags) | PASS |
| JS syntax — `node --check` clean | PASS (verified 2026-08-11) |
| Feature gating — participant endpoints 404 with flags off | PASS (verified) |
| Conformance log updated (`26_PLATFORM_ARCHITECTURE.md` §9) | PASS |

**Gate status: RC-APPROVED / CR4-B MULTI-AGENT COLLABORATION LOCKED (2026-08-11).** All check
blocks pass and the CR4-B surface is locked per §5; remaining threads per §6. Environment /
test-hygiene note (retained in the record, not a product failure): the delegation checks run
against a seeded session with the feature flag on; flag-off checks run against a fresh server
with `AEGIS_FEATURE_AGENTS=false`; the workspace binds a persisted session on page load, so
clear `data/sessions` (or restart the server) before a clean journey run.
