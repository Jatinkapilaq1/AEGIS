# AEGIS Refactor Roadmap

> Product Bible — Document 07
> Status: Approved draft — Phase 1 (documentation & foundation).
> This roadmap retires the debt items in `06_TECHNICAL_DEBT.md` in a disciplined order.
> **Nothing in this document is scheduled to run during Phase 1.** Each step requires its
> own Analyze → Propose → approval → Implement → Validate cycle.

---

## 0. Principles of the refactor

1. **Behavior-preserving first.** Every step must keep the working product working: the
   same CLI, the same `/api/*` routes, the same session schema (until Phase 5 explicitly
   changes it under the review gate), the same reports, the same extension.
2. **The golden rule is structural.** Discovery (engines) and interpretation (AI) stay
   on opposite sides of a contract. Refactors strengthen that boundary; they never blur it.
3. **Tests before refactor.** No refactoring step begins until the existing behavior is
   pinned by tests (unit for pure logic, the E2E harness for integration). This is the
   validation half of the review-gate discipline.
4. **Small steps, review gates.** Each item below is independently shippable and separately
   reviewable. Do not batch.
5. **Always additive.** Old entry points remain; new ones are introduced alongside, then
   the old one is removed only after equivalence is proven.

## 1. Phase R1 — Foundation & packaging (retires D-01, D-02, D-12)

**Goal**: the repo becomes installable, testable, and verifiable without the author's
machine. No behavior change.

- [ ] Add `pyproject.toml`: project metadata, `dependencies` (all runtime deps including
  fastapi/uvicorn/pydantic/starlette/matplotlib/pymupdf), `[project.optional-dependencies]`
  dev = pytest, ruff, mypy (or pyright). Set `aegis.__version__` as single source.
- [ ] Freeze `requirements.lock` from the working venv.
- [ ] `pip install -e .[dev]` verified on a clean environment (or documented container).
- [ ] Introduce pytest: first tests are **golden tests of pure logic**:
  - `risk.py`: known-vector cases (empty → 0/0/0; critical-heavy → high prob/loss; bounds).
  - `compliance.py`: classify() keyword coverage; map_findings → controls.
  - `fixes.FIX_KB`: every category key exists with summary/steps/verify; `verify_fixes`
    comparing logic.
  - `attack_path._derived_steps` and `_honest_empty` invariants (no fabrication).
  - `settings` parsing (env → values; bad values → clear errors).
- [ ] Move the E2E harness into the repo (`tests/e2e/`) as the integration tier, referenced
  by a documented `make`/`nox`/`just` task (keep `SKIP_A`/`SKIP_B` toggles).
- [ ] Document the golden-rule contracts in module docstrings (`10_ENGINEERING_STANDARDS.md`).

**Validate**: `pip install -e .[dev]` on clean env; `pytest` green; `node tests/e2e/e2e.mjs`
green (28 checks); CLI `main.py` scan still works; web still serves.

## 2. Phase R2 — Configuration hardening (retires D-06 config half)

- [ ] Pydantic-settings `Settings` model: typed, validated, provider enum
  (`ollama|openai|mock`), explicit error on bad values.
- [ ] `AEGIS_LLM_BASE_URL`/key/model/temperature validated; secrets never logged.
- [ ] Configurable `PATHS` via env override (retires D-13 partial) while defaulting to the
  `J:\AEGIS` layout so nothing breaks today.

**Validate**: unit tests on settings; web + CLI boot with defaults; bad env fails fast with
a readable message.

## 3. Phase R3 — Reasoner contracts (retires D-07, D-10)

- [ ] Extract `risk.py` model into a pure, documented, tested function; pin the exact
  formulas as golden tests. Add rationale comments for every constant.
- [ ] Pydantic output schemas for attack-path JSON (`AttackPath`, `AttackStep`); validate
  every LLM response; on schema failure → deterministic `_derived_steps` (already exists).
- [ ] Cross-check each attack step against the findings it cites; any step that cannot be
  evidenced is either dropped or explicitly flagged "hypothesis" in the report.
- [ ] Personas/narrative/chat: add a light groundedness check (must reference provided
  findings; else mark as general guidance).

**Validate**: property tests for risk; adversarial LLM-output tests; E2E attack-path
rendering unchanged; reports identical for the same data.

## 4. Phase R4 — Integration architecture (retires D-03, D-05, D-08, D-15)

**Goal**: decouple the pipeline without breaking the one-pipeline-three-faces property.

- [ ] Introduce `PipelineContext` (or reuse the web `Session`): agent stages receive
  `context` explicitly; `ui` becomes a **strategy** injected at start (ConsoleUI vs
  WebUI), replacing the global `_web_*` monkey-hooks. `settings.LAST_OBSERVATIONS` removed
  (observations travel with the context).
- [ ] Scan runner: engine registry + per-engine time budget + optional parallelism for
  independent engines (nuclei ∥ sqlmap ∥ passive); progress events already flow through
  `ui.emit` → no UI change needed. Add cancellation support surfaced to the web Session.
- [ ] Fix `verify_fixes` to re-run the same multi-engine pipeline (retires D-05); the
  certificate compares apples to apples.
- [ ] Structured logging with a per-session trace id; engine timings recorded.
- [ ] Cross-platform env support (retires D-13): no hard-coded `.exe`; paths from config;
  CI matrix (Windows + Linux) running unit tests + a smoke E2E.

**Validate**: CLI and web E2E both green; two concurrent sessions do not cross-talk
(regression test); `verify_fixes` certificate semantics unchanged; scan timing recorded.

## 5. Phase R5 — Data architecture (retires D-09, continues D-01)

- [ ] Typed domain models (Pydantic) for `Finding`, `Session`, `Risk`, `AttackPath`,
  `Report`; a versioned session schema with a migration path from the current JSON
  (`from_dict` stays as the import path).
- [ ] Split `report.py` into `reporting/{pdf,docx,excel,sections,styles}.py` behind the
  stable `build()` contract.
- [ ] Report data model fed from typed models (retires the ad-hoc dict threading).
- [ ] Repository layer for sessions/reports (file-backed today; interface allows DB later
  in Phase 6).

**Validate**: existing session JSONs still load; `build()` output byte-identical for the
same inputs (golden file tests on the 22-page PDF + DOCX + XLSX); E2E green.

## 6. Phase R6 — Observability & audit (retires D-15 remainder)

- [ ] Structured event/audit records on the Session (who/what/when per action), stored with
  the session; foundation for Phase 6 RBAC/audit.
- [ ] Health/status endpoint enriched (engine availability, last scan durations).

**Validate**: audit entries written for every API mutation; dashboards/E2E green.

## 7. Phase R7 — Frontend shell (retires D-04, D-16)

- [ ] Split the SPA into modules (ES modules, still no CDN / offline): a small state store,
  components for messages/findings/risk-gauge/attack-path/report-card/sidebar, and an
  API client. Polling → SSE (`EventSource` on the existing events cursor).
- [ ] Introduce the design tokens (colors/type/spacing from `09_UI_UX_AUDIT.md`) as CSS
  variables; progressive-disclosure depth L1/L2/L3 implemented on findings.

**Validate**: E2E harness (which targets the DOM) stays green — this is the strongest
regression net; manual walkthrough of all flows.

## 8. What is deliberately NOT in this refactor

- **No** change to the 11-stage workflow or the `/api/*` surface (until a future phase
  explicitly proposes it under the gate).
- **No** auth/tenancy (Phase 6 of the product roadmap, not refactor).
- **No** engine additions (Phase 7 continuous engine, product roadmap).
- **No** UI redesign (that is `08_PRODUCT_ROADMAP.md` Phase 2, product shell) — the R7
  frontend split is structural only.

## 9. Sequence & dependencies

```
R1 (packaging+tests) ──► R2 (config) ──► R3 (reasoner contracts)
        │                                  │
        └───────────────┬──────────────────┘
                        ▼
                 R4 (integration) ──► R5 (data) ──► R6 (audit)
                        │
                        └─────────► R7 (frontend split)
```

R1 is the prerequisite for everything. R2 and R3 can run after R1 in either order. R4
depends on R1+R3 (contracts must be pinned before decoupling). R7 depends on R4 (session
streaming) and R1. R5/R6 after R4.

## 10. Definition of done per step

- Tests added for the changed surface, green.
- E2E harness green (28 checks) after each step.
- CLI + web + extension still work.
- No `TODO`/`FIXME` left behind; debt register (`06`) updated: the item is marked retired.
- Product Bible updated (`07` and `08` as needed) and the gate for the next step approved.
