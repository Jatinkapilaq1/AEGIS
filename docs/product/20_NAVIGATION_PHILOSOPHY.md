# AEGIS Navigation Philosophy

> Product Bible — Document 20
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> The rule that shapes every screen decision: **no page should exist unless conversation
> cannot solve it.** This is the discipline that keeps AEGIS an AI workspace instead of a
> scanner-with-chat. Layout: `18`; commands: `15`; context: `17`.

---

## 1. The rule

> **A page is a last resort.** If a user's need can be expressed as a message and resolved
> in the conversation, it must be — not rendered as a separate app with its own menu,
> header, and state.

Navigation in the workspace is therefore **conversation-first + palette-second**:
- Primary: ask in the conversation ("open last assessment", "compare today's report").
- Secondary: ⌘K palette (search + run intent) — `15` §6.
- Tertiary: the sidebar is a *jump-to-thread/filter*, not a set of mini-apps.

## 2. What is NOT a page

In the current UI, several things *look* like pages and will be absorbed into the workspace:

| Current behavior | Workspace replacement |
|---|---|
| Reports modal | Reports list in context panel / palette; each report opens in the thread + panel |
| Sessions sidebar section | **Assessments** thread list; opening = joining the thread |
| Scan flow | An intent ("Scan microsoft.com") that runs in a thread |
| Settings | Palette section + context panel (preferences are context-correctable) |
| Compliance evidence | A compliance matrix **artifact** in the thread + panel (`19`) |
| Report format picker | A slot in the report intent (chips) — `15` §5 |

There is exactly **one persistent page**: the workspace shell itself (`18`). Everything
else is conversation state.

## 3. What may remain a page (the exceptions)

Only two kinds of surfaces survive as standalone views, and both are thin:

1. **Settings/administration** — where the user is *configuring the tool*, not using it to
   do security work. Even here, the context panel + palette covers most; a full settings
   surface only for deep configuration (LLM provider, paths, engines) that is inherently
   form-like. Phase 6 RBAC/tenant admin joins it.
2. **Raw/export fallbacks** — e.g. a printable report view, an embedded PDF preview — these
   are *presentations of an artifact*, not navigation destinations. They are opened from an
   artifact, never linked from a menu.

Everything else must justify itself in the review gate: *"Can the user do this from a
conversation?"* If yes → it is a message/artifact, not a page.

## 4. Navigation primitives

The workspace uses exactly four navigation primitives:

| Primitive | What it does |
|---|---|
| **Composer** | Start/continue any workflow via language |
| **Palette (⌘K)** | Search everything + run intents fast (keyboard-first) |
| **Sidebar** | Jump to a thread list / section (Assessments, Reports, Assets…) |
| **Deep links** | `?target=`, `?sid=`, `?art=` — open a thread + artifact directly (already partially exists) |

No breadcrumbs, no tabs-as-apps, no per-section headers with their own nav. State lives in
the conversation; location is expressed by "which thread + which artifact."

## 5. URL model

Deep links are the only URLs, and they are **stateless pointers into the workspace**:

- `/?target=microsoft.com` — prefill + start/join assessment thread (exists today).
- `/?sid=ab12` — open session thread (exists today).
- `/?art=<artifact_id>` — open thread + load artifact in panel (`19` §7).
- `/?q=report` — open palette with a search pre-filled (nice-to-have).

Back/forward navigation = moving between threads/artifacts, never between "pages". The SPA
history maps: thread opened → pushState(`?sid=`), artifact opened → pushState(`?art=`).
Reloading restores exactly what the user saw (replays from persisted session `16` §6).

## 6. Sidebar sections re-derived (why "Scan" is gone)

The sidebar (`18` §3) lists **state categories** (Assessments, Assets, Reports,
Compliance, Monitoring, Agents, Extension, Settings) — not **actions**. Scanning, auditing,
reporting are *actions*; actions belong to the composer/palette. This is the concrete
enforcement of §2.

## 7. Failure of the rule (anti-patterns)

- A "Reports" page with its own header + new report button → a page, not a thread list.
- A "Compliance" dashboard as a separate app before its artifact exists → premature page.
- Any modal that asks a question the conversation could answer → the composer wins.
- Any screen that requires the user to navigate away from the thread to act → rework.

## 8. Migration note

The current dashboard already behaves mostly like the workspace (one SPA, sidebar +
thread + composer + deep links). `22` §M3–M4 turns the reports modal and format picker into
thread/panel interactions. No navigation regression is introduced during the transition —
old flows remain reachable until the new path proves equivalent (review gate per phase).

## 9. Cross-references

- Layout: `18`; commands/palette: `15`; context: `17`; artifacts: `19`; interaction
  principles: `21`; migration: `22`; current deep-link behavior: `05` §7.
