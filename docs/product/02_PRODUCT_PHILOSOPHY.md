# AEGIS Product Philosophy

> Product Bible — Document 02
> Status: Approved draft — Phase 1 (documentation & foundation).

---

## 1. The core philosophy

> **AEGIS reveals complexity progressively. It guides, explains, and never overwhelms.**

Security is intimidating. The current industry makes it worse: dashboards full of red
numbers, jargon nobody outside the SOC understands, and reports that say "you have a
CVE-2023-XXXX with CVSS 9.1" and expect the reader to know what to do.

AEGIS takes the opposite stance. It behaves like a great doctor: it interviews, examines
(the lab runs behind the scenes), then explains the diagnosis in plain language before
showing the technical detail — and it only reveals more complexity when you want it.

## 2. The doctor & the lab (the golden rule)

This is the single most important idea in the product and must survive every phase:

- **AI = the doctor.** It interprets, explains, reports, and recommends. It never *invents*
  evidence.
- **Live engines = the lab.** They discover, verify, and stay current. All findings come
  from real probes and real feeds, never from the model's training memory.

Practical consequences:

- Every finding must be traceable to a probe output, an engine result, or a feed entry.
- The LLM can *suggest* a hypothesis, but it can never *emit* a finding that the lab did
  not produce.
- When the lab is silent (no findings), the product says so honestly instead of inventing
  drama (`attack_path.py` already returns an honest empty chain — keep this invariant).

## 3. Conversation is the interface

The 11-stage agent workflow (see `docs/ARCHITECTURE.md`) is already, at its heart, a
conversation: INTRO → FINGERPRINT → SCAN → FEEDS → CONNECT → RISK → EXPLAIN → REPORT →
PERSONAS → FIX → EXTRAS, with a permission gate before each step.

The philosophy: **the conversation is the product.** The dashboard is a rendering of that
conversation, not a separate admin tool. Every action a user takes — start a scan, answer a
gate, ask a question, download a report — should feel like continuing a conversation with a
very capable, very careful assistant.

## 4. Explain everything, nothing is a black box

Security products that black-box their output are dangerous: users cannot verify the model,
and executives cannot trust the number. AEGIS commits to:

- **Plain-English first**: each finding has a doctor-style explanation (the `_find_doctor`
  layer in `reporting/report.py` already does this).
- **Evidence links**: each finding points at the probe/feed that produced it, with matched
  evidence text.
- **Methodology visibility**: the report documents exactly which engines ran, in what order,
  and what each does (`METHODOLOGY` in `reporting/report.py`).
- **Honest uncertainty**: when the model is unavailable, deterministic fallbacks take over
  (mock reasoner, fixed playbook) rather than a wrong-sounding answer.

## 5. Trust is the product

For a security tool, trust is not a feature — it is the product. AEGIS earns trust through:

1. **Honesty** — never fabricate, never exaggerate, never hide uncertainty.
2. **Privacy** — local by default (Ollama), scans never leave the machine; this is a
   selling point, not an accident. Extend it as a first-class property in every phase.
3. **Consistency** — the same agent pipeline powers CLI and web; the same facts appear in
   the chat, the dashboard, and the report. No two screens tell different stories.
4. **Consent** — every stage is gated; the user is asked before anything happens, and the
   legal boundary (authorized targets only) is enforced and displayed.
5. **Recoverability** — sessions persist and resume (`web/driver.py`); an interrupted scan
   is never a lost scan.

## 6. Progressive disclosure (reveal, don't dump)

The same feature has three depths, and the UI must respect them:

| Depth | Audience | What they see |
|---|---|---|
| L1 — Outcome | Everyone | Risk in words: "your site has 3 critical weaknesses; an attacker could steal your database." |
| L2 — Structure | Technical staff | Severity chips, findings list, attack-path steps, per-finding evidence. |
| L3 — Raw | Security engineers | Engine logs, probe outputs, raw findings JSON, API payloads, reproduction commands. |

The current dashboard already hints at this (severity chips → findings cards → doctor
chat/Explain). The product shell (Phase 2) must make the three depths explicit and one
click apart.

## 7. Deterministic where it matters

The LLM is powerful but non-deterministic. AEGIS draws a hard line:

- **Deterministic**: findings, severity from live engines; the fix playbook
  (`fixes/FIX_KB`) used by on-demand report generation; compliance mapping
  (`compliance/CONTROL_LIBRARY`); risk arithmetic; report structure.
- **LLM-assisted**: attack-path narrative, doctor explanations, personas, chat answers.
  Always grounded in the deterministic findings, always validated against a schema
  (`attack_path.py`'s JSON schema).

If the LLM is down, the product still functions (offline mode). This must remain true at
every phase.

## 8. Work in the open, as a product

AEGIS is being built as a real product, not a script. That means:

- Every feature has a written rationale (this document set).
- Every phase has a review gate: Analyze → Propose → approval → Implement → Validate →
  update the Product Bible.
- The Product Bible (this `docs/product/` folder) is the living record of decisions and
  the contract for what AEGIS is and will be.

## 9. Anti-patterns we refuse

- **Red-badge screens** that frighten without explaining. (Every red thing must have a
  "what it means, what to do" pair.)
- **AI-generated findings.** Never. The lab produces findings; the doctor interprets them.
- **Feature creep** that breaks the golden rule. If a proposed feature would force the AI
  to guess, it is not ready.
- **Black-box risk numbers.** Every score must be decomposable into its inputs.
- **Moving the finish line.** Working behavior today must still work tomorrow; changes are
  additive and backward-compatible.

## 10. How to use this document

Use this philosophy to resolve disagreements. If a design choice would make AEGIS feel more
like a legacy dashboard and less like an AI-native security workspace, it fails the test —
unless it is explicitly required by enterprise-readiness (Phase 6), in which case the
enterprise feature must still speak plain English and preserve conversation-first UX.
