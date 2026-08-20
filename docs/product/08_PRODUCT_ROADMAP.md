# AEGIS Product Roadmap

> Product Bible — Document 08
> Status: Approved draft — Phase 2.5 (experience & strategy; no code changes).
> The ten-phase evolution from today's working product to the AI-native Security Operating
> System. Implementation phases do not begin until the relevant document set is reviewed
> and explicitly approved.

---

## 0. How the roadmap works

- Each phase is an **independent, shippable increment** that must keep every working feature
  working (CLI, web, extension, reports, API).
- Every phase follows the review gate: **Analyze → Propose → approval → Implement →
  Validate → update Product Bible**.
- Refactoring debt from `06`/`07` is folded into the phase where it belongs, not sequenced
  separately (except R1 foundation, which is Phase 2's precursor).
- Each phase lists: goal, key deliverables, personas served, debt retired, risks.

---

## Phase 1 — Product Bible & foundation ✅ (complete)

**Goal**: make the product's direction explicit and reviewable before any implementation.
No code changes.

- Deliverables: the Product Bible documents in `docs/product/` (01–13: vision, philosophy,
  principles, personas, architecture review, debt, refactor roadmap, this roadmap, UI/UX
  audit, engineering standards, design language, motion system, brand guidelines).
- **Gate**: review and approval of this document set.

## Phase 2 — AI Operating System Foundations (blueprint ✅ / implementation deferred to after Phase 2.5)

**This is not "UI design", not a "dashboard redesign", not "frontend modernization."**
It changes how humans interact with AEGIS forever: from a scanner interaction
(user → paste URL → scan → report → done) to the AI-workspace interaction
(conversation → AI thinks → tools execute → artifacts appear → conversation continues).

**Goal**: design the architecture that supports this experience — without redesigning
pages, without breaking the backend, `/api/*`, reports, extension, or session engine, and
without forcing a premature visual redesign.

**Deliverables (blueprint, complete — documents 14–22):**

| Doc | Spec |
|---|---|
| 14 | **AI Workspace Architecture** — how conversation drives every workflow; the layered architecture |
| 15 | **Command System** — intent routing, slash commands, quick actions, natural language |
| 16 | **Conversation Engine** — streaming, context, artifacts, history, memory, thinking layers |
| 17 | **Context Engine** — current organization → project → asset → assessment → report → finding |
| 18 | **Workspace Layout** — sidebar, conversation, context panel, bottom composer, ⌘K palette |
| 19 | **Artifact Architecture** — every artifact type, lifecycle, storage, rendering, versioning, sharing |
| 20 | **Navigation Philosophy** — no page exists unless conversation cannot solve it |
| 21 | **Interaction Principles** — movement, AI responses, loading, interruptions, recovery |
| 22 | **Migration Plan** — incremental evolution of the existing UI without breaking anything |

**Implementation (deferred to after Phase 2.5 — approved, gated by the Apple Rule, `10` §6a,
delivered as Capability Releases per `22`):**

- **CR1 — Live Intelligence Streaming** (SSE): real-time assessment streaming over the
  versioned event bus (`aegis.events.v1`, `docs/specs/event_protocol_v1.md`), streaming
  event architecture, graceful fallback, no regressions. *"This product is alive."*
- **CR2 — Conversational Security Workspace**: conversation as the primary interface,
  command palette, context-aware prompts, persistent session memory, workspace default
  (`?classic=1` fallback then retire). *"I'm talking to a security engineer."* **Status:
  implemented (approved proposal `docs/proposals/CR2_Conversational_Security_Workspace.md`,
  plus Architectural Correction #1 — ExecutionContext, capability registry, artifact
  manifests, feature-flagged workspace shell — accepted without a new gate).** Pytest 102
  green; workspace frontend modules live in `aegis/web/static/js/`; platform architecture
  recorded in `26`. E2E Part D (workspace conversation flow) still gated on the DVWA
  target.
- **CR3 — Interactive Investigation**: attack graphs, evidence explorer, artifact panel,
  explain-on-demand. *"I'm investigating, not reading."* **Status: implemented and
  STATUS LOCKED** (2026-08-09, `CR3_RELEASE_CANDIDATE.md`); investigation contract
  `docs/specs/investigation_contract_v1.md`; `pytest` 174/174 at lock, CR3 journey 23/23.
- **CR4 — Security Copilot**: multi-agent collaboration, AI planning, automated
  remediation suggestions. *"The AI is working with me."* **Status: planning + step
  execution STATUS LOCKED** (2026-08-09, `CR4_RELEASE_CANDIDATE.md`); multi-agent
  collaboration STATUS LOCKED (2026-08-11, `CR4B_RELEASE_CANDIDATE.md`, 46/46); tracked
  remediation workflow (CR4-C) STATUS LOCKED (2026-08-11,
  `CR4C_RELEASE_CANDIDATE.md`, `pytest` 299/299, CR4-C journey 19/19). Phase 9 full
  remediation scope (30-minute checklist, team integrations) remains open.
- Each release has an **Implementation Proposal** (`10` §6b) in `docs/proposals/`,
  approved before code. The CR1 SSE charter is explicitly approved in `22`; CR1's proposal
  answers the Apple Rule's five questions before any code and carries **five binding
  amendments + the event-bus architecture requirement** (proposal §0). Every release
  retires the flow it replaces (**Replace, Don't Accumulate**, `10` §6c) and is built
  **for CR4 while implementing CR1** (`10` §6d).
- Foundation (R1 from `07`) is folded in: `pyproject.toml`, correct dependency lock,
  pytest scaffolding + golden tests, E2E harness moved into the repo. *Tests before
  cosmetics.*
- Design system tokens from `09`/`11` adopted across dashboard + extension + report cover.
- Progressive disclosure L1/L2/L3, thinking layers, honest-empty states, per-stage status
  chips, scan cancellation + restart.
- Executive layer: "plain-English summary" card at the top of every completed assessment.

Personas: P1, P2, P3, S3. Debt retired: D-01, D-02, D-04 (via CR2), D-09 (via CR3), D-12,
D-16 (via CR1). Risks: scope creep into visual redesign — guard by E2E (28 checks) staying
green throughout, the additive/flagged releases in `22`, and the Replace, Don't Accumulate
rule (`10` §6c).

**Validation**: E2E harness green at every capability release; manual walkthrough by persona
P2/P3; screenshots in the review pack updated.

## Phase 2.5 — Experience & Strategy (complete: documents 23–25 ✅)

**Not architecture, not design, not code — the experience and the strategy.** Phase 2
designed *how AEGIS works*; Phase 2.5 defines *what it should feel like, where it stands,
and how we know we are improving*. Three documents:

| Doc | Spec |
|---|---|
| 23 | **Experience Specification** — the emotional blueprint: every moment (opening, greeting, assessment, findings, silence, errors, reports, fix/verify, closing), the six experience principles, experience invariants, anti-experiences |
| 24 | **Competitive Positioning** — the strategy bible: 18 products (Nessus, Burp, OpenVAS, Detectify, Pentest-Tools, Vanta, Drata, Wiz, Defender, ChatGPT, Claude, Copilot, Cursor, Perplexity, Arc, Linear, Notion), what to borrow and what to NEVER copy |
| 25 | **North Star Metrics** — one North Star (Actionable Recommendations Delivered), four guardrails, and the measurement tree; local-first instrumentation |

**Permanent rule established**: the **Apple Rule** (`10` §6a) — every implementation phase
must answer five questions before a single line of code (why it exists, what problem it
solves, how it fits the vision, why this implementation is better, how it removes
complexity).

**Gate**: Phase 2.5 completes the Product Bible as AEGIS's operating system for product
development — approved here, and implementation phases are checked against `23`/`24`/`25`
as well as the architecture set `14`–`22`.

## Phase 3 — Reasoning contracts (trustworthy AI)

**Goal**: make the golden rule *mechanically* enforceable, not just prompt-level.

- Pydantic output schemas for attack-path, personas, narratives; strict validation with
  deterministic fallback (already exists as `_derived_steps`).
- Evidence cross-checking: every attack step must reference a real finding or be flagged
  "hypothesis".
- Pin the risk model (golden/property tests, documented constants).
- Groundedness checks on chat answers; "this is general guidance, not from your scan" label
  when the model generalizes.

Personas: P1, P2. Debt retired: D-07, D-10. **Validation**: adversarial LLM-output tests;
existing reports unchanged.

## Phase 4 — Integration architecture (decouple & schedule)

**Goal**: one pipeline, three faces, no fragile globals.

- `PipelineContext` + UI strategy injection (retires the `ui._web_*` monkey-hooks, D-03).
- Scan runner: engine registry, per-engine budget, parallelism for independent engines,
  cancellation; progress events unchanged → UI unaffected.
- `verify_fixes` re-runs the multi-engine pipeline (D-05).
- Structured logging + per-session trace (D-15); cross-platform config + CI matrix (D-13).

Personas: P1, S1, S2, S5. Debt retired: D-03, D-05, D-08, D-13, D-15.

## Phase 5 — Data architecture (typed, versioned, persistable)

**Goal**: every artifact is a typed, versioned model; the platform can evolve without
breaking past sessions.

- Pydantic domain models: Finding, Session, Risk, AttackPath, Report; versioned session
  schema + migration from current JSON (`from_dict` preserved as import path).
- Repository layer for sessions/reports (file-backed now; DB-ready later).
- Split `report.py` into format modules behind the stable `build()` (D-09).

Personas: all. Debt retired: D-09, D-01 remainder. **Validation**: golden file tests on
PDF/DOCX/XLSX; old sessions load; E2E green.

## Phase 6 — Security & access (multi-tenant, RBAC, audit)

**Goal**: enterprise-ready without losing the local-first identity.

- Tenants, users, roles (RBAC); per-tenant isolation of sessions/reports.
- API auth (API keys/tokens) — extension updated to use keys; localhost still auto-trusted.
- Audit trail on all mutating actions; compliance evidence export (per persona S4).
- Secrets handling (engine creds, DVWA creds, LLM keys) moved to a secret store/encrypted
  config; never logged.
- Enforce `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` as a hard gate (allowlist) — resolves D-06
  enforcement.

Personas: S1, S2, S4, S5. Debt retired: D-06, D-11. Risks: the biggest scope jump; keep
single-user mode as default (no forced login), enterprise mode opt-in.

## Phase 7 — Continuous engine (monitoring & drift)

**Goal**: AEGIS answers "are we still safe?" — scheduled, diffed, alerted.

- Scheduling + persistent scanning across tenants; risk-score timeline + drift detection
  (new findings since last scan).
- Continuous monitoring tier wiring (the roadmap's NIGHT WATCH) with risk trend chart
  (already promised in `promo/OFFERS.monitor`).
- Deeper engines: subdomain enumeration, WebRTC/socket probes (the promised DEEP SCAN+
  "50+ extra probes"), OSV/GitHub advisories beside NVD/KEV.

Personas: P1, P2, S2, S4. Risks: resource use on the local model — budgets + rate limits.

## Phase 8 — Compliance workspace

**Goal**: compliance mapping becomes a product, not a report section.

- Compliance dashboard: per-framework posture (ISO 27001 / SOC 2 / GDPR / + PCI DSS /
  NIST CSF), gap list per control, evidence repository, exportable audit packs.
- Framework coverage UI: show *which* controls AEGIS can test, which need human evidence.
- Compliance tier wiring (the roadmap's COMPLIANCE PACK).

Personas: S4, S1, P3. Risks: over-claiming compliance coverage — always label tested vs.
claimed.

## Phase 9 — Remediation workflow (fix-it, prove-it as product)

**Goal**: from "report" to "fixed and verified".

- Per-finding work items with status (open / in progress / fixed / verified), assigned to
  team members, comments; Jira/Slack integrations (the roadmap's NIGHT WATCH auto-pilot).
- Fix verification re-scan UI with the PASS/PARTIAL/FAIL certificate front-and-center
  (already generated by `fixes.certificate`).
- Prioritized "30-minute fix" checklist surfaced in the dashboard (L1 for P2/P3).
- Gate config becomes data (D-14: tiers configurable rather than hard-coded in
  `promo/__init__.py`).

Personas: S3, S2, P1, P2. Debt retired: D-14.

## Phase 10 — Platform & SDK

**Goal**: AEGIS as a platform others build on.

- Public Python API/SDK + documented REST contract (OpenAPI from the existing FastAPI app).
- Integrations hub (webhooks, CI pipeline scanning, GitHub App).
- Open-source governance: repo public, contribution guide, issue templates, the Product
  Bible as the canonical spec; CI/CD pipeline; releases/versioning (D-01 complete).
- Community/education angle (persona S6): guided lab content using the existing DeepScan
  DVWA capability.

Personas: S1, S2, S5, S6. Risks: support burden — scope the SDK to documented surfaces only.

---

## Roadmap map (dependency order)

```
Phase 1   Product Bible           ──► gate ──► Phase 2   Interaction blueprint (14–22) ✅
Phase 2.5 Experience & Strategy   (23–25: experience, positioning, metrics) ✅
Phase 2+  Capability Releases     (CR1 SSE → CR2 conversation → CR3 investigation →
                                   CR4 copilot; each proposal-approved, flagged, reversible)
Phase 3   Reasoning contracts     (needs 2.5: the operating system is complete)
Phase 4   Integration architecture  (needs 2+3: contracts pinned first)
Phase 5   Data architecture        (after 4)
Phase 6   Security & access        (after 5)
Phase 7   Continuous engine        (after 4; parallel with 6/8/9)
Phase 8   Compliance workspace     (after 5; uses 6 tenants)
Phase 9   Remediation workflow     (after 4/5; uses 6/7)
Phase 10  Platform & SDK           (after 6/7/8/9)
```

## Definition of done (all phases)

- Working features preserved (CLI, web, extension, `/api/*`, reports, session data).
- Tests added/updated; E2E harness green.
- Product Bible updated; `06` debt register updated (retired items marked).
- Reviewed and approved before the next phase begins.
