# AEGIS Current Architecture Review

> Product Bible — Document 05
> Status: Approved draft — Phase 1 (documentation & foundation).
> This is a review of the codebase **as it exists today** (August 2026), written to feed
> `06_TECHNICAL_DEBT.md` and `07_REFACTOR_ROADMAP.md`. It describes what is, not what
> should be.

---

## 1. Executive summary

AEGIS is a **local, AI-driven web-application security agent** with three faces: a console
CLI agent (`main.py` → `aegis/agent.py`), a FastAPI web dashboard (`web.py` →
`aegis/web/server.py` + single-page frontend), and a Manifest V3 browser extension
(`phishguard/`). All three are driven by the **same 11-stage agent workflow**, which is the
single most important architectural decision in the codebase.

The architecture is **sound at the conceptual level and thin at the structural level**:
excellent product logic (golden rule, no-fabrication reasoning, deterministic risk,
professional reports, live feeds) wrapped in a small, tightly-coupled set of modules with
no packaging, no test suite in the repo, and several integration seams that only work
because the process is single-user and single-process.

The codebase is small and readable (~4,800 lines of Python across ~25 modules, plus a
1,139-line single-file frontend and a 442-line extension content script). It is
deliberately **monolithic-by-design-so-far**: one FastAPI app, one `agent.py` orchestrator,
one `report.py` report builder, one `index.html`. That is a strength for the current stage
and the primary constraint for the next stage.

## 2. Topology (how the pieces fit)

```
                        ┌────────────────────────────────────────────┐
                        │                 main.py                    │
                        │        (console entry point, 4 lines)      │
                        └───────────────────┬────────────────────────┘
                                            │ run()
                        ┌───────────────────▼────────────────────────┐
                        │              aegis/agent.py                 │
                        │    The 11-stage orchestrator (347 lines)   │
                        │  - gates every stage via aegis.promo       │
                        │  - binds output through aegis.ui            │
                        └──┬─────────┬──────────┬───────────┬─────────┘
                           │         │          │           │
              ┌────────────▼──┐  ┌───▼────┐  ┌──▼────────┐  └──────────────┐
              │  aegis.intel  │  │ aegis. │  │ aegis.    │  │  aegis.       │
              │  (engines,    │  │reasoning││ reporting │  │  compliance   │
              │   passive,    │  │ (llm,  │  │ (report, │  │  fixes        │
              │   feeds, ...) │  │ risk,  │  │  personas)│  │  promo        │
              └───────┬───────┘  └────┬───┘  └────┬──────┘  └───────┬──────┘
                      │               │           │                  │
      external tools: │               │           │                  │
      httpx, ffuf,    │               │           │                  │
      nuclei, sqlmap, │               │           │                  │
      NVD/KEV API     │               │           │                  │
      Ollama/OpenAI   │               │           │                  │
                      │               │           │                  │
        ┌─────────────▼───────┐  ┌────▼────┐  ┌───▼───────┐   ┌───────▼────────┐
        │  aegis/web/server.py│  │ driver  │  │ report.py │   │  index.html    │
        │   FastAPI (167 ln)  │  │ Session │  │ PDF/DOCX/ │   │ single-page UI │
        │   /api/* 11 routes  │  │ Registry│  │ Excel     │   │  (1,139 lines) │
        └─────────────────────┘  └─────────┘  └───────────┘   └───────┬────────┘
                                      ▲                              │
                                      └────── attach_ui() ────────────┘
                          (the SAME agent pipeline drives CLI + web)
```

### The key binding: `aegis/ui.py` monkey-hooks

The console agent and the web dashboard share **one pipeline** via a global hook
mechanism in `aegis/ui.py`:

- `ui._web_emit / _web_ask / _web_data` are module-level globals, initially `None`.
- `driver.attach_ui()` (called by the web server) swaps these globals to functions that
  push events into the `Session` event queue.
- Every `ui.*` call the agent makes therefore streams to the browser session *and* (when
  no web driver is attached) prints to the console.

**Consequence:** there is exactly one implementation of the scan workflow. The web UI is a
remote control + rendering of the CLI agent. This is elegant and is the reason the E2E
harness could verify the exact same behavior in both faces. It is also the main coupling
point to preserve (and formalize) during refactoring.

## 3. Module-by-module review

### 3.1 Entry points

| File | Lines | Role |
|---|---|---|
| `main.py` | 4 | Console entry point: `from aegis.agent import run; run()`. |
| `web.py` | 4 | Web entry point: `uvicorn.run("aegis.web.server:app", host="127.0.0.1", port=8000)`. |

### 3.2 `aegis/agent.py` (347 lines) — the orchestrator

Runs the 11-stage workflow with a permission gate before each stage (via
`aegis.promo.gate`). Key behaviors:

- **Stages**: intro → target collection → gate(scan) → fingerprint → scan (5 engines +
  DeepScan + feeds + dedupe) → gate(connect) → attack path → gate(risk) → risk + narrative
  → gate(explain) → doctor explainer → compliance + fix playbook → report build (user picks
  format) → gate(personas) → persona summaries → gate(fix) → fix loop + certificate →
  gate(compliance) → compliance narrative → gate(integrations) → gate(monitor) → exit promo.
- **Source-target branch**: if `source_scan.is_source_target(target)`, Stage 2 becomes a
  repo scan instead of a URL scan.
- **DeepScan gate**: only runs the authenticated DVWA DeepScan when the target smells like
  DVWA (name/title heuristics) — not run blindly.
- **Dedupe**: findings deduped by `(name, matched_at)`.
- **Observations**: collected from passive probes, stored in
  `settings.LAST_OBSERVATIONS` (a module-level mutable — see debt), attached to reports
  and the honest-empty attack path.
- **Emit**: findings/attack/risk/narrative/report are `ui.emit_data`'d so the web session
  stores them.

**Strengths**: single source of truth for the whole product flow; gates are centralized;
honest-empty behavior on no findings.
**Weaknesses (structural)**: `run()` is one 80-line function; stages are functions that
reach directly into `ui`, `settings`, `report_mod`, `personas_mod`; observations smuggled
through `settings` as a mutable global; report stage is not gated (format is asked but the
personas gate follows); `_stage_fix` calls `verify_fixes` which calls `scanner.run_nuclei`
(a legacy single-URL wrapper) rather than the multi-engine pipeline.

### 3.3 `aegis/ui.py` (97 lines) — console + web hook layer

- Banner, colors, `header/info/warn/ok/fail`, `ask`, `confirm`, `promo`, `emit_data`,
  `attach_ui`/`detach_ui`, `KIND_MAP`.
- `ask()` uses the `_web_ask` hook when attached (returns the web-answered value);
  `confirm()` likewise. `emit`/`emit_data` push events.

### 3.4 `aegis/intel/` — the lab (discovery layer)

| Module | Lines | Role |
|---|---|---|
| `engines.py` | 267 | Subprocess wrappers for httpx (`probe_urls`, `probe_tech_only`), ffuf (`discover_content`), sqlmap (`run_sqlmap`, batch/smart, capped at 6 param URLs), nuclei (`run_nuclei_multi` over a URL list); `normalize_finding` maps raw nuclei JSON into the common finding schema; `_run` wraps subprocess with timeout + `errors="replace"`. |
| `passive.py` | 191 | AEGIS Passive: security-header checks (HSTS/CSP/XCTO/XFO/Referrer-Policy/Permissions-Policy), cookie flags (HttpOnly/Secure/SameSite), TLS checks, sensitive-path exposure (`/security.txt`, `.git/config`, `.env`, `phpinfo`, backups, `wp-config`, `xmlrpc`), directory listing, robots/sitemap/in-page link crawl (`extract_links`). |
| `feeds.py` | 116 | Live NVD (`nvd_cves_for_product`) + CISA KEV (`known_exploited_vulnerabilities`) with a 3600s file cache under `data/feeds_cache/`; `enrich_with_feeds` adds KEV-exploited CVEs as findings and merges by template_id/name. |
| `fingerprint.py` | 81 | Tech-stack detection: server, `X-Powered-By`, generator meta, cookies, title; regex-based. |
| `source_scan.py` | 128 | Repo targets: shallow git clone to `data/source_scans/`, then `SECRET_PATTERNS` + `INSECURE_PATTERNS` grep for secrets / insecure code. |
| `deepscan.py` | 152 | `DeepScanner`: DVWA login with CSRF token handling (`TOKEN_RE`), then probes: SQLi, reflected XSS, command injection, LFI/path traversal, brute-force/rate-limit. Returns findings in the common schema. |
| `scanner.py` | 59 | Legacy single-URL Nuclei wrapper (used only by `fixes.verify_fixes`). |

**Strength**: every engine normalizes into one finding schema; feeds keep knowledge
unbounded; engines are time-bounded and degrade gracefully (engine missing → warn + skip).
**Weakness (structural)**: subprocess orchestration is procedural and sequential (httpx →
passive → ffuf/nuclei → sqlmap → deepscan → feeds); no engine parallelism, no per-engine
timeout budget, no cancellation; scan duration is roughly the sum of engine runtimes
(observed ~4.5–5.5 min on DVWA).

### 3.5 `aegis/reasoning/` — the doctor (AI layer)

| Module | Lines | Role |
|---|---|---|
| `llm.py` | 74 | `LLM` class: provider-agnostic OpenAI-compatible client; `enabled` probe; `chat()` → `chat/completions`; `MockReasoner` offline fallback (deterministic canned answers). Default provider `ollama` → `http://localhost:11434/v1`, model `llama3.2`. |
| `attack_path.py` | 206 | Structured, no-fabrication kill-chain builder. SYSTEM prompt demands strict JSON (`intro` / `steps[{title,action,tool,example,why,impact,fix}]` / `fix_order`). Never invents: empty scan → `_honest_empty()` (hardening signals from observations if present, else a true empty chain). Robust `_parse_json` (strips fences, finds braces), markdown fallback parser, and a **deterministic `_derived_steps`** chain when the LLM is down. |
| `risk.py` | 96 | Quantitative model: `BASE_BREACH_COST` (small 120k / medium 1M / large 5M), `SEVERITY_WEIGHT`, `FINDING_EXPOSURE`. `probability = min(0.95, weight_sum/(2.5+weight_sum) × count_factor + exploited_boost)`; `expected_loss = base × probability × exposure`; `score = min(100, max(5, prob×100×0.8 + (loss/base)×45))`. Empty findings → honest zero-risk result. `narrate()` uses the LLM as a risk consultant, grounded only in provided numbers. |

**Strength**: deterministic fallbacks for every AI path; schema-enforced structured output;
honest-empty invariants. **Weakness**: risk model constants are magic numbers with no
documentation of calibration or unit-test coverage; LLM outputs are validated loosely
(JSON parse only) — see `06_TECHNICAL_DEBT.md`.

### 3.6 `aegis/reporting/` — the report layer

| Module | Lines | Role |
|---|---|---|
| `report.py` | 1,332 | The "golden booklet" generator. `build()` dispatches to `_to_pdf` / `_to_docx` / `_to_excel`. PDF: branded cover, TOC, exec summary with matplotlib severity chart, findings register with doctor-style explanations (`_find_doctor`) and CWE hints, evidence-linked attack-path with command demos, risk drivers, compliance mapping, remediation playbook, configuration observations, appendix (glossary, tools, references). Uses registered TrueType fonts (Arial/Consolas, DejaVu fallback via matplotlib) for correct Unicode. 22-page PDF verified from the real DVWA scan. |
| `personas.py` | 26 | CEO/CTO/Developer summaries via the LLM, grounded in findings/attack/risk. |

**Strength**: genuinely consultancy-grade output; deterministic structure with
LLM-assisted explanations; all three formats share one `_base_data`. **Weakness**: 1,332
lines in one module; section builders are long functions; DOCX/Excel paths are thinner than
PDF; hard-coded `C:/Windows/Fonts` paths with graceful matplotlib fallback.

### 3.7 `aegis/web/` — the dashboard

| Module | Lines | Role |
|---|---|---|
| `server.py` | 208 | FastAPI app. Routes: `GET /`, `POST /api/sessions`, `GET /api/health`, `GET /api/sessions`, `GET /api/lookup?url=`, `GET /api/sessions/{sid}/events?since=`, `POST /api/sessions/{sid}/answer`, `POST /api/sessions/{sid}/report?fmt=`, `POST /api/sessions/{sid}/chat`, `GET /api/reports`, `GET /api/reports/{name}`, plus static mount. Pydantic models: `ScanRequest`, `AnswerRequest`, `ChatRequest`. `_latest_report()` finds most recent `AEGIS_audit_*`. |
| `driver.py` | 211 | `Session` class (event queue, thread, answers queue, state machine pending/running/done/error, `snapshot(since)`, `post_answer`, persist/`from_dict`), `Registry` (create/get/lookup/list, dedupe by active target → `reused: true`, prune to ~6/12), persistence to `data/sessions/<sid>.json`, resume, `attach_ui`/`detach_ui`. |
| `static/index.html` | 1,139 | Single-file SPA. Chat-stream UI (messages, stages, typing indicator), findings cards with severity chips, risk gauge, attack-path markdown render, report download card, prompt widgets with autopilot, Doctor chat composer, sidebar sessions with filter + relative timestamps, reports modal (30 most recent), welcome lookup hint, deep links (`?target=`, `?sid=`), copy-target button, auto-approve toggle. No CDN, fully offline. |

**Strength**: the session/driver layer gives persistence, resume, dedupe, and streaming —
real product infrastructure, not a demo. The `/api/lookup` route is the contract the
browser extension consumes. **Weakness**: frontend is one giant `<script>` block; no build
step, no templating, no componentization; state held in a global `state` object; polling
for events (`poll()`) rather than SSE/WebSocket.

### 3.8 `aegis/fixes/` (223 lines)

`FIX_KB`: deterministic per-category remediation playbooks (summary/steps/commands/verify)
for sql-injection, xss, rce, default-login, weak-credentials, misconfig, exposure,
outdated, tls, disclosure, redirect, ssrf, generic. `generate_fix()` enriches with an LLM
note when available (deterministic base is always used). `verify_fixes()` re-scans via the
legacy `scanner.run_nuclei` and compares template IDs. `certificate()` → PASS / PARTIAL /
FAIL.

### 3.9 `aegis/compliance/` (129 lines)

`CONTROL_LIBRARY` (ISO 27001 A.8.x/A.9.x/A.12.x, SOC 2 CC6/CC7/CC8, GDPR Art 32/25/5(1)(f));
`CATEGORY_CONTROLS` maps finding categories → controls; `classify()` keyword-scores a
finding into a category; `map_findings()` → NON-COMPLIANT rows per finding; `narrative()`
LLM compliance summary; `summary_counts()`.

### 3.10 `aegis/promo/` (96 lines)

`PLANS` (guardian/vault/night_watch/compliance/deep_scan) and `OFFERS` (stage-matched
upsells with freebies). `gate(stage, message)` asks permission; on "no" it fires the offer,
then re-confirms. `offer()` prints message + freebie + related tier.

### 3.11 `phishguard/` — the browser extension (MV3)

- `manifest.json` (1,018 B): background service worker + content script + popup; permissions
  scoped to local AEGIS (`127.0.0.1:8000`); icons 16/32/48/128.
- `background.js` (8,078 B): toolbar badge + `/api/lookup` calls; typo-squatting lookalike
  detector (edit distance + character swap) against scanned domains.
- `content.js` (6,237 B): in-page pill (OK/WARN/HIGH/OFF) + local page signals (login over
  HTTP, cross-origin login form).
- `popup.html/js/css`: popup with risk gauge, scan button, configurable server URL.

## 4. Data model (as persisted)

Session JSON (`data/sessions/<sid>.json`) contains: `sid`, `target`, `created_at`,
`state`, `findings[]` (common schema), `attack` (attack-path result), `risk` (risk dict),
`narrative`, `report` (path + fmt), `events[]` (streamed UI events), plus `answers`.
The finding schema (common contract across all engines):
`template_id, name, severity, matched_at, info, tags, source, exploited, reference,
evidence` (plus observations).

## 5. Configuration model

`config/settings.py` (53 lines): `PATHS` (everything on `J:\`, never `C:`), `SCAN_WORKDIR`,
LLM settings from env (provider/base_url/key/model/temperature), feed cache TTL,
NVD/KEV API URLs, DVWA creds, `SEVERITY_RANK`. `.env` loaded from repo root. Env vars are
read unvalidated (see debt). `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=true` is declared in
`.env.example` but not enforced in code.

## 6. Public API surface (stable contract — must not break)

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Dashboard SPA |
| POST | `/api/sessions` | Create (or reuse) a session; body `{target}` → `{sid, target, reused}` |
| GET | `/api/health` | `{ok, llm, model}` — used by extension + dashboard |
| GET | `/api/sessions` | Session list with severity counts |
| GET | `/api/lookup?url=` | Domain status for extension / welcome hint |
| GET | `/api/sessions/{sid}/events?since=` | Event stream snapshot (resume/streaming) |
| POST | `/api/sessions/{sid}/answer` | Answer a gate prompt `{answer}` |
| POST | `/api/sessions/{sid}/report?fmt=pdf\|docx\|excel` | Generate any format on demand |
| POST | `/api/sessions/{sid}/chat` | Doctor chat `{message}` → `{reply}` |
| GET | `/api/reports` | Latest 30 report files |
| GET | `/api/reports/{name}` | Download a report file |

## 7. Runtime characteristics observed

- **Scans are sequential and slow-ish**: DVWA full scan ≈ 4.5–5.5 min (nuclei dominates).
  The web session streams progress, so the UX hides it well.
- **Local & private**: default LLM is local Ollama (llama3.2); no external data egress in
  the scan path except live feeds (NVD/KEV) and nuclei template updates.
- **Single-process, single-user**: FastAPI + thread per session; no auth, no tenant
  isolation. Extension talks to `127.0.0.1:8000` only.
- **Offline-resilient**: engines missing → skip with warning; LLM down → mock reasoner /
  deterministic fallbacks; feeds down → cache or empty enrich. The product still produces
  a report with whatever the lab produced.

## 8. What works well (protect these)

1. **One pipeline, three faces** (CLI = web = extension data source). Do not break it.
2. **The golden rule** enforced in code (findings only from engines; LLM interprets).
3. **Honest-empty paths** (no-findings risk narrative, empty attack chain).
4. **Deterministic fallbacks** for every LLM path.
5. **Session persistence, resume, and dedupe** — real product behavior.
6. **Stable, documented `/api` surface** consumed by the extension and E2E harness.
7. **Professional report generator** with three formats.
8. **Live, cached feeds** (NVD + KEV) keeping knowledge unbounded.
9. **E2E harness** (`J:\AEGIS\.tmp\e2e\e2e.mjs`) verifying both faces (28 checks green).

## 9. What needs attention (details in `06_TECHNICAL_DEBT.md`)

- No packaging (`pyproject.toml`), no version management, stale/incomplete
  `requirements.txt` (missing fastapi/uvicorn/pydantic/starlette/matplotlib/pymupdf).
- No test suite in the repo (only the external E2E harness).
- `ui.py` global hooks = coupling + a global mutable `settings.LAST_OBSERVATIONS`.
- Single 1,139-line `index.html`; polling instead of SSE/WebSocket.
- Legacy `scanner.py` used by `verify_fixes` (inconsistent with multi-engine pipeline).
- Unvalidated env config; `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` not enforced.
- Magic-number risk model with no calibration docs.
- Sequential engine execution; no parallelism or per-engine budget.
- No auth/tenant model (fine today, blocks enterprise — Phase 6).
