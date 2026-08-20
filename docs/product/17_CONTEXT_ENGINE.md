# AEGIS Context Engine

> Product Bible — Document 17
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> The always-known context stack: AEGIS should always know what it is talking about, so
> every AI response uses context automatically and no user is ever re-prompted for what the
> product already knows. Design doc: `14`; consumed by `15` (intent slots) and `16`
> (conversation).

---

## 1. Why this layer exists

Most AI apps fail here: the model does not know *what* the user means when they say
"compare today's report" or "explain finding 3". The user then retypes context the app
already has — a broken promise of AI UX. The context engine makes the product's state
explicit, current, and shared between the frontend and every AI call.

## 2. The context stack

Context is a **stack of scopes, from widest to narrowest**. Each AI response and each intent
resolution reads the current stack; a narrower scope overrides a wider one.

```
Organization ──► Project ──► Asset ──► Assessment (session) ──► Report ──► Finding
```

| Scope | Meaning | Today's data source |
|---|---|---|
| Organization | Who owns this data (tenant) | (placeholder — Phase 6) |
| Project | Logical grouping of assets | (placeholder — derived later) |
| **Asset** | A target host / URL under management | sessions (deduped targets); `data/sessions/*.json`; `/api/lookup` |
| **Assessment** | One scan session of an asset | `Session` object (`aegis/web/driver.py`), `sid`, persisted JSON |
| **Report** | A generated output (pdf/docx/excel or artifact) | `reports/AEGIS_audit_*`; `GET /api/reports`; artifact registry (`19`) |
| **Finding** | A specific verified weakness | `session.data["findings"]` (common schema) |

## 3. Current-context resolution

The engine resolves "current X" deterministically — it is **not** an AI guess:

1. **Explicit** — user names it: "explain finding 3 in session ab12" → literal resolve.
2. **Recent** — last-touched session/report/finding in this thread (frontend tracks
   "last selected" and the backend tracks the session's last activity).
3. **Pinned** — user-pinned context (visible, correctable, §5).
4. **Default** — most recent session for the current asset; most recent report; etc.
5. **Empty** — nothing in scope: the workspace greeting path (`18` §greeting) asks for a
   target once, then sets asset context for the thread.

Resolved context is **echoed and confirmable**: "I'll explain finding 3 — [SQL Injection]
on /login (session ab12)." Users can correct one step (narrower scope) without re-asking.

## 4. Context API (additive)

A read-only endpoint (added in implementation phase) exposes the current stack:

```
GET /api/context            → { organization?, project?, asset?, session?, report?, finding? }
GET /api/context?asset=…    → resolve for a given asset
```

- Frontend fetches on workspace load and after every state change (session switch,
  artifact open, finding select).
- The conversation engine attaches `ctx` to messages (`16` §4), and the command router uses
  it to fill slots (`15` §5) — "scan" becomes "scan <current asset>" with one clarification
  only if the stack is empty.
- The **AI prompt builder** reads the same stack: every LLM call (attack path, narrative,
  personas, chat) receives the resolved context, so "explain finding 3" and
  "summarize for the CEO" get their subject without extra questions.

## 5. Context is visible & correctable

- The context panel (`18` §right panel) renders the current stack as breadcrumbs/selects.
- Each scope is a dropdown (asset list, session list, report list, finding list). Changing
  it updates the stack; the conversation reflects the change ("Now viewing session ab34").
- Preferences (default format, auto-approve, depth) live in a small `settings`/localStorage
  block; they are part of context so the AI honors them ("Generate PDF" when the default
  format is pdf).
- **Pinning**: a user can pin an asset (e.g. "always default to microsoft.com for this
  org"). Pinned scopes outrank recency. Persisted per-org (Phase 6) or per-machine (now).

## 6. Resolution rules (avoid wrong guesses)

- Never silently act on a wrong target. If resolution is ambiguous or the target is
  unknown/expired, surface a chip-choice: "Which asset? [microsoft.com] [contoso.com]".
- Never let context *fabricate*: context is resolved from real session/report/finding
  records; the AI may never invent an asset or a finding to satisfy the stack.
- Resolution result is always visible in the thread (echo), so a mistake is obvious and
  correctable in one click.

## 7. Multi-tasking & thread-local context

- Each conversation thread (session) has **its own context stack**, seeded from the
  resolved scope when the thread was created. Running several threads (multi-tasking `16`
  §10) never shares context accidentally — thread A's "current finding" stays in thread A.
- The greeting workspace (`18`) shows the **default stack** (most recent/pinned) until a
  thread is opened.

## 8. Memory integration

- Context is memory-in-action: the stack persists across sessions (asset registry +
  last-activity), so tomorrow "open last assessment" resolves instantly.
- Memory is correctable (§5) and never trusted blindly (resolution is deterministic).

## 9. Phases & future

- **Phase 2**: asset / assessment / report / finding scopes fully functional; org/project
  as placeholders with the right shape (nested scopes) so Phase 6 fills them in without
  reshaping.
- **Phase 6**: organization scope binds to tenants/RBAC (`08` Phase 6); context resolution
  becomes tenant-scoped automatically (the stack shape is already tenant-first).
- **Phase 7 (monitoring)**: an "alert/drift" scope can be layered on (current watch, drift
  delta), reusing the same stack.

## 10. Testing

- Unit: resolution order (explicit > recent > pinned > default > empty); scope-correctness
  (narrow overrides wide); echo/confirm behavior.
- Integration: `/api/context` returns correct stack across session switches and artifact
  opens; prompt builder receives resolved context.
- E2E: "explain finding N" routes to the right finding without re-asking; corrected context
  updates the thread.

## 11. Cross-references

- Intent routing fills slots from context: `15` §5.
- Conversation attaches context to messages: `16` §4.
- Artifacts are context scopes themselves: `19` §lifecycle.
- Right panel renders the stack: `18` §context panel.
- Multi-agent participants read the same stack: `14` §7.
