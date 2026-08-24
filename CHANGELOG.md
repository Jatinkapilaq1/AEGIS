# Changelog

All notable changes to AEGIS will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.5] - 2026-08-23

### Fixed

- Landing-page input now routes through the conversational submit path instead of opening the assessment modal, preventing "Hi" from being normalized to "http://Hi" and triggering a scan
- Assessment modal target validation rejects plain words (Hi, hello, thanks, etc.) by requiring bare input to match a hostname/IP pattern before auto-prefixing http://
- Dashboard landing button changed from "Assess" to "Send" with text input instead of URL input to reflect conversational behavior
- Added 7 new regression tests covering dashboard input wiring, HOST_RE validation, greeting routing, and scan path preservation (903 total)

## [0.2.4] - 2026-08-23

### Fixed

- pytest LLM hermeticity: conftest forces offline env vars before any AEGIS imports, preventing a real .env OpenRouter key from leaking into tests
- Null provider response hardening: LLM.chat safely handles HTTP 200 responses with null/empty/malformed content instead of raising AttributeError

## [0.2.3] - 2026-08-23

### Fixed

- Restored clean UTF-8 text in renderer.js after Windows PowerShell encoding corruption introduced mojibake into v0.2.2.
- Preserved the v0.2.2 frontend syntax fix for the "Like I'm 5" label without altering any other renderer content.

## [0.2.2] - 2026-08-23

### Fixed

- Frontend JS syntax error in renderer.js (`"Like I'm 5"` quoting)
- Pre-session greeting routing: short messages like "hi", "hello", "hey" no longer trigger scan intent — they return a transient assistant response via the existing `/api/assistant` greeting path
- Scan target extraction: arbitrary short words (≤2 tokens) can no longer become scan targets — only strings that look like URLs, domains, or IP:port combinations qualify
- Transient assistant responses are now rendered in the conversation log (user message + AI reply visible immediately, no session created)
- Dashboard view logic: conversation section is visible when transient messages exist in the log

### Added

- JS syntax release gate: pytest runs `node --check` on every shipped JS module; skips cleanly if Node is not available
- Browser/bootstrap smoke tests: verifies GET /, HTML content type, JS imports, workspace CSS, and `/api/assistant` endpoint
- 48 new tests: greeting pattern matching, scan slot extraction, greeting routing through IntentRouter, response structure validation, JS syntax gate, bootstrap smoke

## [0.2.1] - 2026-08-23

### Fixed

- Production static asset caching: cache middleware now correctly applies `max-age=3600` to versioned JS/CSS and `no-cache` to HTML in production mode
- Cache busting: workspace HTML now references CSS/JS with `?v=<VERSION>` query strings derived from `aegis.__version__`, so upgrading AEGIS automatically invalidates stale browser caches
- Release artifact builder: ZIP root folder prefix is now derived from the same `__version__` source of truth as the ZIP filename, preventing version mismatches between archive name and contents

### Changed

- OpenRouter/OpenAI-compatible LLM provider documentation added to README
- `.env.example` updated with accurate Ollama setup instructions and OpenAI-compatible provider examples
- README public clone URL and LLM configuration section updated

### Added

- LLM grounding regression tests (13 tests): assessment context injection, anti-hallucination, provider failure fallback, secret hygiene, prompt bounds

## [0.2.0] - 2026-08-22

### Added

- Conversational workspace: ChatGPT/Gemini-style assessment interface with real-time streaming
- Completion summary card with deterministic severity breakdown, risk score, and review actions
- Typed prompt system: authorization, finding selection, report format, and explain-mode prompts render as context-aware UI controls
- Answer validation: invalid answers re-prompt instead of crashing the assessment
- Terminal state lock: completed/failed assessments cannot be resurrected by trailing events
- Demo state cleanup tool (`python tools/clean_demo_state.py --yes`)
- Session inventory hydration: ContextPanel and LiveRunPanel show consistent counts immediately on selection

### Changed

- Elapsed time calculation: backend epoch-second timestamps normalized to milliseconds; duration freezes on completion instead of ticking indefinitely
- Target-unreachable assessments now fail with a clear error state instead of producing a misleading "Scan complete / 0 findings" result
- Report generation failures no longer corrupt the assessment state; the assessment stays complete and report errors are surfaced independently
- SSE reconnection events display as informational status, not error toasts
- LLM availability warnings are suppressed from the event stream; LLM status is shown in the dependency health panel instead

### Fixed

- LLM warning spam: multiple `LLM()` instantiations no longer emit duplicate offline warnings into session event streams
- Intro consolidation: web-mode intro emits one combined message instead of four fragmented events
- ASCII banner suppressed in web mode (CLI-only)
- Word-boundary-aware intent classification for slash-commands

## [0.1.0] - 2026-08-20

### Added

- Interactive security assessment workspace with real-time progress
- Authorized target assessment flow with explicit consent validation
- Automated reconnaissance and vulnerability discovery
- Findings with severity-coded analysis and risk scoring
- Attack-path investigation and graph-based reasoning
- AI-assisted explanations and investigation (Ollama / OpenAI)
- Remediation and verification workflow
- PDF, DOCX, and Excel report generation
- Assessment history with session persistence and reopen
- Authentication and session ownership
- Role-based access control (RBAC)
- Target authorization safeguards
- Rate limiting and abuse controls
- Secrets handling and rotation
- Deployment hardening (production mode)
- `python web.py --check` startup diagnostics
- Windows 10/11 validated support
- Linux and macOS experimental support

### Known Limitations

- External security-engine availability varies by platform
- Linux and macOS have not received full end-to-end engine-stack validation
- Single-worker deployment is the validated v0.1 topology
- TLS termination is required for public deployment
- Documented Go-engine redirect/isolation assurance limitations remain
