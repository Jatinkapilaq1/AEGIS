# AEGIS Engineering Standards

> Product Bible — Document 10
> Status: Approved draft — Phase 1 (documentation & foundation).
> The standards every AEGIS contribution must meet. Some are already satisfied; others are
> aspirational until the relevant refactor phase. Standards marked **(planned)** take
> effect from the phase named; everything else is in force **today**.

---

## 1. Golden rule (applies everywhere, always)

- **Findings come only from live engines/feeds.** AI interprets, explains, reports,
  recommends. AI never *emits* a finding.
- Any AI output that cannot be evidenced is a **hypothesis** and must be labeled as such.
- An empty scan must produce an honest-empty result, never a fabricated one.

## 2. Architecture boundaries

- `aegis.intel` (discovery) must never import `aegis.reasoning` (AI). The dependency
  direction is one-way: reasoning and reporting may consume intel findings; intel may not
  consume AI.
- The stable contracts — `/api/*` routes, the finding schema, the session schema — are
  versioned. Breaking a contract requires a Product-Bible review and an approved proposal.
- One pipeline, three faces: CLI, web, and extension all observe the same agent workflow.
  Do not fork behavior per face.

## 3. Code style

- **Language**: Python 3.11+ for the backend; vanilla JS (ES2020, no build step, no CDN)
  for the frontend until the frontend split (Phase 2/R7) decides otherwise — offline
  property is mandatory regardless.
- **Formatting**: 4-space indent; 88-column line limit; single quotes preferred; UTF-8
  everywhere (`errors="replace"` on subprocess pipes, `encoding="utf-8"` on file I/O).
- **Docstrings**: every module has a one-line purpose + (for non-obvious logic) a short
  description. Golden-rule contracts stated in module docstrings of `intel` and `reasoning`.
- **Naming**: `snake_case` functions/vars, `UpperCamelCase` classes, private helpers
  `_leading_underscore`.
- **No comments unless they explain *why*** (per opencode guidance, we do not add
  noise-comments; a terse why-comment is welcome).
- **(planned, Phase 4/R1)** `ruff` for lint+format; `mypy`/`pyright` on typed modules;
  run in CI.

## 4. Typing & validation

- **(planned, Phase 3)** All AI outputs validated against Pydantic schemas before use;
  schema failure → deterministic fallback.
- **(planned, Phase 5)** Domain models (Finding, Session, Risk, AttackPath, Report) are
  typed Pydantic models; raw dicts are only read for migration.
- Config is validated on load (Phase 4/R2); secrets never logged.

## 5. Testing

- **Tiers**:
  1. **Unit/contract** (pytest): pure logic — risk model, compliance mapping, fix KB,
     attack-path derived steps + honest-empty, settings parsing, report `build()` golden
     files.
  2. **Integration** (pytest): server routes against the driver in-process; session
     persistence/resume/dedupe.
  3. **E2E** (`tests/e2e/`, Node + Chrome for Testing): the 28-check harness covering
     dashboard and extension (Part A real DVWA scan; Part B extension load/pill/handoff).
- **(planned, R1)** Every new behavior ships with tests. A PR that changes pure logic
  without tests is not mergeable.
- E2E must stay green after every phase (it is the regression net for the DOM-based
  dashboard and the extension).
- Golden files (PDF/DOCX/XLSX) are regenerated intentionally, reviewed, and committed.

## 6. Validation gates (the review discipline)

Every phase/feature:

1. **Analyze** — read the code, document the current behavior.
2. **Propose** — write the plan (what, why, files, tests, risks).
3. **approval** — explicit user approval before any implementation.
4. **Implement** — small, shippable, behavior-preserving steps.
5. **Validate** — unit + E2E green; manual walkthrough; screenshots when UI changed.
6. **Update the Product Bible** — mark debt retired in `06`, update `07`/`08`/`09`.

### 6a. The Apple Rule (permanent — all implementation, this product's law)

Established Phase 2.5. Every implementation phase must answer **five questions** before a
single line of code is written:

1. **Why does this exist?**
2. **What user problem does it solve?**
3. **How does it fit into the long-term AEGIS vision?**
4. **Why is this implementation better than the alternatives?**
5. **How can we remove complexity instead of adding it?**

A phase that cannot answer all five is **not ready for implementation**. The five answers
are recorded in the proposal's `Propose` step and reviewed at approval. This rule applies
from CR1 (SSE) through every later release and phase (multi-agent, cloud, platform); it
exists so AEGIS stays a coherent product built from vision, never a collection of
disconnected AI-generated features. Proposals are judged against the experience (`23`), the
market (`24`), and the metrics they move (`25`).

### 6b. The Implementation Proposal (mandatory, every capability release)

Before any implementation, a technical design proposal must exist and be approved. It is a
living contract for the release: detailed enough to prevent poor implementation decisions,
short enough to review. **Every implementation proposal has exactly this structure:**

1. **Capability Name**
2. **Purpose**
3. **User Value**
4. **Current Architecture**
5. **Proposed Architecture**
6. **Files Added**
7. **Files Modified**
8. **Files Unchanged**
9. **API Changes**
10. **Database Changes**
11. **Migration Strategy**
12. **Rollback Strategy**
13. **Feature Flags**
14. **Performance Impact**
15. **Accessibility Impact**
16. **Security Impact**
17. **Testing Strategy**
18. **Acceptance Criteria**
19. **Risks**
20. **Alternatives Considered**
21. **Apple Rule** (the five questions, answered in the proposal)

Proposals live in `docs/proposals/` (e.g. `CR1_live_intelligence_streaming.md`) and are
referenced from `22` and `08`. Approval of the proposal **is** the `approval` step of the
review gate (§6, step 3).

### 6c. Replace, Don't Accumulate (permanent rule)

As AEGIS evolves, avoid leaving multiple ways to perform the same task indefinitely.
Enterprise software becomes cluttered because every new workflow is added without
simplifying the old ones.

- If conversation becomes the preferred way to start an assessment, **don't permanently
  maintain competing entry points** that confuse users (sidebar button + menu + wizard +
  conversation all doing the same thing).
- Introduce new interactions **behind feature flags while validating them**.
- Once proven, **migrate users thoughtfully** (flag default flip, `?classic=1` escape
  hatch for one release) and **retire obsolete flows when appropriate** — retire is a
  first-class task, logged in `06` as debt to close, not an afterthought.
- Backward compatibility is a **transition** property, not a permanent state. The goal is a
  cleaner product over time (`22` §2 strategy; the capability-release framing in `22`).

Enforcement: every proposal's **Migration Strategy** and **Rollback Strategy** (§6b items
11–12) must name the competing flows that survive, and the plan (and release) that retires
the obsolete one.

### 6d. Capability-release discipline (CR1 onward)

Capability Releases (CR1–CR4, `22`) are governed by the process rules above plus three
binding engineering constraints, established by the approved CR1 proposal (§0):

1. **Amendments are binding constraints.** An approved proposal may carry amendments.
   They are not feature additions to consider; they are contracts the implementation must
   satisfy. Deviations require a new proposal approval.
2. **Event Bus standard.** Live intelligence flows over an internal
   **`Event Producer → Event Bus → Transport → Client`** architecture — never a bespoke
   `engine → transport` path. The bus (`aegis/web/bus.py`) projects the session event log
   into versioned envelopes per `docs/specs/event_protocol_v1.md` (event protocol v1):
   self-contained, registry-driven taxonomy, never-fake streaming, never anonymous
   payloads. Transports (SSE today; WebSocket/extension/desktop/mobile/CLI later) are
   replaceable and subscribe to the same bus.
3. **Build for CR4 while implementing CR1.** Every decision today makes future
   capabilities (conversation, artifacts, multi-agent, extension, cloud) easier, not
   harder. No rewrites; carefully layered capabilities. New event `type`s/`stage`s are
   added to the registry spec **before** they are emitted — never invented during
   implementation.

## 7. Performance budget

- A scan must stream progress continuously; the UI must never block on a scan.
- **(planned, Phase 4)** per-engine time budgets + cancellation; parallel independent
  engines. Target: DVWA full scan < current ~5 min with visible progress.
- Frontend: no blocking main-thread work; report generation is server-side; lazy-load
  report formats on demand (already the case).

## 8. Privacy & security

- Local-first: default LLM is local Ollama; no scan data egress. Live feeds (NVD/KEV) and
  template updates are the only network calls in the scan path.
- Secrets (LLM keys, DVWA creds) come from env/config, never hard-coded, never logged.
- **(planned, Phase 6)** enforce `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` as a hard gate;
  RBAC, tenants, audit trail, API auth.
- The extension communicates only with `127.0.0.1:8000` (configurable), scoped MV3
  permissions.

## 9. Platform portability

- Everything currently assumes Windows/`J:\` layout with `C:/Windows/Fonts` fallbacks
  (graceful via matplotlib). This is accepted today.
- **(planned, Phase 4/R2/R4)** paths configurable via env; cross-platform CI (Windows +
  Linux); no hard-coded `.exe`.

## 10. Versioning & releases

- `aegis/__init__.py` is the single version source (currently `0.1.0`).
- **(planned, R1)** `pyproject.toml` reads version from it; releases are tagged; changelog
  maintained (CHANGELOG.md) from Phase 2 onward.
- SemVer: breaking API/session changes → major; features → minor; fixes → patch.

## 11. Documentation

- Public-facing behavior is documented in the Product Bible (`docs/product/`) and
  `docs/ARCHITECTURE.md`.
- README covers install/run; a fresh clone must be runnable **(planned, R1)**.
- Every phase updates the Bible: mark debt retired, refresh roadmap status, refresh the
  UI/UX audit if UI changed.

## 12. Definition of done (checklist for every task)

- [ ] **Apple Rule:** the phase's five answers (why / user problem / vision fit / why
  better / how it removes complexity) are recorded in the proposal and approved.
- [ ] **Implementation Proposal** (template §6b) exists in `docs/proposals/` and is
  approved before code; it names competing flows to retire under **Replace, Don't
  Accumulate** (§6c).
- [ ] Behavior preserved (CLI, web, extension, `/api/*`, reports, sessions) unless the
  approved proposal says otherwise.
- [ ] Tests added/updated; `pytest` and E2E green.
- [ ] Golden rule and architecture boundaries respected.
- [ ] No new secrets in code/logs; no new global mutable state.
- [ ] `06` debt register updated; Product Bible updated.
- [ ] Reviewed and approved before merging into the main product line.
