# AEGIS North Star Metrics

> Product Bible — Document 25
> Status: Approved draft — Phase 2.5 (experience & strategy; no code changes).
> Without metrics you never know whether you are improving. This document defines the one
> metric AEGIS optimizes for, the guardrails that keep it honest, and the measurement tree
> that makes every phase's effect visible.
>
> Constraint that shapes everything here: AEGIS is local-first — no scan data egress
> (`10` §8). Metrics are therefore computed **locally**; telemetry is opt-in and aggregated
> (never raw findings, never full sessions). The privacy promise is a product feature
> (`24` §7.3), and the metrics honor it.

---

## 1. The North Star

**North Star Metric: Actionable Recommendations Delivered (ARD).**

> The number of evidence-backed, user-understood recommendations delivered per active user
> per week.

An "actionable recommendation" is counted only when all four are true:

1. **Emitted by an engine or verified feed** (golden rule — the AI explains, never emits).
2. **Explained in plain language and acknowledged by the user** — the user read it (opened
   its evidence, asked a question about it, or acted on it). A finding nobody opened is not
   *delivered*.
3. **Carries a next step** (a fix plan, a re-check, a "watch" item).
4. **Not previously delivered** (deduplicated per session and across sessions for the same
   target).

**Why this metric:** it measures the product's actual promise — "the AI actually understood
security" (`23` §7). It rewards depth (findings that matter), trust (findings that get
read), and action (recommendations that lead somewhere). It cannot be gamed by a faster
scanner alone: more findings without understanding does not raise it. It cannot be gamed by
a prettier dashboard alone: nothing delivered does not raise it.

**Where it lives:** computed from session events (`16` §3) + artifact access logs (`19` §6)
+ the fix/verify certificate trail (`08` Phase 9). First instrumentation lands with M1's
streaming events.

---

## 2. Guardrail metrics (the honest frame)

The North Star is only valid if it is not optimized at the expense of the product's soul.
Four guardrails — if any regresses, the North Star number is suspect:

| Guardrail | Definition | Floor |
|---|---|---|
| **Groundedness** | % of AI statements that reference a verified finding/evidence; hypotheses correctly labeled | No fabricated findings — any single violation is a red-line regression |
| **Honesty** | Honest-empty rate: % of assessments whose result copy matches the canonical honest states (`23` §2 M7, `13` §10) | 100% |
| **Performance** | Median AI response latency (below) | Under budget, never degraded to win ARD |
| **Reliability** | Assessment completion rate (below) | Never sacrificed for engagement |

Guardrails are not targets to hit; they are tripwires. A dashboard that improves ARD while
tripping a guardrail has not improved — it has broken trust.

---

## 3. The metric tree

Each metric: **definition · why · source · target · cadence.**

### Activation — time-to-first-value

**TTFV — Time to First Value**
- *Definition:* median minutes from first launch to the first *delivered* recommendation
  (`§1`).
- *Why:* the single strongest predictor of whether a new user comes back; it is the
  greeting's (`23` M2) and workspace's (`18`) whole point.
- *Source:* session timestamps (launch → first acknowledged finding) in the registry
  (`driver.py` Session), frontend ack events.
- *Target:* < 15 min for a first-time P2/P3 (first-time includes context-gathering);
  monitor by persona (`04`).
- *Cadence:* weekly.

### Engagement — the conversation works

**Conversation depth**
- *Definition:* median messages per session (all kinds, `16` §2); also median follow-up
  turns after a finding is shown.
- *Why:* the workspace thesis is conversation-as-flow (`03`, `15`); shallow threads mean
  users are either satisfied instantly or lost.
- *Source:* session event log length.
- *Target:* ≥ 6 turns median on assessments; ≥ 2 follow-up turns after first finding.
- *Cadence:* weekly.

**Command palette usage**
- *Definition:* % of sessions using ⌘K or `/` slash at least once; % of *actions* started
  via palette vs. old buttons.
- *Why:* M3's purpose (`22`); proves users adopt the conversational command layer, and
  predicts M6 (flip default).
- *Source:* frontend intent-router events (`15`).
- *Target:* ≥ 60% of sessions by M6+; ≥ 40% of actions via palette/slash.
- *Cadence:* weekly from M3.

**Explain usage**
- *Definition:* per delivered recommendation, the rate at which users open evidence /
  ask "why" / request L2/L3 detail (`13` L1→L3).
- *Why:* the doctor thesis — explanation is the differentiator (`24` §7.1). Zero explain
  usage means users don't trust or don't need; spikes mean findings aren't clear.
- *Source:* finding artifact open events + AI follow-up intent ("explain", `15` intent
  table).
- *Target:* ≥ 50% of recommendations receive at least one explain interaction.
- *Cadence:* weekly.

**Artifact creation rate**
- *Definition:* mean artifacts (report variants, attack graph, compliance matrix, fix
  plan, certificate — `19`) created per completed assessment; download/open rate.
- *Why:* artifacts are the deliverable the user keeps (`23` M9). Low creation = reports
  don't feel crafted.
- *Source:* artifact registry (`19` §2).
- *Target:* ≥ 3 distinct artifact types per completed assessment; ≥ 60% of assessments
  download a report.
- *Cadence:* weekly.

### Performance — the calm is real

**AI response latency**
- *Definition:* p50/p95 ms from intent submission to first *substantive* AI content token
  (not the first connection byte); and to full response.
- *Why:* "intelligence unfolding" (`23` M4) breaks the moment thinking feels like waiting;
  latency is the experience floor.
- *Source:* M1 SSE event timestamps vs. client-side timers; `16` §3.
- *Target:* p50 first-token < 1.5 s local (Ollama); p95 full response < 20 s on assessment
  narrative. **M1 charter: document before/after.**
- *Cadence:* every milestone + weekly.

**Assessment completion time**
- *Definition:* median wall time from assessment start to "Security Assessment Completed"
  (`13` §10), by target class (small/medium/large).
- *Why:* progress honesty (`23` M4) plus throughput; users must not fear long scans.
- *Source:* session lifecycle events.
- *Target:* no regression vs. today's DVWA baseline (~5 min full scan, `10` §7); improve
  via Phase 4 parallelism.
- *Cadence:* per milestone.

**Report generation time**
- *Definition:* median ms to produce each format (PDF/DOCX/XLSX) after request.
- *Why:* a report that hangs feels un-crafted (`23` M9).
- *Source:* report `build()` timings (`05` §3).
- *Target:* PDF < 3 s; DOCX/XLSX < 2 s.
- *Cadence:* per release.

**Assessment completion rate**
- *Definition:* % of started assessments that reach a terminal state (completed, or
  cancelled-with-save).
- *Why:* interrupted runs are the trust killer (`23` M8); low completion = errors or
  dead-ends.
- *Source:* session terminal states (`driver.py`).
- *Target:* ≥ 90% reaching terminal state; interruptions resumable (`21` §5).
- *Cadence:* weekly.

### Outcomes — the product's point

**Remediation time**
- *Definition:* median days from recommendation delivered → fix verified with certificate
  PASS (`23` M10).
- *Why:* the deepest proof of "AI actually understood security" — the user acted and the
  product proved it.
- *Source:* finding status + certificate trail (Phase 9; stubbed as open→closed tracking
  from M1 onward where possible).
- *Target:* < 14 days median for critical findings; trending down.
- *Cadence:* monthly once Phase 9 ships; logged earlier as work-item status where cheap.

**Trust score**
- *Definition:* composite — 40% post-assessment survey ("I understood what was found"),
  30% behavioral (explain usage, re-running AEGIS after a finding), 30% groundedness
  guardrail health.
- *Why:* trust is the brand (`02`, `23` §7); every experience decision is a trust
  decision.
- *Source:* optional in-product one-question prompt after assessment completion + event
  data. Purely local, never egressed.
- *Target:* ≥ 4.0 / 5.0 composite.
- *Cadence:* monthly.

**Extension engagement (PhishGuard)**
- *Definition:* active extensions / week; lookups per active extension / week; pill
  handoff rate (`22` invariant — extension is independent but is a first-contact surface).
- *Why:* the extension is the foot in the browser door (`24` §7.3) and a distribution
  channel for the workspace.
- *Source:* extension API call counts (`/api/lookup`, `/api/health`).
- *Target:* ≥ 3 lookups / active extension / week; ≥ 20% of lookups end in a session.
- *Cadence:* monthly.

### Business — the flywheel

**Retention**
- *Definition:* WK1 return rate (launch again within 7 days), WK4 rate; median days
  between launches.
- *Why:* a "close once, never return" product is a failed product; the greeting and memory
  (`23` M11) exist to earn returns.
- *Source:* local launch timestamps.
- *Target:* WK1 ≥ 40%, WK4 ≥ 25%.
- *Cadence:* monthly.

**Enterprise adoption**
- *Definition:* # tenants / teams using enterprise mode (Phase 6), sessions-per-tenant,
  RBAC seats, compliance evidence exports.
- *Why:* the phased enterprise story (`08` Phase 6, `24` §7.6).
- *Source:* Phase 6 tenant metadata.
- *Target:* defined at Phase 6 kickoff; for now, tracked as sessions per installation.
- *Cadence:* monthly from Phase 6.

---

## 4. Instrumentation plan

- **Event model:** the conversation event stream (`16` §3) becomes the instrumentation
  backbone. Add **metric events** as a new, clearly-separated event kind — never mixed
  into finding/artifact payloads.
- **Local-first:** all computation above runs on-device. If aggregate telemetry is ever
  added, it ships as **opt-in**, aggregated only (counts, medians), never raw findings,
  never session contents (`10` §8). The promise "your data never leaves your machine"
  (`13` §8) governs telemetry too.
- **Where:** `metric()` events appended in `driver.py`/server handlers; a local
  `data/metrics/` store (append-only JSONL, gitignored, rotated). No new egress.
- **Landing order:** TTFV, completion rate, AI latency, conversation depth from M1 (the
  stream already carries timestamps); palette usage from M3; artifact metrics from M4;
  greeting/return metrics from M5; trust survey from M6.

## 5. How metrics drive the roadmap

- Every phase (`08`) states, in its proposal, the metrics it expects to move and the
  guardrails it must not trip. If a phase cannot name its metric, it is not ready (ties to
  the Apple Rule, `10` §6).
- Milestones compare **before/after** on the affected metrics (M1's charter explicitly
  requires performance measured before and after).
- A phase that moves its metric but trips a guardrail does not ship as-is.
- Quarterly, the metric set is reviewed against `23` (experience) and `24` (positioning):
  if a metric stops measuring what users feel, it is replaced — the feeling outranks the
  number, always.

## 6. What we will NOT measure (vanity traps)

- **Total scans run** — rewards noise, not value (Nessus's sin, `24` §2.1).
- **Total findings produced** — more findings ≠ better; ARD is capped by understanding.
- **Time in product** — a confusing product also holds attention. Trust and completion
  outrank dwell time.
- **Unbounded "AI messages"** — chat counts without evidence/delivery are theater.
- **Pricing/revenue metrics** in this product bible — they belong to the business layer,
  not the product's health (`24` makes this a strategic bible, not a marketing one).

---

## 7. Cross-references

- The feeling the metrics must preserve: `23_EXPERIENCE_SPECIFICATION.md`.
- Where value is positioned vs. competitors: `24_COMPETITIVE_POSITIONING.md`.
- Event/stream instrumentation carrier: `16_CONVERSATION_ENGINE.md` §8.
- Artifact/registry instrumentation source: `19_ARTIFACT_ARCHITECTURE.md` §4/§6.
- Milestone instrumented beats: `22_MIGRATION_PLAN.md` (M1 latency before/after; M3
  palette; M4 artifacts).
- Privacy boundary: `10_ENGINEERING_STANDARDS.md` §8; brand promise: `13_BRAND_GUIDELINES.md`
  §8.
- Phase targets the metrics attach to: `08_PRODUCT_ROADMAP.md`.
