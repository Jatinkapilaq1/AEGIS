# Investigation Contract v1 — Interactive Investigation (CR3)

> **Binding companion specification** for CR3, per the approved proposal
> `docs/proposals/CR3_Interactive_Investigation.md` §0 and Appendix A/B. The investigation
> projection layer (`aegis/intel/evidence.py`, `aegis/reasoning/graph.py`, the artifact
> additions, and the frontend evidence/graph modules) **must** conform to this document.
> The event transport remains `docs/specs/event_protocol_v1.md` (v1.0); the conversation
> contract remains `docs/specs/conversation_contract_v1.md` (v1.0). Investigation events
> ride that bus — there is **no second transport**.
>
> Version: **1.0** · Status: **binding** (CR3) · Owner: AEGIS engineering · Product Bible
> refs: `22` CR3, `10` §1/§6, `14` §3/§7, `15`, `16` §9, `17`, `19` §7, `20`, `25` §3.
>
> **Approval gate (proposal Appendix B):** this spec is not approved merely because it
> exists. Every item in the Appendix B audit is answered explicitly in §2–§12; the
> conformance tests (§13) lock those answers. The spec is approved only when a reviewer
> signs the audit index (Appendix A).

---

## 1. Purpose and rules

CR3 turns the CR2 workspace into an **investigation environment**: the user moves from an
AI explanation to examining the evidence, relationships, attack path, risk, and
remediation — all inside the workspace, all addressable, all honest. This spec pins the
two things that make that possible without making AEGIS epistemically dangerous: the
**provenance invariant** (§2) and the **freshness invariant** (§5).

Absolute rules (from the proposal amendments):

1. **The AI explains; it never becomes the graph generator of record.** Findings and
   evidence come only from live engines. The attack graph is a deterministic projection.
   The AI can explain, contextualize, prioritize, and recommend — it can never upgrade a
   hypothesis into evidence, and it can never add a node or edge the derivation does not
   back.
2. **Every node and edge carries a provenance tier** — `observed`, `derived`, or
   `hypothesis` — that survives end-to-end: engine output → evidence → finding → derived
   relationship → attack graph → AI explanation (§2).
3. **The investigation view is never stale while pretending to be authoritative.** Every
   projection carries a freshness envelope; the UI distinguishes `current`, `updating`,
   `partially derived`, and `earlier snapshot`; a stale render is never presented as
   current (§5).
4. **Additive only.** This spec extends `aegis.events.v1` and the workspace by adding
   producers, kinds, panels, and artifacts. It changes no engine binary, no scan flow, no
   transport, no existing route payload, and nothing in the CR2 freeze.
5. **No fabricated evidence, no implied relationships.** Evidence is captured verbatim
   from engine output at the normalization boundary (§3.1). Empty is honest-empty. An edge
   the derivation cannot back is omitted or labeled `hypothesis` — never implied.

---

## 2. Provenance and the golden invariant

### 2.1 The three tiers

Every node and every edge in the investigation projections carries exactly one `tier`:

| Tier | Meaning | Backed by | Render authority |
|---|---|---|---|
| `observed` | Direct engine evidence. | Actual engine output (findings, fingerprint/probe records, evidence records). | Full visual authority — the raw output exists in the session. |
| `derived` | A deterministic relationship computed from known findings/evidence. | The derivation algorithm (§4.4); no AI. | Full visual authority *as a relationship*, derived by a verifiable rule. |
| `hypothesis` | Plausible but unverified. | An AI claim or an unattached inference. | Dashed, reduced weight, labeled "hypothesis — not verified". Never implied as fact. |

### 2.2 The lineage (one direction only)

The only permitted lineage:

```
OBSERVED           actual engine evidence
   ↓
DERIVED            deterministic relationship (no AI)
   ↓
HYPOTHESIS         unverified possibility
```

### 2.3 The forbidden inference

AEGIS must never perform (or render) the reverse:

```
LLM says relationship exists
        ↓
therefore graph says it exists
```

Concretely: an LLM-authored attack-path step exists in the graph **only** as a
`hypothesis` node. Its content, its ordering, and its "attacker proceeds from step N to
step N+1" edges are `hypothesis` — the LLM proposed them; nothing verified them. The only
way a real finding attaches to that step is the **deterministic evidence match** (§4.4),
which is `derived`. The AI never promotes a `hypothesis` to `observed` or `derived`, and
no UI state, tooltip, or downstream render may imply that it did.

### 2.4 End-to-end survival

The tier is propagated unchanged: the `evidence` record is `observed`; the `finding` is
`observed`; a finding→step edge backed by the evidence match is `derived`; the step and
chain-order edges are `hypothesis`. AI responses that reference graph nodes carry the
node's tier in the layer's `refs` and text (conversation contract §4 extension). The
renderer, the explanation layers, and the report never relabel a tier.

---

## 3. Evidence model

### 3.1 Capture boundary

Evidence records are created **only** at the engine-result normalization boundary — the
same place `agent._dedupe` and `ui.emit_data("findings", …)` operate. The capture is
additive: engine binaries, invocation, and the scan flow are unchanged. Raw engine output
is preserved verbatim (capped per record, §3.3). The AI never creates, edits, or
summarizes an evidence record.

Sources and their evidence strings:

| Engine | Evidence source |
|---|---|
| Nuclei | `matched-at` (the URL/request the template matched) plus any matched response fields the result carried. |
| httpx | The normalized probe record for the URL (status, title, server, tech hits with `evidence`). |
| AEGIS Passive | The `evidence` string of the observation (verbatim). |
| AEGIS DeepScan | The `evidence` string of the finding (verbatim). |
| AEGIS SourceScan | The `file:line` + clipped line the pattern matched (verbatim). |

A finding produced without any machine evidence (e.g. an observation-only signal) yields
**no** evidence record — honest-empty at the finding level (§3.4), never a synthesized one.

### 3.2 Evidence record schema

```json
{
  "id": "evid:{sid}:ev:{seq}",
  "engine": "Nuclei",
  "source": "Nuclei",
  "matched_at": "https://target.example/path",
  "raw": "engine-output excerpt, verbatim, capped",
  "captured_at": 1783449296.123,
  "finding_id": "{name}|{matched_at}|{source}",
  "finding_ref": "finding:{sid}:{idx}"
}
```

- `id` — `evid:{sid}:ev:{seq}`; `seq` is a per-session monotonic counter over captured
  evidence records. Deterministic, session-scoped, stable once captured.
- `engine` — the producing engine (from the finding's `source`).
- `source` — the finding's `source` field (engine label).
- `matched_at` — the finding's `matched_at` (URL or `file:line`).
- `raw` — verbatim engine-output excerpt (string). May contain attacker-influenced text;
  every renderer treats it as untrusted (§11).
- `finding_id` — the stable finding key **built from the exact fields `agent._dedupe`
  dedupes on** (`name`, `matched_at`) plus `source`, so a finding that survives dedupe has
  a unique, deterministic id and distinct engines never collide:
  `f"{f['name']}|{f['matched_at']}|{f['source']}"`.
- `finding_ref` — the index address the conversation contract already resolves
  (`finding:{sid}:{idx}`, `idx` = position in the deduped findings list).

### 3.3 Evidence index and caps

The evidence projection is the full index for a session:

```json
{
  "evidence": [ { record }, ... ],
  "capped": false,
  "envelope": { "derived_at": 1783449296.123,
                "snapshot": { "evidence": 4, "findings": 3, "attack": 5 },
                "state": "current" }
}
```

- Cap: **≤ 200 records per session**. When the cap is hit, the **oldest** records are
  dropped, `capped: true`, and the panel shows an honest "evidence capped at 200 — oldest
  records dropped" label. Capping sets envelope state to `partially derived` (§5.2).
- `derived_at` — wall-clock time the projection was built. `snapshot` — the snapshot
  versions (§5.1) the projection reflects.
- The index is emitted as `data:evidence` (→ `evidence.updated`, §6) and persisted in
  `session.data["evidence"]`.

### 3.4 Honest-empty and unavailable engines

- **No findings:** `{evidence: [], capped: false, envelope}`; the panel renders the
  honest-empty state ("no verified vulnerabilities — no evidence records").
- **A finding with no evidence:** the finding renders with its evidence affordance empty
  and a local honest note ("no machine evidence captured for this finding").
- **`ENGINE_UNAVAILABLE`** (CR2 honesty matrix C6): the unavailable engine contributes
  **no** evidence records and is never listed as having run. The engines callout is the
  authority; the evidence panel cross-references it. An unavailable engine is *honest
  absence*, not `partially derived` — `partially derived` is reserved for capped/truncated
  or reconstructed projections (§5.2).

### 3.5 Finding ↔ evidence mapping

- **Forward:** a finding maps to `evidence[]` records whose `finding_id ==` the finding's
  key (`name|matched_at|source`). Deterministic, bidirectional, unit-tested.
- **Reverse:** each evidence record carries exactly one `finding_id`/`finding_ref`; a
  record is never shared between findings.
- **Dedupe:** evidence capture runs on the deduped findings (`agent._dedupe`), so a
  deduped-away duplicate produces no orphan records.
- **Refs:** conversation layers resolve `evid:{sid}:ev:{seq}` through the context
  resolver; an evidence ref always resolves to its finding (`finding_ref`), and a finding
  ref surfaces its evidence records. A ref that cannot resolve is `hypothesis` — never
  fabricated.

---

## 4. Attack graph

### 4.1 Producer (deterministic, never AI)

`aegis/reasoning/graph.py` derives the graph **from** (1) the deduped verified findings,
(2) the attack-path artifact (LLM-authored), and (3) the evidence index. It never calls
an LLM. The LLM's only contribution is the attack-path artifact; every element that
originates there is labeled `hypothesis`. The graph producer is a registered capability
provider (`reasoning.graph`, mode `investigate`), versioned/append-only as an artifact of
type `attack_graph`.

### 4.2 Node schema and tier rules

```json
{
  "id": "node:{sid}:{kind}:{idx}",
  "kind": "entry | finding | step | impact | empty",
  "label": "Human-readable name",
  "severity": "info | low | medium | high | critical | null",
  "tier": "observed | derived | hypothesis",
  "refs": ["finding:{sid}:3", "evid:{sid}:ev:2"],
  "findings": ["finding:{sid}:3"]
}
```

| Node kind | Tier | Why |
|---|---|---|
| `entry` | `observed` (fingerprint/httpx output) | Backed by recon/probe engine output. |
| `finding` | `observed` | Findings come only from live engines. |
| `step` | `hypothesis` — **always** | The step is an LLM-authored claim about attacker behavior. Its existence, content, and ordering are unverified; it is never relabeled. |
| `impact` | `hypothesis` (or `observed` when it is a verified terminal finding) | Terminal step/risk driver; the AI's terminal narrative is hypothesis unless it is an actual verified finding node. |
| `empty` | `observed` (honest-empty node) | Rendered only when there are no verified findings (§4.6). |

### 4.3 Edge schema and tier rules

```json
{
  "id": "edge:{sid}:{n}",
  "source": "node:{sid}:{kind}:{idx}",
  "target": "node:{sid}:{kind}:{idx}",
  "kind": "chain | evidence | entry | impact",
  "tier": "observed | derived | hypothesis",
  "refs": ["finding:{sid}:3"],
  "hypothesis": false
}
```

| Edge kind | Tier | Rule |
|---|---|---|
| `chain` (step → next step) | `hypothesis` — **always** | "The attacker proceeds from step N to step N+1" is inherently an unverified sequencing claim; no derivation can prove attacker behavior. Never implied. |
| `evidence` (finding → step) | `derived` | Only when the deterministic evidence match fires (§4.4). Otherwise the step has **no** finding edge. |
| `entry` (entry → finding) | `derived` | The finding's `matched_at`/scope resolves under the entry URL — a deterministic scope containment check. |
| `impact` (step → impact) | `hypothesis` | Terminal narrative, unverified; `observed` only when the impact node is itself a verified finding. |

### 4.4 Derivation algorithm (deterministic, unit-tested)

1. **Findings:** every deduped verified finding becomes a `finding` node (tier
   `observed`) with `refs` to its evidence records (§3.5).
2. **Entry:** the target/fingerprint URL becomes the `entry` node (tier `observed` when
   the fingerprint/httpx probe produced it; `derived` from scope otherwise).
3. **Steps:** each attack-path step becomes a `step` node (tier `hypothesis`). Steps are
   enumerated in artifact order; `idx` is the step index.
4. **Evidence match (the only way a finding attaches to a step):** for each step, test its
   `title`, `action`, `why`, and `example` text against each verified finding's `name` and
   `evidence` for a **case-insensitive token/substring match** (finding `name` or
   `evidence` length ≥ 4 chars appearing in the step text). Every match creates a `derived`
   `evidence` edge. A step with zero matches renders as an isolated `hypothesis` node with
   no finding edge — the user sees exactly that it is unattached.
5. **Chain:** connect consecutive steps with `hypothesis` `chain` edges.
6. **Impact:** the last step's `impact` text creates an `impact` node (tier `hypothesis`;
   `observed` if it duplicates a verified finding).
7. **Root:** the entry node is the root.

Output: `{nodes, edges, root, provenance, envelope}`.

`provenance` (the graph's own honesty ledger):

```json
{
  "mode": "deterministic",
  "ai_input": ["artifact:{sid}:attack_path:v{n}"],
  "tier_counts": { "observed": 3, "derived": 2, "hypothesis": 5 },
  "honesty": "Derived by reasoning.graph v1. AI-authored content is labeled hypothesis; no node or edge is authored by the AI."
}
```

### 4.5 Hypothesis labeling and rendering

- A `hypothesis` node/edge renders **dashed** with a persistent "hypothesis — not
  verified" tag; it is never styled with the same weight as `observed`/`derived`.
- A `derived` edge renders solid but carries a tooltip naming the rule that produced it
  (evidence match / scope containment) and its `refs[]`.
- The graph legend explicitly states the three tiers and the invariant (§2).
- Honest-empty graph (`empty` node): wording is exactly the attack-path honest-empty
  narrative — "no exploitable vulnerabilities verified by the live engines" — rendered as
  the graph root, never an empty canvas pretending nothing was checked.

### 4.6 Graph bounds

≤ **60 nodes** / ≤ **120 edges** (derived from ≤ 25-path findings). Beyond the bound, the
graph collapses to the evidence timeline plus a "truncated — beyond render bounds" label;
it never draws a partial graph as if complete. Truncation sets `partially derived`
(§5.2).

---

## 5. Freshness envelope (the hard requirement)

The investigation view can never become stale while pretending to be authoritative. This
section is the contract for what happens when evidence changes after the graph has
already been rendered.

### 5.1 Snapshot versions

The projection layer maintains **per-session monotonic snapshot versions** for each data
kind, stored durably in `session.data` (never trimmed by the event-log cap):

```
session.data["_snapshots"] = { "findings": 3, "evidence": 4, "attack": 5,
                               "attack_graph": 5 }
```

Every emission of `data:findings` / `data:evidence` / `data:attack` / `data:attack_graph`
increments its counter. An envelope's `snapshot` records the counters it was derived from.
`derived_at` is the wall-clock time of derivation. (Snapshot versions are used instead of
event `sequence` because the event log trims; versions are durable.)

### 5.2 Freshness states

| State | Meaning | Shows |
|---|---|---|
| `current` | Envelope reflects the **latest** snapshot versions for every input (findings, evidence, attack) it consumes. | Full visual authority. |
| `updating` | A newer snapshot has been produced (e.g. a new `evidence.updated` arrived) and the re-derived render is in flight or has just landed. | Non-blocking "regenerating…" indicator; the old render is not presented as current. |
| `partially derived` | The projection is incomplete by construction: evidence capped (`capped: true`), graph truncated beyond bounds, or derived-on-read for a pre-CR3 session. | Honest "partially derived" label with the reason. |
| `earlier snapshot` | The envelope's snapshot is **older** than the latest available snapshot versions (new evidence/findings/attack exist that this projection does not reflect — re-scan, interruption, off-session restore). | Visible "reflects assessment snapshot from {time}" banner + "re-derive" affordance. |

`state` is **computed on render** from the envelope against the latest `session.data`
snapshot versions — never stored as a claim. Unavailable engines are **not** `partially
derived` (§3.4).

### 5.3 Evidence changes after render (the binding flow)

1. New engine output produces findings/evidence **after** a graph already rendered.
2. The agent emits, in order: `data:evidence` (version N+1) then `data:attack_graph`
   (version N+1, re-derived from the new evidence). The bus projects `evidence.updated`
   then `attack_graph.updated`.
3. The client, on `evidence.updated`, marks the graph `updating` (the new envelope has
   arrived; the old render is visibly transitional, never presented as current). On
   `attack_graph.updated`, it swaps to the new envelope, state → `current`.
4. If re-derivation cannot complete (interruption, error, offline): the stored envelope
   stays at version N while the session data is at N+1 → state `earlier snapshot`, banner
   visible, "re-derive" re-runs the deterministic derivation server-side (same algorithm,
   §4.4) and re-emits. The stale render is never labeled current.
5. If evidence is capped after render → `partially derived` + reason.

### 5.4 Rendering obligations

- The freshness chip is visible whenever state ≠ `current`. It may be acknowledged
  (dismissed from focus) but is **never hidden while stale**, and it re-surfaces on any
  selection change or re-render while the state persists.
- `updating`, `partially derived`, and `earlier snapshot` renders use reduced visual
  weight (muted stroke / explicit chip + banner) — never the full authority of `current`.
- Every graph and evidence projection (SSE snapshot, API response, artifact payload)
  carries the envelope; no projection can be consumed without it (§6, §8).

---

## 6. Event taxonomy additions

The protocol spec (`docs/specs/event_protocol_v1.md` §3) and `aegis/web/bus.py`
`TYPE_BY_KIND` gain these types **in the same change that introduces the producers**
(protocol spec §3.2 rule):

| `type` | Producer kind | Meaning | Type-specific payload |
|---|---|---|---|
| `evidence.updated` | `data:evidence` | The evidence index is replaced (full snapshot). | `data`: the evidence index (§3.3) — records + `capped` + `envelope` |
| `attack_graph.updated` | `data:attack_graph` | The attack graph is replaced (full snapshot). | `data`: the graph (§4.2/§4.3) — nodes/edges/root + `provenance` + `envelope` |

Rules:

- **Registration before production.** The names land in the protocol spec + `bus.py`
  before any producer emits; a producer that emits an unregistered kind is a test failure
  (protocol spec §3, `test_bus.py` never-unmapped check).
- **Self-containment.** Each envelope embeds the full snapshot in `payload.data`, so a
  consumer can render it with no out-of-band state (protocol spec §2).
- The conversation contract's `explain` ref types are extended with `node`/`evid` refs
  resolved through the context stack; the response contract itself is unchanged.
- No second transport. SSE/poll fallback inherit automatically (protocol spec §7).

---

## 7. Deep-link semantics

The address bar is part of the investigation surface (proposal §5.5). Grammar:

| Param | Value | Effect |
|---|---|---|
| `?node=` | `node:{sid}:{kind}:{idx}` | Selects the graph node, opens its `refs[]`, activates Investigate. |
| `?evid=` | `evid:{sid}:ev:{seq}` | Opens the evidence record, cross-linked to its finding. |
| `?finding=` | `<0-based index>` | Selects the finding, opens its evidence panel. |
| `?art=` | `<aid>` (exists) | Opens the versioned artifact (unchanged). |

Rules:

1. **Session-scoped.** Every id embeds `{sid}` and must equal the bound session; otherwise
   the request resolves to the session select / an honest "not found in this session".
2. **Traversal-guarded.** Ids are validated structurally (known kinds, integer indices)
   and are never used as filesystem paths; they resolve only against the session's own
   in-memory data (mirrors `/api/artifacts/{aid}` guards).
3. **Deterministic precedence.** When more than one selection anchor is present, the most
   specific wins — `?node=` → `?evid=` → `?finding=` → `?art=` — and the URL is re-written
   to the winning anchor so the address bar always reflects exactly one selection.
4. **Replay.** Loading a deep link restores the session and the exact investigative
   context: `?node=`/`?evid=` imply Investigate mode; panels open; selection
   (`store.selection`) is set.
5. **Missing after change.** A re-scan may remove a node/record. A deep link whose id no
   longer exists shows the session with an honest "no longer present in the latest
   projection" note (earlier-snapshot semantics) — it is never silently re-routed.
6. The full investigative loop — *Finding → evidence → graph node → attack path →
   explanation → remediation* — is replayable because every hop is addressable (§5.5).

---

## 8. API additions

Additive only — no existing route or payload changes:

- `GET /api/sessions/{sid}/evidence` → `{evidence: [...], capped: bool, envelope}`
  (read-only, session-scoped, guarded).
- `GET /api/sessions/{sid}/graph` → `{nodes, edges, root, provenance, envelope}`
  (read-only; derived on read when no stored snapshot exists — pre-CR3 sessions, §11
  migration rule).
- Deep-link query params on the workspace shell: `?node=`, `?evid=`, `?finding=` (in
  addition to existing `?art=`, `?sid=`, `?target=`, `?classic=1`).
- `/api/artifacts` / `/api/artifacts/{aid}` unchanged — new types `evidence_index` and
  `attack_graph` simply appear.

Both endpoints return the **envelope**; consumers must not render a projection without
checking its freshness state (§5.4).

---

## 9. Renderer / state synchronization

- The store gains `assessment.evidence` (the index) and `assessment.graph` (nodes/edges/
  root/provenance/envelope) plus `selection = {node, evid, finding}`.
- SSE `data:evidence` / `data:attack_graph` snapshots map into the store **exactly like**
  `findings`/`attack`/`risk` today (protocol spec §6 client contract). Panels render on
  store change; no polling loops.
- One selection, multiple coordinated panels: selecting a graph node highlights its
  finding, evidence, and (if present) fix plan (proposal §5.3).
- Freshness is computed in the store on every snapshot/selection change (§5.2); panels
  never bypass it.
- No second transport; polling fallback inherits the new kinds with identical semantics
  (protocol spec §7).

---

## 10. CR4 extension seams

Nothing in CR3 closes the seams CR4 specialist agents will register against (`14` §7,
`16` §9):

1. **`refs[]` + author-ready provenance** — every node, evidence record, and artifact
   carries `refs[]` and its origin/provider; a CR4 agent attaches its contribution as a
   new provider with its own provenance, never by mutating `observed`/`derived` content.
2. **Capability-provider registry** — `intel.evidence` and `reasoning.graph` are
   registered providers; CR4 registers *additional* providers/renderers, never as graph
   authors. The graph derivation algorithm (§4.4) is fixed; agents consume its output.
3. **Protocol kinds** — `evidence.updated` / `attack_graph.updated` are registered in the
   protocol spec (§6), so CR4 agents subscribe additively.
4. **Honesty constraint** — a CR4 agent inherits the tier rules (§2): it may explain,
   contextualize, prioritize, and recommend; it may not create `observed`/`derived`
   content or relabel tiers.

---

## 11. Security / XSS / traversal protections

Evidence `raw` strings and graph labels are **engine output** and may contain
attacker-influenced content (payloads echoed from a target, HTML/script fragments). All
handling follows:

1. **Untrusted-text discipline.** Evidence, findings, and graph labels are inserted via
   `textContent` (never `innerHTML`) in every renderer, or passed through the same
   escaping used by the existing thread renderer. No HTML from engine output is ever
   executed.
2. **JSON/SSE safety.** Envelopes are JSON-encoded single `data:` lines (protocol spec
   §7); JSON encoding makes embedded newlines/`</script>` fragments inert at transport
   level. Consumers parse JSON, never splice strings into HTML.
3. **Traversal guards.** Deep-link ids (§7) and evidence/graph endpoints (§8) validate
   structurally, require the bound `{sid}`, and never touch the filesystem. Artifact
   payload serving keeps the existing `/api/artifacts/{aid}` guard (`serve_path`,
   `aegis/artifacts/__init__.py`).
4. **No new auth surface.** Single-user, localhost-bound; unchanged (§16 of proposal).
5. **Refs never execute.** `refs[]` are identifiers resolved through the context stack and
   artifact registry — never evaluated, never used as paths/URLs.

---

## 12. Performance bounds

| Bound | Value | Behavior beyond |
|---|---|---|
| Evidence records | ≤ 200 / session | Oldest dropped, `capped: true`, honest label (§3.3). |
| Graph nodes / edges | ≤ 60 / ≤ 120 | Collapse to evidence timeline + "truncated" label; never a partial-as-complete graph (§4.6). |
| Derivation cost | O(n) over findings/steps, server-side, in-process, per emission | Budget met (`25` §3); no LLM in the derivation path. |
| Render | Offline SVG/canvas ES module, zero CDN/dependencies | No charting library; latency budget per `25` §3. |
| Freshness computation | O(1) compare of snapshot versions per render | Never blocks rendering. |

---

## 13. Conformance (required tests)

The implementation must satisfy, via the listed test modules (all run under
`AEGIS_FEATURE_INVESTIGATE` off → on):

1. `test_evidence.py` — honest-empty; additive capture at the normalization boundary;
   cap (200 → `capped: true`, oldest dropped); `ENGINE_UNAVAILABLE` → no records;
   finding↔evidence mapping bidirectional (§3.5); `raw` is verbatim engine output.
2. `test_graph.py` — nodes/edges carry `tier`; step nodes and chain edges are `hypothesis`
   **always**; evidence match is the only finding→step edge source and is `derived`;
   zero-match steps have no finding edge; honest-empty graph; bounds/truncation;
   `provenance.tier_counts` matches the graph.
3. `test_freshness.py` — snapshot versions increment per emission; state derivation
   `current`/`updating`/`partially derived`/`earlier snapshot`; the **evidence-changes-
   after-render** flow (§5.3): new evidence → `evidence.updated` → `attack_graph.updated`
   → `current`, and the interrupted path → `earlier snapshot` + re-derive; a stale render
   is never labeled `current`.
4. `test_investigation_api.py` — evidence/graph endpoints guarded and session-scoped;
   envelope present in both; deep-link precedence and replay; missing id → honest
   "no longer present"; traversal attempts rejected.
5. `test_bus.py` extension — `evidence.updated` / `attack_graph.updated` map from
   `data:evidence` / `data:attack_graph`; **never unmapped**; registration-before-
   production; full snapshot in `payload.data`.
6. `test_context.py` extension — `node`/`evid` refs resolve through the context stack;
   unresolvable → `hypothesis`.
7. E2E (`cr3_investigation_journey.mjs`) — D9 Investigate activates; D10 graph → node →
   evidence; D11 evidence → explain-in-thread; D12 deep-link reload restores selection;
   plus a D13 freshness check: simulate new evidence after render and assert the visible
   `updating` → `current` transition (no stale-authoritative frame). Full CR2 journey stays
   11/11; full suite stays 107/107 + additions.

---

## Appendix A — Audit index (Appendix B of the proposal)

The proposal's companion-spec audit is answered as follows; each line must be confirmed at
spec-approval review:

| # | Audit point | Answered in |
|---|---|---|
| 1 | Evidence provenance | §3.1 (capture boundary), §3.2 (record schema) |
| 2 | Finding ↔ evidence mapping | §3.5 |
| 3 | Deterministic graph derivation | §4.1, §4.4 |
| 4 | Hypothesis labeling | §2, §4.3, §4.5 |
| 5 | Event taxonomy | §6 |
| 6 | Deep-link semantics | §7 |
| 7 | Empty/unavailable-engine behavior | §3.4, §4.6 |
| 8 | Performance bounds | §12 |
| 9 | Renderer/state synchronization | §9 |
| 10 | CR4 extension seams | §10 |
| 11 | XSS/traversal protections | §11 |
| 12 | Evidence changes after render / freshness | §5 (hard requirement), §13.3 |

**Reviewer sign-off (required before implementation):**

- [ ] §2 golden invariant + forbidden inference accepted
- [ ] §3 evidence capture/mapping accepted
- [ ] §4 deterministic derivation + hypothesis rules accepted
- [ ] §5 freshness contract accepted (evidence-after-render flow)
- [ ] §6–§12 accepted
- [ ] Audit index (§Appendix A) fully answered
- [ ] Sign-off: ________________  Date: ______________
