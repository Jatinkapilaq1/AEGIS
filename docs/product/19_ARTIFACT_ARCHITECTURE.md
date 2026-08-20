# AEGIS Artifact Architecture

> Product Bible — Document 19
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> Artifacts are the typed, versioned outputs AEGIS generates — attack graphs, risk
> dashboards, compliance matrices, executive summaries, timelines, evidence viewers,
> network diagrams, PDF/DOCX/Excel reports, fix plans, verification certificates. They
> live **beside** the conversation, never replacing it. Design doc: `14`; conversation
> integration: `16`.

---

## 1. Principle

A conversation produces artifacts the way a doctor produces a chart, a scan result, and a
prescription. The thread is the record of *how* it was produced; the artifact is the
reusable *result*. Artifacts are:

- **Typed** — each has a schema and a renderer.
- **Versioned** — regenerating an artifact creates a new version (never overwrites history).
- **Stored** — durable, addressable files/records.
- **Attachable** — any artifact can be linked into a conversation thread.
- **Exportable/shareable** — deep links and file downloads (reuse the existing reports
  download pattern).

## 2. Artifact registry (v1)

| Artifact | Source data (existing) | Type / format | Interactive renderer (context panel) |
|---|---|---|---|
| **Risk Dashboard** | `session.data["risk"]` + severity breakdown | JSON + chart | Gauge, breakdown, drivers, narrative |
| **Attack Graph** | `session.data["attack"]` (steps) | JSON | Step list → graph (nodes/edges) |
| **Compliance Matrix** | `compliance.map_findings(findings)` | JSON | Framework × control × status table |
| **Executive Summary** | `personas.generate("CEO/Executive", …)` | Markdown/JSON | Rendered L1 card + PDF page |
| **Timeline** | event stream timestamps + findings | JSON | Chronological event/finding strip |
| **Evidence Viewer** | a finding's `evidence`/`matched_at`/`info` | JSON | Raw evidence + reproduction command |
| **Network Diagram** | httpx/ffuf URL inventory + links | JSON (nodes/edges) | Interactive graph (Phase 4+ engine) |
| **Report (PDF/DOCX/Excel)** | existing `report.build()` | File (pdf/docx/xlsx) | Preview (PDF) / meta (others) |
| **Fix Plan** | `fixes.generate_fix(findings)` (FIX_KB) | JSON | Prioritized checklist + commands |
| **Verification Certificate** | `fixes.certificate(...)` | JSON | PASS/PARTIAL/FAIL panel |

## 3. Lifecycle

```
proposed → generating → ready → (viewed/attached) → versioned → archived
            │ (error)
            ▼
         failed (retryable)
```

| State | Meaning | Notes |
|---|---|---|
| `proposed` | The workflow decided this artifact will exist | appears as a stage chip in the thread |
| `generating` | Producing data + renderer inputs | streaming status, no fake spinner |
| `ready` | Data + renderer available; attachable | inline preview + context panel |
| `failed` | Generation error (retry / skip) | error message with recoverable action (`11`) |
| `versioned` | A new generation superseded it | prior versions retained |
| `archived` | No longer active (trimmed) | retention policy (§6) |

Transition triggers:

- `proposed` → `generating` when the producing workflow starts (e.g. report build).
- `generating` → `ready` when the underlying data exists (findings/risk/attack present)
  and any file is written.
- `ready` → `versioned` when regenerated (e.g. re-running a report for the same session).
- Any state → `failed` on error; retry re-enters `generating`.

## 4. Storage

- Artifact **registry** (metadata index): `data/artifacts/registry.json` — id, type,
  session, version, states, timestamps, renderer, file path, parent artifact.
- Artifact **payloads**: `data/artifacts/<session>/<type>/v<version>.<ext>` for files
  (pdf/docx/xlsx/json/md/png). JSON artifacts are small and inline-able.
- Reports today already live under `reports/`; the artifact registry **indexes** them by
  reference (`report` artifact → path) rather than duplicating — no change to existing
  report storage.
- Existing session JSON remains the source of truth for findings/risk/attack; artifacts are
  derivations with their own lifecycle, so regenerating never mutates scan data.

## 5. Rendering

- A **renderer registry** maps `artifact.type` → web component (context panel `18` §6) and
  → export format.
- Renderers are data-driven and offline (no CDN — the no-CDN property from `05` is
  preserved).
- **In-thread preview**: a compact inline card at the generating message (title, state,
  mini-visual) with "Open in panel" — the panel holds the interactive version.
- **Export**: PDF/DOCX/Excel use existing report files; interactive artifacts (risk
  dashboard, attack graph, compliance matrix, timeline) export to PDF via a simple
  printable view (Phase 2 nice-to-have; not required for blueprint).
- Unsupported renderer on a narrow screen → fallback to L1 card + download link
  (progressive disclosure).

## 6. Versioning & retention

- Every generation gets `(type, version)` — monotonic per (session, type). A regenerated
  report for the same session creates `v2`; the thread links to the latest.
- Retention: keep last N versions per (session, type) — default 5 — plus any version a
  conversation message explicitly references (the reference pins it).
- Versioning is **append-only**: never overwrite a produced artifact. This preserves the
  audit story (Phase 6 audit needs this).
- `registry.json` is small; prune references when payloads are archived.

## 7. Sharing & deep links

- Deep-link scheme: `?art=<artifact_id>` opens the thread + loads the artifact in the
  context panel. The thread is the anchor (the artifact never "is" a page — `20`).
- Download links reuse the existing `GET /api/reports/{name}` pattern; add
  `GET /api/artifacts/{id}` (additive route, `22` M2) serving the payload with correct
  headers.
- **Share** = a link + (Phase 6) tenant-scoped access; no data leaves the machine unless
  the user exports.

## 8. Artifacts and the conversation

- A `generating` artifact = a stage chip; `ready` = an `artifact` message with preview
  (`16` §2). Attaching an artifact never spawns a popup — it opens in the context panel.
- Asking "open last assessment" resolves the latest session **and** its report artifact via
  context (`17`) — the conversation is the index; artifacts are the results.
- Thinking layers (`16` §8) reference artifacts: "Recommendation (see Fix Plan v2)".

## 9. Testing

- Unit: lifecycle transitions; version monotonicity; registry integrity (no dangling refs);
  retention pruning.
- Integration: generate → ready → versioned for report/compliance/certificate from a real
  persisted session; deep link resolves; download serves correct bytes.
- E2E: run assessment → risk dashboard + report artifacts appear in thread and panel;
  regenerate → v2; open deep link restores thread + panel.

## 10. Cross-references

- Where artifacts render: `18` §6 (context panel); how they attach: `16` §5; how they are
  found: `17` §scope; intent that creates them: `15` §registry; migration: `22` M3/M4.
- Reports today: `05` §3.6; certificate logic: `aegis/fixes/certificate`.
