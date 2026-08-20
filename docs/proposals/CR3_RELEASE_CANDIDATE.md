# CR3 — Release Candidate Gate

> **Status: RC-APPROVED / CR3 STATUS LOCKED** (2026-08-09). All check blocks and the
> regression lock verified: `pytest tests -q` 174/174, CR3 browser journey 23/23, CR2
> browser journey 11/11 on a fresh server/session state with **default flags** (investigate
> off), and CR3 feature-gating 404s confirmed with flags off. Per §5, CR3 is now frozen —
> only **P0/P1 · security · regression** changes are permitted; everything else defers to
> CR4. Companion to `CR3_Interactive_Investigation.md` (exit criteria, §18 Acceptance
> Criteria). This is a **gate**, not a design document — every line maps to a verifiable
> artifact, not an aspiration.
>
> Product Bible refs: `10` §1 (golden rule), `26` §8/§9 (extension points, conformance).
> Binding specs: `docs/specs/investigation_contract_v1.md`,
> `docs/specs/event_protocol_v1.md`, `docs/specs/conversation_contract_v1.md`.

---

## 0. What this gate is

CR3 is complete when three things are simultaneously true: the **investigation surface**
(Evidence → Findings → Risk → Attack Path → AI Explanation → Remediation) renders from
existing session data with honest provenance tiers, the **freshness lifecycle**
(current → new source → updating → new projection → current) never presents a stale or
partially-derived projection as current, and **provenance survives end-to-end** — engine
output → evidence → finding → graph → AI explanation — with deep links (`?node=`/`?evid=`/
`?finding=`) reopening exactly and Explain-on-demand driving a real grounded response.

Verification is external and repeatable: the browser journey
(`J:\AEGIS\.tmp\e2e\cr3_investigation_journey.mjs`, checks D9–D13 + D14 hygiene), the CR2
journey (`J:\AEGIS\.tmp\e2e\cr2_journey.mjs`, D1–D8) run with default flags, and the unit
suite (`pytest tests -q` from the repo root).

---

## 1. Block A — Investigation surface

| # | Flow | Pass evidence |
|---|------|---------------|
| A1 | Investigate activates for a bound finished session | Journey D9 (`target-chip` bound, session row active, both panels `current`) |
| A2 | Evidence index shows only engine-captured evidence | Journey D9/D10 (`ev:0`, `ev:1` with engine + raw, no AI-authored rows) |
| A3 | Attack graph renders derived nodes/edges with tier sections | Journey D9 (`observed (3)` / `hypothesis (3)`) |
| A4 | Graph node → incident edges highlighted with provenance | Journey D10 (`entry:0 entry finding:0`, `finding:0 evidence step:0`) |
| A5 | Evidence record selection + finding ref + Explain affordance | Journey D10 (`ev:0` selected, `finding:cr3seed:0` chip, explain button) |
| A6 | Explain-on-demand from an evidence record drives the real intent | Journey D11 (`/explain 0` → `chat` event, `intent: explain`) |
| A7 | Deep links reopen exact context on reload | Journey D12 (`?node=` entry + 2 incident edges; `?evid=ev:1`; `?finding=1` coordinates findings + graph node) |

---

## 2. Block B — Provenance and honesty

The graph/evidence projections are **derived by the engine pipeline, never by the AI**,
and every hop stays addressable and honestly labeled.

| # | Check | Pass evidence |
|---|-------|---------------|
| B1 | Node tiers survive end-to-end (observed findings/entry, hypothesis steps/impact) | Journey D10 (`hypothesisSteps` are `step:0`, `step:1`, `impact:0`; finding node is observed) |
| B2 | Incident edges of an observed finding are `entry`/`evidence` (derived), never hypothesis | Journey D10 (`incidentKinds` all `entry`/`evidence`) |
| B3 | Explain response is grounded (not hypothesis) with 5 layers | Journey D11 (`hypothesis: false`, `layers = observation/evidence/reasoning/conclusion/recommendation`) |
| B4 | Explain response `refs[]` carry the same finding/evid/node deep links | Journey D11 (`finding:cr3seed:0`, `evid:cr3seed:ev:0`, `node:cr3seed:finding:0`) |
| B5 | Ref chips render with observed tiers; clicking restores the exact record | Journey D11 (`ref-chip ref-evid/ref-node`, `ref-tier observed`, chip click restores `evid:cr3seed:ev:0`) |
| B6 | Evidence/graph kinds ride the bus (no second transport) | `aegis/web/bus.py` `TYPE_BY_KIND` (`data:findings`, `data:evidence`, `data:attack`, `data:attack_graph`); journey D13 event-order checks |
| B7 | Finding deep link never silently re-routes | `aegis/web/static/js/refs.js` + `main.js applyDeepLink` (present-or-honest-warn; retries only while the SSE replay populates findings) |

---

## 3. Block C — Freshness matrix

Each row is a *guaranteed behavior* with a journey check or unit test. The freshness
computation is derived on read against the latest snapshot versions, never a stored claim.

| # | Guarantee | Mechanism | Regression |
|---|-----------|-----------|------------|
| C1 | Fresh render labeled `current` | Envelope snapshot == latest source versions | Journey D9; `tests/test_freshness.py` |
| C2 | New source ⇒ transient `updating`, then the new projection ⇒ `current` | Client overlay on `finding.discovered`/`artifact.updated`, settled by `evidence.updated`/`attack_graph.updated` | Journey D13 (a)/(c) |
| C3 | Interrupted re-derive: earlier projection **never** shown as current | `freshnessState` → `earlier snapshot` (server + client mirror) | Journey D13 (b) — server reports `earlier snapshot`, client overlay `updating` |
| C4 | `data:findings` always followed by `data:evidence`; `data:attack` by `data:attack_graph` | `Session.emit_data` emits source then derived kind | Journey D13 event-order checks |
| C5 | Done/error sessions stay live: later turns/emits stream, page never drops off | `settings.SSE_DONE_IDLE_S` grace + `transport.js` resume-after-terminal | Journey D11/D13 on a `done` session; `tests/test_sse.py` |
| C6 | `_debug_emit` is a test-only control channel, 404 in production | `settings.E2E_CONTROL` default off; guarded endpoint drives the REAL `emit_data` pipeline | `tests/test_investigation_api.py` (debug-emit tests), verified 404 with flags off |

---

## 4. Corrections sealed inside the gate

These were found by the journey and fixed as part of CR3 work (all before this gate):

1. **Live streams for finished sessions.** The seeded session is `done`, so the SSE
   stream ended at replay and later turns (Explain) and control emits never reached the
   page. `aegis/web/server.py` `_sse_gen` now holds a done/error session's stream open for
   `settings.SSE_DONE_IDLE_S` (default 30s) of quiet before the terminal frame, and
   `aegis/web/static/js/transport.js` resumes from the last sequence ~1s after a terminal
   frame. A done session is interactive; the page must not drop off the live stream.
2. **Finding deep links.** `applyDeepLink` ran before the SSE replay populated
   `assessment.findings` (graph/evidence are REST-backed and awaited; findings stream in),
   so `?finding=` reported "no longer present" on reload. `main.js` now retries briefly
   (8s) while the finding resolves present; it never silently re-routes.
3. **Sidebar session list.** `Sidebar._render` read `this.sessions` (only set via
   `setSessions`, which nothing called) instead of `state.sessions`, so the sidebar never
   listed sessions. `panels.js` now renders the store slice.
4. **Journey selector fixes (test code):** the hypothesis tier includes the impact node;
   incident edge labels use the short ids (`entry:0`, `finding:0`).

---

## 5. Freeze rules (post-approval)

Once this gate is `RC-APPROVED`, **CR3 is frozen**. The only changes permitted to CR3
surfaces (investigation workspace, evidence/graph panels, freshness contract, SSE/bus
event kinds, deep-link resolution) are:

- **P0/P1** defect fixes;
- **Security** fixes;
- **Regression fixes** — anything covered by the regression lock (§6) or a red freshness/
  honesty row (§3).

Everything else — including cosmetic improvements and new flows — defers to CR4 and is
tracked in the CR4 proposal. Approved exceptions are recorded here, with rationale.

---

## 6. Regression lock

- `tests/test_sse.py` asserts SSE framing, resume-from-`since`, and the `stream.done`
  terminal — updated to exercise the idle-grace termination (`idle_s=0.1`).
- `tests/test_investigation_api.py` asserts `_debug_emit` 404s without `E2E_CONTROL` and
  drives the real emit pipeline with it.
- The CR2 browser journey (D1–D8) must stay 11/11 under **default flags** (investigate
  off) — the flag-off path is byte-identical to CR2.
- `E2E_CONTROL` and `FEATURE_INVESTIGATE` default **off**; all CR3 endpoints 404 with
  flags off (verified explicitly at gate time).

---

## 7. Sign-off

| Item | Result |
|------|--------|
| Block A — investigation surface (A1–A7) | PASS — journey D9–D12 |
| Block B — provenance and honesty (B1–B7) | PASS — journey D10/D11 + refs/deep-link tests |
| Block C — freshness matrix (C1–C6) | PASS — journey D13 + `test_freshness.py` + debug-emit tests |
| Unit suite — `pytest tests -q` green | PASS (174 passed) |
| Browser journey — `cr3_investigation_journey.mjs` 23/23 | PASS |
| CR2 journey — `cr2_journey.mjs` 11/11 (default flags) | PASS |
| Feature gating — all CR3 endpoints 404 with flags off | PASS (verified) |
| JS syntax — `node --check` on all `static/js/*.js` | PASS |
| Conformance log updated (`26_PLATFORM_ARCHITECTURE.md` §9) | PASS |

**Gate status: RC-APPROVED (2026-08-09).** All check blocks pass and the release is locked
per §5. Environment/test-hygiene note (retained in the record, not a product failure):
both journeys were verified against a fresh server state. The workspace intentionally binds
a persisted session on page load, so a stale restored session changes which route natural
language takes; clear `data/sessions` (or restart the server) before a clean journey run.
