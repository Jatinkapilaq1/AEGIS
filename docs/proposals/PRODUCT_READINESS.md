# Product Readiness Track — PR-1 … PR-12 (proposal)

> **Status: APPROVED (2026-08-11).** Review-gate resolution and the approved decisions are
> recorded in the Review Gate Record below. Approval of this proposal is the `approval` step
> of the review gate (§6, step 3 of `10_ENGINEERING_STANDARDS.md`); it does **not** by itself
> authorize any code change — each PR gate's implementation still requires its own scoped
> proposal/contract/approval. This document is the **process and gate contract**: it defines
> what "ready" means (PR-1…PR-12), who approves each gate, what evidence closes each gate,
> and what is explicitly off-limits while the track is open.
>
> Product Bible refs: `10` §6 (review discipline) / §6b (proposal template) / §6d
> (capability-release discipline) / §8 (privacy & security), `22` §3 (CR4 visible outcome),
> `08` Phase 6 (Security & access), `08` Phase 7 (Continuous engine), `06` D-06/D-11/D-13/
> D-15 (debt items the track retires), `26` §9 (conformance log), `24` §7.4 item 10
> (autonomous-action refusal — preserved throughout).
> Predecessors: CR1–CR4-C all RC-APPROVED / STATUS LOCKED (CR4 planning 2026-08-09;
> CR4-B 2026-08-11; CR4-C 2026-08-11). This track **holds those freezes**.

---

## 0. Binding rules (approved with this proposal)

1. **No new product capabilities during Product Readiness** unless classified as **P0/P1**,
   **security**, **regression**, or **explicitly approved product-readiness work**. Product
   readiness *is* P0/P1/security/regression work — feature work is not. Any non-readiness
   feature request is deferred and needs a new capability proposal.
2. **CR4 architecture stays frozen.** CR4 planning, CR4-B, and CR4-C surfaces are not
   reopened during this track unless a P0/P1, security, or regression finding forces it —
   and even then, the fix is the smallest surgical change that resolves the finding, approved
   per the freeze rules of `CR4_RELEASE_CANDIDATE.md` §5, `CR4B_RELEASE_CANDIDATE.md` §5, and
   `CR4C_RELEASE_CANDIDATE.md` §5.
3. **The regression floor is the load-bearing wall.** Every PR gate must land with the full
   floor green: `pytest tests -q` 299/299, CR4-C journey 19/19, CR4-B journey 46/46, CR4 plan
   smoke 10/10, CR3 journey 23/23, CR2 journey 11/11, `node --check` clean. A PR gate that
   reds the floor is blocked until the floor is green again.
4. **No hardening without a gate.** A PR gate's implementation is scoped, proposed, and
   approved like any change — the readiness track defines *what* and *when*, not a blank
   check to alter architecture (rule 2).
5. **Shipping beats polishing.** Each gate has an explicit exit criterion and a reviewer.
   Gates are sequential but may be worked in parallel where independent (see §4), so the
   track converges on private beta instead of looping on any single surface.

---

## Review Gate Record (2026-08-11)

**Status: PROPOSAL-APPROVED.** The review gate (§6, step 3) passed; the binding rules (§0)
and the gate list (PR-1…PR-12, §3) were reviewed and affirmed. This approval authorizes the
Product Readiness Track and its governance — it does **not** authorize any code change; each
gate's implementation is scoped and approved separately (rule 4).

**Resolved decisions:**

| Decision | Resolution |
|---|---|
| Track scope | Product readiness only. No new product capabilities during readiness unless P0/P1, security, regression, or explicitly approved readiness work (rule 1). |
| CR4 freeze | CR4 planning / CR4-B / CR4-C stay frozen; reopened only by a P0/P1/security/regression finding, fixed surgically with a recorded exception (rule 2). |
| Gate ordering | PR-4 → PR-6 → PR-2/PR-3 → PR-5 → PR-1 → PR-7 → deployment (PR-8/PR-9) → beta (PR-10/PR-11) → PR-12. Rationale: fix production-state reliability first (the per-process artifact-registry clobbering is a real correctness defect), then observability, then auth/config, then API protection, then UX polish, then the security gate before any production build or beta. |
| First gate | **PR-4 (Storage, backup & recovery)** opens immediately; companion contract `docs/specs/storage_contract_v1.md` is its scoped deliverable, to be audited and explicitly authorized before implementation. |
| Parallel work | PR-1 (UX) and PR-6 (observability) may progress in parallel with the auth chain per §4. |

---

## 1. Why this exists (the position)

The engineering core is complete and frozen: conversation → planning → execution → multi-agent
collaboration → delegation → provenance → remediation → verification, with consent, golden-rule
honesty, no-second-execution-system, and flag-off byte-identity all locked by the regression
floor. The product is **feature-complete at the engineering-core level / release-candidate
stage** — not yet public-production ready. What remains is not "make the AI smarter"; it is
"make what we built safe, polished, deployable, observable, and usable by real people."

## 2. Current architecture (what the track starts from)

- **Runtime:** FastAPI + uvicorn single-process server (`aegis/web/server.py`), SSE event
  bus (`aegis/web/bus.py`), ES-module workspace frontend (`aegis/web/static/js/`), flag-gated
  capabilities (`AEGIS_FEATURE_*` in `config/settings.py`).
- **State:** sessions as `data/sessions/{sid}.json`; artifacts append-only + versioned in
  `data/artifacts/`; no database.
- **Identity/access:** single-user, local-first, **no auth** (D-11); localhost auto-trust;
  extension talks to `127.0.0.1:8000` only (§8 of `10`).
- **Secrets/config:** env/config-driven; never hard-coded or logged (§8 of `10`); D-06
  (unvalidated config / unenforced `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`).
- **Observability:** no formal logging/monitoring discipline (D-15).
- **Deployment:** no packaging/CI/HTTPS/environment separation (D-13 Windows/J:-drive
  assumptions are a production blocker).
- **Roadmap anchors:** Phase 6 (Security & access), Phase 7 (Continuous engine) define the
  destination; this track is the product-readiness slice of those phases, not the full
  enterprise scope.

## 3. The gates

Each gate: **Objective** (what "ready" means), **Mechanism** (how it is implemented/verified),
**Evidence** (the artifact/test that closes it). All pending until the gate is opened and
approved; reviewer sign-off is recorded in the appendix.

| Gate | Objective | Mechanism (summary) | Evidence / exit |
|---|---|---|---|
| **PR-1** | Frontend/product UX readiness | Dashboard/workspace polish, onboarding, remediation visualization, refined error/loading/empty states; a11y + `prefers-reduced-motion`; keep ES-module, flag-gated, render-only discipline | UX pass list checked in the workspace journeys; no-JS-error/hygiene checks green; reviewer walkthrough |
| **PR-2** | Authentication & authorization | Authz model scoped per Phase 6 default: single-user localhost auto-trust preserved, auth opt-in; API tokens/keys; extension keyed; session/report isolation | Auth proposal approved + tests (auth on/off byte-identical default); Phase 6 D-11 retirement partial |
| **PR-3** | Secrets/configuration & environment isolation | Secret store/encrypted config; validated settings (D-06); hard-enforced `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`; dev/staging/prod env separation | Config-validation tests; secrets never logged; env split documented + CI-enforced |
| **PR-4** | Storage, backup & recovery | Data-dir strategy (sessions + artifacts), backup/restore procedure, corruption/upgrade path, `data/artifacts/registry.json` clobbering hazard resolved | Backup/restore runbook tested; data-dir isolation env; restore drill green |
| **PR-5** | API/rate-limit/abuse protection | Rate limiting, input validation hardening, scan-cost caps, no-open-SSE-resource abuse; localhost-first still ergonomic | Abuse tests (malformed/intent-flood/deep-link traversal); limits configured |
| **PR-6** | Observability, logging & alerting | Structured logging discipline (D-15), request/session tracing, error telemetry, alerting on engine/scanner + turn-worker failures; never log secrets | Logging spec + redaction tests; alert route fires on seeded failure |
| **PR-7** | Security assessment | External-style review: auth/authz testing, abuse cases, prompt/agent abuse, dependency + container scanning, threat-model review of every PR change | Review report + findings triaged (P0/P1 fixed, others recorded); scans clean |
| **PR-8** | Production deployment & HTTPS | Packaging/distribution, production infra, domain, TLS termination, environment separation, CI/CD, backups | Deployment runbook; staging deploy; HTTPS verified; CI green |
| **PR-9** | End-to-end production smoke tests | Full E2E journeys against a production-shaped build over HTTPS (CR2/CR3/CR4/CR4-B/CR4-C), plus operational drills (restart, stale, backup restore) | Production smoke report green; floor re-run on prod build |
| **PR-10** | Private-beta readiness | Beta agreement, onboarding, feedback/issue intake, failure collection, P0/P1 triage loop; observability verified live | Beta runbook; intake pipeline; known-issues list triaged |
| **PR-11** | Beta exit criteria | Measured exit: stability (no open P0/P1), real-workflow coverage, telemetry review, UX feedback closed | Beta exit review signed; recommendations recorded |
| **PR-12** | Public-launch authorization | Final audit across PR-1…PR-11 + regression floor + conformance log update; launch decision | Launch authorization record; docs updated (`08`/`22`/`26`) |

## 4. Sequencing & dependencies

- **Chain:** PR-2 (auth) and PR-3 (secrets/env) are prerequisites for PR-8 (deployment) and
  PR-5 (abuse). PR-4 (storage) is a prerequisite for PR-8 and PR-9. PR-6 (observability) is a
  prerequisite for PR-10 (beta) and PR-11. PR-7 (security) gates PR-9/PR-10 — no production
  build or beta before the security assessment is cleared.
- **Parallelizable:** PR-1 (UX) and PR-6 (observability) are independent of the auth chain;
  PR-5 hardens endpoints independently of deployment.
- **Beta requires:** PR-1, PR-2, PR-3, PR-4, PR-5, PR-6, PR-7, PR-8, PR-9.
- **Launch requires:** every gate PR-1…PR-11 signed off + PR-12 authorization.
- **Gate opening:** a PR gate becomes active only when its scoped implementation proposal is
  approved; gates are opened in dependency order or in parallel per the above.

## 5. Files/scope discipline

- **No new REST endpoints / no new event kinds / no contract changes** unless a gate's
  scoped proposal explicitly authorizes them (e.g. PR-2 auth endpoints — additive, flag-gated,
  localhost-default byte-identical).
- CR4/CR4-B/CR4-C frozen files are touched only per rule 2 (P0/P1/security/regression), and
  any touch is recorded as an approved exception in the closing gate record.
- Everything lands behind a feature flag where a behavior change is involved (per §6c
  Replace, Don't Accumulate).

## 6. Acceptance criteria (track level)

- [ ] All PR-1…PR-11 gates signed off with evidence in the appendix.
- [ ] PR-12 launch authorization recorded.
- [ ] Full regression floor green on the production-shaped build (PR-9).
- [ ] Security assessment (PR-7) report closed with no open P0/P1 findings.
- [ ] Conformance log (`26` §9) and docs (`08`/`22`) updated to reflect product-readiness
      completion and, if reached, public launch.
- [ ] CR4/CR4-B/CR4-C freezes intact (no unapproved CR4-surface change).

## 7. Risks

| Risk | Mitigation |
|---|---|
| Feature creep disguised as readiness | Rule 1 + rule 4: every PR change is a scoped, approved proposal; non-readiness features are deferred |
| Reopening CR4 architecture | Rule 2: frozen unless P0/P1/security/regression; smallest surgical fix; approved exception recorded |
| Endless polish on one gate | Gate exit criteria + reviewer sign-off; parallel execution; shipping beats polishing (rule 5) |
| Hardening regresses the floor | Rule 3: a gate that reds the floor is blocked until green |
| Scope blow-up toward full enterprise (tenants/RBAC) | Track covers the product-readiness slice of Phase 6/7; full enterprise scope stays on the roadmap, not in this track |

## 8. Alternatives considered

- **Begin another capability release (CR5).** Rejected — the core is complete and frozen; the
  binding next step is productionization, not capability.
- **Fold readiness into the CR4 threads.** Rejected — CR4 is frozen and the freezes are the
  point; a separate track keeps the freeze discipline legible.
- **Ad-hoc hardening without gates.** Rejected — the project's whole discipline is gated,
  evidence-based change; hardening without gates is how "almost ready" never ships.
- **Jump straight to public launch.** Rejected — no auth, secrets, deployment, observability,
  or external security review exists; that is precisely what this track builds.

## 9. Apple Rule

1. **Why does this exist?** The engineering core is RC-complete and frozen; the product is not
   safe/polished/deployable/observable yet, and the remaining work is productionization — a
   distinct, gated track.
2. **What user problem does it solve?** Real users cannot use the product yet: no onboarding,
   no auth/abuse protection, no deployment, no monitoring, no security clearance. "Ready"
   means "safe, polished, deployable, observable, usable by real people."
3. **How does it fit the long-term vision?** It is the Phase 6/7 product-readiness slice and
   the path to private beta → public launch while keeping the local-first identity and the
   no-autonomous-mutation law intact.
4. **Why is this better than the alternatives?** It keeps the freeze discipline, makes
   readiness evidence-based gate-by-gate, and prevents the classic trap of adding features
   forever while never shipping.
5. **How can we remove complexity instead of adding it?** It adds no capability — it defines
   gates that retire existing debt (D-06, D-11, D-13, D-15) and converge on shipping; scope is
   capped by rule 1 and the §8 rejections.

## Appendix A — Reviewer sign-off

| Gate | Opened | Reviewer | Result | Closing evidence |
|---|---|---|---|---|
| PR-1 | | | PENDING | |
| PR-2 | 2026-08-13 | | **RESEARCH + PROPOSAL READY — AWAITING REVIEW DECISIONS** | `docs/proposals/PR2_Authentication_Authorization.md` (research + proposal only, no code). Four design decisions PENDING: (1) loopback auto-trust vs strict auth; (2) PR-6 taxonomy amendment (`auth.failed`) vs status-only via `request.completed`; (3) API-key source (env vs PR-3 store); (4) auth-surface scope. Implementation BLOCKED until decisions resolved + `auth_contract_v1.md` audited. 331/331 floor unchanged; no PR-5/PR-1/PR-8 or Phase 6 RBAC scope. Consumes credential/config supplied by PR-3. |
| PR-3 | 2026-08-13 | | **RESEARCH + PROPOSAL READY — AWAITING REVIEW DECISIONS** | `docs/proposals/PR3_Secrets_Configuration_Environment.md` (research + proposal only, no code). Four design decisions PENDING: (1) secret-store backend (DPAPI / keyring / encrypted-file / env-only); (2) validator (Pydantic `Settings` vs hand-rolled); (3) allowlist default (honor-when-set vs dev-default-on); (4) strict-mode posture. Implementation BLOCKED until decisions resolved + `config_secrets_contract_v1.md` audited. 331/331 floor unchanged; no PR-5/PR-1/PR-8 or Phase 6 tenant scope. Supplies the credential/config consumed by PR-2 auth. |
| PR-4 | 2026-08-11 | AEGIS engineering | **FROZEN (2026-08-12)** | Drills D1–D9 green; pytest 308/308; CR4-C 19/19; CR4-B 46/46 (SR-2 isolation adaptation); CR4 10/10; CR3 23/23; CR2 11/11; node --check clean; SR-1 refusal + stale-lock reclaim observed in E2E logs; `storage_contract_v1.md` signed (Appendices A, §12) |
| PR-5 | | | PENDING | |
| PR-6 | 2026-08-12 | AEGIS engineering | **FROZEN (2026-08-13)** | Drills OBS-D1…OBS-D8 + R-D1/R-D2 green (23/23); pytest **331/331** (308 accepted floor unchanged + 23 drills); OBS-D6 turn budget 1.7 ms added < 5 ms; §11 named tests 59/59; node --check clean; frozen CR4/CR4-B/CR4-C surfaces untouched; `observability_contract_v1.md` signed (Appendix A sign-off) |
| PR-7 | | | PENDING | |
| PR-8 | | | PENDING | |
| PR-9 | | | PENDING | |
| PR-10 | | | PENDING | |
| PR-11 | | | PENDING | |
| PR-12 | | | PENDING | |

## Appendix B — Approved exceptions (frozen-surface touches)

Recorded here per freeze rules (`CR4_RELEASE_CANDIDATE.md` §5, `CR4B_RELEASE_CANDIDATE.md` §5,
`CR4C_RELEASE_CANDIDATE.md` §5). None at proposal time. Each entry: gate, file, change,
rationale, authorization.

| Gate | Frozen file | Change | Rationale | Authorized |
|---|---|---|---|---|
| PR-4 | `.tmp/e2e/cr4b_agents_journey.mjs` (harness under `.tmp`, **not** a product/frozen surface) | Flag-off and flag-on servers each get their own `AEGIS_DATA_DIR` (`e2e_data_off` / `e2e_data_on`) with a seeded copy of the `cr4bagents` session | SR-2's named purpose — resolve the E2E two-server hazard: the journey runs both servers concurrently, and under SR-1 sharing one data dir is an honest refusal. The 46 checks and all CR4-B product surfaces are unchanged. | PR-4 authorization (2026-08-11) |

---

**Proposal status:** APPROVED (2026-08-11). **PR-4 is FROZEN (2026-08-12)** — `docs/specs/storage_contract_v1.md` v1.0 implemented and accepted: drills D1–D9 green, full regression floor green (pytest 308/308, CR4-C 19/19, CR4-B 46/46, CR4 10/10, CR3 23/23, CR2 11/11, node --check clean), with SR-1 honest refusal + stale-lock reclaim and SR-2 E2E isolation observed in the wild. **PR-6 (observability, logging & alerting, D-15) is FROZEN (2026-08-13)** — `docs/specs/observability_contract_v1.md` v1.0 implemented and accepted: drills OBS-D1…OBS-D8 + R-D1/R-D2 green (23/23), full regression floor green (pytest 331/331 — 308 accepted floor unchanged + 23 drills; §11 named tests 59/59), OBS-D6 turn budget 1.7 ms added < 5 ms, node --check clean, frozen CR4/CR4-B/CR4-C surfaces untouched. **PR-2 and PR-3 are at RESEARCH + PROPOSAL READY (2026-08-13)** — `docs/proposals/PR2_Authentication_Authorization.md` and `docs/proposals/PR3_Secrets_Configuration_Environment.md` are research/proposal-stage artifacts; the joint design review's four decisions are PENDING, PR-2/PR-3 implementation is BLOCKED until they are resolved and each gate's contract is audited; PR-3 supplies the credential/config that PR-2 auth consumes; 331/331 floor load-bearing and untouched; PR-6 taxonomy changes require explicit amendment approval. Remaining chain: **PR-2/PR-3 auth + config/secrets → PR-5 API/abuse → PR-1 UX polish → PR-7 security assessment** → deployment (PR-8/PR-9) and beta gates (PR-10/PR-11) per §3/§4.
