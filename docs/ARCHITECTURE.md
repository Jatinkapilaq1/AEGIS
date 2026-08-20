# AEGIS - Architecture & Workflow

An AI security agent that scans a website, chains its weaknesses into an attack path,
quantifies risk in dollars, explains everything like a doctor, and produces a
professional audit report (PDF / DOCX / Excel).

## The golden rule

> **AI = the doctor (interprets, explains, reports).**
> **Live feeds = the lab equipment (discovers, verifies, stays current).**
> The AI never *invents* a vulnerability from training memory. Discovery is always done
> by the live intel engine. This keeps knowledge unbounded and never stale.

## Workflow (11 stages, each followed by a permission gate)

```
[ 1] INTRO      - explain purpose, legal warning, ask for the link + permission
[ 2] FINGERPRINT- detect tech stack + versions (httpx headers, generator meta, cookies)
[ 3] SCAN       - MULTI-ENGINE live scan, normalized into one shared finding schema:
                 httpx probe -> AEGIS Passive (headers/cookies/TLS/exposure)
                 -> ffuf content discovery + link crawl -> Nuclei templates
                 -> sqlmap (smart SQLi) -> DeepScan (login-protected apps only)
                 -> feeds enrichment (NVD + CISA KEV)
[ 4] FEEDS      - live NVD + CISA KEV queries enrich findings (never stale data)
      GATE -> risk:          if NO -> promo suggestion for the declined layer
[ 5] CONNECT    - LLM chains findings into an ATTACK PATH (structured, evidence-linked,
                  never fabricated: empty scan -> honest "no findings" chain)
      GATE -> explain
[ 6] RISK       - probability of breach + expected loss in dollars
      GATE -> report
[ 7] EXPLAIN    - doctor layer: ELI5 / flowchart / command example per finding
      GATE -> format choice
[ 8] REPORT     - professional audit in PDF / DOCX / Excel (user picks format):
                 cover, TOC, exec summary with chart, findings register with evidence,
                 attack-path demos, risk drivers, compliance, playbook, appendix
      GATE -> personas
[ 9] PERSONAS   - CEO one-pager / CTO diagram / Developer commands
      GATE -> fix
[10] FIX LOOP   - 'fix it, then prove it': apply fixes, re-scan, verify, certify
      GATE -> compliance
[11] EXTRAS     - compliance evidence, Jira/Slack integrations, continuous monitoring
      END -> exit promo
```

## Promotional layer

Every gate's "NO" triggers a creative, stage-matched upsell (never a pushy ad).
Tiers: GUARDIAN (free hook) -> THE VAULT (audit) -> NIGHT WATCH (monitoring).
Always pair a freebie with the paid offer.

## Directory layout

```
J:\AEGIS\
  main.py                 entry point (runs the agent in the console)
  web.py                  entry point (uvicorn server for the web UI)
  config\settings.py      paths + env config (everything on J:, never C:)
  aegis\
    agent.py              multi-engine workflow orchestrator with gates
    ui.py                 console colors, prompts, confirmations + UI attach hooks
    intel\
      fingerprint.py      tech stack detection
      engines.py          engine wrappers: httpx, ffuf, sqlmap, nuclei (normalized findings)
      passive.py          AEGIS Passive: headers, cookies, TLS, exposure, link crawl
      source_scan.py      shallow git clone + secrets/insecure-pattern scan (repo targets)
      scanner.py          standalone single-URL Nuclei wrapper (legacy path)
      deepscan.py         authenticated DeepScan probes (SQLi, XSS, RCE, LFI, brute-force)
      feeds.py            live NVD + CISA KEV queries (cached to J:)
    reasoning\
      llm.py              OpenAI-compatible client + offline mock fallback (Ollama)
      attack_path.py      structured, no-fabrication kill-chain builder
      risk.py             breach probability + expected-loss model
    reporting\
      report.py           professional PDF / DOCX / Excel audit generator
      personas.py         CEO / CTO / Developer summaries
    web\
      server.py           FastAPI routes (sessions, events, answers, reports, chat)
      driver.py           Session/Registry: dedupe, persistence, resume
      static\index.html   single-page dashboard (no CDN, offline)
    promo\__init__.py     stage-matched promotional offers
  tools\
    nuclei\               nuclei engine binary
    httpx\                httpx probe binary (v1.10.0)
    ffuf\                 ffuf fuzzer binary (2.2.1)
    wordlists\            webcommon.txt (ffuf content-discovery word list)
  data\
    templates\            nuclei templates (auto-updated)
    feeds_cache\          NVD / KEV JSON cache
    scan_tmp\             per-scan work dir (reports' charts, nuclei input files)
    sessions\             persisted session state (*.json)
    web_e2e_test2.py      end-to-end regression harness
  reports\                generated audit reports
  docs\                   this file
```

## Live intel engine (why data is never bounded)

- NVD CVE API  -> all CVEs ever published (back to 1999), matched to fingerprint
- CISA KEV     -> vulnerabilities attackers are exploiting right now
- Nuclei templates repo -> updated daily by the research community
- Local binaries: httpx (probing/fingerprint), ffuf (content discovery),
  sqlmap (SQLi), nuclei (template scanning), all normalized into one finding schema
- (Future) OSV / GitHub Advisories, Exploit-DB, researcher blog web-search watch

## Build state

| Module        | Status        |
|---------------|---------------|
| fingerprint   | DONE          |
| engines (httpx/ffuf/sqlmap/nuclei wrappers) | DONE |
| passive (headers/cookies/TLS/exposure/crawl) | DONE |
| source_scan (git secrets + insecure patterns) | DONE (repo targets) |
| scanner       | DONE (legacy single-URL nuclei) |
| deepscan (login-based active probes) | DONE |
| feeds         | DONE          |
| attack_path (structured, no-fabrication) | DONE |
| risk          | DONE          |
| explainer     | BASIC (cli)   |
| report (professional pdf/docx/excel) | DONE |
| personas      | DONE          |
| promo/gates   | DONE          |
| fix-loop + certificate | DONE |
| compliance (SOC2/ISO27001/GDPR) | DONE |
| LLM via Ollama (local, free) | DONE |
| integrations  | STUB          |
| monitoring    | STUB          |
| web UI + session persistence/dedupe | DONE (FastAPI + single-page dashboard) |

## Phase 2 (money layer) - COMPLETE

- Local Ollama (v0.32.5) installed on J with llama3.2 - real reasoning, free, private.
  Your scans never leave the machine - a genuine selling point for security work.
- Compliance engine maps every finding to SOC 2 / ISO 27001 / GDPR controls and
  writes an executive compliance narrative.
- Fix-it-prove-it: per-finding remediation playbook (knowledge base + LLM fixes),
  verification re-scan, and a PASS/PARTIAL/FAIL certificate.
- All three report formats now include: Compliance Mapping, Remediation Playbook,
  and Fix Verification Certificate sheets/sections.
- DeepScan (Stage 2b): when the target is a login-protected app like DVWA, AEGIS
  logs in with CSRF token handling and runs active, exploited probes. Verified live
  against DVWA: SQLi (critical), Command Injection/RCE (critical), Reflected XSS (high),
  LFI via path traversal (high), missing brute-force protection (medium). These flow
  through attack path, risk-in-dollars, doctor explainer, and all report formats.

## Phase 3 (web UI) - COMPLETE

- FastAPI backend (`aegis/web/server.py`) + session engine (`aegis/web/driver.py`).
  The driver binds to `aegis/ui.py`, streaming every stage as events and turning the
  CLI's prompts into API-answerable questions - the SAME agent pipeline runs in both
  CLI and browser.
- Single-page frontend (`aegis/web/static/index.html`): professional AI-assistant
  interface (ChatGPT/Claude/opencode standard) - left sidebar with session history,
  conversational message stream (stages, findings cards by severity, risk metrics,
  attack-path markdown, report download card), inline prompt widgets with auto-pilot,
  and a Doctor chat composer (LLM-backed Q&A). No CDN, fully offline.
- Run with: `python web.py` -> http://127.0.0.1:8000 (backend: FastAPI/uvicorn on 8000).

## Phase 4 (multi-engine deep scanning) - COMPLETE

The old single Nuclei pass was replaced with a normalized multi-engine pipeline
orchestrated by `aegis/intel/engines.py`:

- **httpx** probes the target, extracts server/tech/headers, and fingerprints the
  final URL (redirects followed).
- **AEGIS Passive** (`passive.py`) checks security headers, cookie flags, TLS posture,
  sensitive paths (`.git/config`, `.env`, backups, `phpinfo`, `wp-config`, `xmlrpc`,
  `security.txt`), directory listing, and crawls robots.txt/sitemap/in-page links.
- **ffuf** content discovery with `-ac` (auto-calibration) against the bundled word
  list, plus the link crawl for candidate URLs.
- **Nuclei** runs the daily-updated template set (rate-limited, targets file).
- **sqlmap** batch/smart mode, capped at 6 parameterized URLs, injected when a
  candidate SQLi surface exists.
- **DeepScan** is now gated on the target actually being a login-protected lab app
  (DVWA/name/title match), not run blindly.
- **NVD + CISA** feeds enrich the combined result set.

Every engine normalizes into one shared finding schema (`normalize_finding`), then
the agent dedupes (`_dedupe`) and feeds the result through the attack path, risk,
explainer and report. Verified end-to-end on DVWA: **17 findings**
(3 critical, 2 high, 5 medium, 5 low, 2 info) across passive checks, DeepScan probes
(SQLi, XSS, command injection, LFI, brute-force) and security.txt.

## Phase 5 (no-fabrication structured reasoning) - COMPLETE

- `reasoning/attack_path.py` now builds a structured JSON chain where every step
  carries `title / action / tool / example / why / impact / fix` and must reference a
  real finding. When the scan has no findings it returns an honest empty chain instead
  of inventing one; a deterministic fallback builds steps without the LLM when the
  model is unavailable.
- `reasoning/risk.py` was rewritten (score, severity breakdown, top drivers, chart data,
  empty-narrative path). Data ordering in the UI was fixed so risk + narrative render
  right after the findings.

## Phase 7 (professional report redesign) - COMPLETE

`reporting/report.py` was rewritten as a consultancy-grade document:

- PDF: branded cover page, table of contents, executive summary with a matplotlib
  severity chart, findings register with per-finding evidence blocks, attack-path
  sections with curl demonstrations, risk drivers table, compliance mapping,
  remediation playbook, configuration observations, and an appendix; page headers and
  footers throughout. All style names are `AX*` prefixed to avoid reportlab stylesheet
  collisions.
- DOCX and XLSX structured equivalents (XLSX has one sheet per section).
- A 22-page PDF was generated from the real DVWA scan and verified section-by-section.

## Phase 8 (PhishGuard + UI/UX add-ons) - COMPLETE

- **`phishguard/` browser extension (Chrome/Edge, Manifest V3)**: live phishing shield
  wired to the local AEGIS server. Toolbar badge + in-page pill + popup show
  HIGH/WARN/OK/OFF based on real scan history (`/api/lookup`), a typo-squatting
  lookalike detector against your own scanned domains (edit-distance + character-swap
  heuristics), and local page signals (login over HTTP, cross-origin login form
  action). Load unpacked from `chrome://extensions`; server URL configurable in the
  popup. Every request stays on `127.0.0.1:8000`.
- **Server additions**: `GET /api/lookup?url=` returns the best matching session
  summary (risk, severity counts, top findings, report) for a hostname;
  `POST /api/sessions/{sid}/report?fmt=pdf|docx|excel` generates any format on demand
  from persisted scan data (deterministic fix playbook, no LLM round-trips);
  `/api/sessions` now includes per-session severity counts.
- **Dashboard add-ons**: multi-format download buttons on the report card (lazy
  generate DOCX/Excel/PDF), session filter + relative timestamps + severity chips in
  the sidebar, per-finding **Explain** button (doctor chat), risk gauge in metrics,
  copy-target button, persistent auto-approve toggle, welcome-screen "already
  scanned?" lookup hint, and deep links (`/?target=…` prefill, `/?sid=…` resume).

## Session persistence & dedupe - COMPLETE

- `web/driver.py`: a Registry dedupes sessions by target - a new scan for an already
  **active** target returns the existing session (`reused: true`), so two scans never
  run concurrently against one site. Session history in the sidebar shows one entry per
  target (most recent wins, pruned to ~6/12).
- Finished sessions persist to `data/sessions/<sid>.json` and reload on restart
  (`from_dict`/`persist`). Answered prompts are marked `answered` so resuming a finished
  session does not replay old questions; the UI shows the existing findings/report.
- The web server returns the `reused` flag on session create, and `/api/sessions/{sid}/events`
  streams events since a cursor (`?since=`), letting the dashboard resume running scans.
