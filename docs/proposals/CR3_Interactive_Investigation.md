# CR3 — Interactive Investigation

> **Implementation Proposal** — follows the mandatory template (`10` §6b). Approval of
> this proposal **is** the `approval` step of the review gate. No implementation until
> approved.
>
> Product Bible refs: `22` CR3, `08` Phase 2 (CR3), `14` §3/§7 (orchestration + multi-agent
> readiness), `15` (explain/attack_path intents), `16` (conversation), `17` (context), `18`
> (workspace layout), `19` (artifact architecture), `20` (navigation), `21` (interaction),
> `23` (M2/M3/M6/M11), `24` (§7.3 borrow, §7.4 refuse), `25` (§1 ARD, §3), `26` §8 (CR3
> extension points), `10` §1/§6.
> Binding protocols: `docs/specs/event_protocol_v1.md` (v1.0), `docs/specs/conversation_contract_v1.md`
> (v1.0). Companion spec created by this proposal: `docs/specs/investigation_contract_v1.md`.
> Predecessors: CR1 (approved, implemented, verified), CR2 (RC-APPROVED / STATUS LOCKED
> 2026-08-08 — `CR2_RELEASE_CANDIDATE.md`).

---

## 0. Binding amendments (approved with the proposal)

CR3 builds **on** the CR2 substrate (bus is the conversation, artifacts append-only,
response contract, Replace-Don't-Accumulate, modes-are-context). It adds **ten binding
amendments** plus one architecture requirement. They are constraints, not feature
additions. The investigation contract lives in `docs/specs/investigation_contract_v1.md`
(created in this release); the event protocol is extended in the same change that
introduces each producer (protocol spec §3.2).

1. **Investigation is additive context, never a new surface.** CR3 activates the existing
   `investigate` mode inside the same workspace shell. It changes the offered intent set
   and the panel content; it **never** changes the conversation column and never creates a
   new navigation surface (`20` §2, CR2 §5.10). Classic UI is untouched (flag off).
2. **Evidence is captured, never invented.** Evidence records come only from what the live
   engines already produced — captured additively at the engine-result boundary
   (normalization), with engine binaries and the scan flow unchanged. AI never enriches
   evidence (`10` §1). An empty evidence set is an honest-empty state.
3. **The graph is derived, not authored — with three-tier provenance end-to-end.** The
   attack graph is a deterministic projection of the verified findings and the attack-path
   artifact. Every node and every edge carries a **provenance tier** and `refs[]`:
   **Observed** (backed by direct engine evidence), **Derived** (a deterministic
   relationship computed from known findings/evidence), or **Hypothesis** (plausible but
   unverified — rendered dashed, never implied). The tier survives every hop: engine output
   → evidence → finding → derived relationship → attack graph → AI explanation. The AI
   *explains* the graph; it never becomes the graph generator of record. In particular, the
   chain *ordering* inherited from the LLM-authored attack-path artifact is **Hypothesis**
   unless each step is individually evidence-backed. No invented edges, no implied
   relationships.
4. **Same bus, same transport, additive kinds.** Graph and evidence updates ride
   `aegis.events.v1` through the existing SSE/poll transport. New types are registered in
   the protocol spec and the bus registry **in the same change that introduces the
   producer** (protocol spec §3). No second transport.
5. **Deep links are the address bar of investigation.** `?art=` is extended with
   `?node=`, `?evid=`, `?finding=`. Every graph node, evidence record, and artifact is
   addressable, reopenable, and traversal-guarded (`19` §7, `20`).
6. **Replace, Don't Accumulate.** The Investigate surface retires the flows it proves
   equivalent to (dashboard-style viewing via panels). The Reports modal stays until the
   panel proves equivalent (CR3 §11). No parallel investigation surface accumulates.
7. **Expandable reasoning, honest labels.** AI response layers become expandable and their
   `refs[]` navigable. Expansion never fabricates — layers already carry only real
   references, and `hypothesis`/`offline` labels are preserved verbatim.
8. **Build for CR4 while implementing CR3.** Graph nodes, evidence records, and the
   capability-provider registry are the seams where specialist agents register in CR4
   (`14` §7). Nothing in CR3 closes that seam; every structure carries `author`-ready
   provenance (`16` §9).
9. **No flashy animation.** Motion serves state, priority, and relationship only (`12`,
   `23` §5). Investigation reads as calm, composed, and inspectable.
10. **The investigation view is never stale while pretending to be authoritative.** Every
    projection (graph, evidence, findings) carries a **freshness envelope**: `derived_at`
    plus the snapshot versions it was derived from (the `findings`/`evidence`/`attack`
    event sequence it reflects). The UI distinguishes **current** (derived from the latest
    session snapshot), **updating** (a new snapshot is being derived), **partially
    derived** (some sources unavailable or truncated — honest-empty rules apply), and
    **earlier snapshot** (derived from an older snapshot than the latest session data —
    e.g. after a re-scan, interruption, or off-session restore). New evidence re-derives
    the graph; a stale render is never passed off as current.

**Architecture requirement:** introduce the **investigation projection layer** as thin
additive seams in front of the existing pipeline — `aegis/intel/evidence.py` (evidence
index from engine results) + `aegis/reasoning/graph.py` (attack-graph projection from
findings + attack-path artifact) — with the existing agent, session engine, engine
binaries, reports, and extension untouched except additive evidence capture at the
normalization boundary (§4) and additive protocol/bus/registry registrations (§5). The
frontend gains two ES modules (graph panel, evidence panel) behind the existing static
serving; nothing else in the shell changes.

**CR3 deliverable expectations** — users notice exactly these transitions: (1) after a
scan, the workspace offers *Investigate* — the thread, findings, risk, attack path,
artifacts, and evidence become one coordinated surface; (2) every finding and every step
of the attack chain can be clicked into the underlying evidence and re-explained, without
leaving the workspace; (3) deep links survive reload; (4) nothing else changes until
parity is proven. If the user can no longer do anything they could do before, we moved too
fast.

**CR3 exit criteria** — complete only when all of these hold: Investigate mode renders the
coordinated surface (Evidence → Findings → Risk → Attack Path → Artifacts → AI
Explanation → Remediation) from **existing** session data · attack graph is a derived
projection with `refs[]` and honest hypothesis labeling (unit-tested) · every node and
edge carries an **Observed/Derived/Hypothesis provenance tier that survives end-to-end**
engine output → evidence → finding → graph → AI explanation, and the AI never authors the
graph of record (unit-tested) · graph/evidence projections expose a **freshness envelope**
and the UI never presents a stale or partially-derived render as current (unit-tested) ·
evidence explorer shows only engine-captured evidence, honest-empty when none ·
explain-on-demand works from any finding, graph node, and evidence record · deep links
(`?node=`/`?evid=`/`?finding=`/`?art=`) reopen exactly · graph/evidence kinds ride the bus
(no second transport) · classic UI + CR2 workspace green with the flag off · CR2
conformance log still green (107/107) with CR3 additions additive · `pytest` green ·
Product Bible updated (`22` CR3, `08` Phase 2, `26` §8) · metrics from `25` §4 extended
(graph open, evidence drill-in, explain-from-node).

---

## 1. Capability Name

**CR3 — Interactive Investigation.** The release that turns AEGIS from a conversational
scanner into an **investigation environment**: the user moves from an AI explanation to
actually examining the evidence, relationships, attack path, risk, and remediation — all
inside the workspace.

---

## 2. Purpose

CR2 proved the user can *talk* to a security engineer. CR3 proves the user can *investigate*.
Today, findings are explained in the thread and buried in a PDF. The user must trust the
AI's summary or leave the workspace to dig. CR3 makes every claim **drillable**: an
explanation references findings; a finding references evidence; evidence references the
engine output and the request it matched; the attack path chains it all together; the fix
plan closes the loop. Investigation becomes the product's core motion, not a report you
read afterward.

The central question the release answers:

> **How does a user move from an AI explanation to actually investigating the underlying
> evidence, relationships, attack path, risk and remediation without leaving the
> workspace?**

---

## 3. User Value

- **Trust through drill-down.** Every AI claim is one click from the raw evidence that
  justifies it — the golden rule made visible (`10` §1).
- **"I'm investigating, not reading."** (`22` CR3). The attack path is an interactive
  graph, not a paragraph; findings and evidence are reachable from it.
- **Context is continuous.** Findings → risk → graph → artifacts → remediation flow in one
  coordinated surface; the user never re-asks, never exports-and-returns.
- **Verifiable remediation.** Fix plans and verification certificates hang off the same
  surface (CR5 precursor) — the loop from "here's a problem" to "here's proof it's fixed"
  is inspectable.
- **Addressable state.** Anything the user is looking at can be deep-linked and reopened
  exactly (`20`).
- **Honest by construction.** Unavailable engines, empty evidence, and hypothesis
  relationships are surfaced — the surface never implies work that did not happen
  (extends CR2 honesty matrix C6).

---

## 4. Current Architecture

What CR3 builds on, already implemented and verified:

- **Session data artifacts** (`driver.emit_data`): `findings` (full snapshot), `attack`
  (`{steps, narrative, summary, fix_order, fabricated}`), `risk`
  (`{probability, expected_loss, score, top_risk, …}`), `narrative`, `report`. All project
  to `aegis.events.v1` as `finding.discovered` / `artifact.updated` / `report.completed`.
- **Finding schema** (`engines.normalize_finding`): `template_id`, `name`, `severity`,
  `matched_at`, `info`, `tags`, `source`, `exploited`, `reference`, `evidence` (string),
  plus `observations` attached by the agent. DeepScan findings carry `evidence` strings.
- **Attack path** (`reasoning/attack_path.py`): `build_attack_path(findings)` →
  `{steps: [{title, action, tool, example, why, impact, fix}], narrative, summary,
  fix_order, fabricated}`; `_honest_empty()` when no findings.
- **Artifact registry** (`aegis/artifacts/`): append-only, versioned manifests; types
  `risk_dashboard`, `attack_path`, `compliance_matrix`, `executive_summary`, `fix_plan`,
  `verification_certificate`, `report`; `GET /api/artifacts` + `GET /api/artifacts/{aid}`;
  deep link `?art=`; retention 5 + pinned (`19`).
- **Workspace panels** (`static/js/panels.js`): `ContextPanel`, `ArtifactPanel`,
  `AssessmentPanel` (findings + risk gauge) render from `session.data` client-side.
  Modes render as chips; `investigate` mode id exists (`server.py:_modes`) and is
  currently **inactive**.
- **Conversation**: `explain` and `attack_path` intents exist; the response contract
  (5 layers + `refs[]`, `hypothesis`, `offline`) is enforced and tested; context stack
  (`aegis/context/`) resolves finding_index.
- **Engine statuses** (CR2 RC): `session.data["engines"]` records
  `ENGINE_UNAVAILABLE` vs `ENGINE_COMPLETED` per engine; the report no longer lists
  unavailable engines as executed.
- **Event protocol**: `event_protocol_v1.md` §3.2 already registers
  `fingerprint.*`/`passive.*`/`nuclei.*`/`report.*`/`thinking.*` as *registered, not
  emitted* — the pattern CR3 follows for new kinds.
- **Honesty + freeze**: CR2 is `RC-APPROVED / STATUS LOCKED` (107/107 pytest, 11/11
  journey). CR3 must be **additive** against that baseline.

**Gaps CR3 fills:** evidence is a one-line string per finding (rich engine output is
discarded at normalization); the attack path is a list, not a graph; findings/risk/attack
live in separate panels and the report, not one surface; `investigate` mode is inert;
explain is reachable but not from every node; deep links stop at artifacts.

---

## 5. Proposed Architecture — the investigation surface

### 5.0 The ten architectural questions — index

| # | Question |
|---|---|
| Q1 | What is the evidence model, and where does it live? |
| Q2 | How is the attack graph derived — and kept honest? |
| Q3 | What does Investigate mode change in the workspace? |
| Q4 | How do graph/evidence updates stream (event kinds)? |
| Q5 | How do deep links address nodes, evidence, and findings? |
| Q6 | How does explain-on-demand work from any node or evidence record? |
| Q7 | How does remediation attach to the surface (CR5 precursor)? |
| Q8 | What is the migration/replacement plan? |
| Q9 | What is the performance budget, and how is offline preserved? |
| Q10 | What does CR3 deliberately NOT do? |

### 5.1 Q1 — The evidence model

**Evidence is a per-session index, captured from engine output, never invented.**

- **Producer seam (additive):** `aegis/intel/evidence.py` runs at the engine-result
  boundary — after each engine's normalized findings are produced, it folds the already
  emitted raw output into an **evidence record** per finding. Engine binaries and the scan
  flow are unchanged; `normalize_finding` gains additive fields only
  (`evidence[]`, from data the engine already returned — e.g. nuclei `curl-command`/
  `extract`/`matched-at`, httpx headers, passive header/cookie/TLS detail, sqlmap
  injectable parameter). This is a **normalization change**, not an engine change
  (§22).
- **Shape:** `evidence = { finding_id, source, template_id, matched_at, kind,
  records: [{type, detail, ts}] }`, where `type ∈ {request, response, output, matched-url,
  header, cookie, payload, command, parameter, certificate}`. Stored in
  `session.data["evidence"]` (the same snapshot mechanism as findings) and registered as an
  artifact type (`evidence_index`, render `"evidence"`, provider `intel.evidence`,
  mode `investigate`).
- **Honest-empty:** a finding with no captured evidence still exists; its evidence index
  is empty and the UI says so. An engine recorded `ENGINE_UNAVAILABLE` contributes no
  evidence records (§3, CR2 C6).
- **Timeline:** `session.events` already is the timestamped log; the evidence timeline view
  is a **projection** of the event log filtered to evidence-producing events, cross-linked
  by `event_id` (protocol §2). No parallel timeline store.
- **Reference model:** `finding_id` is stable (`template_id` + `matched_at` + `source`,
  deduped the same way `_dedupe` does). Evidence refs from AI responses resolve through the
  context stack (`17`).

### 5.2 Q2 — The attack graph, derived and honest

- **Producer seam (additive):** `aegis/reasoning/graph.py` derives the graph **from** the
  verified findings and the attack-path artifact. It never calls an LLM and never invents.
  Output: `{nodes: [{id, kind, label, severity, refs[], findings: []}], edges:
  [{source, target, kind, hypothesis, refs[]}], root, provenance, envelope}`.
- **Node kinds:** `entry` (in-scope URL/fingerprint), `finding` (verified weakness), `step`
  (attack-path chain step), `impact` (terminal step/risk driver). Each node carries
  `refs[]` into findings, evidence records, and artifacts.
- **Provenance tiers (binding, end-to-end):** every node and edge carries a `tier` of
  `observed` | `derived` | `hypothesis`, propagated unchanged through evidence → finding →
  graph → AI explanation. `observed` = backed by direct engine evidence; `derived` = a
  deterministic relationship computed from known findings/evidence; `hypothesis` = plausible
  but unverified, rendered dashed and never implied. The AI explains the graph; it never
  becomes the graph generator of record. The chain *ordering* inherited from the
  LLM-authored attack-path artifact is **`hypothesis`** unless each step is individually
  evidence-backed (step `evidence` matches a verified finding).
- **Edges:** chain order from the attack-path `steps` (tier `hypothesis` unless
  evidence-backed, above); a **finding→step** edge exists only if the step references that
  finding's evidence (`evidence` field) or the finding is in `findings[:25]` the path was
  built from — those are `derived`. Any edge the derivation cannot back is either omitted or
  labeled `hypothesis: true` and rendered dashed — never implied.
- **Freshness envelope (binding):** the graph artifact carries `derived_at` +
  `{findings_seq, attack_seq, evidence_seq}` — the event sequence it was derived from. The
  UI renders one of **current / updating / partially derived / earlier snapshot** from the
  envelope against the latest session data; a re-scan or interruption re-derives rather
  than reusing a stale render (amendment 10).
- **Honest-empty:** no verified findings → the graph renders the honest-empty node
  ("no exploitable vulnerabilities verified by the live engines") exactly as
  `_honest_empty()` already words it.
- **Artifact:** registered type `attack_graph` (render `"graph"`, provider
  `reasoning.graph`, mode `investigate`), versioned/append-only like all artifacts.
  Regeneration after a re-scan → v2.

### 5.3 Q3 — Investigate mode in the workspace

Modes are context, not pages (CR2 §5.10). Activating **Investigate** (auto-proposed when
`session.data` has findings + attack path; user may force it) changes:

- **Offered intent set:** `explain`, `attack_path`, `fix`, `verify`, `compliance`, `report`,
  `status` move to the front; `scan`-creation intents recede; `open`/`stop`/`prefs`/
  `close`/`help` unchanged.
- **Panel composition** (same shell, same three-column layout, `18`): context panel shows
  the coordinated surface as a **breadcrumb sequence** — *Evidence → Findings → Risk →
  Attack Path → Artifacts → AI Explanation → Remediation*; the artifact panel hosts the
  selected investigation artifact viewer (graph | evidence | risk | compliance | fix plan |
  certificate); the assessment panel becomes the findings list with per-finding evidence
  affordances.
- **Conversation column never changes.** The thread stays the source of truth; every
  drill-in is a ref that can be explained in-thread.
- **Selection is shared state:** selecting a graph node highlights the finding, its
  evidence, and (if present) its fix plan — one selection, multiple coordinated panels
  (`store.selection`, existing pattern).

### 5.4 Q4 — Streaming: graph/evidence event kinds

- New **registered-then-produced** protocol types, following `event_protocol_v1.md` §3.2:
  `evidence.updated` (producer kind `data:evidence`) and `attack_graph.updated` (producer
  kind `data:attack_graph`). Both carry the **full embedded snapshot** in `payload.data`
  (self-containment, protocol §7).
- `attack_graph` and `evidence_index` artifacts are created via the existing artifact
  producer (`artifact.created`, `aegis.events.v1`) — versioned, referenced by the thread.
- Added to the spec + `bus.py` `TYPE_BY_KIND` **in the same change** that introduces the
  producers. No second transport; SSE/poll fallback inherit automatically.
- New client-side `data:` handling maps `evidence`/`attack_graph` snapshots into the store
  exactly like `findings`/`attack`/`risk` today.

### 5.5 Q5 — Deep links and addressability

Extends the artifact deep-link contract (`19` §7, `20`):

- `?art=<aid>` (exists) — opens a versioned artifact.
- `?finding=<idx>` — selects a finding, opens its evidence panel.
- `?node=<graph-node-id>` — selects a graph node, opens its refs.
- `?evid=<evidence-id>` — opens one evidence record (cross-linked to its finding).
- `?sid=` + mode — restores the session and the exact investigation state.

Server-side handling stays traversal-guarded (only ids within the session's own data,
mirroring `/api/artifacts/{aid}` guards). All ids are session-scoped; nothing cross-session.
Because every hop is addressable, the full investigative loop
(*Finding → evidence → graph node → attack path → explanation → remediation*) is
replayable: each step is a URL, and each URL restores the exact investigative context it
was taken from. An investigation is never trapped inside one UI state.

### 5.6 Q6 — Explain-on-demand from any node or evidence record

- The existing `explain` intent already resolves `finding_index` via the context stack.
  CR3 extends the resolver to accept `node`/`evid` refs (`aegis/context/resolver.py`):
  `explain <node>` resolves to the node's finding set + evidence; `explain <evidence>`
  resolves to its finding.
- The response stays on the **same 5-layer contract**; layers reference the resolved
  objects via `refs[]`; anything unresolvable is `hypothesis: true` (never fabricated).
- The "explain" affordance is a verb on every finding, graph node, and evidence record
  (same intent, more entry points — `15` explain intent, `16` §8).

### 5.7 Q7 — Remediation attached to the surface

- `fix_plan` and `verification_certificate` artifacts already exist as manifest types
  (CR5 precursor, `26` §8). CR3 wires them **onto** the coordinated surface: a node/finding
  with a fix plan shows it; after `fix`/`verify`, the certificate appears beside the
  finding it verifies.
- Remediation is display-and-reference only in CR3 (fix KB data, suggestions, no target
  mutation) — autonomous remediation remains CR4/Phase 9.

### 5.8 Q8 — Migration / replacement plan

Follows Replace-Don't-Accumulate (`10` §6c) and the CR2 parity pattern:

1. **Additive first:** Investigate mode + graph/evidence panels ship behind
   `AEGIS_FEATURE_INVESTIGATE` (default off). Classic and CR2 workspace remain
   byte-for-byte with the flag off.
2. **Parity spot-checks:** panel renderings are DOM-compared against the classic renderings
   they replace (findings list, risk gauge, report sections for evidence). Evidence panel
   content must equal what the report's evidence section shows.
3. **Flip by default** only after the parity checklist (§11) passes and the journey's new
   investigation checks are green.
4. **Retire:** the dashboard-scanning flows that the panels prove equivalent to step down;
   the Reports modal retires only when artifact-panel report viewing proves equivalent
   (report download stays — it is a separate flow, never replaced by a viewer).
5. Rollback: single config change; `?classic=1` hatch works post-flip (same as CR2).

### 5.9 Q9 — Performance budget and offline property

- **Graph bounds:** ≤ 60 nodes / ≤ 120 edges (derived from ≤ 25-path findings); beyond,
  the graph collapses to the evidence timeline and a "truncated" label — never a fake
  graph. Derivation is O(n) over findings and always runs server-side in-process.
- **Streaming:** graph/evidence updates arrive as SSE snapshots (small JSON); panels render
  on store changes (existing pattern). No polling loops, no new egress.
- **Offline:** zero new dependencies, zero CDN, vanilla ES2020 modules behind the existing
  static serving; graph rendered with an offline, dependency-free SVG/canvas module
  (no charting library). `25` §3 latency budget respected.
- **Memory:** evidence index capped (e.g. last 200 records/session); compaction rules
  inherit from CR2 (`16` §7).

### 5.10 Q10 — What CR3 deliberately does NOT do (scope boundary)

See §22. Headline: no new engines, no scan-flow changes, no multi-agent, no AI planning,
no autonomous remediation, no new transports, no report-generator changes, no
authentication, no charting library.

---

## 6. Files Added

| File | Purpose |
|---|---|
| `aegis/intel/evidence.py` | Evidence index: capture engine-output evidence at the normalization boundary, honest-empty, cap 200/session. |
| `aegis/reasoning/graph.py` | Attack-graph projection from findings + attack-path artifact; honest edges + hypothesis labeling. |
| `aegis/artifacts/evidence.py` (or additions to `aegis/artifacts/`) | `evidence_index` + `attack_graph` manifest types, metadata, renderers. |
| `aegis/web/static/js/evidence.js` | ES module: evidence explorer panel + timeline view. |
| `aegis/web/static/js/graph.js` | ES module: offline SVG/canvas attack-graph renderer (no library). |
| `docs/specs/investigation_contract_v1.md` | Binding companion spec (evidence model, graph schema, deep-link ids, timeline projection). |
| `tests/test_evidence.py` | Evidence index: honest-empty, additive capture, cap, ENGINE_UNAVAILABLE → no records. |
| `tests/test_graph.py` | Graph derivation: node/edge refs, hypothesis edges, honest-empty, bounds/truncation. |
| `tests/test_investigation_api.py` | Deep-link handling, refs resolution (`node`/`evid`/`finding`), artifact types. |
| `J:\AEGIS\.tmp\e2e\cr3_investigation_journey.mjs` | E2E journey additions (D9–D12: graph render, node→evidence, evidence→explain, deep-link reload). |

## 7. Files Modified

| File | Change (additive) |
|---|---|
| `aegis/intel/engines.py` | `normalize_finding` keeps additive evidence fields from raw engine output (no binary/flow change). |
| `aegis/agent.py` | After findings/attack are emitted: emit `data:evidence` + `data:attack_graph` snapshots (thin projection calls). |
| `aegis/web/bus.py` | `TYPE_BY_KIND` gains `data:evidence` → `evidence.updated`, `data:attack_graph` → `attack_graph.updated`. |
| `aegis/web/server.py` | `_modes`: Investigate active when findings + attack path present; deep-link query handling (`?node=`/`?evid=`/`?finding=`); `/api/sessions/{sid}/evidence` + `/api/sessions/{sid}/graph` (read-only, guarded). |
| `aegis/context/resolver.py` | Accept `node`/`evid` refs; resolve to findings + evidence. |
| `aegis/web/static/js/main.js` | Mode-aware intent set; deep-link parsing; store wiring for evidence/graph snapshots. |
| `aegis/web/static/js/panels.js` | AssessmentPanel → coordinated findings+evidence; ArtifactPanel hosts graph/evidence viewers; Investigate composition. |
| `aegis/web/static/js/store.js` | `assessment.evidence`, `assessment.graph`, selection `{node, evid, finding}`. |
| `aegis/reporting/report.py` | `_derive_observations`/evidence section source from the evidence index (parity source for §11). |
| `aegis/artifacts/__init__.py` | Register `evidence_index`, `attack_graph` types + meta. |
| `docs/specs/event_protocol_v1.md` | §3.1/§3.2: add `evidence.updated`, `attack_graph.updated` (registered now, produced in this release). |
| `docs/product/08_PRODUCT_ROADMAP.md` | Phase 2 CR3 status. |
| `docs/product/22_MIGRATION_PLAN.md` | CR3 status + retirement notes. |
| `docs/product/26_PLATFORM_ARCHITECTURE.md` | §8 extension points updated; conformance additions. |

## 8. Files Unchanged

- `aegis/agent.py` scan flow, `aegis/intel/*` engine binaries and invocation, `web.py`,
  `aegis/execution.py`, `aegis/reasoning/llm.py`, `aegis/reporting/*` generators (except
  the parity read in §7), `aegis/promo`, `aegis/fixes`, `aegis/compliance`,
  `aegis/web/static/index.html` (classic), extension, all CR1/CR2 verified contracts.

## 9. API Changes

Additive only — no existing route or payload changes:

- `GET /api/sessions/{sid}/evidence` → `{evidence: [...], capped: bool}` (guarded, read-only).
- `GET /api/sessions/{sid}/graph` → `{nodes, edges, root, provenance, envelope}`
  (derived, read-only).
- Deep-link query params on the workspace shell: `?node=`, `?evid=`, `?finding=` (in
  addition to existing `?art=`, `?sid=`, `?target=`, `?classic=1`).
- `/api/artifacts` and `/api/artifacts/{aid}` unchanged (new types just appear).

## 10. Database Changes

None. `session.data["evidence"]` / `["attack_graph"]` persist inside the existing
`data/sessions/{sid}.json`; artifacts persist in the existing `data/artifacts/` registry
(new types, same mechanics). Metrics extend the existing local JSONL (no new store).

## 11. Migration Strategy

1. Flag-gated additive surface (`AEGIS_FEATURE_INVESTIGATE`, default off) — classic and
   CR2 workspace byte-identical with it off.
2. Parity checklist before default flip: evidence panel = report evidence section
   (DOM-compare spot checks); findings list = classic findings; risk gauge = classic risk;
   graph nodes = attack-path steps; deep links reopen exactly.
3. Default flips; Reports modal retires only after artifact-panel report viewing parity.
4. Old sessions (pre-CR3) still render: evidence index and graph are **derived on
   read** for sessions without stored snapshots (pure derivation from findings + attack
   path + event log), so past reports stay inspectable. Derived-on-read projections carry
   the same freshness envelope and are labeled accordingly — never presented as a live
   current render.
5. Rollback: config change restores prior default; `?classic=1` hatch works.

## 12. Rollback Strategy

`AEGIS_FEATURE_INVESTIGATE=false` (or removal) restores the exact pre-CR3 workspace.
Because CR3 only *adds* producer kinds, panels, and artifacts, rollback is lossless — old
data remains readable. Report/artifact deep links keep working; evidence/graph snapshots
are inert on rollback.

## 13. Feature Flags

| Flag | Default | Scope |
|---|---|---|
| `AEGIS_FEATURE_WORKSPACE` | on (CR2) | unchanged |
| `AEGIS_FEATURE_INVESTIGATE` | off → on after parity | Investigate mode, graph/evidence panels, deep-link extensions |
| `AEGIS_FEATURE_SSE` | on | unchanged (polling fallback inherits new kinds) |

## 14. Performance Impact

- Evidence capture: O(n) over findings at the normalization boundary; < few ms per scan.
- Graph derivation: O(n) over findings/steps, server-side, once per emission.
- Rendering: offline SVG/canvas; graph bounded (≤ 60/120); beyond → timeline + truncation
  label. Panels render on store change (no polling). No new egress; `25` §3 budget met.

## 15. Accessibility Impact

- Graph is keyboard-navigable (nodes focusable; arrow keys move focus; Enter opens refs)
  with a list alternative (the attack-path steps remain a readable list).
- Evidence panel uses standard list semantics; severity is never color-only (text labels +
  glyphs per `13`).
- Motion respects `12` and `prefers-reduced-motion`; no auto-playing animation.
- Contrast/labels follow `11`/`13`; a11y checks join the E2E journey (`09`).

## 16. Security Impact

- Deep links and evidence/graph endpoints are session-scoped and traversal-guarded
  (mirror `/api/artifacts/{aid}`).
- Evidence records carry only engine output already stored locally; no new external calls.
- No authentication changes (single-user local, unchanged from today); the `06` §auth
  note stays out of scope.

## 17. Testing Strategy

- **Unit/contract:** `test_evidence.py` (honest-empty, additive capture, cap, unavailable
  engine → no records), `test_graph.py` (refs, hypothesis edges, **provenance tiers
  observed/derived/hypothesis end-to-end**, honest-empty, bounds), `test_freshness.py`
  (freshness envelope: current / updating / partially derived / earlier snapshot; a stale
  render is never labeled current), `test_context.py` extension (node/evid resolution),
  `test_bus.py` (new kinds map, never unmapped).
- **Integration:** evidence/graph endpoints guarded and scoped; old-session derived-on-read
  behavior; SSE emits `evidence.updated`/`attack_graph.updated` with full `payload.data`.
- **E2E (`cr3_investigation_journey.mjs`):** D9 Investigate mode activates from a real
  session; D10 graph renders nodes → click node → evidence panel; D11 evidence →
  explain-in-thread; D12 deep-link reload restores selection. Re-run full CR2 journey —
  must stay 11/11; full suite stays 107/107 + additions.

## 18. Acceptance Criteria

- [ ] `AEGIS_FEATURE_INVESTIGATE=false` → byte-identical CR2 workspace; CR2 journey still 11/11.
- [ ] Investigate mode auto-proposes from a finished session with findings + attack path
      and renders the coordinated Evidence → Findings → Risk → Attack Path → Artifacts →
      AI Explanation → Remediation surface from existing session data.
- [ ] Attack graph is a derived projection (no LLM, no invention); every node/edge carries
      `refs[]`; unverifiable edges are `hypothesis: true` (unit-tested); honest-empty when
      no verified findings.
- [ ] Provenance tiers (`observed`/`derived`/`hypothesis`) survive end-to-end from engine
      output through evidence, finding, derived relationship, and AI explanation; the AI
      explains the graph and never authors the graph of record (unit-tested).
- [ ] Freshness envelope on graph/evidence projections distinguishes current / updating /
      partially derived / earlier snapshot; a stale or partially-derived render is never
      presented as current (unit-tested).
- [ ] Evidence explorer shows only engine-captured evidence; a finding with none is
      honestly empty; unavailable engines contribute no evidence.
- [ ] "Explain" works from any finding, graph node, and evidence record; responses stay on
      the 5-layer contract; unresolvable refs are `hypothesis: true`.
- [ ] Deep links `?art=`/`?finding=`/`?node=`/`?evid=` reopen exactly, traversal-guarded.
- [ ] `evidence.updated`/`attack_graph.updated` ride the bus; registered in the protocol
      spec + `bus.py` in the same change; no second transport.
- [ ] Remediation: fix plans and verification certificates are reachable from the
      surface; nothing mutates targets.
- [ ] Parity: panels DOM-match classic renderings; Reports modal retires only after
      viewer parity; report download unchanged.
- [ ] `pytest` green (107 + additions); full CR2 journey green; `cr3_investigation_journey`
      green; a11y checks green.
- [ ] Docs updated (`22`/`08`/`26`); conformance log records CR3 status; CR2 freeze intact.

## 19. Risks

| Risk | Mitigation |
|---|---|
| Graph implies a relationship the evidence does not support | Derived-only edges; unverifiable → `hypothesis` dashed or omitted; unit-tested honest cases |
| Graph order silently inherits LLM judgment | Chain ordering from the attack-path artifact is `hypothesis` unless each step is evidence-backed; provenance tier is enforced end-to-end |
| Stale investigation view presented as authoritative | Freshness envelope on every projection; UI states current / updating / partially derived / earlier snapshot; new evidence re-derives (amendment 10) |
| Evidence capture drifts into "engine changes" | Binary/flow untouched; only additive normalization fields; scope boundary enforced (§22) |
| Panel/graph diverges from classic renderings | DOM-compare spot checks; panels beside modal until parity (CR3 §11) |
| CR2 regression | Flag-gated additive surface; full CR2 journey + 107-suite re-run before any flip |
| Old sessions render as empty investigation | Derived-on-read projection for pre-CR3 sessions |
| Performance on large scans | Graph bounds + truncation label; evidence cap; no charting library |
| Scope creep into redesign / multi-agent | Freeze: every release flagged, gated, reversible; CR4 seams documented, not built |
| Accumulating entry points | Replace, Don't Accumulate: panels retire dashboard flows at parity |

## 20. Alternatives Considered

- **Fully client-side derivation only** (no evidence capture): cheapest, but loses the raw
  engine output the evidence explorer is meant to show (`22` CR3). Rejected for the
  explorer; kept as the fallback for old sessions (§11).
- **A charting/graph library** (D3/cytoscape): faster to build, violates the offline
  no-CDN/no-dependency property (`10` §3). Rejected; offline SVG/canvas module instead.
- **A separate "Investigation" page**: violates Modes-are-context (`20` §2, CR2 §5.10).
  Rejected; Investigate is a mode, not a page.
- **Putting the graph in the report**: the report is a snapshot for others; investigation
  is interactive. Both coexist (report unchanged, `22` §4).
- **Deriving the graph from the LLM attack narrative only**: risks fabricated edges;
  rejected per Q2 — derivation is deterministic over verified findings.

## 21. Apple Rule

Ship it, prove it, then promote it (`10` §6a). Investigate mode ships inactive and
flag-gated; it promotes to the default only after the parity checklist and E2E checks
pass; anything that fails parity stays hidden or is cut — it is never force-promoted to
make a release look complete.

## 22. Scope boundary (what CR3 deliberately does NOT do)

- **No new engines, no engine binary changes, no scan-flow changes** — evidence capture is
  additive normalization only.
- **No multi-agent, no AI planning, no autonomous remediation** — CR4/Phase 9. CR3 only
  makes the seams (refs, providers, author-ready provenance) that CR4 will use.
- **No new transports** — everything rides `aegis.events.v1`.
- **No report-generator changes** — reports are indexed and parity-checked, not modified.
- **No charting library / CDN / build step** — offline ES modules only.
- **No auth/RBAC/tenancy, no cloud, no extension changes** — unchanged from today.
- **No engine parallelism** (Phase 4 scan runner).
- **No visual redesign** — composition changes inside the existing shell; motion is
  state/priority/relationship only.

---

## Appendix A — Binding contracts created by this proposal

1. `docs/specs/investigation_contract_v1.md` — evidence record schema, graph schema
   (`nodes`/`edges`/`root` + refs), **provenance tiers** (`observed`/`derived`/
   `hypothesis`) with end-to-end lineage rules, **freshness envelope** and staleness
   semantics (current / updating / partially derived / earlier snapshot), deep-link id
   grammar (`?node=`/`?evid=`/`?finding=`), timeline projection rule, honest-empty and
   hypothesis-edge rules, derivation determinism, caps (evidence ≤ 200, graph ≤ 60/120).
2. `docs/specs/event_protocol_v1.md` §3.1/§3.2 — `evidence.updated`,
   `attack_graph.updated` registered and produced (same change as producers).
3. `docs/specs/conversation_contract_v1.md` — `explain` ref types (`node`/`evid`) resolved
   through the context stack; response contract unchanged.

## Appendix B — Contract review checklist (binding at companion-spec approval)

The companion spec `investigation_contract_v1.md` is **not approved until every point
below is explicitly answered in its text**. Approval of the spec = approval of these
answers; nothing is "assumed" or deferred to code review.

1. **Evidence provenance** — every evidence record carries `engine`, `source` (request/
   artifact), `captured_at`, and the raw engine output it was captured from; the contract
   proves the record came from the engine, not the AI.
2. **Finding ↔ evidence relationships** — `finding_id` ↔ `evidence_id` mapping is
   deterministic and bidirectional; the rules for one finding ↔ many evidence and shared
   evidence are stated.
3. **Graph derivation rules** — the exact deterministic algorithm for nodes, edges,
   root, and order; what input it consumes (findings + attack-path artifact + event log)
   and what it never consumes (LLM output as ground truth).
4. **Hypothesis labeling** — when a node/edge is `hypothesis` vs `observed` vs `derived`,
   how it renders (dashed, never implied), and the specific rule that LLM-authored chain
   ordering is `hypothesis` unless evidence-backed.
5. **Event taxonomy** — the exact payload schema for `evidence.updated` /
   `attack_graph.updated`, registration-before-production rule, and unmapped-kind failure
   (bus never drops silently).
6. **Deep-link semantics** — id grammar, session scoping, traversal guards, reload
   restore, and the ordering of resolution when multiple params are present.
7. **Empty / unavailable-engine behavior** — honest-empty states for evidence, graph,
   findings; `ENGINE_UNAVAILABLE` contributes nothing and is not implied.
8. **Performance bounds** — evidence cap, graph node/edge bounds, truncation labels, and
   the offline-render constraint; what happens beyond the bounds.
9. **Renderer / state synchronization** — how the store, SSE snapshots, and panels stay in
   sync; selection (`store.selection`) invariants across panels.
10. **CR4 extension seams** — every seam a CR4 specialist agent will need (refs,
    capability providers, author-ready provenance) is documented and additive; nothing in
    CR3 closes them.
11. **Security / XSS / traversal of evidence and artifact content** — evidence records
    may contain attacker-influenced strings from engine output; rendering must be
    escaped/inserted safely, deep-link ids validated, endpoints session-scoped.
12. **Evidence change after render (staleness)** — what happens when new evidence arrives
    after the graph has rendered: re-derivation trigger, envelope version bump, and the
    UI state transitions (current → updating → current), with explicit prohibition of
    presenting an earlier snapshot as current.
