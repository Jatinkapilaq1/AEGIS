# AEGIS Product Vision

> Product Bible — Document 01
> Status: Approved draft — Phase 1 (documentation & foundation). No code changes until review gate approves.

---

## 1. The one-line vision

**AEGIS becomes an AI-native Security Operating System — a conversation-first security
workspace that feels like ChatGPT, Cursor, Linear, Notion, Arc or Vercel — not like a
legacy security dashboard.**

It does not *replace* the current vulnerability scanner. It *evolves* it. Every working
feature we have today (multi-engine live scanning, no-fabrication reasoning, risk-in-dollars,
professional PDF/DOCX/Excel reports, the PhishGuard extension, session persistence) is the
foundation. We are building the layer around it that makes AEGIS a product people open every
day, trust with their whole security program, and feel good about using.

## 2. Why now

The current implementation already proves the hard parts:

- Real multi-engine discovery (httpx, AEGIS Passive, ffuf, Nuclei, sqlmap, DeepScan,
  SourceScan) normalized into one finding schema.
- AI as the doctor — never fabricates a finding; live intel is the lab.
- Risk quantified in dollars (probability × exposure × breach cost).
- Consultancy-grade PDF/DOCX/Excel reports and a working single-page web dashboard.
- A Manifest V3 browser extension (PhishGuard) wired to live scan history.
- Fully local and private (Ollama/llama3.2) — a genuine enterprise selling point.

What is missing is the **product** part: cohesive information architecture, a design system,
a real security model for who can see what, packaging, and an engineering baseline
(tests, packaging, configuration validation). That is what this roadmap builds.

## 3. The vision statement

> AEGIS is the doctor and the lab in one room, working for you, in your language.
>
> Type a URL — or just ask "is my site safe?" — and AEGIS interviews you, discovers what
> an attacker could actually do, explains every weakness like a doctor explains a diagnosis,
> shows the chain an attacker would walk, prices the risk in dollars, and hands you a board-
> ready report plus a fix plan you can execute today. It works on your machine. Your data
> never leaves it. And it grows with you — from a free one-shot check to continuous
> monitoring, compliance evidence, and automated remediation.

## 4. Strategic objectives (Phase 2 → Phase 10)

The roadmap evolves AEGIS in ten phases. The strategic throughline:

| Objective | How the roadmap delivers it |
|---|---|
| Conversation-first UX | Product shell (Phase 2) rebuilds the dashboard around the conversation as the primary surface, with progressive disclosure into structure. |
| Trustworthy AI | Phase 3 (reasoning contracts) formalizes the golden rule into typed, validated LLM outputs; every AI claim is evidence-linked or explicitly marked as hypothesis. |
| Modular architecture | Phase 4 (integration architecture) decouples engines, AI, and web into stable public APIs; Phase 5 (data architecture) gives every artifact a typed model and persistence. |
| Multi-tenant & enterprise ready | Phase 6 (security & access) adds orgs, roles, RBAC, audit trail, and secrets handling. |
| Continuous, not episodic | Phase 7 (continuous engine) adds monitoring, scheduling, drift detection, and a security score timeline. |
| Compliance & remediation as product | Phase 8 (compliance workspace) and Phase 9 (remediation workflow) turn compliance mapping and fix loops into first-class products. |
| Platform | Phase 10 (platform & SDK) exposes the AEGIS API/SDK, integrations hub, and open-source governance. |

## 5. Product direction (North Star commitments)

Every decision in this roadmap is checked against these commitments:

1. **AI First.** The AI is not a feature bolted onto a scanner; the scanner is the lab that
   feeds the AI doctor. Interfaces are designed around conversation, then progressively
   revealed structure.
2. **Conversation First.** The chat is the home screen, not an afterthought. Navigation,
   state, and actions all live in the conversation flow.
3. **Progressive Disclosure.** Beginners see one question at a time; experts can open the
   full engine log, raw findings, and API payloads behind a click.
4. **Explain Everything.** Every number, finding, and recommendation has a plain-English
   explanation and an evidence link. Nothing is a black box.
5. **Enterprise Ready.** From day one of the redesign, think tenants, roles, audit trails,
   and data residency — not as a rewrite but as a discipline.
6. **Modular Architecture.** Engines, AI, web, reporting, and data are separate, testable,
   versioned components with stable contracts.
7. **Beautiful Engineering.** Fast, clean, tested code with a design system — because
   security tooling that feels old and janky gets ignored, and an ignored tool protects
   nobody.

## 6. What we are NOT doing (guardrails)

- No redesign of the UI in Phase 1.
- No rewriting of working systems (engines, agent, report generator, extension).
- No breaking of the existing `/api/*` routes — they remain the stable contract.
- No change to the persisted session schema (`data/sessions/*.json`) in Phase 1.
- No feature removal. Everything that works today must keep working after each phase.
- No start on Phase 2 implementation until this document set is reviewed and approved.

## 7. Success signals

AEGIS has succeeded at this vision when:

- A non-security user (see `04_USER_PERSONAS.md`) can run a scan, understand the risk, and
  act on the fix plan without reading a manual.
- A consultant can produce a client-ready audit in under an hour, start to finish.
- The same local install serves one user and (Phase 6+) a whole organization, with the
  same conversation-first experience.
- Every AI-generated statement in the product is traceable to evidence or clearly labeled
  as an hypothesis.
- The codebase passes its own standards (see `10_ENGINEERING_STANDARDS.md`): linted, typed,
  tested, versioned, documented.

## 8. Audience

This document is the north star for everyone working on AEGIS — engineering, design,
product, and (eventually) the open-source community. When a decision is ambiguous, return
here and ask: *does this move AEGIS toward an AI-native Security Operating System, or back
toward a legacy scanner?*
