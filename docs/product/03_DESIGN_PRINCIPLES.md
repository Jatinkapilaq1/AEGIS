# AEGIS Design Principles

> Product Bible — Document 03
> Status: Approved draft — Phase 1 (documentation & foundation).

---

## The seven principles

Every design, implementation, and review decision in AEGIS is measured against these seven
principles. A feature that violates a principle must be reworked or rejected, unless the
override is explicitly agreed and recorded in the Product Bible.

---

### 1. AI First

**The AI is the product; the scanner is its lab.**

- Interfaces are designed around the AI doctor first: how does the conversation help the
  user understand and act?
- The multi-engine scan pipeline is a means, not the message. Users should rarely have to
  think about which engine ran — unless they want to (L3).
- AI features (explain, attack path, personas, chat) are not "extra" — they are the reason
  AEGIS exists.

**Check:** Is this feature an AI-first experience, or an engine feature wearing an AI hat?

### 2. Conversation First

**The chat is the home screen.**

- Starting a scan, answering a gate, asking a question, and downloading a report are all
  conversational actions.
- Navigation between sessions, findings, and reports feels like continuing a thread, not
  switching between admin pages.
- State is visible in the conversation: what stage we are on, what was asked, what was
  answered, what is pending.

**Check:** Can the user accomplish the core job purely through conversation + one obvious
  action? If not, the interaction is not conversation-first.

### 3. Progressive Disclosure

**Reveal complexity progressively; never overwhelm.**

- Three depths everywhere: Outcome (L1) → Structure (L2) → Raw (L3).
- Defaults are always the shallowest safe depth. Digging deeper is always one click.
- The dashboard, report, and extension each expose the same three depths consistently.

**Check:** Would a first-time user feel calm on this screen? Can an expert reach raw detail
  in one click?

### 4. Explain Everything

**No black boxes. Every number, finding, and recommendation has a plain-English explanation
and an evidence link.**

- Every finding: severity + plain-English "what happened, what it means, what to do".
- Every score: decomposable into inputs (findings, severity weights, probability, exposure).
- Every AI statement: either linked to evidence or explicitly marked as a hypothesis.
- Jargon is always defined the first time it appears (report glossary pattern already in
  `reporting/report.py`).

**Check:** Could a non-technical stakeholder repeat back what this means? Could a security
  engineer verify where it came from?

### 5. Enterprise Ready

**Design for tenants, roles, and audit from day one — even when running single-user.**

- Data ownership: scan data belongs to a tenant; every artifact is attributable.
- Access: RBAC-aware from the start (Phase 6 formalizes it; the model must not block it).
- Auditability: every action can be recorded; every AI statement can be traced.
- Data residency: local-first remains a core property, not a downgrade.

**Check:** Would this design survive being deployed to a five-person startup AND a
  SOC-run enterprise without a rewrite?

### 6. Modular Architecture

**Engines, AI, web, reporting, and data are separate, testable, versioned components with
stable contracts.**

- The golden rule boundary is also an architectural boundary: discovery components must
  never depend on AI components.
- Public contracts (the `/api/*` surface, the finding schema, the session schema) are
  versioned and stable.
- Each module is independently testable and independently deployable.

**Check:** Can this component change without touching its neighbors? Is its contract
  documented and stable?

### 7. Beautiful Engineering

**Fast, clean, typed, tested, documented code — because tooling that feels janky gets
ignored, and an ignored tool protects nobody.**

- Linted, type-checked, tested (standards in `10_ENGINEERING_STANDARDS.md`).
- Performance matters: scans stream progress; the UI never blocks; reports generate fast.
- Design system consistency (tokens, typography, spacing) across dashboard, report, and
  extension.
- The code is a reference for the engineering standards it defines.

**Check:** Would we be proud to open-source this module? Does it set the standard it asks
  others to follow?

---

## Principle interactions & precedence

Principles can conflict. Resolution order (highest wins):

1. **AI First** and **Explain Everything** (trust & the golden rule) — never trade these.
2. **Conversation First** — the UX core; overrides pure dashboard ergonomics.
3. **Progressive Disclosure** — shapes depth, never the core honesty of a screen.
4. **Enterprise Ready** — may add friction, but never break the golden rule.
5. **Modular Architecture** — structural; violations become tech debt (see 06).
6. **Beautiful Engineering** — the craft bar; minor violations may be accepted in a phase
   but must be tracked as debt.

## How to apply

- **Design review**: run the feature against the "Check" line of all seven.
- **Code review**: a PR that crosses a module boundary must respect contracts; a PR that
  adds UI must respect the three depths.
- **Roadmap (08)**: every phase states which principles it advances and which it may strain,
  plus how it preserves the golden rule.
