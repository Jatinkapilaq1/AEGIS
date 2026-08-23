# AEGIS

AI-native security assessment, investigation and remediation
in one interactive workspace.

<!-- ![AEGIS Workspace](docs/assets/aegis-workspace.png) -->

[Quick Start](#quick-start) · [How It Works](#what-aegis-does) · [Platform Support](#platform-support)

---

AEGIS brings reconnaissance, vulnerability discovery, attack-path reasoning, risk analysis, and reporting into one interactive workspace. It continuously combines automated security engines with AI-powered investigation to assess a target you own, explain what it finds, and produce a professional audit report.

---

## What AEGIS does

```
Target Authorization
       ↓
Reconnaissance
       ↓
Vulnerability Analysis
       ↓
Attack Path Reasoning
       ↓
Risk Prioritization
       ↓
AI Investigation & Remediation
       ↓
Report (PDF / DOCX / Excel)
```

AEGIS guides you through each phase. You authorize a target, AEGIS performs automated reconnaissance and vulnerability scanning, reasons about how findings chain into attack paths, prioritizes by risk, and lets you investigate and remediate findings interactively. When you are done, AEGIS generates a professional audit report.

<!-- ![Assessment in progress](docs/assets/aegis-assessment-running.png) -->

---

## Requirements

- **Python 3.12.x** (tested; Python 3.14 is not yet supported)
- **Git**
- **Windows** (Linux and macOS are not yet officially validated)

Optional:
- **[Ollama](https://ollama.com/)** with a pulled model (e.g. `ollama pull llama3.2`) for AI-powered investigation. AEGIS runs in full offline mode without it — scanning, findings, risk, reports all work.

---

## Quick Start

```bash
git clone https://github.com/Jatinkapilaq1/AEGIS.git
cd AEGIS
```

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python web.py
```

Then open **http://127.0.0.1:8000** in your browser.

---

## Your first assessment

1. Open the AEGIS workspace in your browser.
2. Click **New Assessment**.
3. Enter a target you own or are authorized to test.
4. Confirm authorization when prompted.
5. Watch the assessment progress through recon, scanning, attack-path analysis, and risk scoring.
6. Review findings and risk in the workspace.
7. Investigate or remediate findings as needed.
8. Generate your report (PDF, DOCX, or Excel).

<!-- ![Findings and risk](docs/assets/aegis-findings-risk.png) -->

---

## Configuration

AEGIS works with zero configuration. All settings have sensible defaults.

Copy `.env.example` to `.env` and edit as needed:

```bash
cp .env.example .env
```

Key environment variables:

| Variable | Default | Description |
|---|---|---|
| `AEGIS_LLM_PROVIDER` | `ollama` | LLM provider (`ollama` or `openai`) |
| `AEGIS_LLM_MODEL` | `llama3.2` | Model name |
| `AEGIS_LLM_API_KEY` | (empty) | API key for non-Ollama providers |
| `AEGIS_LLM_BASE_URL` | `http://localhost:11434/v1` | LLM endpoint |
| `AEGIS_ENV` | `development` | Environment mode |
| `BIND_HOST` | `127.0.0.1` | Server bind address |
| `BIND_PORT` | `8000` | Server port |

See `.env.example` for the full list.

### LLM configuration

AEGIS works with or without a language model. **Without a reachable LLM, AEGIS retains full automated scanning, findings, risk scoring, attack-path analysis, and report generation** — only AI-powered conversation is unavailable.

Run `python web.py --check` before starting to verify your LLM configuration.

#### Option A: Local Ollama (free)

Install [Ollama](https://ollama.com), pull a model, and start the server:

```bash
ollama pull llama3.2
ollama serve
```

Then in `.env`:

```
AEGIS_LLM_PROVIDER=ollama
AEGIS_LLM_BASE_URL=http://localhost:11434/v1
AEGIS_LLM_MODEL=llama3.2
```

#### Option B: Any OpenAI-compatible provider

AEGIS supports any provider that exposes the OpenAI-compatible `/chat/completions` API, including OpenRouter, OpenAI, Groq, and others.

Example with [OpenRouter](https://openrouter.ai):

```
AEGIS_LLM_PROVIDER=openai
AEGIS_LLM_BASE_URL=https://openrouter.ai/api/v1
AEGIS_LLM_API_KEY=<your-key>
AEGIS_LLM_MODEL=<supported-model>
```

> **Note:** Model availability varies by provider. The model `google/gemini-3.5-flash-lite` was validated during development on OpenRouter but may change or become unavailable.

---

## Security and responsible use

> **Use AEGIS only against systems you own or have explicit authorization to test.**

Scanning systems without authorization is illegal in most jurisdictions. AEGIS includes multiple safeguards:

- **Target authorization** — AEGIS validates and records authorization for every assessed target.
- **Session ownership** — Each assessment is bound to the identity that created it.
- **Rate limiting** — Abuse prevention and concurrency controls protect against unintended impact.
- **Deployment hardening** — Production mode enforces strict security boundaries.

AEGIS prints a legal warning and requests explicit consent before every scan.

---

## Reports

AEGIS generates professional audit reports in three formats:

- **PDF** — Full branded report with executive summary, findings register, attack-path analysis, risk analysis, remediation playbook, and compliance mapping.
- **DOCX** — Structured equivalent for editing and collaboration.
- **Excel** — Tabular format for data analysis.

Reports are saved to `reports/` and available for download from the workspace.

<!-- ![Generated report](docs/assets/aegis-report.png) -->

---

## Architecture

```
aegis/
├── web/           # FastAPI server, workspace UI, SSE streaming
├── intel/         # Reconnaissance engines, scanner integration
├── reasoning/     # Attack-path reasoning, risk analysis
├── reporting/     # PDF, DOCX, Excel report generation
├── security/      # Target auth, execution isolation, RBAC, rate limiting
├── secrets/       # Secrets management and rotation
├── storage/       # Session persistence, artifact registry
├── artifacts/     # Artifact management and serving
├── conversation/  # AI conversation engine
├── commands/      # Slash-command handlers
└── fixes/         # Remediation and verification
```

For detailed architecture documentation, see `docs/ARCHITECTURE.md`.

---

## Platform support

AEGIS v0.2 has been validated primarily on Windows.

| Platform | Status | Notes |
|---|---|---|
| Windows 10/11 | Supported | Fully validated with the current AEGIS engine stack |
| Linux | Experimental | Core application is portable; external security engines must be installed separately |
| macOS | Experimental | Core application is portable; external security engines have not yet received full validation |
| Python | 3.12.x | Python 3.12 is the validated runtime |

### External security engines

On Windows, AEGIS may use bundled engine binaries where available.
On Linux and macOS, install the required engines separately and ensure they are
available on `PATH`, or configure their paths through AEGIS environment variables.

Run `python web.py --check` before starting AEGIS to verify your environment and
see actionable setup instructions for missing dependencies or engines.

---

## Development

AEGIS includes a comprehensive test suite:

```bash
pytest tests/ -q
```

---

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) for details.
