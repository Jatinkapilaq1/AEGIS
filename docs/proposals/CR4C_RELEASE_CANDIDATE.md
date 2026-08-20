# CR4-C — Release Candidate Gate (Remediation Workflow)

> **Status: RC-APPROVED / CR4-C REMEDIATION WORKFLOW LOCKED (2026-08-11).** The formal
> acceptance audit passed on all R-A1–R-A12 conformance tests and every §18 gate:
> `pytest tests -q` **299/299**, CR4-C browser journey **19/19** (`cr4c_remediation_journey.mjs`
> P1–P6, run 2026-08-11), CR4-B journey 46/46, CR4 plan smoke 10/10, CR3 journey 23/23 + CR2
> journey 11/11, JS syntax clean (`node --check`), flag-off byte-identical `fix`/`verify`
> (pytest under default settings), proof-only `verified` via real re-scan certificate, exact-match
> Fix-KB provenance, no-second-execution-system invariant, P-A15 capability authority (`fix`
> False / `verify` True), consent inheritance (verify keeps its R3 gate; autopilot untouched),
> render-only board/certificate (D7 — no new REST endpoints), and zero contamination of the
> frozen CR4 planning and CR4-B surfaces beyond the single authorized registry growth. Per §5,
> the accepted CR4-C surface is now **frozen** — only **P0/P1 · security · regression** changes
> are permitted. Companion to `CR4C_Remediation_Workflow.md` (§18 acceptance criteria,
> D1–D8, amendments 1–8, Appendix A/B/C) and the binding
> `docs/specs/remediation_contract_v1.md` (v1.0). This is a **gate**, not a design document —
> every line maps to a verifiable artifact, not an aspiration.
>
> Product Bible refs: `22` §3 (CR4 visible outcome — remediation suggestions + `remediation`
> specialist), `08` Phase 9 (fix-it, prove-it precursor), `10` §1 (golden rule) / §6c
> (replace, don't accumulate) / §6d (capability-release discipline), `14` §7, `24` §7.4 item 10
> (verification is a first-class result; no autonomous action), `19` (artifact authorship),
> `26` §7/§8 (additive rules, extension points). Binding specs:
> `docs/specs/remediation_contract_v1.md` (v1.0, §14 conformance + Appendix A audit index),
> `docs/specs/participant_contract_v1.md` (v1.0, **frozen** — single registry-growth exception
> recorded in `CR4C_Remediation_Workflow.md` Appendix C), `docs/specs/planning_contract_v1.md`
> (v1.0, **frozen** per `CR4_RELEASE_CANDIDATE.md` §5), `docs/specs/event_protocol_v1.md` (v1.0,
> additive-fields rule, registered-not-emitted §3.2), `docs/specs/conversation_contract_v1.md`
> (v1.0, R3 gate).

---

## 0. What this gate is

CR4-C is accepted when the **tracked remediation surface** is exactly the approved contract:
every finding becomes a work-item (`open → in_progress → fixed → verified`) in an additive
`session.data["remediation"]` slice (absent for pre-CR4-C sessions); fix suggestions are
**verbatim** from the Fix KB with LLM text confined to an additive `llm_note` (honest-empty
offline); `verified` is reachable **only** through a real `verify_fixes` re-scan certificate
whose per-item diff shows the finding resolved; a remediation turn is a **normal turn**
(`HANDLERS` + `TurnWorker.submit(..., author=...)`) with no second execution system and no
target mutation; the `remediation` specialist is registered, capability-record enforced,
fail-closed, and inert-until-delegated; consent is inherited not transferred (verify keeps its
R3 gate incl. delegated, autopilot untouched); the frozen CR4 planning surface is untouched;
the CR4-B surface changes only by the one authorized registry growth; the board + certificate
render render-only from existing artifact slices (no new REST endpoints, no new event kinds);
and with `AEGIS_FEATURE_REMEDIATE=false` `fix`/`verify` are byte-identical to today.

Verification is external and repeatable: the unit/contract suites (`tests/test_remediation.py`
28, `tests/test_participants.py` +4, `tests/test_participant_api.py` +3, `tests/test_author.py`
+1 — part of the full 299), the CR4-C browser journey
(`J:\AEGIS\.tmp\e2e\cr4c_remediation_journey.mjs`, P1–P6, 19 checks), and the standing floors
(CR4-B journey 46/46, CR4 plan smoke 10/10, CR3 journey 23/23, CR2 journey 11/11) — CR3/CR2/
CR4-B under **default flags**, CR4 plan smoke and the CR4-C journey with their features on.

---

## 1. Block A — Work-items, provenance, proof

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| A1 | One work-item per finding; exact schema (§2); statuses `open/in_progress/fixed/verified` | `ensure_work_items` (cardinality, `finding_ref`, `template_id`, category, author, refs); work-item set stable across turns (refresh in place, never duplicated) | `test_ensure_work_items_one_per_finding`; `test_one_item_per_finding_across_many_turns`; E2E P3/P4 |
| A2 | State machine exact: `open → in_progress → fixed → verified`; `fixed` is a human-acknowledgment step; forbidden transitions refused; `verified` never demoted | `/fix` acknowledgment turns advance once per turn (`advance_work_status`); `apply_verification` only moves `fixed` items whose per-item result is `resolved: true`; `verified` is terminal | `test_advance_work_status_is_the_single_user_ack_step`; `test_apply_verification_only_fixed_and_resolved`; `test_verified_never_demoted` |
| A3 | Fix-KB provenance exact-match (D3, amendment 3): `steps`/`commands`/`verify`/`summary` verbatim from `FIX_KB[category]`; LLM text confined to additive `llm_note`, honest-empty offline | `generate_fix` returns the KB entry (copies, not references); LLM enrichment is a separate field that never lands in steps/commands | `test_generate_fix_provenance_exact_offline`; `test_generate_fix_llm_text_only_in_note`; `test_generate_fix_returns_kb_copies` |
| A4 | Proof-only `verified` (amendment 4): only a real re-scan certificate with per-item `resolved: true` sets it; `ENGINE_UNAVAILABLE`/failed scan changes nothing | certificate = `verify_fixes` re-scan result diffed per work-item; engine-unavailable cert is honest `FAIL` and no status changes | `test_verify_completed_engine_verifies_fixed_items`; `test_verify_partial_keeps_unresolved_fixed`; `test_verify_unavailable_engine_changes_no_work_item`; `test_unavailable_engine_certificate_is_honest_fail`; E2E P5 |
| A5 | No second execution system (amendment 1): remediation rides `HANDLERS` + `TurnWorker.submit`; no thread/engine/scheduler/`commands[]` execution | helpers and handlers are source-scanned for banned execution machinery; `verify` reuses the existing `verify_fixes`/`run_nuclei` path (same whole-session re-scan, per-item diff only) | `test_remediation_helpers_have_no_execution_machinery`; `test_verify_remediated_reuses_the_existing_verify_fixes` |

---

## 2. Block B — Session schema, attribution, participant

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| B1 | Additive session schema (§10, amendment 8): `session.data["remediation"]` absent until the first remediation turn; existing sessions load unchanged; durable via the session JSON | slice written only by `fix`/`verify` on the normal turn path; `Registry.persist(sid)` (additive method on `Registry`; module-level `persist` pre-existing) writes the JSON | `test_slice_absent_until_remediation_turn`; `test_to_dict_from_dict_round_trips_slice`; `test_registry_persist_durable_write`; `test_persist_unknown_sid_is_noop` |
| B2 | Attribution (amendment 6): work-items, `remediation_board` artifact, and certificate carry the producing turn's `author` (default `aegis`; `remediation` when delegated) | author threaded through `worker.submit(..., author=...)` → manifest + slice | `test_author.py::test_remediation_work_items_stamped_with_producing_author`; E2E P3 (manifest author) |
| B3 | `remediation` participant (D5, Appendix C): registered specialist with `fix`+`verify`; fail-closed lookup; capability-record enforced; inert-until-delegated; hidden when the flag is off | registry record additive to the CR4-B set (the one authorized change); server strips the record with `AEGIS_FEATURE_REMEDIATE` off; delegation via the existing CR4-B path | `test_participants.py::test_remediation_specialist_registered_with_fix_verify`, `test_remediation_flag_defaults_off_and_independent`, `test_remediation_flag_never_touches_autopilot_prefs`; `test_participant_api.py::test_remediation_participant_hidden_when_flag_off`, `test_remediation_participant_visible_with_flag_on`, `test_remediation_delegation_runs_through_existing_path`, `test_delegate_unknown_session_traversal_guard` |
| B4 | Capability authority (P-A15): `fix` stays `target_changing: False`, `verify` stays `target_changing: True`; capability records byte-identical across the flag | authoritative registry classification; no provider registration relaxes either | `test_participants.py::test_remediation_capabilities_keep_authoritative_classification`; `test_remediation.py::test_fix_is_not_target_changing_and_verify_is`; E2E P1 (record identity off vs on + classification) |

---

## 3. Block C — Consent, honesty, compatibility, flag-off

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| C1 | Consent inherited not transferred (§7, amendment 5): suggestion generation non-target-changing (no gate); `verify` keeps its R3 gate incl. delegated (P-A7); no participant authorizes anything | verify rides the existing open-gate consent; delegation never creates/widens/carries consent | `test_fix_is_not_target_changing_and_verify_is`; CR4-B P-A7 tests (unchanged); E2E P1/P6 (no controls, no new consent acts) |
| C2 | Autopilot bounds unchanged (D8): no remediation path reads/writes `plan.autopilot` / `prefs.autopilot`; no plan activity authorized | handlers touch only the remediation slice; turn leaves `data["plan"]` absent | `test_remediation_turns_never_touch_autopilot`; `test_participants.py::test_remediation_flag_never_touches_autopilot_prefs` |
| C3 | Failure honesty (§8): re-scan failure distinguished `ENGINE_UNAVAILABLE` vs `ENGINE_COMPLETED`; failed scan updates no work-item; no new timeout/cancel regime | honest `FAIL - re-scan could not run (engine unavailable)` certificate; existing turn semantics | `test_unavailable_engine_certificate_is_honest_fail`; `test_verify_unavailable_engine_changes_no_work_item`; E2E P5 |
| C4 | Compatibility (§9, amendment 7): CR4 planning untouched (T17 green); CR4-B frozen except the recorded registry growth; no new REST endpoints; no new event kinds; board render-only (D7) | content-based scan of the frozen files; `test_no_remediation_endpoint_registered`; board derived from `remediation_board` artifact | `test_plan_module_has_no_remediation_coupling`; `test_no_remediation_endpoint_registered`; CR4 plan smoke 10/10; CR4-B journey 46/46 |
| C5 | Security boundary (§11): no target mutation / privilege escalation / credentials / remediation execution; fix commands inert text; render-only board with text + status labels (a11y, §12) | `verified` proof-only + exact-match locks; board/certificate are text + status labels, zero controls (no buttons/inputs/selects) | `test_board_payload_is_render_only`; `test_board_artifact_rides_the_turn`; E2E P6 (zero controls + status labels) |
| C6 | Flag-off byte-identical (§13, amendment 7): `AEGIS_FEATURE_REMEDIATE=false` → pre-CR4-C `fix`/`verify` (no slice, no board artifact, no `author`/engine/result fields on the cert, deterministic across calls); full floor green under default flags | handlers skip all remediation reads/writes with the flag off; panel hidden; `remediation` record inert; capability records unchanged | `test_flag_off_fix_leaves_no_remediation_trace`; `test_flag_off_verify_keeps_pre_cr4_c_shape`; `test_flag_off_fix_is_deterministic_across_calls`; E2E P1 (off-phase, no board, clean page); CR4-B 46/46 + CR4 10/10 + CR3 23/23 + CR2 11/11 |

---

## 4. Acceptance audit — evidence (2026-08-11)

| # | Checkpoint | Evidence | Result |
|---|-----------|----------|--------|
| 1 | R-A1 — schema + state machine | `tests/test_remediation.py` (schema/ack-step/verification/never-demote) | PASS |
| 2 | R-A2 — additive session schema + persistence | `test_slice_absent_until_remediation_turn`, round-trip, durable write | PASS |
| 3 | R-A3 — exact-match provenance | `test_generate_fix_provenance_exact_offline`, `test_generate_fix_llm_text_only_in_note`, `test_generate_fix_returns_kb_copies` | PASS |
| 4 | R-A4 — proof-only `verified` | completed/partial/unavailable-engine turn tests + `test_apply_verification_only_fixed_and_resolved` | PASS |
| 5 | R-A5 — no second execution system | source scan + verify-reuse test | PASS |
| 6 | R-A6 — `remediation` participant | participants (4) + participant_api (3) + author (1) CR4-C tests; E2E P1 (inert flag-off) | PASS |
| 7 | R-A7 — consent | `test_fix_is_not_target_changing_and_verify_is`, `test_remediation_turns_never_touch_autopilot` | PASS |
| 8 | R-A8 — failure honesty | unavailable-engine cert + no-change tests; E2E P5 | PASS |
| 9 | R-A9 — compatibility | `test_plan_module_has_no_remediation_coupling`, `test_no_remediation_endpoint_registered`; CR4 10/10 + CR4-B 46/46 | PASS |
| 10 | R-A10 — security boundary + render-only board | `test_board_payload_is_render_only`, `test_board_artifact_rides_the_turn`; E2E P6 | PASS |
| 11 | R-A11 — bounds/offline | `test_one_item_per_finding_across_many_turns`; no new deps; `llm_note` honest-empty offline | PASS |
| 12 | R-A12 — flag-off | `test_flag_off_*` (byte-identical `fix`/`verify`, deterministic, no trace) + E2E P1 off-phase | PASS |
| 13 | Suite — §18 | `pytest tests -q` **299/299** (12.65s, run 2026-08-11); `node --check` clean (all `static/js/*.js` + all `.tmp/e2e/*.mjs`); CR4-B 46/46, CR4 10/10, CR3 23/23, CR2 11/11; docs updated (`08`/`22`/`26`) | PASS |
| 14 | E2E journey P1–P6 | `cr4c_remediation_journey.mjs` **19/19** (run 2026-08-11); result JSON `J:\AEGIS\.tmp\e2e\cr4c_remediation_journey_result.json`; screenshot `shots/cr4c_remediation_journey.png` | PASS |

---

## 5. Freeze rules (post-approval)

Once this gate is `RC-APPROVED`, the accepted CR4-C surface — the additive
`session.data["remediation"]` slice and work-item state machine, the exact-match Fix-KB
provenance rule, proof-only `verified`, the evolved `fix`/`verify` handlers, the `remediation`
participant record (already the one approved CR4-B registry growth), the `remediation_board`
artifact, and the board + certificate frontend — is **frozen**. The only changes permitted are:

- **P0/P1** defect fixes;
- **Security** fixes;
- **Regression fixes** — anything covered by the regression lock (§7) or a red row in
  Blocks A–C.

Everything else — cosmetic improvements and new flows — defers to the remaining threads (§6).
The CR4 planning surface stays frozen per `CR4_RELEASE_CANDIDATE.md` §5 and the CR4-B surface
per `CR4B_RELEASE_CANDIDATE.md` §5.

**Approved additive seams (recorded per freeze rules, no frozen behavior changed):** the
`Registry.persist(sid)` method + its docstring on `aegis/web/driver.py` (an additive method on
the pre-existing `Registry` class; the module-level `persist` and every existing method are
unchanged) — the durable write for the additive slice. The journey's P1 off-phase runs with
`AEGIS_FEATURE_PLAN=on` solely so `/api/capabilities` exposes `target_changing` (the endpoint
strips the field when PLAN is off — a pre-existing CR4 T15 rule); the byte-identical flag-off
claim itself is locked by the pytest `test_flag_off_*` tests under **default** settings plus the
default-flag floors.

## 6. Remaining threads (explicitly untouched by this acceptance)

The accepted scope is the tracked remediation workflow precursor only. The following stay open
and are **not** part of this lock:

- **Phase 9 full remediation scope** (D8): the "30-minute fix" prioritized checklist,
  Jira/Slack/team-assignment integrations, dashboard changes, gate-config-as-data (D-14).
- **Auto-remediation / target mutation** — explicitly out of scope forever for CR4-C
  (`CR4C_Remediation_Workflow.md` §5.10/§20; `24` §7.4 item 10).
- **Plan-step specialist attribution** (CR4-B D2 deferral) and **participant config-file
  extensibility** (CR4-B D7 refinement) — still open CR4-B threads.

No code changes happen in the CR4-C thread unless a regression/P0/P1/security issue is
discovered.

---

## 7. Regression lock

- `tests/test_remediation.py` (28): work-item schema/cardinality, ack-step state machine,
  proof-only verification (completed/partial/unavailable), exact-match provenance, no
  execution machinery, verify-reuse, consent + autopilot bounds, honest failure, compatibility
  (plan untouched, no new endpoints), render-only board, per-finding bounds, flag-off
  byte-identity.
- `tests/test_participants.py` (CR4-C +4): `remediation` registered, P-A15 classification,
  flag default-off/independence, autopilot untouched.
- `tests/test_participant_api.py` (CR4-C +3): inert flag-off (hidden + 404 + delegate denied),
  visible flag-on, delegation via the existing attributed path; existing fail-closed/traversal
  guards still green.
- `tests/test_author.py` (CR4-C +1): work-items stamped with the producing `author`.
- The CR4-C journey (P1–P6, 19/19), CR4-B journey (46/46), CR4 plan smoke (10/10), CR3 journey
  (23/23), and CR2 journey (11/11) must stay green; CR3/CR2/CR4-B run under **default flags**.
- `AEGIS_FEATURE_REMEDIATE` defaults **off**; with it off `fix`/`verify` are byte-identical to
  the pre-CR4-C surface (no slice, no board, no cert fields added, deterministic across calls).

---

## 8. Sign-off

| Item | Result |
|------|--------|
| Block A — work-items/provenance/proof (A1–A5) | PASS — test_remediation.py R-A1/R-A3/R-A4/R-A5 |
| Block B — schema/attribution/participant (B1–B4) | PASS — R-A2/R-A6 + test_author.py |
| Block C — consent/honesty/compat/flag-off (C1–C6) | PASS — R-A7/R-A8/R-A9/R-A10/R-A11/R-A12 |
| Acceptance audit — 14 checkpoints (§4) | PASS |
| Unit suite — `pytest tests -q` green | PASS (299 passed, run 2026-08-11) |
| CR4-C journey — `cr4c_remediation_journey.mjs` 19/19 | PASS (run 2026-08-11) |
| CR4-B journey — 46/46 / CR4 plan smoke — 10/10 | PASS |
| CR3 journey — 23/23 / CR2 journey — 11/11 (default flags) | PASS |
| JS syntax — `node --check` clean | PASS (verified 2026-08-11) |
| Feature gating — panel hidden + `remediation` record inert flag-off | PASS (E2E P1 + participant_api) |
| Conformance log updated (`26_PLATFORM_ARCHITECTURE.md` §9) | PASS |

**Gate status: RC-APPROVED / CR4-C REMEDIATION WORKFLOW LOCKED (2026-08-11).** All check blocks
pass and the CR4-C surface is locked per §5; remaining threads per §6. Environment/test-hygiene
note (retained in the record, not a product failure): the journey runs the flag-off and flag-on
phases **sequentially** against one seeded session (`cr4crem`) with a server restart and a
cleaned artifact registry between phases — the `/api/context` resolver binds the workspace to
the latest session and each uvicorn process owns an in-memory artifact registry persisted to a
shared data dir, so simultaneous servers would shadow the session binding and clobber artifact
state. Clear `data/sessions` + `data/artifacts` (or restart the server) before a clean journey
run.
