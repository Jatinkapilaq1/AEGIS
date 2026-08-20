# Changelog

All notable changes to AEGIS will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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
