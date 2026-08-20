# Remediation Contract v1 — Remediation Workflow (CR4-C)

> **Binding companion specification** for CR4-C Remediation Workflow, per the approved
> proposal `docs/proposals/CR4C_Remediation_Workflow.md` (Review Gate Record, D1–D8,
> amendments 1–8, Appendix A/B). The remediation surface (the `session.data["remediation"]`
> work-item slice, the exact-match Fix-KB provenance rule, proof-only `verified`, the
> `remediation` participant record, the evolved `fix`/`verify` handlers, and the
> remediation board/certificate frontend) **must** conform to this document. The event
> transport remains `docs/specs/event_protocol_v1.md` (v1.0); the conversation contract
> remains `docs/specs/conversation_contract_v1.md` (v1.0); the participant contract remains
> `docs/specs/participant_contract_v1.md` (v1.0, **frozen** — the single exception recorded
> in Appendix C of the proposal); the planning contract remains
> `docs/specs/planning_contract_v1.md` (v1.0, **frozen** per `CR4_RELEASE_CANDIDATE.md` §5).
> Remediation events ride the existing bus — there is **no second transport**.
>
> Version: **1.0** · Status: **AUDITED — 0 gaps / 0 blockers (2026-08-11); approved for
> implementation** · Owner: AEGIS engineering · Product Bible refs: `22` §3,
> `08` Phase 9, `10` §1/§6/§6b/§6c, `14` §7, `19` (artifact authorship), `24` §7.4 item 10,
> `26` §7/§8.
>
> **Approval gate (proposal Appendix B):** this spec is not approved merely because it
> exists. Every item in the proposal's Appendix B audit (1–12) is answered explicitly in
> §2–§13; the approved decisions D1–D8 are answered in those sections; the conformance tests
> (§14) lock those answers. The spec is approved only when a reviewer signs the audit index
> (Appendix A) with **0 gaps / 0 blockers**.

---

## 1. Purpose and rules

CR4-C turns the existing stateless fix→verify loop into a tracked, attributable remediation
workflow: every finding becomes a work-item (open → in progress → fixed → verified), fix
suggestions come verbatim from the fix knowledge base (`aegis.fixes` `FIX_KB`), "verified" is
achievable **only** by a real re-scan certificate, a `remediation` specialist owns the loop,
and the board + certificate are first-class in the workspace — while **no participant, intent,
or step ever mutates the target**. This spec pins the ten things that keep that safe:
**work-item state** (§2), **proof-only `verified`** (§3), **exact-match provenance** (§4),
the **no-second-execution-system guarantee** (§5), the **`remediation` participant** (§6),
**consent** (§7), **failure** (§8), **compatibility** (§9), the **additive session schema**
(§10), and **security** (§11) — plus bounds (§12) and flag-off (§13).

Absolute rules (from the proposal amendments):

1. **A remediation turn is a normal turn.** Suggestions, work-item updates, and verification
   all ride `HANDLERS[name]` → `TurnWorker.submit(..., author=...)`. There is **no second
   execution system**: no participant thread, engine, scanner, scheduler, queue, or transport
   (§5).
2. **Suggestions never mutate the target.** `steps[]`/`commands[]` are advisory text applied
   by the human. The only live target act in CR4-C is `verify` (re-scan), which keeps its R3
   consent gate exactly as today (§7).
3. **Fix-KB provenance is exact.** Suggested steps/commands come **verbatim** from the KB
   entry for the classified category; LLM output is additive `llm_note` prose only
   (honest-empty offline); no LLM text ever lands in steps/commands; uncategorized findings
   map to `generic` and stay honest (§4).
4. **`verified` means proof.** A work-item may become `verified` **only** via a certificate
   produced by a real `verify_fixes` re-scan whose per-item diff shows the finding resolved.
   No manual, conversational, or LLM status fabrication (§3).
5. **Consent inherited, not transferred.** No participant authorizes anything. Suggestion/
   plan generation is non-target-changing (no gate); `verify` is target-changing (R3 gate,
   unchanged, incl. when delegated per participant contract P-A7). `plan.autopilot` /
   `prefs.autopilot` are never read or written (participant contract D8) (§7).
6. **Attribution preserved.** Work-item writes, plan artifacts, and certificates carry the
   producing turn's `author` (default `aegis`); a delegated `remediation` turn attributes to
   that participant. Provenance tiers and the golden rule are unchanged (§6, §9).
7. **Compatibility.** The CR4 planning surface is untouched (D2, T17 green). The CR4-B
   surface is untouched except the participants registry grows by the `remediation`
   specialist — the approved proposal change recorded in proposal Appendix C (§9).
8. **Additive session schema.** `session.data["remediation"]` is optional and additive; all
   existing session records load unchanged; events stay `aegis.events.v1` with additive
   fields only (§10).

---

## 2. Work-item schema and state machine (Appendix B item 1; D1)

Additive `session.data["remediation"]` slice, created on the first remediation turn and
absent for pre-CR4-C sessions:

```
{
  "version": 1,
  "items": [
    {
      "finding_ref": "finding:<sid>:<i>",
      "name": "<finding name>",
      "severity": "<finding severity>",
      "category": "<classified category, always present>",
      "status": "open" | "in_progress" | "fixed" | "verified",
      "plan_ref": "artifact:<sid>:fix_plan:v1",
      "verify_ref": "artifact:<sid>:verification_certificate:v1",
      "author": "<participant id>",
      "updated": "<ISO timestamp>"
    }
  ]
}
```

- **Cardinality:** one work-item per finding present in `session.data["findings"]` at the
  time of the generating turn; items are not duplicated; a re-run refreshes fields in place.
- **State machine (permitted transitions):**
  - `open → in_progress` — user action (acknowledging the work is being addressed).
  - `in_progress → fixed` — user action (acknowledging the human applied the remediation).
  - `fixed → verified` — **only** a certificate from a real re-scan whose per-item diff
    shows the finding resolved (§3). No other actor sets `verified`.
- **Forbidden transitions:** `open → fixed` (must pass through `in_progress`);
  `open/in_progress → verified` directly; `verified → fixed` (a verified item stays
  verified; a later finding on the same category is a new item); any transition written by
  the LLM or a non-producing participant.
- **Author:** every item carries the `author` of the turn that created/updated it (default
  `aegis`; the `remediation` participant when delegated) (§6).

---

## 3. Proof-only `verified` (Appendix B item 2; amendment 4)

- The `verified` transition is bound to `verify_fixes(target, before_ids)` (the existing
  `scanner.run_nuclei` re-scan) and the `certificate(...)` it produces.
- The certificate carries a **per-item result** (`{template_id, resolved: bool}`); a work-item
  whose `template_id` is absent from the after-scan set resolves to `true`.
- `verified` is set only when the item's per-item result is `resolved: true` and the overall
  scan completed with a real engine result. An `ENGINE_UNAVAILABLE`/failed scan updates
  nothing (honest, no status change).
- **Unit lock:** a test asserts `verified` is unreachable except through the certificate path;
  conversational text, handler text, and LLM output can never set it.
- A work-item whose finding has no `template_id` can never be verified by re-scan; it is
  labeled `fixed` at most, and the reason is surfaced honestly (no fabrication).

---

## 4. Exact-match provenance (Appendix B item 3; D3)

- `generate_fix(finding)` returns `steps[]` and `commands[]` **verbatim** from
  `FIX_KB[category]` (the classified category; `generic` for uncategorized).
- `llm_note` is a separate additive field: enrichment prose only, capped, honest-empty when
  the LLM is disabled/offline (`response.py` `offline` handling as for `aegis` prose).
- **Never** is LLM text placed into `steps[]`, `commands[]`, or `verify`. The fix-plan
  artifact and the conversation answer surface exactly the KB-derived text.
- **Unit lock:** a test asserts, across the KB and any LLM note, that `steps`/`commands`
  equal the KB entry exactly and no LLM output appears in them.

---

## 5. No-second-execution-system (Appendix B item 4; amendment 1)

- A remediation turn **is** a normal turn. Delegation/evolution sets `author` at submit; the
  handler runs via `HANDLERS[name](slots, ctx, services)` exactly as today; the worker
  streams the answer with attribution. No participant thread, no scheduler, no separate
  queue, no new execution context.
- **Prohibited patterns (exhaustive):** spawning a thread/subprocess/scheduler from a
  remediation path; starting a scan/engine outside the existing `verify_fixes` path; writing
  events outside `worker.submit`; opening a second SSE/poll transport; attaching or creating
  an `ExecutionContext`; executing `commands[]` in any way, shape, or form.
- **Unit lock:** `test_remediation.py` asserts the remediation path never spawns a
  thread/engine and never bypasses `worker.submit`; the participants module remains
  metadata-only (participant contract P-A3).

---

## 6. The `remediation` participant (Appendix B item 5; D5)

- Registry record (participant contract §2 schema):

```
{ "id": "remediation", "role": "specialist",
  "label": "Remediation",
  "capabilities": ["fix", "verify"] }
```

- **Registry growth (the one CR4-B change):** this record is the approved proposal change
  that grows the CR4-B starter set; no other participant-contract surface changes.
- Fail-closed lookup and capability-record enforcement apply as for every participant
  (participant contract §2/§5): unknown participant or out-of-record capability ⇒ denied
  before any handler runs.
- **Classification authority (P-A15):** `fix` stays `target_changing: False` and `verify`
  stays `target_changing: True` in `CAPABILITIES`; provider registration never relaxes either.
- **Inert-until-delegated:** the participant initiates nothing un-invoked; it cannot create a
  turn, re-route a turn, or self-invoke (participant contract amendment 10).
- Delegation (`/delegate remediation <goal>` or `POST /api/participants/remediation/delegate`)
  threads `author: remediation` through the producing turn, its work-item writes, and its
  artifacts (participant contract §3, D6).

---

## 7. Consent under remediation (Appendix B item 6; amendment 5)

- **No new consent acts.** Evolving `fix`/`verify` changes nothing about what those intents
  are allowed to do.
- Suggestion/plan generation (`fix`): non-target-changing, no gate — same as today.
- `verify`: target-changing → R3 open-gate consent, unchanged, including when delegated
  (participant contract P-A7). The R3 gate never auto-resolves; `post_answer` is the sole
  resolver (planning contract §3.1/CR4 A5 preserved).
- No participant authorizes anything; no consent transfer; delegation neither creates,
  widens, nor carries consent.
- **Autopilot bounds unchanged (D8):** no remediation path extends, reads, or writes
  `plan.autopilot` or `prefs.autopilot`; unit-locked.

---

## 8. Failure/timeout/interrupt (Appendix B item 7)

- Remediation turns use the **existing turn semantics**: same queue, same R3/R6 checks, same
  `llm.error` failure path (conversation contract §7 R1–R9 unchanged).
- Re-scan failure is honest per the CR2 honesty matrix: `ENGINE_UNAVAILABLE` vs
  `ENGINE_COMPLETED` are distinguished; a failed scan updates no work-item status.
- **No new timeout/cancel regime** (participant contract D5 preserved); turn-worker defaults
  are binding.

---

## 9. Compatibility (Appendix B item 8; amendment 7)

- `aegis/conversation/plan.py`, plan API, `plan.*` events, and `data["plan"]` are
  **untouched** (D2; proposal Appendix C; `CR4_RELEASE_CANDIDATE.md` §5 freeze). **T17 stays
  green**.
- The CR4-B surface is untouched except the single approved registry growth (§6). Delegation,
  `author` threading, consent, and flag-off semantics of the participant contract are
  inherited unchanged.
- `fix_plan` and `verification_certificate` artifacts are byte-unchanged with
  `AEGIS_FEATURE_REMEDIATE=false` (flag-off byte-identity, §13).
- CR3 surfaces (bus, artifacts, investigation) untouched beyond additive fields; CR2/CR3
  contracts unchanged.
- Replay stays render-only and side-effect-free with the additive `remediation` slice and
  the `remediation_board` artifact (protocol §5).

---

## 10. Additive session schema (Appendix B item 9; amendment 8)

- `session.data["remediation"]` is optional and additive (schema in §2). All existing session
  records load unchanged; a session with no slice is a valid pre-CR4-C session.
- The slice is written by the `fix`/`verify` handlers on the normal turn path; reads are
  render-only (board derivation); nothing in CR2/CR3 session handling reads it unless CR4-C
  is on.
- No new event kinds this release (registered-not-emitted, protocol §3.2): work-item activity
  is carried by existing kinds with additive `author` fields.

---

## 11. Security boundary (Appendix B item 10)

CR4-C **does not implement**:

- Any target mutation by any participant, intent, or step — fix steps/commands are text
  suggestions **rendered inert** (displayed to the user, never executed by the platform).
- Privilege escalation, credential handling, or remediation *execution* of any kind.
- New engines, engine binary changes, scan-flow changes, new transports, new network egress,
  or auth/RBAC changes.

**Enforcement:**

- The `verified` proof-only rule (§3) and the exact-match provenance rule (§4) are unit-locked.
- The `remediation` participant is capability-record enforced and fail-closed (§6); delegation
  endpoints remain session-scoped and traversal-guarded (participant contract P-A16).
- `verify` remains the only target-changing capability and keeps its R3 gate (§7).
- No new REST endpoints for board state (render-only derivation, D7).

---

## 12. Bounds and offline (Appendix B item 11)

- **No new dependencies**, no CDN, no new egress. `remediation.js` (if added) is a vanilla
  ES2020 module behind the existing static serving; offline LLM fallback applies to
  `llm_note` exactly as to `aegis` prose.
- **State cost:** O(findings) per generating turn — one item per finding, refreshed in
  place; board rendering is render-only from existing store slices.
- **Scan cost:** `verify` runs the same single `run_nuclei` re-scan as today; per-work-item
  diff is in-memory. No per-item scans, no fan-out.
- **No new stores:** the slice rides `data/sessions/{sid}.json` (additive); artifacts remain
  append-only and versioned.
- **a11y:** board and certificate are text + status labels, never color-only (`13`);
  keyboard-navigable; respects `12`/`prefers-reduced-motion`.

---

## 13. Flag-off (Appendix B item 12; D6)

- `AEGIS_FEATURE_REMEDIATE=false` (default) → **pre-CR4-C `fix`/`verify` byte-identical**:
  handlers skip all remediation-slice reads/writes; the `remediation_board` artifact and
  board UI are not offered; the `remediation` participant record is inert (participant
  surface flag-off, participant contract §13).
- Under default flags, the full floor stays green: `pytest` (263 + additions), CR4 plan
  smoke 10/10, CR3 23/23, CR2 11/11 — before any remediation feature is flipped.
- Rollback is a config change restoring exact pre-CR4-C behavior; lossless because CR4-C
  only adds a defaulted slice and gated additive surfaces (proposal §12).

---

## 14. Conformance (required tests)

The following lock the answers in §2–§13. Each maps to the proposal acceptance gates (§18).
Unit/contract tests live in `tests/test_remediation.py`, `tests/test_participants.py`,
`tests/test_participant_api.py`, and `tests/test_author.py`; the E2E journey is
`.tmp/e2e/cr4c_remediation_journey.mjs` (steps P1–P6).

| # | Test | Locks |
|---|---|---|
| R-A1 | Work-item schema + state machine: per-finding items; `open → in_progress → fixed → verified`; forbidden transitions refused; LLM/participant can never write `verified`. | §2, §3, proposal gate "State" |
| R-A2 | Additive session schema: `session.data["remediation"]` absent/empty for pre-CR4-C sessions; existing sessions load unchanged; replay side-effect-free. | §10, amendment 8 |
| R-A3 | Exact-match provenance: `steps`/`commands` verbatim from `FIX_KB`; `llm_note` additive honest-empty prose; no LLM text in steps/commands/verify. | §4, D3, proposal gate "KB provenance" |
| R-A4 | Proof-only `verified`: only a real re-scan certificate with per-item `resolved: true` sets `verified`; `ENGINE_UNAVAILABLE`/failed scan changes nothing. | §3, amendment 4, proposal gate "Proof-only verified" |
| R-A5 | No second execution system: remediation rides `HANDLERS` + `TurnWorker.submit`; no thread/engine/scheduler/execution of `commands[]`; participants module metadata-only. | §5, amendment 1, proposal gate "No second execution system" |
| R-A6 | `remediation` participant: registered (`fix`+`verify`); fail-closed lookup; capability-record enforcement; inert-until-delegated; P-A15 classification (`fix` False / `verify` True) unchanged. | §6, D5, proposal gate "Participant" |
| R-A7 | Consent: `verify` keeps R3 gate (incl. delegated, P-A7); suggestion generation non-target-changing; no participant authorizes anything; no autopilot reads/writes. | §7, amendment 5, proposal gate "Consent" |
| R-A8 | Failure/timeout/interrupt: existing `llm.error` path; `ENGINE_UNAVAILABLE` honesty on re-scan; no new regime. | §8, participant contract D5 |
| R-A9 | Compatibility: CR4 planning untouched (T17 green); CR4-B frozen except the recorded registry growth; `fix_plan`/`verification_certificate` byte-unchanged with the flag off. | §9, amendment 7, proposal gate "Compatibility" |
| R-A10 | Security boundary: no target mutation / privilege escalation / credential handling / remediation execution; fix commands rendered inert; no new endpoints/engines/egress. | §11, amendment 2, proposal gate "Security" |
| R-A11 | Bounds/offline: no new deps; O(findings) state; board render-only; offline `llm_note` honest-empty. | §12 |
| R-A12 | Flag-off: `AEGIS_FEATURE_REMEDIATE=false` → byte-identical `fix`/`verify`; full floor green under default flags. | §13, proposal gate "Flag-off" |

---

## Appendix A — Audit index (Appendix B of the proposal)

Sign-off required for approval. Every proposal Appendix B item (1–12) is answered by a
section + tests above; no item is "assumed" or deferred to code review.

| Proposal Appendix B item | Answered in | Conformance |
|---|---|---|
| 1 Work-item schema + state machine | §2 | R-A1 |
| 2 Proof-only `verified` | §3 | R-A1, R-A4 |
| 3 Exact-match provenance | §4 | R-A3 |
| 4 No-second-execution-system | §5 | R-A5 |
| 5 `remediation` participant | §6 | R-A6 |
| 6 Consent | §7 | R-A7 |
| 7 Failure/timeout/interrupt | §8 | R-A8 |
| 8 Compatibility | §9 | R-A9 |
| 9 Additive session schema | §10 | R-A2 |
| 10 Security boundary | §11 | R-A10 |
| 11 Bounds/offline | §12 | R-A11 |
| 12 Flag-off | §13 | R-A12 |
| Proposal gates: State / KB provenance / Proof-only verified / No second execution / Consent / Participant / Compatibility / Flag-off / Security / Suite | §2–§13 | R-A1–R-A12 |

**Sign-off:**

| Item | Result |
|---|---|
| Contract audit (Appendix A) — every item answered | **PASS — 0 gaps, 0 blockers (2026-08-11)**. R-A1–R-A12 defined, each mapped to a proposal gate and to §2–§13. |
| Conformance tests (§14) — defined and mapped | **PASS — R-A1–R-A12 defined (2026-08-11)** |
| `remediation_contract_v1.md` approved for implementation | **APPROVED** — implementation authorized on 2026-08-11; proceeds per proposal §6–§7 (additive only, flag-gated), then T-tests/E2E → Acceptance/RC. |
