# AEGIS AI Workspace Architecture

> Product Bible — Document 14
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> The foundational architecture document for Phase 2. It defines the mental model shift
> and the layered architecture that lets conversation drive every AEGIS workflow — while
> the existing scanner, APIs, reports, extension, and session engine stay intact.

---

## 1. The mental model shift

The current product is shaped like a scanner:

```
User → Paste URL → Scan → Report → Done
```

The target product is shaped like an AI workspace:

```
Conversation → AI thinks → Tools execute → Artifacts appear → Conversation continues
```

This is not a UI preference. It is a different **architecture**. We are not "building
pages"; we are building **an AI workspace** where every workflow begins, lives, and ends
inside a conversation, and where tools (the existing engines) execute *because the
conversation asked them to*.

The existing 11-stage agent already has the skeleton of this: it is a conversation with
permission gates. Phase 2 keeps that skeleton and inverts the driver — instead of the user
following a scripted agent, the user talks to an AI orchestrator that *invokes* the agent's
stages as tools.

## 2. Core principle

> **Everything grows from conversation.**
> No workflow begins from a menu. Every workflow begins from a message.

Practical consequences:

- The dashboard is a rendering of a conversation, not a control panel.
- Every action (scan, audit, report, compare, verify, compliance evidence, Jira tickets,
  open an old assessment) is expressible as natural language, a slash command, or a palette
  action — all three funnel into the **same intent router**.
- The moment any page ("Scan", "Reports", "Settings") looks like a separate app, we have
  regressed to the scanner model. Navigation philosophy is `20_NAVIGATION_PHILOSOPHY.md`.

## 3. The workspace, top to bottom

```
┌─────────────────────────────────────────────────────────────────────┐
│                          WORKSPACE SHELL                             │
│  (sidebar · conversation column · context panel · composer · ⌘K)     │
├─────────────────────────────────────────────────────────────────────┤
│                       ORCHESTRATION LAYER                            │
│   intent router → agent dispatcher → session lifecycle               │
│   (this is NEW in Phase 2 — conversation-driven)                     │
├─────────────────────────────────────────────────────────────────────┤
│                     EXISTING AGENT + PIPELINE (untouched)            │
│   aegis/agent.py 11-stage workflow · aegis/ui.py hooks               │
│   engines.py · passive.py · deepscan.py · feeds.py · reasoning/      │
├─────────────────────────────────────────────────────────────────────┤
│                      ARTIFACT LAYER (NEW)                            │
│   generated outputs: risk dashboard · attack graph · compliance      │
│   matrix · report (pdf/docx/excel) · fix plan · certificate          │
├─────────────────────────────────────────────────────────────────────┤
│                        PERSISTENCE LAYER (existing)                  │
│   data/sessions/*.json · reports/* · feeds_cache/ · settings         │
└─────────────────────────────────────────────────────────────────────┘
```

- The **existing pipeline stays exactly as-is**: same `agent.py` stages, same engine
  normalization, same findings schema, same report builder, same `/api/*` routes, same
  session JSON, same extension. The migration plan (`22`) is built on this guarantee.
- The **orchestration layer is additive**: it sits *in front of* the agent, converting
  user intents into agent invocations and streaming results back into the conversation.

## 4. The four new layers (this phase's deliverables)

Phase 2 does not rewrite the existing pipeline; it designs and specifies the four new
layers that turn AEGIS into an AI workspace:

| Layer | Purpose | Spec |
|---|---|---|
| **Command system** | Intent recognition: natural language, `/slash` commands, ⌘K quick actions → one router | `15_COMMAND_SYSTEM.md` |
| **Conversation engine** | Streaming, context, artifacts, history, memory — the substrate every workflow lives in | `16_CONVERSATION_ENGINE.md` |
| **Context engine** | Always-know: current org → project → asset → assessment → report → finding | `17_CONTEXT_ENGINE.md` |
| **Artifact system** | Typed, versioned, rendered outputs living beside the conversation | `19_ARTIFACT_ARCHITECTURE.md` |

Plus three cross-cutting specs: the workspace layout (`18`), navigation philosophy (`20`),
interaction principles (`21`), and the migration plan that guarantees nothing breaks (`22`).

## 5. Conversation-driven flow (target interaction)

```
User: "Audit my API"
   │  (conversation engine) → intent router
   ▼
Router: intent=audit, target="<current asset/API>", depth=standard
   ▼
Orchestrator: resolves context (17) → asks ONE clarifying question if needed
   ▼
Agent invoked (existing pipeline, unchanged): fingerprint → scan → feeds
   ▼
Streaming events → conversation (16): stages, findings, progress, thinking layers
   ▼
Artifacts generated (19): risk dashboard, attack graph, report
   ▼
Conversation continues: "What should I fix first?" → explain → fix plan artifact
```

## 6. Thinking layers (expose reasoning)

Every AI response exposes expandable reasoning (see `16` §Thinking):

```
Observation ──► Evidence ──► Reasoning ──► Conclusion ──► Recommendation
```

Each layer is data, not prose: it references the finding/engine/feed that produced it.
The user can expand any layer to raw (L3) — consistent with progressive disclosure.

## 7. Multi-agent readiness (placeholder, not built yet)

Phase 2 does **not** build multi-agent. But the architecture must let future agents plug
into the *same conversation*:

```
Commander ─┐
Pentester ─┤
Threat     ─┼──► shared conversation stream (16) ──► shared context (17)
Hunter     ─┤
Compliance ─┤
Cloud      ─┘
```

The conversation engine (16) is defined so that an "agent" is just a **participant with a
role and tool access** on the same thread. Every message is attributable to a participant;
every artifact has an author. When Phase 10 introduces agents, they attach to an existing
conversation rather than spawning a new app.

## 8. What does NOT change (the invariant)

- The 11-stage agent pipeline (`agent.py`).
- The `/api/*` routes (the stable contract; extension + E2E depend on them).
- The findings / session / report data models.
- The report generators (pdf/docx/excel).
- PhishGuard extension behavior.
- The session engine (persistence, dedupe, resume).

Anything that touches these must go through the migration plan (`22`) and the review gate.

## 9. Architecture constraints (from principles `03`)

1. **AI First**: the orchestration layer is AI-shaped; the agent is a tool it calls.
2. **Conversation First**: no workflow starts from a menu.
3. **Progressive Disclosure**: L1 outcome → L2 structure → L3 raw, inside the thread.
4. **Explain Everything**: every AI claim carries evidence links (thinking layers).
5. **Enterprise Ready**: context engine is designed with tenant scoping in mind (Phase 6
   adds auth; the shape already supports org → project → asset).
6. **Modular**: each new layer is independently testable and has a documented contract.
7. **Beautiful Engineering**: the workspace shell respects `11` and `12`.

## 10. Success criteria for this phase

At the end of Phase 2 (blueprint), a reviewer can answer:

- Does every existing workflow have an explicit place in the workspace? (→ yes, mapped)
- Can the interaction model be described entirely in conversation terms? (→ yes)
- Is the migration path from the current UI to the workspace incremental and reversible?
  (→ `22`)
- Are streaming, artifacts, context, and future multi-agent all specified? (→ 14–22)
- Is the existing functionality provably intact? (→ `22` §2 invariant + E2E)
- Has any page/visual been force-redesigned prematurely? (→ no; blueprint only)
