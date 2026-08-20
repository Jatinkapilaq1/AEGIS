# AEGIS Migration Plan (current UI → AI workspace)

> Product Bible — Document 22
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> How to evolve the existing AEGIS UI into the AI workspace **without breaking** the
> backend, the `/api/*` routes, the reports, the extension, or the session engine.
>
> **Framing (Phase 2.5 decision):** implementation is delivered as **Capability Releases
> (CR1–CR4)**, not milestones. Every release is named for a user-visible capability and is
> judged by whether AEGIS *feels* more like the AI-native Security Operating System (`23`,
> `25`). Each release has an **Implementation Proposal** (`10` §6b) in `docs/proposals/`
> that must be approved before code, and must answer the Apple Rule (`10` §6a).

---

## 1. Hard constraints (the invariant)

The migration is additive and reversible. At every capability release, all of these remain
intact:

- **Backend / API**: the 11 routes in `05` §6 never change shape. New behavior = **new**
  additive endpoints; old endpoints keep working and keep their payloads.
- **Reports**: `report.build()` and the report files (`reports/AEGIS_audit_*`) are
  untouched. Artifacts *index* them (`19` §4) — they never regenerate or move them.
- **Extension**: `phishguard` talks to `/api/lookup`, `/api/health`, `/api/sessions`,
  `/api/sessions/{sid}/report`. Those stay. The extension is independent of the workspace
  shell and unaffected by it.
- **Session engine**: `driver.py` (Session/Registry, persistence, dedupe, resume, events
  cursor) is the backbone. The workspace **uses** it; nothing rewrites it.
- **CLI**: `main.py` + `agent.py` continue to work exactly as today.
- **E2E harness**: the 28-check `e2e.mjs` stays green. The DOM classes it targets remain
  present through the transition (feature-flag-driven), and the harness is extended only
  by *adding* workspace checks after the classic checks pass.

## 2. Strategy

```
CLASSIC MODE (today) ──► HYBRID (additive, behind ?workspace=1) ──► WORKSPACE (default)
   everything works        new layers live beside old UI            old UI reachable via
                            feature-flag off = exact current UX      ?classic=1, then retired
```

- Every capability release is **independently shippable** and **reversible** (flag off
  restores the exact current UI).
- **Replace, Don't Accumulate** (`10` §6c): each release retires an obsolete flow once its
  replacement is proven — never a permanent pile of competing entry points.
- The existing `index.html` remains the host page; the workspace is introduced as an
  additive shell + view that reuses the same data/endpoints. Components are lifted out of
  the monolith incrementally (aligns with `07` R7 frontend split), never deleted first.
- Each capability release runs the full review gate (Analyze → Propose → approval →
  Implement → Validate) with E2E + manual walkthrough before the next begins.

## 3. Capability Releases

### CR1 — Live Intelligence Streaming

> **Visible outcome:** real-time assessment streaming; streaming event architecture;
> conversation stays responsive; graceful fallback; no regressions.
> **Users should feel: "This product is alive."**

- **Add**: `GET /api/sessions/{sid}/events/stream` (SSE) that replays the same event set as
  the existing cursor and then pushes live, via the internal **event bus**
  (`aegis/web/bus.py`) projecting the session log into versioned envelopes
  (`aegis.events.v1`, `docs/specs/event_protocol_v1.md`). Additive route; the polling
  endpoint remains untouched (verified: `05` §6 route list unchanged).
- **Frontend**: switch the dashboard's transport to `EventSource` when the feature flag is
  on, falling back to the existing `poll()` untouched on failure/unavailability. No layout
  change — same events, same `handleEvent`, same DOM.
- **Validate**: events received are byte-identical to the cursor replay; classic UI
  behavior unchanged; E2E green (harness exercises both paths — polling via flag-off,
  streaming via flag-on); latency before/after documented (`25` §3 latency metrics).
- **Debt retired**: D-16 (polling → SSE) *without* touching the driver.
- **Proposal**: `docs/proposals/CR1_live_intelligence_streaming.md` — **approved with five
  binding amendments** (event protocol v1, taxonomy registry, event recording readiness,
  observability, never-fake streaming) **plus an architecture requirement**
  (Event Producer → Event Bus → Transport → Client) and **CR1 exit criteria**, all recorded
  in the proposal §0. Implementation proceeds only on conformance to §0 and §18.

#### CR1 charter (approved — the contract CR1 must satisfy)

The charter below is **explicitly approved**. CR1's proposal answers the Apple Rule's five
questions (`10` §6a) before any code. CR1 objectives, verbatim:

- Introduce Server-Sent Events as an **additive transport**.
- Preserve the existing event cursor semantics.
- **Do not remove polling.**
- Support **automatic fallback** (EventSource unavailable/failed → existing `poll()`).
- No API regressions.
- Existing frontend continues working.
- Existing session persistence unchanged.
- Existing reports unchanged.
- Existing browser extension unchanged.
- Existing tests remain green (E2E 28-check harness + pytest).
- New transport behind a **feature flag**.
- Performance measurements documented **before and after** (per `25` §3 latency metrics).
- Rollback possible with a **single configuration change**.

The **binding amendments** (proposal §0) extend the charter: streamed messages are versioned
`aegis.events.v1` envelopes (never anonymous payloads); event `type`s come only from the
documented taxonomy registry; envelopes are self-contained so events can be recorded later
(journal format specified in the protocol spec — persistence not implemented in CR1);
developer metrics are exposed via additive `/api/metrics` + a client beacon; and streaming
never fakes activity (`llm.*`/`thinking.*` registered but not emitted). Every decision also
follows **Build for CR4 while implementing CR1** (`10` §6d).

**CR1 implementation status (post-approval):** implemented and verified per proposal
§0/§18. `pytest` 19/19 green (`tests/`); additive E2E Part C (5 checks) green; rollback
proven live (flag-off server: `features.sse=false`, stream route 404, `?sse=1`
forced-failure falls back to `poll()` and POSTs a client beacon). Measured (local, flag-on):
one `EventSource` connection, **zero** polling requests, 13 events/assessment,
p50 emit-to-serve latency **15.6 ms** (vs the 650 ms polling worst case). One justified
deviation, documented in the protocol spec §7: terminal SSE frames are named
`stream.done`/`stream.failed` (not `done`/`error`) to avoid the `EventSource` `error`
name collision. Full 28-check E2E (Parts A/B) requires the DVWA target on `127.0.0.1:8080`;
Part A is the remaining gate for this environment.

### CR2 — Conversational Security Workspace

> **Visible outcome:** conversation becomes the primary interface; command palette;
> context-aware prompts; persistent session memory.
> **Users should feel: "I'm talking to a security engineer."**

- **Context engine** (was M2): additive `GET /api/context` (read-only, resolves the stack
  per `17` §4); slim context strip (breadcrumbs: asset › session › report › finding) above
  the thread; correctable selects.
- **Command palette + slash** (was M3): ⌘K palette and `/`-slash completion in the
  composer, both driving the intent router (`15`); first cut runs in the browser and calls
  the same endpoints the current buttons call. Old buttons still work during validation.
- **Greeting + sidebar regroup** (was M5): the workspace greeting state (`18` §2) as the
  empty-thread view; sidebar regrouped to `Home / Assessments / Assets / Investigations /
  Reports / Compliance / Monitoring / Agents / Extension / Settings` (no "Scan" action
  item); items open threads/lists — no new pages.
- **Flip default** (was M6): `?workspace=1` becomes default; `?classic=1` preserves the
  exact old UI for one release as the rollback hatch, then the classic entry point is
  retired (Replace, Don't Accumulate, `10` §6c). Full E2E suite against workspace mode
  before the flip.
- **Validate**: context resolution rules unit-tested (`17` §10); palette + slash run
  intents with results identical to the old buttons; greeting stats correct from context;
  E2E green at each step.
- **Debt retired**: D-04, D-12, D-02 (sidebar/workspace consolidation).
- **Implementation status (AC#1 applied):** implemented per the approved proposal plus
  **Architectural Correction #1** (accepted without a new review gate): the stop flag is
  replaced by a first-class `ExecutionContext` (`aegis/execution/` — cancellation token,
  checkpoints, lifecycle, controller); a Capability Registry (`aegis/capabilities/`,
  `GET /api/capabilities`) maps intents→capabilities→providers/modes; an Artifact
  Manifest (`aegis/artifacts/`, `GET /api/artifacts` returns manifests) makes artifacts
  self-describing; the frontend splits into feature-flagged offline ES modules
  (`aegis/web/static/js/` — store/renderer/transport/palette/panels/main + workspace
  shell) with the classic `index.html` byte-for-byte under `AEGIS_FEATURE_WORKSPACE=false`.
  `pytest` **102 passed** (incl. `test_execution.py`, `test_capabilities.py`,
  `test_artifact_manifest.py`). Platform architecture recorded in `26`. Remaining gate:
  E2E Part D (workspace conversation flow) waits on the DVWA target (CR1 Part A).

### CR3 — Interactive Investigation

> **Visible outcome:** attack graphs; evidence explorer; artifact panel; explain-on-demand.
> **Users should feel: "I'm investigating, not reading."**

- **Context panel + artifacts** (was M4): right context panel (`18` §6) rendering from
  **existing** session data — risk dashboard, findings list, attack path, report preview,
  compliance matrix — derived from `session.data` + `compliance.map_findings` + report
  files, rendered client-side.
- **Attack graph** (`19` attack graph artifact): render the chained attack path as an
  interactive graph (state/priority/relationship motion per `12`, `23` §5); each node links
  to its evidence.
- **Evidence explorer**: per-finding evidence viewer (commands, outputs, matched URLs,
  engine provenance) reachable from the finding and the graph.
- **Artifact registry + serving** (was M4): metadata registry + `GET /api/artifacts/{id}`
  serving existing report files by reference (`19` §4/§7). Reports modal stays until the
  panel proves equivalent.
- **Explain-on-demand** (`15` explain intent): "why this finding / what does it mean" from
  any finding or graph node, driving the L1→L3 registers (`13`).
- **Validate**: panel views match the classic renderings (DOM-compare spot checks); report
  download via artifact deep link equals old download; E2E green + added panel/graph checks.
- **Debt retired**: D-09 report split (via artifact indexing).

### CR4 — Security Copilot

> **Visible outcome:** multi-agent collaboration; AI planning; automated remediation
> suggestions.
> **Users should feel: "The AI is working with me."**

- **Multi-agent seam activated** (from `14`, `16` §9): the message schema's `author` field
  becomes real — specialist agents (recon, analysis, compliance, remediation) participate
  in the conversation, each grounded in the live engines and evidence. No agent emits a
  finding it cannot evidence (golden rule, `10` §1).
- **AI planning**: AEGIS proposes a plan for a multi-step goal (e.g., "investigate X and
  report") and executes it step-by-step with user review — never autonomous action without
  consent (`24` §7.4 item 10).
- **Automated remediation suggestions** (Phase 9 precursor): per-finding fix plan
  suggestions surfaced in the conversation and artifact panel, drawn from the fix KB
  (`aegis.fixes`) with verify steps — suggestions only, no mutation of target systems.
- **Frontend decomposition** (was M7): lift palette, context panel, composer, message
  renderer, artifact viewers out of the monolith into ES modules behind the existing
  static serving (no CDN) — enabling engineering for the copilot surface.
- **Validate**: agent outputs cross-checked against findings (no fabrication); planning
  steps reviewable/cancellable; fix suggestions match the fix KB exactly; E2E + a11y passes.
- **Debt retired**: D-01 remainder (frontend split completes), D-14 precursor (fix data).

> **Status: implemented.** Planning + step execution **STATUS LOCKED** (2026-08-09,
> `CR4_RELEASE_CANDIDATE.md`); multi-agent collaboration (CR4-B) **STATUS LOCKED**
> (2026-08-11, `CR4B_RELEASE_CANDIDATE.md`); tracked remediation workflow (CR4-C —
> per-finding work-items `open → in_progress → fixed → verified`, exact-match Fix-KB
> provenance, proof-only `verified`, `remediation` specialist, render-only board +
> certificate, `AEGIS_FEATURE_REMEDIATE`-gated) **STATUS LOCKED** (2026-08-11,
> `CR4C_RELEASE_CANDIDATE.md`; binding `docs/specs/remediation_contract_v1.md`; `pytest`
> 299/299, CR4-C journey 19/19). Suggestions remain **suggestions only** — no mutation of
> target systems, ever. Phase 9 full remediation scope (30-minute checklist, team
> integrations, D-14) and auto-remediation stay out of scope.

## 4. What is deliberately deferred (NOT in CR1–CR4)

- No auth/RBAC/tenants (Phase 6) — the workspace stays single-user like today.
- No engine/scan changes (Phase 4 scan runner; Phase 7 continuous) — the workspace drives
  the *existing* pipeline.
- No report generator changes — reports are indexed, not modified.
- CR4 begins the **multi-agent seam** and **remediation suggestions** (the Phase 9/10
  precursors), but it does **not** ship autonomous mutation, tenant isolation, or the
  public SDK — those remain Phase 6/9/10.

## 5. Risk register

| Risk | Mitigation |
|---|---|
| SSE change breaks dashboard | Polling kept as fallback; events identical; flag-off = exact current UX (CR1) |
| Palette intent ≠ old button behavior | Router calls the exact same endpoints; E2E equivalence (CR2) |
| Panel/graph rendering diverges from classic | Spot-compare DOM; panel added *beside* modal until proven (CR3) |
| Harness breaks on renamed selectors | Feature-flag keeps old DOM until harness updated deliberately (CR2) |
| Scope creep into redesign | Every release is flagged, gated, reversible; visual redesign explicitly out of scope |
| Multi-agent fabrication | Golden rule enforced: agents cite live-engine evidence or stay labeled hypothesis (CR4) |
| Accumulating entry points | Replace, Don't Accumulate: each release retires the flow it replaces (all) |
| Session engine coupling | Workspace consumes `driver`/`Session`; never mutates its internals |

## 6. Sequence & dependency

```
CR1 (Live Intelligence Streaming) ─► CR2 (Conversational Workspace) ─► CR3 (Interactive
Investigation) ─► CR4 (Security Copilot)
```

CR1 is safe on its own and is the foundation everything streams over. CR2 depends on CR1's
stream (conversation-first). CR3 depends on CR2 (context + conversation surface). CR4
depends on CR3 (investigation artifacts) and the message-schema seam. Each release is
independently shippable and reversible (flag off restores the prior experience).

## 7. Definition of done (per capability release)

- [ ] Additive only: no existing route/payload/report/extension/session behavior changed.
- [ ] Feature flag present: flag off == exact prior UI.
- [ ] E2E harness green (28 checks) at every step; new checks added for the new surface.
- [ ] Unit/integration tests for new modules (SSE, context, router, artifacts, agents).
- [ ] Implementation Proposal (`10` §6b) approved; Apple Rule answered; obsolete flow to
  retire named (Replace, Don't Accumulate, `10` §6c).
- [ ] Manual persona walkthrough (P2/P3) passes; experience invariants (`23` §9) respected.
- [ ] Product Bible updated (debt register `06` updated; this doc's releases marked).
- [ ] Approved before the next release.

## 8. Cross-references

- Architecture: `14`; commands: `15`; conversation/streaming: `16`; context: `17`; layout:
  `18`; artifacts: `19`; navigation: `20`; interaction: `21`; refactor roadmap: `07`
  (R4/R7 tie-ins); current architecture: `05`; debt: `06` (D-04, D-16, D-09).
- The experience each release must preserve: `23`; the market position releases realize:
  `24`; the metrics each release must measure before/after: `25`.
- Implementation readiness: the Apple Rule + proposal template + Replace, Don't Accumulate,
  `10` §6a–§6c. Proposals live in `docs/proposals/` (e.g. `CR1_live_intelligence_streaming.md`).
