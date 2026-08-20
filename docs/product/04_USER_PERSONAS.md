# AEGIS User Personas

> Product Bible — Document 04
> Status: Approved draft — Phase 1 (documentation & foundation).

---

## 1. How to read this document

Personas define *who* AEGIS serves and *what each person needs*. They drive the roadmap
(08), the UI/UX audit (09), and every design decision. Each persona lists:

- **Profile** — who they are.
- **Jobs to be done** — what they hire AEGIS for.
- **Needs** — what they require from the product.
- **Fears** — what would make them stop using it.
- **AEGIS depth** — which progressive-disclosure layer they live in (L1 outcome, L2
  structure, L3 raw — see `02_PRODUCT_PHILOSOPHY.md` §6).

Primary personas are served first in every phase. Secondary personas are served without
diluting the primary experience.

---

## 2. Primary personas

### P1 — Penetration Tester / Security Consultant

- **Profile**: Professional pentester, often freelance or at a boutique firm. Charges by
  the hour or per engagement. Runs authorized tests against client infrastructure.
- **Jobs to be done**: Stand up a scan quickly, get trustworthy evidence, chain findings
  into a credible attack story, and produce a client-ready report fast.
- **Needs**: Control over engines and depth; raw evidence (probe outputs, matched lines);
  speed; the no-fabrication guarantee (their reputation depends on it); multi-format
  reports they can brand.
- **Fears**: False positives, invented findings, a tool that silently skips a check, or
  reports that look amateurish in front of a client.
- **Depth**: L2/L3 (structure + raw evidence; needs the report generation L1 polish).
- **Drives**: Phases 4, 7 (engine depth, continuous), 8 (compliance evidence), 9 (fix
  verification), 10 (SDK for integration into their own workflows).

### P2 — IT / Security Manager at a Small Business (MSSP Customer)

- **Profile**: Owns security for a business of 10–200 staff. Not a deep security engineer —
  a competent IT generalist who is accountable for "are we safe?"
- **Jobs to be done**: Know whether their website is at risk, understand it in plain
  language, get a budget-friendly fix plan, and show something credible to their boss.
- **Needs**: One-click scans, plain-English explanations, a prioritized fix checklist, an
  executive summary they can forward without embarrassment.
- **Fears**: Jargon walls, scary numbers with no meaning, being told to "fix CVE-X" with no
  guidance, paying for tools that need a PhD to operate.
- **Depth**: L1/L2 (outcome first, structure on demand).
- **Drives**: Phases 2 (product shell), 9 (remediation workflow), 7 (continuous monitoring
  so "are we still safe?" is always answerable).

### P3 — Founder / CEO of a Small Company

- **Profile**: Runs the business, signs the checks, worries about breaches and insurance
  and due-diligence questions from buyers/investors.
- **Jobs to be done**: Get a one-page answer: "am I at risk, how much could it cost, what do
  I do first?" And have evidence for compliance conversations.
- **Needs**: The CEO one-pager (already in `reporting/personas.py`), risk in dollars, a
  prioritized top-3 actions list. Nothing technical.
- **Fears**: Being the person who ignored the security report; no idea what anything means;
  tools that waste their time with training and configuration.
- **Depth**: L1 only.
- **Drives**: Phases 2 (executive summary surface), 8 (compliance evidence), risk clarity.

---

## 3. Secondary personas

### S1 — MSSP / Managed Security Provider

- **Profile**: Operates AEGIS for many clients. Needs isolation, quotas, per-client
  branding, and repeatable processes.
- **Jobs to be done**: Scan client X on a schedule, generate branded reports, track
  findings to remediation across clients.
- **Needs**: Multi-tenant workspaces (Phase 6), scheduling (Phase 7), API access (Phase
  10), templateable reports.
- **Fears**: Cross-client data leakage; no billing/usage model; a tool that can't scale
  past a handful of tenants.
- **Depth**: L2/L3 plus admin surfaces.

### S2 — Enterprise SOC Analyst / DevSecOps Engineer

- **Profile**: Part of a security team. Wants AEGIS to fit into Jira/Slack pipelines,
  ticketing, and existing tooling rather than be another dashboard to watch.
- **Jobs to be done**: Automate scans, export findings to the ticketing system, alert on
  new criticals, track drift between scans.
- **Needs**: Integrations (Jira, Slack — the roadmap's Phase 9/10), raw finding export,
  scheduling, CI-friendly interfaces.
- **Fears**: A tool that requires manual babysitting or can't be audited.
- **Depth**: L2/L3 + API.

### S3 — Developer / Engineering Lead

- **Profile**: Writes and owns the app being scanned. Receives the fix checklist and needs
  exact, actionable remediation.
- **Jobs to be done**: Understand the finding at code level, apply the fix, prove it worked.
- **Needs**: Per-finding "fix it, then prove it" playbook (`fixes/FIX_KB`), commands,
  re-scan verification, certificate of passing.
- **Fears**: Vague advice ("harden your server"), no way to prove the fix worked.
- **Depth**: L2/L3.
- **Drives**: Phases 9 (remediation workflow), 7 (drift detection after fixes).

### S4 — Compliance / Audit Team

- **Profile**: Prepares for SOC 2, ISO 27001, GDPR audits. Needs evidence that controls
  are being monitored and findings mapped to the framework.
- **Jobs to be done**: Produce a compliance-mapped report, demonstrate continuous control
  evidence.
- **Needs**: The compliance mapping already in `compliance/CONTROL_LIBRARY`; exportable
  evidence; a compliance workspace (Phase 8).
- **Fears**: Manual evidence collection; frameworks whose mapping is a hand-wave.
- **Depth**: L2/L1 (executive compliance narrative) + export.

### S5 — Cloud / Platform Engineer (Future)

- **Profile**: Onboards new websites/apps into AEGIS, manages engine binaries, storage,
  and the local deployment.
- **Jobs to be done**: Install, configure, update engines, monitor AEGIS health.
- **Needs**: A clean packaging story (`pyproject.toml`, `tools/` management), health checks
  (already `GET /api/health`), sane configuration validation.
- **Fears**: A tool that only works on the author's machine; undocumented paths (J:\
  hard-coding, `C:/Windows/Fonts` fallbacks).
- **Depth**: Admin.
- **Drives**: Phase 4/5 packaging & configuration.

### S6 — Student / Learner (Emerging)

- **Profile**: Learning security. Scans only authorized targets (e.g., DVWA lab).
- **Jobs to be done**: See how real tooling works, understand attack chains, learn
  remediation.
- **Needs**: The doctor explanations, the glossary, the step-by-step attack path as a
  teaching tool.
- **Fears**: Tools that punish mistakes; overwhelming interfaces.
- **Depth**: L1/L2.
- **Drives**: Community/education angle in Phase 10 (open source).

---

## 4. Persona → phase map

| Persona | 2 Shell | 3 Reasoning | 4 Integrations | 5 Data | 6 Security | 7 Continuous | 8 Compliance | 9 Remediation | 10 Platform |
|---|---|---|---|---|---|---|---|---|---|
| P1 Pentester | ● | ● | ● | ● | ○ | ● | ● | ● | ● |
| P2 IT Manager | ●● | ● | ○ | ○ | ○ | ● | ○ | ● | ○ |
| P3 CEO | ●● | ● | ○ | ○ | ○ | ○ | ● | ○ | ○ |
| S1 MSSP | ○ | ○ | ● | ● | ●● | ● | ● | ● | ●● |
| S2 DevSecOps | ○ | ○ | ● | ● | ● | ● | ● | ● | ●● |
| S3 Developer | ● | ● | ○ | ○ | ○ | ● | ○ | ●● | ● |
| S4 Compliance | ○ | ○ | ○ | ● | ● | ● | ●● | ● | ○ |
| S5 Platform | ○ | ○ | ● | ●● | ● | ● | ○ | ○ | ○ |
| S6 Student | ●● | ●● | ○ | ○ | ○ | ○ | ○ | ● | ○ |

(●● = primary driver, ● = important, ○ = nice to have)

## 5. Golden thread

Every persona, no matter how technical, gets the doctor-first experience: plain-English
explanation before detail, evidence before claims, and a path from "I'm worried" to "I know
what to do." That is the personality of AEGIS and it is non-negotiable across all nine
personas.
