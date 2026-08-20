# AEGIS Technical Debt Register

> Product Bible — Document 06
> Status: Approved draft — Phase 1 (documentation & foundation).
> Every item is rated **P0 (blocks), P1 (must fix before Phase 2 scale), P2 (should fix),
> P3 (nice to fix)**. Each entry lists: what, why it matters, where, and the intended
> retirement path (feeds `07_REFACTOR_ROADMAP.md`).

---

## 1. Debt inventory

### D-01 — No packaging / distribution (P0)

- **What**: No `pyproject.toml` / `setup.cfg`; `requirements.txt` is stale and incomplete.
  `aegis/__init__.py` declares `__version__ = "0.1.0"` but nothing installs it.
- **Why it matters**: Every phase (tests, enterprise, SDK) needs a real package. Today the
  only way to run is "clone the J:\AEGIS template into the right drive" — `config/settings.py`
  even hard-codes root from `__file__` (fine) but tool paths assume `J:\` layout. Onboarding
  (persona S5) is impossible for anyone else.
- **Where**: repo root (`requirements.txt`, `.env.example`), `config/settings.py`.
- **Fix**: Add `pyproject.toml` (project metadata, `dependencies`, optional dev extras),
  freeze a correct `requirements.lock` from the venv, document `pip install -e .[dev]`,
  keep `J:\AEGIS` layout via configurable `PATHS` (env override).
- **Retire**: Phase 4 (integration architecture) / Phase 5 (data architecture) per `07`.

### D-02 — No automated tests in the repository (P0)

- **What**: The repo has no pytest suite. Only external artifact is the E2E harness at
  `J:\AEGIS\.tmp\e2e\e2e.mjs` (28 checks, drives real DVWA + the extension). It lives
  *outside* the repo (`.tmp`) and is a browser harness, not a unit/contract test.
- **Why it matters**: The review-gate discipline (Analyze → Propose → approval →
  Implement → Validate) cannot validate without tests. Refactors (Phase 4/5/7) will be
  blind without a safety net. Risk model, fix KB, compliance mapping, and report generation
  are all pure logic that is cheap to test today.
- **Where**: none — absent.
- **Fix**: pytest unit/contract tests (see `10_ENGINEERING_STANDARDS.md`); bring the E2E
  harness into the repo under `tests/e2e/` as the integration tier.
- **Retire**: Phase 2 (product shell) — test scaffolding is a foundation deliverable.
- **Status: CLOSED (via CR2 + AC#1).** `tests/` now has 102 passing tests including the
  CR1/CR2 suites and AC#1's `test_execution.py`, `test_capabilities.py`,
  `test_artifact_manifest.py`. E2E harness (`.tmp/e2e/e2e.mjs`) remains external and is the
  DVWA-gated integration tier (CR1 Part A still open in this environment).

### D-03 — `aegis/ui.py` global monkey-hooks (P1)

- **What**: `ui._web_emit / _web_ask / _web_data` are module-level globals; `attach_ui()`
  swaps them. The web driver binds to these. Two processes would not share them; two
  simultaneous web users *would* cross-talk through any shared process-global state.
- **Why it matters**: It is the crux of the "one pipeline, three faces" elegance, but it is
  also the single most fragile seam: no injection, no context, no typing. Any refactor
  that touches `ui` risks the web UI silently. `settings.LAST_OBSERVATIONS` is a second
  global mutable smuggled through settings.
- **Where**: `aegis/ui.py`, `aegis/web/driver.py`, `aegis/agent.py`
  (`_merge_observations`).
- **Fix**: Introduce an explicit `Session`/`PipelineContext` object passed through the
  agent; UI becomes a strategy (console writer vs. web event emitter) injected at run start,
  not swapped globals.
- **Retire**: Phase 4 (integration architecture). Do **not** do this in Phase 1/2 — it
  changes the pipeline contract.

### D-04 — Single-file frontend (`index.html` 1,139 lines) (P1)

- **What**: Entire SPA — markup, styles, and a single giant `<script>` with ~40 functions
  and a global `state` object — lives in one file. Event streaming is polling
  (`poll()` every N ms) rather than SSE/WebSocket.
- **Why it matters**: Violates Beautiful Engineering; impossible to unit-test; slow to
  extend (Phase 2 product shell, Phase 9 remediation workspace will need components); global
  state + polling will break with multi-user (Phase 6).
- **Where**: `aegis/web/static/index.html`.
- **Fix**: Split into modules (ES modules or a tiny build step), extract a state store,
  move event streaming to SSE (`EventSource`) or WebSocket. Keep no-CDN/offline property.
- **Retire**: Phase 2 (product shell) — this *is* the shell; and continue in Phase 9.
- **Status: CLOSED (via CR2 + AC#1).** `aegis/web/static/js/` holds the offline ES-module
  workspace: `store.js` (single source of truth), `renderer.js` (pure envelope→DOM),
  `transport.js` (SSE), `api.js`, `palette.js`, `panels.js`, `main.js`; shell is
  `workspace.html` + `css/workspace.css`, feature-flagged via `AEGIS_FEATURE_WORKSPACE`
  (flag off = classic `index.html` byte-for-byte). Classic-monolith retirement remains
  gated on the CR2 feature-parity checklist (`22` CR2 §11).

### D-05 — Legacy `scanner.py` path in fix verification (P1)

- **What**: `fixes.verify_fixes()` calls `scanner.run_nuclei(target)` — the legacy
  single-URL Nuclei wrapper — while the main scan uses the multi-engine `engines.py`
  pipeline. Fix verification therefore verifies against a *different, narrower* probe set
  than the original scan.
- **Why it matters**: A "PASS certificate" could be produced while the original engines
  would still find the issue (or vice versa). The certificate's credibility is the fix-loop's
  whole value.
- **Where**: `aegis/fixes/__init__.py` (`verify_fixes`), `aegis/intel/scanner.py`.
- **Fix**: Make `verify_fixes` re-run the multi-engine pipeline (or at least the same
  engine set that produced each finding), comparing findings by `template_id`/`matched_at`.
- **Retire**: Phase 4.

### D-06 — Unvalidated configuration & unenforced guardrail (P1)

- **What**: `config/settings.py` reads env vars without validation (bad floats crash;
  unknown providers fall through to OpenAI default; `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`
  is declared in `.env.example` but **never read** anywhere in code).
- **Why it matters**: Silent misconfiguration is a security product's worst failure mode —
  a user might believe they are local-only while a bad `AEGIS_LLM_BASE_URL` sends data
  elsewhere. The authorized-targets guardrail exists as a promise, not a mechanism.
- **Where**: `config/settings.py`, `.env.example`, `agent.py` (legal gate is a prompt, not
  an enforcement).
- **Fix**: Pydantic-settings `Settings` model with validation; explicit provider enum;
  enforce `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` as a hard gate (allowlist-based) in
  `agent.run()` and `server.create_session()`.
- **Retire**: Phase 4 (config) + Phase 6 (security) for the enforcement piece.

### D-07 — Magic-number risk model with no calibration docs (P1)

- **What**: `risk.py` constants (`BASE_BREACH_COST`, `SEVERITY_WEIGHT`, `FINDING_EXPOSURE`,
  the `0.92`, `2.5`, `0.8`, `45` coefficients) are undocumented. No tests pin behavior.
- **Why it matters**: The score is the headline number of the whole product (gauge 88/100,
  "expected loss $X"). If it changes unintentionally, every report and every conversation
  changes. It must be pinned by tests and documented by rationale.
- **Where**: `aegis/reasoning/risk.py`.
- **Fix**: Extract the model into a pure function; property tests (empty findings → 0;
  monotonicity in severity/count; bounded 0–100; known-vector golden test); document each
  constant in the module docstring + `docs/product/`.
- **Retire**: Phase 3 (reasoning contracts) — pin before refactoring around it.

### D-08 — Sequential engine execution / no per-engine budget (P2)

- **What**: `agent._stage_scan` runs httpx → passive → ffuf/nuclei → sqlmap → deepscan →
  feeds serially; each engine has its own subprocess timeout but no overall scan budget, no
  parallelism, no cancellation (web "stop" is absent).
- **Why it matters**: Scan duration ≈ sum of engine times (~5 min on DVWA). As the engine
  set grows (Phase 7 continuous), this becomes unacceptable; cancellation is a UX must
  (Phase 2).
- **Where**: `aegis/intel/engines.py`, `aegis/agent.py`.
- **Fix**: Introduce a scan-runner with per-engine time budgets, optional parallelism for
  independent engines (nuclei ∥ sqlmap ∥ passive), progress + cancel signals through the
  Session.
- **Retire**: Phase 4 (engine scheduler) / Phase 7 (continuous).

### D-09 — `report.py` monolith (1,332 lines) (P2)

- **What**: All three format generators plus all section builders in one module.
- **Why it matters**: Maintenance risk; impossible to extend per-format; the report is the
  flagship artifact, so it deserves structure.
- **Fix**: Split into `reporting/pdf.py`, `reporting/docx.py`, `reporting/excel.py`,
  `reporting/sections.py`, `reporting/styles.py` behind the stable `build()` contract.
- **Retire**: Phase 5 (data architecture) — safe to do alongside typed report data.

### D-10 — LLM output validation is shallow (P2)

- **What**: `attack_path` validates JSON structure (parse + field defaults), but does not
  verify the "no fabrication" contract programmatically: nothing checks that each step's
  `example`/`fix` maps to a real finding, nor that `fix_order` entries exist in the KB.
  `personas`/`narrative`/`chat` outputs are free text.
- **Why it matters**: The golden rule says AI never invents; today it *could* (the prompt
  tells it not to, but nothing enforces it). A hallucinated step in a client report is a
  reputation-ending bug.
- **Fix**: Add an output contract validator (Pydantic) on attack-path JSON; cross-check
  step titles/examples against findings; mark any LLM content that can't be evidenced as
  "hypothesis" explicitly.
- **Retire**: Phase 3 (reasoning contracts).

### D-11 — No auth / tenant model / audit trail (P2 today, P0 at Phase 6)

- **What**: FastAPI has zero auth; anyone who can reach `127.0.0.1:8000` can create scans,
  read all sessions, and download reports. Session registry is in-memory (persisted to
  disk) and process-local.
- **Why it matters**: Fine for a personal local tool; blocks MSSP (S1) and enterprise (S2)
  personas entirely. No audit trail means no compliance story.
- **Fix**: Phase 6 introduces tenants/roles/RBAC/audit/secret handling. Do not bolt on
  half-auth now (would waste the redesign); do design the driver/session model so a
  `tenant_id` column and `actor_id` on events are cheap later.
- **Retire**: Phase 6.

### D-12 — `requirements.txt` incomplete vs. running code (P0, part of D-01)

- **What**: `requirements.txt` lists requests, python-dotenv, PyYAML, python-docx,
  reportlab, openpyxl. The web app also imports fastapi, uvicorn, pydantic, starlette,
  matplotlib, pymupdf (report PNG rendering in E2E), numpy. These exist only in the venv.
- **Why it matters**: A fresh `pip install -r requirements.txt` does not produce a working
  web product.
- **Fix**: Fold into D-01's `pyproject.toml` + lock file.
- **Retire**: Phase 4/5.
- **Status: PARTIAL (D-02's scaffold landed; full lock still open).** The `.venv` is the
  working environment used by CI-equivalent local runs (`pytest` 102 green). A correct
  `pyproject.toml`/lock is still tracked under D-01 (Phase 4/5).

### D-13 — Windows/J:-drive assumptions (P2)

- **What**: Font paths `C:/Windows/Fonts` (with matplotlib fallback — good), subprocess
  `.exe` paths on `J:`, `cmd`-style workflows in docs. No Linux CI story.
- **Why it matters**: Limits contributors, CI, and any cloud deployment (Phase 10).
- **Fix**: Configurable paths (env override), document fallbacks, add cross-platform CI
  matrix in Phase 4.
- **Retire**: Phase 4.

### D-14 — `promo`/monetization is entangled with core agent flow (P3)

- **What**: `aegis.promo.gate` wraps every stage; offers and gates are hard-coded into
  `agent.run()` and `promo/__init__.py` with no configuration.
- **Why it matters**: Product tiers (P2/P3 roadmaps) will want configurable gates. Not a
  bug today — but gate logic should be data, not control flow.
- **Fix**: Make stage gates declarative (config-driven) with `gate`/`offer` as a strategy.
- **Retire**: Phase 8/9 or when monetization config is needed.

### D-15 — No observability / logging discipline (P2)

- **What**: `ui.warn` prints; subprocess failures warn; there is no structured logging, no
  request logging, no scan trace IDs, no metrics.
- **Why it matters**: Debugging multi-engine scans and diagnosing "why did this finding
  appear" needs a trace; enterprise (Phase 6) demands audit + observability.
- **Fix**: Structured logging (stdlib `logging` → JSON), a per-session trace context
  (reuse Session as the context), engine timings recorded per scan.
- **Retire**: Phase 4/5.

### D-16 — Web state/polling → no live push (P3)

- **What**: Dashboard polls `/api/sessions/{sid}/events?since=`. Good enough at 800ms; not
  real-time, not multi-tab safe.
- **Fix**: SSE push over the existing events cursor (natural fit — events are already
  append-only with a cursor).
- **Retire**: Phase 2.

## 2. Severity rollup

| Priority | Items |
|---|---|
| P0 | D-01 packaging, D-02 tests, D-12 requirements lock |
| P1 | D-03 ui hooks, D-04 frontend monolith, D-05 verify_fixes legacy, D-06 config validation, D-07 risk model pinning |
| P2 | D-08 engine scheduler, D-09 report split, D-10 LLM validation, D-11 (future) auth, D-13 cross-platform, D-15 observability |
| P3 | D-14 promo data, D-16 SSE push |

## 3. Ordering principle

P0 + P1 are the **foundation** for Phase 2 (product shell) and must be addressed in
Phase 4/5 refactoring. Nothing here blocks the Phase 1 documentation deliverable, and none
of it requires changing the product's current behavior. The `07_REFACTOR_ROADMAP.md` maps
each D-item to the phase that retires it.
