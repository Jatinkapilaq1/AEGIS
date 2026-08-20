# AEGIS Command System

> Product Bible — Document 15
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> How every user request — natural language, `/slash` command, or ⌘K quick action — is
> recognized, routed to the right workflow, and executed against the existing pipeline.
> Design doc: `14_AI_WORKSPACE_ARCHITECTURE.md`; context: `17_CONTEXT_ENGINE.md`.

---

## 1. Goal

Users should **never have to hunt through menus**. Everything is possible through natural
language, with slash commands and the command palette as faster/looser affordances for
power users. All three input paths converge on **one intent router**, so behavior is
identical regardless of how the user asks.

```
natural language ──┐
"/slash" command ──┼──► INTENT ROUTER ──► workflow (agent stage / action / query)
⌘K quick action ───┘
```

## 2. The intent model

An intent is a **typed, structured request** that the router produces. It is *not* a UI
event — it is the contract between "what the user asked" and "what the system does."

```json
{
  "intent": "scan",
  "target": "https://microsoft.com",
  "depth": "standard",
  "slots": { "auth": false }
}
```

Fields:

- `intent` — the canonical action name (from the intent registry below).
- `target` — the asset/URL (resolved via context engine `17` if omitted).
- `slots` — optional parameters (format, depth, persona, framework…).
- `confidence` — how sure the router is (for ambiguity handling, §5).
- `source` — `nl` | `slash` | `palette`.

## 3. Intent registry (v1)

Every intent maps to an **existing** workflow or a thin orchestrator around it. No existing
endpoint changes. Slots carry the parameters the pipeline already accepts.

| Intent | User says / palette item | Maps to (existing) | Slots |
|---|---|---|---|
| `scan` | "Scan microsoft.com" / "Run an assessment" | `POST /api/sessions` → agent 11-stage | target, depth |
| `audit` | "Audit my API" / "Full audit" | `POST /api/sessions` + deep scan | target, depth=deep |
| `report` | "Generate a report for my board meeting" | `POST /api/sessions/{sid}/report?fmt=` | sid, fmt, audience |
| `explain` | "Explain CVE-2025-XXXX" / "Explain finding 3" | Doctor chat `POST /api/sessions/{sid}/chat` + `_find_doctor` | sid, findingId |
| `attack-path` | "Show attack path" | `GET /api/sessions/{sid}/events` → attack data | sid |
| `compare` | "Compare today's report" | Read two sessions' risk/findings (new read-only compare) | sids |
| `compliance` | "Generate SOC2 evidence" | `aegis.compliance` mapping + report section | framework, sid |
| `jira` | "Create Jira tickets" | (integration stub; Phase 9 wires real) | sid, project |
| `verify` | "Verify remediation" | `fixes.verify_fixes` + certificate | target, sid |
| `ceo` | "Summarize for CEO" | `personas.generate("CEO/Executive")` | sid |
| `open` | "Open last assessment" | `GET /api/sessions` → latest → session | sid |
| `monitor` | "Watch this site weekly" | (Phase 7 continuous engine) | target |
| `status` | "How am I doing?" / "Posture" | Health + latest sessions → summary | — |
| `help` | "What can you do?" | Command registry → grouped list | — |

**Intent → route table is the single source of truth.** Adding a feature = adding a row
(and its workflow); it never forks the UI.

## 4. Routing implementation (additive, not invasive)

- A new `aegis/commands/` module (blueprint; created in implementation phase):
  - `registry.py` — intent table above (name, aliases, slots schema, handler, gate).
  - `router.py` — dispatches intent → handler.
  - `handlers/` — one thin handler per intent; each calls **existing** functions/routes.
- Handlers never reimplement scan/report/compliance logic; they call the same code the UI
  calls today (agent stages, `report.build`, `compliance.map_findings`,
  `personas.generate`, `fixes.verify_fixes`).
- **Intent classification** (NL → intent): three passes, cheapest first:
  1. **Slash command** exact match (`/scan`, `/audit`, `/ceo`, …) — instant, highest
     confidence, no LLM needed.
  2. **Keyword/pattern rules** for the 20–30 most common phrasings (regex on
     "scan|assess", "report", "explain", "compare", "verify", "jira", "ceo|executive",
     "open … assessment", "monitor|watch"). Deterministic, offline, no model required.
  3. **LLM fallback** (optional) for novel phrasings, constrained to return one intent from
     the registry; if confidence < threshold → ambiguity prompt (§5).
- Every classified intent is **echoed back** in the thread: "Starting a security assessment
  of microsoft.com." Transparency and recoverability (principles `03`).

## 5. Ambiguity & slot-filling (never six questions)

When a request is missing required slots, ask **the minimum**, ideally inferred from context:

- Prefer context engine (`17`): if target omitted and there's a *current asset*, use it —
  say so: "Assessing current asset microsoft.com." If no context, ONE question.
- For `report` with audience omitted: infer from wording — "for my board meeting" →
  `fmt=pdf, audience=executive`. If unknown, one chip-question: "PDF, DOCX, or Excel?"
- Never ask for slots the workflow can default. The current gate prompts already default
  well (e.g. `report format? (pdf/docx/excel) default pdf`); the router keeps that
  behavior and makes it a chip/choice, not free-text (`09` UX-06).

## 6. Command palette (⌘K)

- Opens with `Ctrl/Cmd+K` (and a visible affordance in the sidebar).
- Sections (as in `18_WORKSPACE_LAYOUT.md`): **Actions / Sessions / Reports / Assets /
  Settings / Findings / Agents (placeholder) / Extensions**.
- Every palette row = one intent with slots pre-filled from context. Selecting a row is
  identical to typing the command: it funnels through the router.
- Palette is **search-first**: type to filter; keyboard nav; `Enter` runs, `Esc` closes,
  focus returns to the composer (motion `12`, focus rules `11`).
- Rows show intent name, target it will act on (resolved from context), and a 1-line
  description. No surprises.

## 7. Quick actions

Palette rows are grouped, and a small set appears as **chips above the composer** only when
useful (progressive disclosure — never a button wall):

- Primary suggestions are contextual: with a current asset → "Audit asset", "Report",
  "Explain top finding". Empty workspace → "Scan a site", "Try the DVWA lab".
- These are affordances for discoverability, **not** the interaction model. The model is
  conversation.

## 8. Errors & recovery

- Unknown/ambiguous request → router replies in-thread with 2–3 suggested intents it *did*
  understand (matches `11` error philosophy: what failed, why, what to do).
- Workflow failure (engine missing, timeout) → the existing graceful degradations apply
  (engines skip with warning; offline fallbacks). Router surfaces them as conversation
  events, never silent.
- Cancel → `21_INTERACTION_PRINCIPLES.md` §interruptions; recovery via session resume
  (`driver.py` persistence) stays intact.

## 9. Gates & permissions

- Slash/palette/NL intents honor the **same permission gates** as the CLI: legal check,
  authorized targets only (`AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` enforcement lands in
  Phase 6; the router surfaces the legal warning in-thread from day one).
- Future RBAC (Phase 6): every intent declares its minimum role; router enforces at the
  single choke point (one place to check, not per-screen).

## 10. Testing

- Unit: registry integrity (every intent has a handler + slots schema), keyword-rule
  coverage table, router echo correctness.
- Integration: NL string → intent for the full table; palette action → intent; ambiguity
  path returns suggestions.
- E2E: drive the current dashboard, then the workspace shell, with the same intents and
  assert identical results (the migration guarantee `22`).

## 11. Cross-references

- Workspace layout `18` (palette & composer placement); context `17` (slot-filling);
  interaction `21` (interruptions/recovery); navigation `20` (no pages — commands instead);
  motion `12` (palette transitions); copy `13` (intent echo phrasing).
