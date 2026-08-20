# CR4-C — Remediation Workflow

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved. **Proposal only — no code and no companion spec are written by this document.**
>
> Product Bible refs: `22` §3 (CR4 visible outcome — automated remediation suggestions,
> specialists incl. **remediation**), `08` Phase 9 (remediation workflow: fix-it, prove-it),
> `10` §1 (golden rule) / §6 (review gate) / §6a (Apple Rule) / §6b (proposal template) /
> §6c (replace, don't accumulate) / §6d (capability-release discipline), `14` §7
> (participant = identity + role + tool access on one thread), `24` §7.4 item 10 (never
> autonomous action without consent; verification is a first-class result),
> `19` (artifacts — author on the manifest), `26` §7/§8 (additive-only rules; capability
> registry and turn worker are the composition seams).
> Binding protocols: `docs/specs/event_protocol_v1.md` (v1.0 — additive-fields rule §1,
> registered-not-emitted §3.2), `docs/specs/conversation_contract_v1.md` (v1.0 — R3 gate,
> response contract), `docs/specs/planning_contract_v1.md` (v1.0, **frozen** per
> `CR4_RELEASE_CANDIDATE.md` §5), `docs/specs/participant_contract_v1.md` (v1.0, **frozen**
> per `CR4B_RELEASE_CANDIDATE.md` §5 — except the participants registry growth this proposal
> authorizes, Appendix C). Companion spec created by this proposal at approval time:
> `docs/specs/remediation_contract_v1.md` (not yet written).
> Grounding: research brief `docs/research/CR4C_Remediation_Research_Brief.md` (2026-08-11) —
> the fix-it → prove-it loop already exists on the normal turn path (`aegis.fixes`,
> `fix`/`verify` capabilities, `fix_plan`/`verification_certificate` artifacts); CR4-C adds
> per-finding tracked state, Fix-KB provenance, work-item-scoped verification, a
> `remediation` specialist participant, and a board UI — **suggestions only, no target
> mutation**.
> Predecessors: CR1 (approved, implemented, verified), CR2 (RC-APPROVED / STATUS LOCKED),
> CR3 (RC-APPROVED / STATUS LOCKED), CR4 planning (RC-APPROVED / CR4 PLANNING STATUS LOCKED
> 2026-08-09), CR4-B multi-agent (RC-APPROVED / CR4-B MULTI-AGENT COLLABORATION LOCKED
> 2026-08-11 — this proposal preserves both freeze boundaries, Appendix C).

---

## Review Gate Record (2026-08-11)

**Status: PROPOSAL-APPROVED FOR CONTRACT DRAFTING.** The review gate (§6, step 3) passed with
D1–D8 resolved (below), the six research-brief gaps affirmed, and the CR4-B boundary
checkpoints affirmed (Option A — tracked workflow, suggestions only, zero target mutation).
This approval authorizes drafting the companion contract
`docs/specs/remediation_contract_v1.md` and **nothing else** — no implementation. The
companion spec is **not** approved until its own contract audit (Appendix B of this proposal,
§3.3 of the spec) passes with **0 gaps / 0 blockers**; implementation remains blocked until
explicit implementation authorization.

**Review-gate evaluation — the six gaps and the CR4-B boundaries:**

| Review checkpoint | Proposal answer |
|---|---|
| Gap 1 — Per-finding remediation state | §5.1 (D1): `session.data["remediation"]` work-items; lifecycle open → in_progress → fixed → verified |
| Gap 2 — Work-item-scoped verification | §5.4 (D4): same re-scan, per-work-item diff; certificate drives status |
| Gap 3 — Strict KB provenance | §5.3 (D3): steps/commands verbatim from `FIX_KB`; `llm_note` additive honest-empty prose |
| Gap 4 — `remediation` participant integration | §5.5 (D5): registry growth, capability-record enforced, CR4-B author threading |
| Gap 5 — Remediation/certificate UI | §5.9 (D7): additive `remediation.js` board + certificate view, flag-gated |
| Gap 6 — Auditable remediation trail | §5.1/§5.8 (D1/D7): replayable slice + `remediation_board` artifact; no new event kinds |
| Boundary — No second execution system | amendment 1; §5.0 |
| Boundary — No automatic target mutation | amendment 2; §5.10 |
| Boundary — `target_changing` remains capability-registry authority | §5.2/§5.4, §18 (P-A15 preserved; `fix` False / `verify` True) |
| Boundary — KB suggestions have exact provenance | amendment 3; §5.3 |
| Boundary — `verified` means proof, not attempted remediation | amendment 4; §5.4 |
| Boundary — Existing consent/security gates remain authoritative | amendment 5 (R3 gate incl. delegated P-A7; no autopilot) |
| Boundary — CR4-B author/participant provenance intact | amendment 6; §5.8 |
| Boundary — CR4/CR4-B regression floors remain mandatory | amendment 7; §18, Appendix C |
| Boundary — Auto-remediation stays out of scope | §5.10, §20 (Option C rejected) |

**D1–D8 resolutions (approved):**

| Decision | Resolution |
|---|---|
| **D1** State location | **Approved as proposed:** `session.data["remediation"]` additive slice (per-finding work-items); absent/empty for pre-CR4-C sessions. |
| **D2** Capability surface | **Approved as proposed:** evolve existing `fix` / `verify` (add tracking + provenance); **no** parallel `remediate`/`verify-item` intents (replace, don't accumulate, `10` §6c). |
| **D3** Fix-KB provenance | **Approved as proposed:** steps/commands **verbatim** from `FIX_KB`; LLM output is additive `llm_note` prose only, honest-empty offline — never merged into steps/commands. |
| **D4** Verify scope | **Approved as proposed:** same whole-session re-scan, diffed **per work-item** (no new engine); certificate carries per-item result and drives the status transition. |
| **D5** Participant | **Approved as proposed:** register `remediation` specialist (role `specialist`, capabilities `fix` + `verify`); attribution via CR4-B author threading. |
| **D6** Feature flag | **Approved as proposed:** dedicated `AEGIS_FEATURE_REMEDIATE` (default off), independent of `AEGIS_FEATURE_AGENTS`/`AEGIS_FEATURE_PLAN`. |
| **D7** Board surface | **Approved as proposed:** remediation board derived **render-only** (a `remediation_board` artifact); no new REST endpoint for state. |
| **D8** 30-minute checklist + D-14 | **Approved as proposed:** **defer** to full Phase 9 scope; CR4-C ships the tracked workflow precursor only. |

**Explicitly not approved here:** implementation, the companion contract, and any change to
CR3/CR4/CR4-B frozen surfaces beyond the participants-registry growth in D5 (Appendix C).

**Contract audit (Appendix B) — result:** run against the companion spec at its draft; every
point (1–12) was explicitly answered in `docs/specs/remediation_contract_v1.md` §2–§13 and
locked by R-A1–R-A12 (§14). **Audit passed — 0 gaps / 0 blockers (2026-08-11)**; the spec is
**approved for implementation** and implementation is **authorized** (Appendix A of the
spec).

---

## 0. Binding amendments (approved with the proposal)

1. **No second execution system.** A remediation turn is a normal turn: `HANDLERS[name]`
   → `TurnWorker.submit(..., author=...)`. No participant thread, engine, scheduler, separate
   queue, or new transport.
2. **Suggestions never mutate the target.** Fix steps and commands are advisory — applied by
   the human. The only live target act in CR4-C is `verify` (re-scan), which keeps its R3
   consent gate exactly as today.
3. **Fix-KB provenance (exact-match rule).** Suggested `steps[]`/`commands[]` come verbatim
   from the KB entry for the classified category; LLM enrichment is additive `llm_note` prose
   only (honest-empty when offline); no LLM text ever lands in steps/commands. Uncategorized
   findings map to `generic` and stay honest (never fabricated).
4. **`verified` is proof-only.** A work-item may transition to `verified` **only** via a
   certificate produced by a real `verify_fixes` re-scan whose per-item diff shows the
   finding resolved. No manual, conversational, or LLM status fabrication.
5. **Consent inherited.** No participant authorizes anything. Suggestion/plan generation is
   non-target-changing (no gate); `verify` is target-changing (R3 gate unchanged, incl. when
   delegated, per CR4-B P-A7). `plan.autopilot` / `prefs.autopilot` are never read or written
   (CR4-B D8 preserved).
6. **Attribution (CR4-B).** Work-item writes, plan artifacts, and certificates carry the
   producing turn's `author` (default `aegis`); a delegated `remediation` turn attributes to
   that participant. Provenance tiers and the golden rule are unchanged.
7. **Compatibility.** The CR4 planning surface is untouched (D2 preserved, T17 green). The
   CR4-B surface is untouched except the participants registry grows by one `remediation`
   specialist — the approved proposal change the CR4-B contract anticipates (Appendix C).
   With `AEGIS_FEATURE_REMEDIATE=false`, `fix`/`verify` behave byte-identically to today.
8. **Additive session schema.** `session.data["remediation"]` is optional and additive; all
   existing session records load unchanged; events stay `aegis.events.v1` with additive
   fields only.

---

## 1. Capability Name

**Remediation Workflow** (CR4-C) — tracked, attributable fix-it → prove-it as a product.

## 2. Purpose

Turn the existing stateless fix→verify loop into a per-finding remediation workflow: every
finding becomes a tracked work-item (open → in progress → fixed → verified), fix suggestions
are locked to the fix KB (exact-match, honest), verification is the only proof of
"verified", a `remediation` specialist owns the loop, and the board + certificate are
first-class in the workspace — while **no participant or intent ever mutates the target**.

## 3. User Value

- **Know what to fix and what's done.** Each finding has a status and a plan; the board
  answers "what's still open?" at a glance.
- **Trust the suggestions.** Steps/commands come verbatim from the KB; nothing fabricated,
  no invented commands.
- **Prove it.** "Fixed" is only ever proven by a real re-scan certificate (PASS/PARTIAL/FAIL
  per work-item) — the `24` §7.4 item 10 "acts and verifies while staying honest" promise.
- **Accountable.** Remediation is attributable to the participant that produced it (CR4-B
  author), without any widening of consent or a second execution system.

## 4. Current Architecture

- `aegis/fixes/__init__.py`: static `FIX_KB` (13 categories), `generate_fix` (KB + optional
  LLM note), `verify_fixes` (live re-scan → before/after diff), `certificate`
  (PASS/PARTIAL/FAIL).
- `aegis/commands/handlers.py`: `handle_fix` (fix_plan artifact, suggestions only),
  `handle_verify` (verification_certificate artifact, live re-scan). Both author-aware
  (CR4-B).
- Capability registry: `fix` (generate, target_changing **False**), `verify` (verify,
  target_changing **True**).
- Artifacts: `fix_plan` (render `fix_plan`), `verification_certificate` (render
  `certificate`) registered; no dedicated frontend renderers (generic artifact open today).
- Participants: `recon` / `analysis` / `compliance`; **no `remediation`**.
- `agent.py` CLI assessment uses the same fixes module.
- No per-finding state anywhere; `/verify` is whole-session only.

## 5. Proposed Architecture — the remediation surface

### 5.0 The architectural questions — index

| # | Question | Answer section |
|---|---|---|
| Q1 | Where does remediation state live? | §5.1 (D1) |
| Q2 | Capability surface: evolve or add? | §5.2 (D2) |
| Q3 | Fix-KB provenance rule | §5.3 (D3) |
| Q4 | Verification scope + certificate | §5.4 (D4) |
| Q5 | The `remediation` participant | §5.5 (D5) |
| Q6 | Consent under remediation | §5.6 (amendment 5) |
| Q7 | Failure/timeout/interrupt | §5.7 |
| Q8 | Events and data with `author` | §5.8 (amendment 6) |
| Q9 | Frontend: board + certificate | §5.9 (D7) |
| Q10 | What CR4-C deliberately does NOT do | §5.10 |

### 5.1 Q1 — State location (D1)

Additive `session.data["remediation"]` slice:

```
{
  "version": 1,
  "items": [
    {
      "finding_ref": "finding:cr4c:0", "name", "severity", "category",
      "status": "open" | "in_progress" | "fixed" | "verified",
      "plan_ref": "artifact:<sid>:fix_plan:v1",
      "verify_ref": "artifact:<sid>:verification_certificate:v1",
      "author": "<participant id>",
      "updated": "<ts>"
    }
  ]
}
```

- Created on the first remediation turn; absent for pre-CR4-C sessions (loads unchanged).
- Status machine: `open → in_progress → fixed → verified`; `fixed` is a human-action
  acknowledgment, `verified` is **certificate-driven only** (amendment 4).
- This is a replayable slice of existing events/artifacts — render-only reads derive the
  board; the slice itself is written by the fix/verify handlers (additive).

### 5.2 Q2 — Capability surface (D2)

Evolve the existing intents; **no parallel intents**:

- `fix` — unchanged output, plus: creates/refreshes the work-items from `session.data`
  findings and produces the `fix_plan` artifact under the exact-match rule (D3). Still
  `target_changing: False`.
- `verify` — unchanged re-scan; now diffs per work-item, updates each item's status
  (fully_resolved → `verified`; partial → stays `fixed` with remaining findings listed),
  and emits the certificate. Still `target_changing: True`, R3-gated.

Flag-off (amendment 7): both handlers branch on `AEGIS_FEATURE_REMEDIATE` and skip all
tracking writes/reads when off — byte-identical to today.

### 5.3 Q3 — Fix-KB provenance (D3)

- `generate_fix` returns `steps`/`commands` **verbatim** from `FIX_KB[category]`.
- LLM `llm_note` is a separate additive field (honest-empty when offline/disabled); it never
  populates steps/commands.
- Unit lock: a test asserts that across the KB and any LLM note, steps/commands equal the KB
  entry exactly and no LLM text appears in them (amendment 3).

### 5.4 Q4 — Verification scope + certificate (D4)

- `verify_fixes(target, before_ids)` unchanged at the engine level (same `run_nuclei`
  re-scan, same `ENGINE_UNAVAILABLE` honesty path).
- Work-item mapping by `template_id`: certificate gains a per-item result
  (`{template_id, resolved: bool}`) so each work-item's `verified` transition is provable.
- No new engine, no per-item targeted scan, no new network behavior.

### 5.5 Q5 — The `remediation` participant (D5)

- Register `remediation` (`role: specialist`, `label: "Remediation"`, capabilities
  `["fix", "verify"]`) in `aegis/participants/__init__.py` — the approved growth of the
  CR4-B starter set this proposal authorizes (Appendix C).
- Delegation works exactly as CR4-B: `/delegate remediation <goal>` or
  `POST /api/participants/remediation/delegate`, capability-record enforced, author
  threading, P-A7/P-A15 applied to `verify`.
- The participant is inert until delegated (CR4-B amendment 10).

### 5.6 Q6 — Consent under remediation

- Suggestion/plan generation (`fix`): non-target-changing, no gate — same as today.
- `verify`: target-changing → R3 open-gate consent, unchanged, including when delegated
  (CR4-B P-A7).
- No participant authorizes anything; no consent transfer; autopilot bounds unchanged
  (amendment 5; CR4-B D8).

### 5.7 Q7 — Failure/timeout/interrupt

- Reuses existing turn semantics: same queue, same R3/R6 checks, `llm.error` for LLM
  enrichment failure, `ENGINE_UNAVAILABLE` for a failed re-scan (CR2 honesty matrix), honest
  empty states. No new timeout/cancel regime (CR4-B D5 preserved).

### 5.8 Q8 — Events and data with `author`

- Work-item activity rides existing kinds (`user.message` → `intent.recognized` →
  `ai.response` → `artifact.created`) with CR4-B `author` threading.
- Artifacts: `fix_plan` (exists), `verification_certificate` (exists), new
  `remediation_board` (render `remediation`) derived from the slice for replay/audit.
- No new event kinds this release (registered-not-emitted, protocol §3.2) — no new producer
  exists for a dedicated remediation taxonomy.

### 5.9 Q9 — Frontend: board + certificate (D7)

- Additive `remediation.js` ES module + panel (flag-gated): per-finding status list with
  plan/certificate refs; certificate view for `verification_certificate`
  (PASS/PARTIAL/FAIL front-and-center); render-only, derived from existing store slices.
- Default render unchanged; author chips as per CR4-B.

### 5.10 Q10 — What CR4-C deliberately does NOT do

- **No target mutation** — no AEGIS-applied fixes, ever (amendment 2; `24` §7.4 item 10).
- No Jira/Slack/team-assignment/comment integrations (Phase 9 full scope).
- No "30-minute fix" prioritized checklist, no dashboard changes (D8).
- No gate-config-as-data (D-14; Phase 9 debt, separate).
- No changes to the CR4 planning surface (D2), compliance, report generators, engines,
  transports, auth/RBAC, or the event taxonomy beyond additive fields.
- No new REST endpoints for board state (render-only derivation, D7).

### 5.11 Design decisions (resolved at the review gate)

D1–D8 are **resolved** in the Review Gate Record above (2026-08-11), all approved as
proposed. Any future deviation from a resolution requires a new proposal approval.

---

## 6. Files Added

- `docs/research/CR4C_Remediation_Research_Brief.md` (written, this session).
- `docs/specs/remediation_contract_v1.md` (companion spec — **after** proposal approval).
- `aegis/web/static/js/remediation.js` (board + certificate view, additive ES module).
- `tests/test_remediation.py` (state machine, provenance, certificate-driven status).
- `.tmp/e2e/cr4c_remediation_journey.mjs` (E2E P1–P6).
- `docs/proposals/CR4C_RELEASE_CANDIDATE.md` (acceptance/RC record, after implementation).

## 7. Files Modified

- `aegis/participants/__init__.py` (add `remediation` specialist — the one authorized
  CR4-B-surface change, D5/Appendix C).
- `aegis/fixes/__init__.py` (provenance-exact output shape; per-item certificate diff;
  honest-empty `llm_note`).
- `aegis/commands/handlers.py` (`handle_fix`/`handle_verify` — additive tracking, flag-gated).
- `aegis/web/server.py` (strip remediation surface when `AEGIS_FEATURE_REMEDIATE` off;
  additive).
- `aegis/artifacts/__init__.py` (register `remediation_board` type + renderer meta).
- `aegis/web/static/js/main.js` / `store.js` (flag-gated board wiring, additive).
- `aegis/web/static/js/renderer.js` (certificate/board rendering, additive).
- `config/` (settings: `FEATURE_REMEDIATE`), `docs/product/08`/`22`/`26` (status refresh).

## 8. Files Unchanged

- `aegis/conversation/plan.py`, plan API, `plan.*` events, `data["plan"]` — frozen (D2).
- `aegis/intel/` engines/scanner (verify reuses them, no changes).
- `aegis/conversation/__init__.py` (`TurnWorker`), `aegis/web/bus.py`, `aegis/web/driver.py`.
- `aegis/reporting/*`, `aegis/compliance/*`, `aegis/context/*`, `aegis/execution/*`.
- CR2/CR3 surfaces; `data/sessions/{sid}.json` schema (additive only).

## 9. API Changes

- **No new REST endpoints.** `fix`/`verify` ride the conversation; the board is render-only
  from existing store slices (D7). `/api/participants/{id}/delegate` already serves
  `remediation` once registered (CR4-B).
- Participant capabilities list and `/api/capabilities` gain `remediation`-related entries
  only with the flag on.

## 10. Database Changes

- None. `session.data["remediation"]` is an additive optional slice (amendment 8); artifacts
  are append-only and versioned as today.

## 11. Migration Strategy

- No migration. Flag defaults off; existing sessions load with no remediation slice;
  `fix_plan`/`verification_certificate` artifacts byte-unchanged. On flag-on, the first fix/
  verify turn populates the slice from the session's existing findings.

## 12. Rollback Strategy

- Config change: `AEGIS_FEATURE_REMEDIATE=false` → exact pre-CR4-C `fix`/`verify` behavior
  (amendment 7). Lossless: CR4-C only adds a defaulted slice and gated additive surfaces.
- The `remediation` participant record is additive to the registry; with the flag off the
  participant surface is inert (CR4-B flag-off guarantee holds for it).

## 13. Feature Flags

- `AEGIS_FEATURE_REMEDIATE` (default **off**), independent of `AEGIS_FEATURE_AGENTS`/
  `AEGIS_FEATURE_PLAN`. Gates: remediation panel/board, `remediation` participant record,
  tracking writes in fix/verify, `remediation_board` artifact, certificate per-item view.
- Default-flags regression floor must stay green (263 + additions; CR4 10/10, CR3 23/23,
  CR2 11/11).

## 14. Performance Impact

- Work-item diff is O(findings) per turn; board is render-only from existing slices. The
  re-scan dominates `verify` exactly as today. No new network/egress beyond the existing
  scan path. Author threading remains O(1) (CR4-B §12).

## 15. Accessibility Impact

- Board and certificate are text + status labels, never color-only (`13`); keyboard
  navigable; respects `12`/`prefers-reduced-motion`. Same standards as CR4-B author chips.

## 16. Security Impact

- **No new attack surface:** no new endpoints, no new engines, no credential handling, no
  privilege escalation, no target mutation (amendment 2). `verify` remains the only
  target-changing capability and keeps its R3 gate (incl. delegated, P-A7). Fix commands are
  text suggestions displayed to the user — rendered inert, never executed by the platform
  (mirror the existing `fix_plan` handling). Provenance-exact suggestions prevent injected/
  fabricated remediation text (amendment 3).

## 17. Testing Strategy

- **Unit/contract (`test_remediation.py`):** work-item state machine (open → in_progress →
  fixed → verified; forbidden transitions); `verified` only via a real certificate (amendment
  4); exact-match provenance (steps/commands == KB entry; no LLM text in them); honest-empty
  `llm_note` offline; additive slice absent/empty for pre-CR4-C sessions; flag-off
  byte-identical `fix`/`verify`.
- **Participants (`test_participants.py` extension):** `remediation` registered, capability
  record enforced, fail-closed lookup, P-A15 classification (`fix` False / `verify` True).
- **API:** delegate to `remediation` (author threading, out-of-record denial, verify R3 gate
  when delegated); `/api/capabilities` flag-on/off.
- **Bus/author:** work-item events carry the producing `author`; replay side-effect-free.
- **E2E (`cr4c_remediation_journey.mjs`):** P1 flag-off byte-identical fix/verify; P2 `/fix`
  creates the board + plan (KB-provenance); P3 board status transitions; P4 `/verify` →
  certificate → `verified`; P5 `/delegate remediation ...` attribution + consent; P6 flag-on
  regression + hygiene. Re-run full floor: pytest (263 + additions), CR4 plan 10/10, CR3
  23/23, CR2 11/11 under default flags, `node --check` clean.

## 18. Acceptance Criteria (CR4-C gates)

- [ ] **State:** per-finding work-items with lifecycle `open → in_progress → fixed →
  verified`; additive session slice; absent/empty for pre-CR4-C sessions (amendment 8).
- [ ] **KB provenance:** steps/commands verbatim from `FIX_KB`; `llm_note` additive
  honest-empty prose only; unit-locked (amendment 3).
- [ ] **Proof-only `verified`:** transitions to `verified` only via a real re-scan
  certificate; no fabrication (amendment 4).
- [ ] **No second execution system:** fix/verify ride the existing turn path; no new
  engine/scheduler/transport (amendment 1).
- [ ] **Consent:** `verify` keeps its R3 gate (incl. delegated, P-A7); suggestion generation
  non-target-changing; no participant authorizes anything; autopilot untouched (amendment 5).
- [ ] **Participant:** `remediation` registered and capability-record enforced; attribution
  via CR4-B author threading (D5, amendment 6).
- [ ] **Compatibility:** CR4 planning untouched (T17 green); CR4-B frozen except the
  authorized registry growth; `fix_plan`/`verification_certificate` byte-unchanged with the
  flag off (amendment 7, Appendix C).
- [ ] **Flag-off:** `AEGIS_FEATURE_REMEDIATE=false` → pre-CR4-C fix/verify byte-identical;
  full floor green under default flags.
- [ ] **Suite:** `pytest` green; `cr4c_remediation_journey` green; `node --check` clean;
  docs updated (`08`/`22`/`26`); conformance log records CR4-C status; CR4/CR4-B freeze
  intact (Appendix C).

## 19. Risks

| Risk | Mitigation |
|---|---|
| Status drift / fabrication ("fixed" claimed without proof) | Amendment 4: `verified` only via certificate; unit-locked transitions |
| LLM invents remediation steps/commands | Amendment 3: exact-match provenance; LLM is additive prose only; unit-locked |
| Scope creep toward auto-remediation / target mutation | Amendment 2 + §5.10; every proposal boundary since CR4 planning §22 re-asserts it |
| CR4-B/CR4 freeze violations | Appendix C: the single authorized change (participants registry growth) is recorded; everything else additive/gated |
| Flag-off regression of fix/verify | Amendment 7 + E2E P1 + full floor under default flags |
| Duplicate fix/verify flows | D2: evolve existing intents (replace, don't accumulate, `10` §6c) |

## 20. Alternatives Considered

- **New `remediate`/`verify-item` intents parallel to fix/verify** — duplicates the flow.
  Rejected (D2; `10` §6c).
- **AEGIS applies fixes to the target (auto-remediation)** — target mutation; conflicts with
  `24` §7.4 item 10 and every scope boundary. Rejected — separate future thread, never CR4-C
  (option C in the research brief).
- **New remediation event taxonomy / new store for work-items** — no producer need yet;
  registered-not-emitted (protocol §3.2) and additive-slice discipline. Rejected.
- **Dedicated REST endpoint(s) for the board** — render-only derivation from existing slices
  is simpler and replay-safe (CR3 pattern). Rejected (D7).
- **Fold CR4-C into the CR4 planning surface** — the plan surface is frozen (D2). Rejected.

## 21. Apple Rule

1. **Why does this exist?** `22` §3 names remediation suggestions and the `remediation`
   specialist as the CR4 visible outcome; Phase 9's "fix-it, prove-it" is the roadmap
   destination, and today's fix→verify loop is stateless and unprovable per finding.
2. **What user problem does it solve?** "Which findings are still open? What did we actually
   fix, and who proved it?" is unanswerable today; suggestions aren't guaranteed to match the
   KB, and `verified` isn't tied to a real re-scan proof.
3. **How does it fit the long-term vision?** It is the Phase 9 precursor inside CR4 — turning
   a report into "fixed and verified" while keeping the no-autonomous-mutation law intact.
4. **Why is this better than the alternatives?** It evolves the existing loop instead of
   adding a parallel one; proof-only `verified` and exact-match suggestions preserve honesty
   (`24` §7.4 item 10); a second execution system and auto-remediation were both rejected
   (§20).
5. **How can we remove complexity instead of adding it?** One additive session slice, one new
   participant record, one board module — all riding surfaces that already exist. Nothing
   new is executed, scanned, or transported.

## 22. Scope boundary (what CR4-C deliberately does NOT do)

- **No modification to the locked CR4 planning surface** — `plan.py`, plan API, `plan.*`
  events, `data["plan"]` untouched (D2 preserved, Appendix C).
- **No modification to the CR4-B surface except the authorized registry growth** — the
  `remediation` participant record is the sole CR4-B change, recorded in Appendix C;
  delegation/author/consent semantics are inherited, not altered.
- **No target mutation, no remediation execution, no privilege escalation, no credential
  handling, no new engines/transports/egress** (amendment 2, CR4-B amendment 9 preserved).
- **No Jira/Slack integrations, no team assignment/commenting, no "30-minute fix"
  checklist, no dashboard changes, no gate-config-as-data (D-14)** — Phase 9 full scope,
  deferred (D8).
- **No new event kinds; no new REST endpoints; no report-generator or auth/RBAC/tenancy/
  extension changes; no visual redesign beyond the additive board/certificate module.**

---

## Appendix A — Binding contracts created by this proposal

1. `docs/specs/remediation_contract_v1.md` (created at approval, not before): work-item
   schema + status machine (open → in_progress → fixed → verified), the **proof-only
   `verified`** rule (certificate-driven), the **exact-match Fix-KB provenance** rule
   (steps/commands verbatim; `llm_note` additive honest-empty prose), verify scope
   (per-work-item diff of the existing re-scan), the `remediation` participant record
   (capabilities `fix` + `verify`, capability-record enforcement, P-A15), consent semantics
   (`verify` R3-gated incl. delegated; no participant authorizes anything; autopilot
   untouched), failure/timeout/interrupt (existing turn semantics, `ENGINE_UNAVAILABLE`
   honesty), compatibility (CR4 planning untouched, T17 green; CR4-B freeze except the
   registry growth), flag-off guarantee (byte-identical `fix`/`verify`), and additive session
   schema (`session.data["remediation"]`).
2. `docs/specs/event_protocol_v1.md` — additive `author` fields already live (CR4-B); the
   `remediation_board` artifact rides existing kinds; no new event types this release.
3. `docs/specs/conversation_contract_v1.md` — `fix`/`verify` resolution unchanged; R3 gate
   and response contract unchanged.

## Appendix B — Contract review checklist (binding at companion-spec approval)

The companion spec `remediation_contract_v1.md` is **not approved until every point below is
explicitly answered in its text**. Approval of the spec = approval of these answers; nothing
is "assumed" or deferred to code review.

1. **Work-item schema and state machine** — exact fields, statuses, permitted transitions,
   forbidden transitions; who may move a work-item and on what evidence.
2. **Proof-only `verified`** — the exact certificate condition that allows the `verified`
   transition; the guarantee that nothing else can set it; the unit lock.
3. **Exact-match provenance** — the rule that steps/commands are verbatim KB text; the
   additive/honest-empty `llm_note`; the no-LLM-text-in-steps/commands lock.
4. **No-second-execution-system** — the exhaustive statement of how remediation executes
   (only `HANDLERS` + `TurnWorker.submit`); the prohibited patterns.
5. **`remediation` participant** — registry record, capabilities, fail-closed lookup,
   P-A15 classification, inert-until-delegated; the one approved CR4-B registry change.
6. **Consent** — no participant authorizes anything; `verify` R3 gate unchanged incl.
   delegated (P-A7); autopilot bounds unchanged; no consent transfer.
7. **Failure/timeout/interrupt** — existing turn semantics; `llm.error`; `ENGINE_UNAVAILABLE`
   honesty for re-scan; no new regime.
8. **Compatibility** — CR4 planning untouched (T17 green); CR4-B freeze except the recorded
   registry growth; flag-off byte-identical fix/verify.
9. **Additive session schema** — `session.data["remediation"]` optional, absent/empty for
   pre-CR4-C sessions; replay side-effect-free.
10. **Security boundary** — the prohibited actions list (no mutation, no execution, no
    credentials); fix commands rendered inert; no new endpoints/engines/egress.
11. **Bounds/offline** — no new deps; O(findings) state writes; board render-only; offline
    LLM fallback applies to `llm_note`.
12. **Flag-off** — `AEGIS_FEATURE_REMEDIATE=false` → byte-identical fix/verify; full floor
    (263 + additions, CR4 10/10, CR3 23/23, CR2 11/11) green under default flags.

## Appendix C — CR4/CR4-B freeze boundaries (preserved)

- CR4 planning is `RC-APPROVED / CR4 PLANNING STATUS LOCKED` (`CR4_RELEASE_CANDIDATE.md`
  §5): only P0/P1 · security · regression changes permitted. CR4-C **does not touch** the
  planning surface; remediation reuses the existing fix/verify loop and the turn path beside
  it (D2).
- CR4-B is `RC-APPROVED / CR4-B MULTI-AGENT COLLABORATION LOCKED`
  (`CR4B_RELEASE_CANDIDATE.md` §5). CR4-C makes **one authorized change** to that surface —
  the participants registry grows by the `remediation` specialist (D5) — which the
  participant contract itself requires to go through a proposal change (§2: "must not grow
  without a proposal change"). This proposal **is** that change. It is recorded here as the
  approved exception per the freeze rules; it never changes frozen *behavior*, it only adds a
  registry record.
- CR3/CR2 remain frozen per their RC records; the additive-fields and registered-not-emitted
  rules (`26` §7, protocol §1/§3.2) hold; no existing route/payload/report/extension/session
  schema changes beyond the additive `remediation` slice.
- If implementation discovers an unavoidable additive seam that touches a CR3/CR4/CR4-B
  frozen file, it is recorded as an approved exception here (with rationale) per the freeze
  rules — it never changes frozen behavior, only extends it additively.
