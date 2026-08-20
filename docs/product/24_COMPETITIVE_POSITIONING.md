# AEGIS Competitive Positioning

> Product Bible — Document 24
> Status: Approved draft — Phase 2.5 (experience & strategy; no code changes).
> Not marketing. **Strategy.** What the market does, what users actually feel about it, and
> precisely which behaviors AEGIS adopts, which it refuses, and why. This document is the
> competitive bible every product decision is checked against.
>
> Method: for each product — what they do well, what they don't, what users love, what users
> hate, the interaction pattern worth learning, and the pattern AEGIS must NEVER copy. Then
> the synthesis: where AEGIS stands, what it borrows, what it refuses.

---

## 1. The field

Eighteen products, five neighborhoods:

| Neighborhood | Products |
|---|---|
| Security scanners | Nessus (Tenable), Burp Suite (PortSwigger), OpenVAS (Greenbone), Detectify, Pentest-Tools |
| Compliance automation | Vanta, Drata |
| Cloud security | Wiz, Microsoft Defender |
| AI assistants | OpenAI (ChatGPT), Claude (Anthropic) |
| AI-native dev tools & UX references | GitHub Copilot, Cursor, Perplexity, Arc Browser, Linear, Notion |

---

## 2. Security scanners

### 2.1 Nessus (Tenable)

- **What they do well:** Enormous plugin coverage; credentialed scanning; compliance
  templates; agent-based reach across fleets; enterprise-grade deployment and a trusted,
  decades-long name.
- **What they don't:** The UI and workflows are heavy; results are a raw CVSS dump; deep
  expertise is required to interpret; the product scans but does not *explain*.
- **What users love:** Coverage and depth. When an enterprise needs "did we check
  everything," Nessus is the safe answer. Reports are authoritative.
- **What users hate:** Noise and false positives; clunky, dated interface; license and
  cost complexity; the learning curve to separate real risk from the wall of findings;
  "reports that list everything and explain nothing."
- **Worth learning:** Remediation workflow discipline, compliance template depth, and the
  agent-based model for reach (AEGIS Phase 7 continuous monitoring can learn from it).
- **NEVER copy:** CVSS-as-the-answer; the table-of-findings report; the "we cover more
  than you can understand" positioning. AEGIS explains risk in human terms or it has
  failed its premise.

### 2.2 Burp Suite (PortSwigger)

- **What they do well:** Mastery of manual testing; the intercept proxy; a deep extension
  ecosystem (BApp store); a legendary community. The gold standard for web-app pentest
  craft.
- **What they don't:** Steep learning curve; a GUI from an earlier era; fundamentally
  single-user; little to offer a non-technical stakeholder.
- **What users love:** Power and control — you drive every byte. Extensibility. The
  reputation of being a real pentester's tool.
- **What users hate:** The dated interface; license tiers (free version crippled); almost
  no collaboration story; it rewards experts and punishes everyone else.
- **Worth learning:** The tool-as-collaborator feel (Repeater, Intruder are craftsman's
  instruments, not forms) and the extension ecosystem as a platform lesson (AEGIS Phase 10
  SDK).
- **NEVER copy:** The insider aesthetic (terminal-era chrome, "you must already be an
  expert"), or assuming the operator wants to drive every byte. AEGIS is the doctor; the
  user is not required to be the lab tech.

### 2.3 OpenVAS (Greenbone)

- **What they do well:** Open source; broad plugin coverage; free; a community path to
  trust.
- **What they don't:** Painful setup; dated interface; noisy results; no AI interpretation;
  upkeep burden on the operator.
- **What users love:** It's free and open. That earns it goodwill no commercial product
  can buy.
- **What users hate:** The UX, false-positive noise, configuration burden, and the fact
  that raw results are left for the user to interpret.
- **Worth learning:** That open-source provenance is itself a trust asset (AEGIS Phase 10
  open-sourcing should treat this as a feature, not an afterthought).
- **NEVER copy:** The interface, the operational burden, or the uninterpreted result
  dump. Free is not a substitute for calm and clarity.

### 2.4 Detectify

- **What they do well:** External attack-surface scanning as a clean SaaS; continuous
  monitoring; crowdsourced research feeding the engine; polished reporting; alerting.
- **What they don't:** Breadth over depth; weak story for authenticated deep testing;
  limited manual control; subscription cost.
- **What users love:** Ease — set it and watch the posture change over time; the
  continuous posture view; clean reports.
- **What users hate:** False positives; limited control over scans; being locked into a
  shallow-but-easy model.
- **Worth learning:** Continuous posture + drift alerting as a *product* (AEGIS Phase 7
  Night Watch), and the crowdsourced engine research model.
- **NEVER copy:** Always-on-monitoring-only positioning or depth-as-upsell. AEGIS's
  continuous tier must sit on top of a deep, explainable assessment, not replace it.

### 2.5 Pentest-Tools

- **What they do well:** Web-pentest-as-SaaS for SMBs and consultants; guided
  point-and-click workflows; affordable reports that non-experts can hand over.
- **What they don't:** Workflow and automation depth; almost no AI layer; the experience
  is a wizard, not a conversation.
- **What users love:** Accessibility and price; being able to produce a professional
  deliverable without a full pentest team.
- **What users hate:** Depth ceilings, manual step-through, occasional rough edges.
- **Worth learning:** The guided, stepwise workflow that carries a non-expert to a
  professional deliverable.
- **NEVER copy:** The wizard-as-primary-interface. AEGIS carries the same non-expert
  audience, but through conversation (`15`), not through multi-page forms.

---

## 3. Compliance automation

### 3.1 Vanta

- **What they do well:** Automated compliance evidence; a vast integration catalog;
  continuous control monitoring; a polished, venture-funded SaaS experience; status pages
  that make audits feel under control.
- **What they don't:** It is not a security scanner — evidence automation is not posture
  discovery; can become evidence-spam; per-seat/per-tool cost grows.
- **What users love:** Cutting audit time; integrations; the polish; "we're ready for the
  auditor" confidence.
- **What users hate:** The checkbox theater (evidence gathered but real risk unaddressed);
  cost; the feeling of automating paperwork rather than securing anything.
- **Worth learning:** The integration-led onboarding and the audit-readiness dashboard
  (AEGIS Phase 8 compliance workspace should aim for the same calm readiness).
- **NEVER copy:** Checkbox compliance theater that implies posture. AEGIS labels
  tested-vs-claimed (`13` §9) — compliance is earned by real assessment, never implied.

### 3.2 Drata

- **What they do well:** The same compliance-automation category as Vanta: automated
  control monitoring, audit automation, evidence collection, a clean dashboard.
- **What they don't:** The same depth limits; same evidence-vs-posture gap; competitive
  cost pressure.
- **What users love / hate:** The Vanta pattern, mirrored — love the audit readiness, hate
  the theater and the cost.
- **Worth learning:** The audit-readiness dashboard and evidence collection UX.
- **NEVER copy:** Same as Vanta — compliance presentation without real security
  substance.

---

## 4. Cloud security

### 4.1 Wiz

- **What they do well:** The security graph; risk-based prioritization; agentless,
  API-driven analysis; extraordinarily fast time-to-value; a genuinely well-designed
  product; clean visualizations of complex relationships.
- **What they don't:** Cloud-posture focused — not web-app pentest depth; enterprise
  pricing; can still overwhelm with findings when prioritization weakens.
- **What users love:** The graph — seeing how exposures chain; the prioritization framing
  ("what can actually be exploited"); the design quality; the speed.
- **What users hate:** Pricing; alert volume at scale; that it doesn't test application
  layers.
- **Worth learning:** The security graph as an interface (AEGIS attack path + context
  panel must aspire to Wiz-level clarity), risk-based prioritization framing, and
  agentless design.
- **NEVER copy:** Enterprise-only posture (AEGIS stays local-first and single-user-first,
  `10` §8), or alert-storm dashboards that hand the user a firehose.

### 4.2 Microsoft Defender

- **What they do well:** Deep OS/cloud/tenant integration; enormous telemetry; unmatched
  enterprise distribution; one-vendor coverage.
- **What they don't:** Complexity; portal sprawl; a learning curve that punishes SMBs;
  integration, not explanation.
- **What users love:** The integration reach; coverage; being part of the stack they
  already have.
- **What users hate:** The sprawl — dozens of blades, overlapping consoles; noise; admin
  burden; "Microsoft everything" lock-in.
- **Worth learning:** The unified-console ambition (one surface for many engines) — which
  is exactly AEGIS's workspace architecture (`14`).
- **NEVER copy:** Portal sprawl. AEGIS has one persistent workspace (`20`), not a forest
  of blades. If a surface can't be reached from the conversation, it doesn't exist.

---

## 5. AI assistants

### 5.1 OpenAI (ChatGPT)

- **What they do well:** Conversational AI at scale; streaming that feels instant;
  artifact/canvas patterns; the model breadth that made AI mainstream.
- **What they don't:** Not a security tool; hallucination risk with no evidence grounding
  by default; no domain depth.
- **What users love:** Naturalness; streaming; "it just works"; the feeling of talking to
  something capable.
- **What users hate:** The black-box reasoning; confident wrongness in high-stakes
  contexts; trust erosion when it fabricates.
- **Worth learning:** The streaming conversation and progressive disclosure of work
  (AEGIS `16` SSE-first streaming is the same craft, aimed at security).
- **NEVER copy:** Ungrounded confidence. In security, a confident hallucination is not an
  embarrassment — it is a risk. AEGIS shows evidence for everything (`10` §1).

### 5.2 Claude (Anthropic)

- **What they do well:** Reasoning depth; an unusually measured, honest voice; thoughtful
  writing; thinking blocks that show the model's reasoning; artifact-in-conversation
  pattern.
- **What they don't:** Same domain limits as any general assistant; occasional over-caution
  that refuses to act.
- **What users love:** The quality of reasoning; the tone; the transparency of thinking;
  the artifacts.
- **What users hate:** Cost/availability; over-caution (refusals that feel like the
  product not doing its job).
- **Worth learning:** The measured tone, the visible thinking layers (`16` §8 thinking
  layers are the security-grounded version), and artifacts living *in* the conversation.
- **NEVER copy:** Over-caution. AEGIS acts — it runs engines, verifies, certifies — while
  staying honest. It never refuses its core job out of timidity.

---

## 6. AI-native dev tools & UX references

### 6.1 GitHub Copilot

- **What they do well:** In-context suggestion; speed; IDE integration; removing keystroke
  friction.
- **What they don't:** Sometimes confidently wrong; can quietly erode the developer's
  understanding; licensing/trust debates.
- **What users love:** Flow — staying in the editor while the AI helps.
- **What users hate:** Confident mistakes that slip through; the feeling of not being sure
  what the AI did.
- **Worth learning:** In-context assistance without breaking flow — the composer should
  feel this unobtrusive.
- **NEVER copy:** Confident incorrectness. AEGIS never suggests without evidence, and its
  recommendations always carry verification (`21`).

### 6.2 Cursor

- **What they do well:** Codebase-native AI; agents that edit files; subagents; a composer
  for multi-step work; project memory.
- **What they don't:** Model cost; verification burden of AI edits; agent memory that can
  drift.
- **What users love:** The "pair programming" feeling — an AI that acts, not just
  advises; speed; agents.
- **What users hate:** When it edits the wrong thing; cost; occasional chaos from
  autonomous agents.
- **Worth learning:** The subagent/participant pattern (AEGIS's multi-agent seam, `14`)
  and the composer for multi-step intents.
- **NEVER copy:** Autonomous writes without review. AEGIS never mutates the target or the
  workspace without consent, and verification is a first-class step (certificates, `08`
  Phase 9).

### 6.3 Perplexity

- **What they do well:** Answer-first; citations; search-native conversation; instant
  value.
- **What they don't:** Depth; domain workflow; citation quality varies.
- **What users love:** Instant answers *with sources* — trust through linkage.
- **What users hate:** Shallow answers when you need depth; the "answer feels credible
  because it's cited" trap.
- **Worth learning:** Source-linked answers — AEGIS's thinking layers and finding evidence
  links are the security-grounded version of citations.
- **NEVER copy:** Shallow answer-first. AEGIS answers, then goes deep on request (L1→L3,
  `13`); an assessment is never a one-paragraph summary with links.

### 6.4 Arc Browser

- **What they do well:** A spatial model of the web; Spaces as organizing contexts; tabs
  as objects; a delightful, opinionated command bar; obsessive craft in micro-interaction.
- **What they don't:** Demands habit change; opinionated to the point of divisiveness;
  niche adoption.
- **What users love:** The organization; the aesthetic; the joy of little details; the
  feeling that someone cared.
- **What users hate:** Relearning a core habit; not being customizable for some; "too
  clever."
- **Worth learning:** The omnipresent command bar (AEGIS ⌘K, `15`), and the craft
  standard for micro-interactions (`12`).
- **NEVER copy:** Arcane gestures or cleverness that demands a re-education. AEGIS is
  keyboard-first but obvious; the calm must never become the cryptic (`23` §8).

### 6.5 Linear

- **What they do well:** Speed; keyboard-first; status clarity; a design culture that is
  "designed, not decorated"; opinionated focus.
- **What they don't:** Spartan for some; little customization; narrow scope (issues).
- **What users love:** The speed; the aesthetics; the keyboard; the conviction of a
  focused product.
- **What users hate:** Sparseness; learning curve for the non-keyboard user.
- **Worth learning:** The keyboard-first + command-menu standard (`15`), the status system
  (AEGIS stage chips, `18`), and the "designed, not decorated" motion discipline (`12`).
- **NEVER copy:** Density or sparseness that excludes the non-technical persona. P2/P3
  (IT manager, CEO) need the calm, plain-English entry (`04`, `13` §9) that Linear can
  afford to skip.

### 6.6 Notion

- **What they do well:** A flexible workspace; blocks/artifacts; templates; enormous
  adaptability.
- **What they don't:** Blank-slate paralysis; performance; the cost of endless
  customization; unstructured chaos for some teams.
- **What users love:** Flexibility; the artifact-as-object model; templates that teach.
- **What users hate:** The blank page; slowness at scale; spending more time organizing
  than working.
- **Worth learning:** The artifact/block-as-object model — AEGIS's conversation is the
  page and artifacts are its blocks (`19`), a curated version of Notion's power.
- **NEVER copy:** Blank-slate start. AEGIS opens with a composed, informed greeting
  (`23` M2), never a void that demands the user configure their own world.

---

## 7. Synthesis

### 7.1 Positioning statement

> AEGIS is the AI Security Agent that explains like a doctor: it assesses like the best
> scanners, speaks like the best analysts, proves like the best verifiers — and runs
> entirely on your machine.

### 7.2 The category AEGIS defines

No product in the field combines **verified scanning + conversational explanation +
evidence-grounded AI + local-first privacy + compliance mapping + fix verification** in
one surface. Scanners verify but don't explain (Nessus, OpenVAS). AI explains but doesn't
verify (ChatGPT, Claude, Copilot). Compliance tools evidence but don't assess (Vanta,
Drata). Cloud tools assess but don't go deep on applications (Wiz). Manual tools are deep
but expert-only (Burp). AEGIS occupies the intersection: **the scanner that explains and
the AI that proves.**

### 7.3 What AEGIS borrows (patterns worth learning)

1. **The security graph as interface** (Wiz) → attack path + context panel (`17`, `19`).
2. **Risk-based prioritization framing** (Wiz) → findings sorted by what can actually be
   exploited, not CVSS order.
3. **Continuous posture + drift alerting** (Detectify) → Phase 7 Night Watch.
4. **Audit-readiness dashboard** (Vanta, Drata) → Phase 8 compliance workspace.
5. **Visible reasoning** (Claude thinking, Perplexity citations) → thinking layers + per-
   claim evidence (`16` §8).
6. **Streaming conversation** (ChatGPT, Claude) → SSE-first transport (`22` M1).
7. **Subagent/participant pattern** (Cursor) → multi-agent seam (`14`).
8. **Omnipresent command menu** (Arc, Linear) → ⌘K palette + slash (`15`).
9. **Status clarity** (Linear) → stage chips; "designed, not decorated" motion (`12`).
10. **Artifact-as-object in conversation** (Claude, Notion) → artifact architecture (`19`).
11. **Tool-as-collaborator craft** (Burp) → every engine is a named partner in the
    conversation, not a hidden step.
12. **Open-source provenance as trust** (OpenVAS) → Phase 10 open-sourcing treated as a
    feature.

### 7.4 What AEGIS NEVER copies (consolidated)

1. **CVSS-as-the-answer / uninterpreted result dumps** (Nessus, OpenVAS). AEGIS explains
   risk in human terms or fails its premise.
2. **Confident hallucination** (Copilot, ChatGPT). In security, fabricated certainty is a
   risk, not a bug. Evidence is mandatory (`10` §1).
3. **Checkbox compliance theater** (Vanta, Drata). Posture is earned, never implied;
   tested-vs-claimed always labeled (`13` §9).
4. **Portal sprawl** (Microsoft Defender). One persistent workspace (`20`); no blade
   forests.
5. **Alert-storm dashboards** (Wiz at scale). Prioritized calm, never a firehose.
6. **Expert-only insider aesthetics** (Burp, terminal-era). The doctor speaks plain
   English first; L3 is depth on request, not the default.
7. **Blank-slate paralysis** (Notion). AEGIS opens informed and composed (`23` M2).
8. **Wizard-as-primary interface** (Pentest-Tools). Conversation replaces multi-page
   forms (`15`).
9. **Over-caution / refusal to act** (Claude). AEGIS acts and verifies while staying
   honest.
10. **Autonomous action without consent or verification** (Cursor at full autonomy).
    AEGIS never mutates target or workspace without consent, and verification is a
    first-class result (certificates).
11. **Marketing theater inside the product** (`13` §3.6). No hype adjectives, no confetti,
    no "revolutionary."
12. **Fear-mongering** (the "YOUR SITE IS DOOMED" school). Composed urgency, never alarm
    (`23` §2 M5).

### 7.5 Where AEGIS wins

- Against scanners: explains what they find; quiet where they scream; local-first where
  they're enterprise subscriptions.
- Against AI assistants: grounded in real assessment; verifies; is a doctor, not a
  generalist.
- Against compliance tools: real posture under the evidence.
- Against cloud tools: deep application-layer testing; works offline on one machine.
- Against manual tools: carries the non-expert to a professional deliverable without
  stripping the expert of depth.

### 7.6 Where AEGIS is at risk (honest)

- **Breadth vs. Nessus/Wiz** — AEGIS can't match plugin/coverage counts. Answer: never
  compete on raw coverage; compete on "the findings that matter, understood." Coverage
  gaps are labeled honestly (`13` §5), which is itself a trust advantage.
- **Manual depth vs. Burp** — expert pentesters may want byte-level control. Answer: the
  SDK (Phase 10) and extendability; the doctor serves, the lab obeys.
- **Enterprise distribution vs. Microsoft/Wiz** — AEGIS wins the local-first, SMB, and
  privacy-first segment first, and phases enterprise capability in (`08` Phase 6) without
  abandoning single-user mode.
- **The field's expectations** — users are trained to expect dashboards and wizard UIs;
  the workspace conversation must be *obviously* better on first use (greeting, `23` M2)
  or it reads as unfamiliar. This is why experience (`23`) precedes implementation.

---

## 8. How to use this document

- **In the review gate (`10` §6):** every feature proposal states which competitor
  pattern it follows, which it refuses, and why. A proposal that accidentally copies a
  NEVER-copy pattern is rejected or redesigned.
- **In roadmap planning (`08`):** each phase's goal is checked against `§7.3` (borrow)
  and `§7.4` (refuse). Phases that copy rather than differentiate are re-scoped.
- **In sales/marketing:** positioning claims in `promo` must match `§7.1` and never
  overstate (golden rule, `13` §8). The competitive bible is also the "we will not say
  that" bible.
- **In experience work:** borrowed patterns must land as the *calm* version — the doctor's
  voice (`23`) governs even the patterns we adopt.

---

## 9. Cross-references

- Why the experience matters before features: `23_EXPERIENCE_SPECIFICATION.md`.
- Personas served (who we defend against whom): `04_PERSONAS.md`.
- Voice/brand (never-copy as copy rules): `13_BRAND_GUIDELINES.md`.
- Architecture that realizes the wins: `14` (workspace), `15` (commands), `16`
  (conversation), `17` (context), `18` (layout), `19` (artifacts), `20` (navigation).
- Phased delivery of the borrowed patterns: `08_PRODUCT_ROADMAP.md`, `22_MIGRATION_PLAN.md`.
- How success is measured: `25_NORTH_STAR_METRICS.md`.
