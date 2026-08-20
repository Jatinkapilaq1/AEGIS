# AEGIS Workspace Layout

> Product Bible — Document 18
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> The spatial arrangement of the AI workspace: sidebar, conversation, context panel,
> bottom composer, and command palette. It replaces "pages + popups" with one persistent
> workspace. Visual tokens: `11`; motion: `12`; navigation model: `20`.

---

## 1. Layout at a glance

```
┌────────────┬──────────────────────────────────────────┬──────────────────────┐
│  SIDEBAR   │           CONVERSATION                   │    CONTEXT PANEL     │
│            │                                          │                      │
│  Home      │  Good afternoon.                         │  ▸ Current Asset     │
│  Assess.   │  Your security posture looks healthy.    │    microsoft.com     │
│  Assets    │  ─────────────────────────────           │  ▸ Assessment        │
│  Investig. │  Last Assessment · Yesterday             │    session ab12 · 17 │
│  Reports   │  Assets Protected · 17                   │  ▸ Report            │
│  Complian. │  Critical Issues · 1                     │    pdf · ready       │
│  Monitor   │  Monitoring · Active                     │  ▸ Finding (3)       │
│  Agents    │  ─────────────────────────────           │    SQL Injection     │
│  Ext.      │  How can I help secure your              │                      │
│  Settings  │  infrastructure today?                   │   [Context list]     │
│            │                                          │                      │
│            │  ┌──────────────────────────────────────┐│                      │
│            │  │  Composer: [ What would you like? ]  ││  (artifact views:    │
│            │  │  [Suggestion chips]      ⌘K          ││   attack graph /     │
│            │  └──────────────────────────────────────┘│   risk / evidence /  │
│            │                                          │   report preview…)   │
└────────────┴──────────────────────────────────────────┴──────────────────────┘
```

- **Sidebar** (left, narrow, collapsible): navigation surface (`20`).
- **Conversation** (center, primary): the thread. This is the product.
- **Context panel** (right, resizable, dismissible): persistent contextual workspace —
  shows the context stack (`17`) and interactive artifact views (`19`) depending on the
  conversation.
- **Composer** (bottom of center column): the input. Everything starts here.
- **Command palette** (⌘K overlay): search + commands + sessions + reports + assets +
  settings + findings + agents (placeholder) + extensions.

## 2. Opening state (greeting, not a form)

The first thing a user sees is a **greeting with posture, then a question** — not a
"SCAN" button.

> Good afternoon. Your security posture looks healthy.
> ────────────────────────────
> Last Assessment · Yesterday
> Assets Protected · 17
> Critical Issues · 1
> Monitoring · Active
> ────────────────────────────
> How can I help secure your infrastructure today?

- The stats come from the context engine's default stack (most recent/pinned asset).
- **Copy** per `13` §10: calm, outcome-first, no "SCAN" button. The CTA is a question.
- Suggestion chips appear *below* the composer only after the greeting is shown
  (progressive disclosure): "Audit microsoft.com", "Explain top finding", "Open last
  assessment", "Try the DVWA lab".

## 3. Sidebar

Navigation philosophy in `20`; this is the layout.

| Item | Purpose | Notes |
|---|---|---|
| **Home** | The workspace greeting + latest state | default view |
| **Assessments** | Session/thread list (replaces "sessions" history) | filterable, severity chips (existing sidebar logic) |
| **Assets** | Known assets registry (from `17`) | pin/unpin, status |
| **Investigations** | Ongoing/queued threads (multi-tasking `16` §10) | running/finished badges |
| **Reports** | Generated reports + artifacts list | `19` |
| **Compliance** | Compliance matrix artifacts (Phase 8 hardens) | placeholder list |
| **Monitoring** | Watch items (Phase 7) | placeholder |
| **Agents** | Future agent roster (Phase 10) | placeholder, `14` §7 |
| **Extension** | PhishGuard status + server URL | link into extension settings |
| **Settings** | Preferences (default format, auto-approve, depth, LLM) | context-correctable |

- **"Scan" is gone.** Scanning is an action (via conversation/palette), not a page.
- Selecting any sidebar item opens the corresponding **thread or view in the conversation
  column** — the sidebar is a filter/jump, never a separate app.

## 4. Conversation column

- Single scrolling thread, top-to-bottom chronology (`16` §message model).
- Live streaming: stage chips, findings, statuses appear as emitted (`12` §2.3).
- Thinking layers expand inline (`16` §8) — L1 collapsed, expand to L2/L3.
- Artifacts inline-preview at the generating message (`19` §render).
- Empty thread (no current session): greeting state; starting any intent creates/opens the
  thread here.

## 5. Composer

- Multi-line input, autosizing, Enter to send / Shift+Enter for newline (existing
  behavior preserved).
- **Slash command support**: typing `/` opens an inline completion list of intents
  (`15` §3) — the palette is the heavy version; slash is the light one.
- **⌘K affordance** in the composer row opens the palette.
- **Suggestion chips** above the composer, contextual (current asset), hidden by default.
- Sending a message = one intent through the router (`15`) → response streams into the
  same thread.

## 6. Context panel (right)

A persistent, contextual workspace that **never hides the conversation**:

| State of conversation | Panel shows |
|---|---|
| Idle/greeting | Context stack (`17` §5): asset, session, report, finding selects |
| Assessment running | Live engine progress + stage status |
| Assessment done | Risk dashboard artifact, findings list, attack graph |
| Finding selected | Finding evidence viewer (L3), doctor explanation, fix plan artifact |
| Report generated | Report preview (pdf rendered / docx+xlsx meta) + download |
| Compliance asked | Compliance matrix artifact (`19`) |
| Anything else | Defaults to context stack + quick actions |

- The panel is **resizable and dismissible**; dismissing it does not lose the conversation.
- Artifact views live *here* rather than popups (`14` right-panel principle). Large
  artifacts (report preview, network diagram) can be expanded to a full-column overlay,
  still anchored to the thread.

## 7. Command palette (⌘K)

- Overlay centered-top; opens with `Ctrl/Cmd+K`.
- Sections per `15` §6: Actions / Sessions / Reports / Assets / Settings / Findings /
  Agents (placeholder) / Extensions.
- Search filters across all sections; each row resolves context before display ("Audit
  [microsoft.com]").
- Motion: `12` §panel (240–320ms, ease-out); reduced-motion honored.

## 8. Breakpoints & motion

- Desktop default: sidebar 240px + conversation fluid + context panel 360px.
- `≤1024px`: context panel becomes an overlay drawer (slide-in, `12` §2.1).
- `≤720px`: sidebar → hamburger drawer; conversation full-width; composer + chips remain.
- Motion: panel transitions `dur-slow` (320ms); palette `dur-med`; chips `dur-fast`;
  streaming per `12` §2.3. Reduced-motion → instant (static alternatives).

## 9. Migration to this layout

- The current dashboard is already structurally close (sidebar + message stream + composer
  + prompt widgets). The workspace layout **evolves** it in place (`22`):
  1. Sidebar items renamed/regrouped (no backend change).
  2. Context panel added (right), fed by `17` (additive endpoint).
  3. Greeting replaces the empty message list (frontend-only).
  4. Palette added (frontend-only).
  5. Popups replaced by panel/overlay progressively; old flows keep working via threads.
- The DOM classes the E2E harness targets remain present through the transition
  (feature-flag: `?workspace=1`), so the 28 checks stay green (`22` §8).

## 10. Testing

- E2E: greet state renders stats; palette opens/closes + runs an intent; context panel
  shows stack; composer slash completion filters intents; all classic flows still reachable
  through threads.
- a11y: panel/palette focus traps, keyboard nav, `prefers-reduced-motion` (per `11`/`12`).

## 11. Cross-references

- Layout tokens/typography: `11` §2–8; motion: `12` §2.
- No-pages navigation model: `20`; context stack in panel: `17` §5; artifacts in panel:
  `19`; streaming in thread: `16`; intent from composer/palette: `15`; migration: `22`.
