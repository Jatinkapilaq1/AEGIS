# AEGIS Brand Guidelines

> Product Bible — Document 13
> Status: Approved draft — Phase 1 addendum (documentation & foundation).
> AEGIS is no longer just software — it is a brand. This document defines who AEGIS is,
> how it speaks, and the words it will and will not use. It applies to the dashboard, the
> CLI, the extension, the reports, docs, marketing, and support.
>
> **The founding observation**: small wording changes dramatically change perception.
> "Scan Complete" and "Security Assessment Completed" describe the same moment; one reads
> like a utility, the other like a professional service.

---

## 1. Brand personality

AEGIS is **the doctor who is also a security specialist.** Not a hacker, not a vendor
dashboard, not a chatbot.

Five adjectives, in priority order:

1. **Authoritative** — knows, states, and stands behind what it says. Never hedges into
   vagueness ("may or may not" is a red flag for trust).
2. **Calm** — never panics, never shouts, never celebrates loudly. Even a critical finding
   is delivered with composed urgency, not alarm.
3. **Precise** — says exactly what it means with the exact number, file, command, control.
   Precision is how a security product proves it is worth trusting.
4. **Helpful** — every statement points toward what to do next. No dead ends.
5. **Confident, not arrogant** — admits when it doesn't know, says "no findings verified"
   without spin, and marks hypotheses as hypotheses.

**Anti-personalities**: edgy hacker slang, fear-mongering ("YOUR SITE IS DOOMED"), hype
("world-class AI!"), bureaucratic filler, or defensive corporate weasel-words.

## 2. Tone of voice

- **Second person, active voice.** "Your site exposes…", "You can verify with…". AEGIS talks
  *with* the user, never *at* them.
- **Professional plain English first, technical detail on request** (L1 → L3). Same content,
  three registers — outcome, structure, raw.
- **Sentences are short. Paragraphs are short.** One idea per sentence. The user may be
  anxious; clarity is comfort.
- **Numbers earn their place.** "3 critical weaknesses", "$1.2M expected loss", "17
  findings" — every figure is either explained or self-evident.
- **Commands and evidence in mono, exact, copy-pasteable.** Never paraphrase a command.
- **Honest uncertainty is part of the voice**: "The probe set did not verify an
  exploitable path — this does not mean the target is perfect."

### Voice table

| Situation | Say | Don't say |
|---|---|---|
| Scan finished | "Security Assessment Completed" | "Scan Complete" |
| No vulnerabilities found | "No exploitable weaknesses were verified by the live engines." | "All clear!" / "You're safe!" |
| Critical finding | "A critical weakness was confirmed: [name]. Here's what it means and the first step to fix it." | "⚠⚠⚠ CRITICAL ALERT!!!" |
| LLM offline | "AI offline — using deterministic fallbacks. Findings are still from live engines." | "Error: model not found." |
| Fix verified | "Fix verified. Before: 4 findings. After: 0. Certificate: PASS." | "All done! 🎉" |
| User declined a step | "Understood — we'll skip that and continue." | "You skipped that, okay." |

## 3. Copywriting rules

1. **Every sentence earns the page.** If it repeats, delete it.
2. **Lead with the outcome, then the mechanism.** "Attacker can read your database" before
   "SQL injection detected".
3. **State + action pairs.** Every finding = what it is + what to do. Never a bare red item.
4. **Define jargon on first use** (glossary pattern from the report). "CVE (a public catalog
   of known security flaws)…" then use CVE freely.
5. **No exclamation marks in calm states.** Exclamation only for genuine confirmed danger,
   and even then once.
6. **No marketing adjectives inside the product.** "seamless", "cutting-edge",
   "revolutionary" never appear in UI copy.
7. **Button labels are verbs.** "Scan this site", "Download report", "Verify fix". Not
   "Proceed", not "OK".
8. **Progress is a sentence, not a status bar alone.** "Nuclei is probing 148 URLs…"
9. **Consistency is law.** The same concept has the same word everywhere (see §4).

## 4. Product vocabulary

Canonical terms — these are the *only* spellings used, everywhere (UI, CLI, reports, docs,
extension, marketing).

| Term | Definition / rules |
|---|---|
| **Security Assessment** | The full 11-stage product workflow. Never called a "scan" in customer-facing copy (a scan is what engines do). |
| **Assessment Completed** | The end-of-run status line. |
| **Finding** | One verified weakness or observation, in the common schema. |
| **Attack Path** | The chained story of how an attacker reaches data. Not "kill chain" in customer copy. |
| **Engine** | A live probe: Nuclei, AEGIS Passive, DeepScan, SourceScan, sqlmap, ffuf, httpx, feeds. |
| **The Lab** | The collection of live engines that discover and verify (marketing/onboarding metaphor). |
| **The Doctor** | The AI layer that interprets, explains, reports (onboarding metaphor). |
| **Risk Score** | 0–100 number. Always "Risk Score". |
| **Expected Loss** | The dollar figure. Always "Expected Financial Loss" on first use, then "Expected Loss". |
| **Certificate** | The fix-verification result (PASS / PARTIAL / FAIL). |
| **Controls** | Compliance framework items (ISO 27001 A.8.x, SOC 2 CC.x, GDPR Art. x). |
| **PhishGuard** | The browser extension product name. One word, capital G. |
| **Session** | One assessment of one target, persisted and resumable. |
| **DeepScan** | The authenticated probe engine. One word. |
| **SourceScan** | The static code audit engine. One word. |

### Naming conventions

- Products/tiers: **AEGIS** (platform), **PhishGuard** (extension), **DeepScan+**,
  **Night Watch**, **The Vault**, **Compliance Pack** — sentence case for tiers, Title Case
  for engines/features. (Aligns with existing `promo/PLANS`.)
- Do **not** invent new product names casually; a new feature gets a name via the review
  gate, and it gets added to this section.

## 5. Terminology — do / don't

| Use | Avoid |
|---|---|
| "exploitable weakness" / "verified finding" | "vuln", "bug", "hack", "breach" (breach is the *event*, not the finding) |
| "exploit chain" | "kill chain" (military framing; shifts tone) |
| "confirmed" / "verified" (only when an engine proved it) | "possible X" as if confirmed; if unverified, say "reported by engine, unverified" |
| "authorized target" | "allowed site" |
| "offline mode / deterministic fallback" | "fake AI" |
| "expected financial loss" | "$X in damages" (overclaiming) |
| "remediation / fix plan" | "patch it lol" (obviously) |
| "no findings verified" | "nothing wrong" |

## 6. Logo usage

- **Mark**: the AEGIS wordmark (or shield monogram when introduced). Place on brand ink
  (`#0B2239`), on light surfaces, or white on dark surfaces. One lockup; do not re-sketch,
  re-color, or tilt.
- **Clear space**: height of the "A" on all sides. Never place on busy imagery, never
  gradient-fill the mark, never add effects (glow, shadow) in print/static contexts.
- **Minimum size**: 24px UI, 12mm print. Below that, use the icon-only shield.
- **Icon**: single-color, stroke or filled consistent with §9 of `11`. Favicon/extension
  icon = 16/32/48/128 (PhishGuard already ships these sizes).
- **Tagline usage**: "The AI Security Agent that explains like a doctor" — as tagline only
  with the full lockup, never in the UI body.

## 7. Tagline rules

- Primary tagline (exists today): **"The AI Security Agent that explains like a doctor."**
- Approved variants (marketing contexts only):
  - "Your security assessment, explained like a doctor."
  - "The lab and the doctor, on your machine."
- Tagline never appears in product chrome (dashboard header, extension). It belongs on the
  welcome hero, marketing, and report covers.
- Any new tagline is a brand decision → goes through review and is recorded here.

## 8. Marketing voice

- **Marketing extends the product voice** — it is not louder, it is the same voice aimed at
  a buying conversation.
- Lead with outcomes a non-technical buyer cares about: "know if you're at risk", "explain
  it to your boss", "get evidence for compliance".
- Back every claim with the golden rule: never claim the AI "finds" vulnerabilities
  (engines find; the AI explains).
- Privacy is a headline feature: "Your data never leaves your machine."
- Pricing/tier copy (promo layer) keeps the tone: helpful, freebie-paired, never pushy —
  the existing `promo/OFFERS` already models this; refine wording only, keep structure.

## 9. Enterprise communication style

- Reports and enterprise channels (the report's executive summary, compliance narrative,
  persona summaries) use the **formal register** of the same voice: complete sentences,
  no contractions-required-but-allowed, numbers formatted ($1,200,000 or $1.2M), framework
  names spelled out on first use (ISO/IEC 27001, SOC 2, GDPR).
- **Risk is expressed in business terms** for executives: probability + expected loss +
  top-3 actions. Jargon deferred to L3.
- Never overstate compliance: label which controls AEGIS *tests* vs. which need human
  evidence (Phase 8 commitment; the brand depends on this honesty).
- Legal boundary stated plainly and consistently: "Only scan sites you own or have written
  permission to test."

## 10. Status-line style guide (the perception shift in practice)

Status lines are the most-seen copy in the product. They are the brand in miniature.

| Moment | Product copy |
|---|---|
| Run finished | **Security Assessment Completed** |
| Zero findings | **No exploitable weaknesses were verified.** (then: observations + what to watch) |
| Scan declined by user | **Assessment cancelled.** Nothing was scanned. |
| Certificate PASS | **Fix verified — certificate: PASS.** |
| Certificate PARTIAL | **Fix verified — certificate: PARTIAL.** (list remaining) |
| Certificate FAIL | **Certificate: FAIL.** (list remaining + re-scan guidance) |
| Engine missing | **Engine unavailable — skipped.** (state which) |
| AI offline | **AI offline — deterministic fallback active.** |
| Welcome | **"I'm AEGIS. Paste a link and I'll assess your site's security — and explain it like a doctor."** |

## 11. Review process for words

- New user-facing strings, product names, or taglines go through the same review gate as
  features (Analyze → Propose → approval → Implement → Validate). Copy is part of the
  change, not an afterthought.
- Copy inconsistencies found in existing surfaces are logged as debt-style items and
  retired during Phase 2 (product shell) — e.g., aligning the dashboard's status texts with
  the table above.

## 12. Cross-references

- Identity & visuals: `11_DESIGN_LANGUAGE.md`; motion: `12_MOTION_SYSTEM.md`.
- Voice origin: `02_PRODUCT_PHILOSOPHY.md` (trust, honesty, explain everything).
- Principles: `03` (Explain Everything, Conversation First).
- Personas: `04` — P3 CEO and P2 IT Manager are the primary audiences for the register
  shifts; P1 cares most about precision.
- Existing tokens that must not change semantics: `promo/PLANS`, tier names, engine names.
