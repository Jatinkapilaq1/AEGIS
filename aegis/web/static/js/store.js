// WorkspaceStore (Architectural Correction #1, Addition #2).
//
// Single source of truth for the whole workspace frontend. Slices:
//   conversation  - the envelope log (user/intent/response/stage/prompt/notice frames)
//   context       - /api/context payload: asset, session_id, thread, defaults, pins,
//                   execution, modes
//   sessions      - deduped session summaries (sid/target/state/findings/severity/
//                   risk/finished_at/report - additive Slice 3 inventory fields)
//   reports       - /api/reports directory listing (name/format/mtime/size)
//   view          - active workspace view (dashboard/assessment/findings/remediation/
//                   report); refresh persists the selected session via ?sid=
//   capabilities  - capability registry (name/provider/mode/description)
//   mode          - the active adaptive workspace mode
//   artifacts     - self-describing artifact manifests
//   assessment    - findings, risk, attack, narrative from the session data frames
//   evidence      - CR3 evidence index (records + capped flag + freshness envelope)
//   graph         - CR3 attack graph (nodes/edges/root/truncated + freshness envelope)
//   plan          - CR4 planning slice (plan record + freshness.envelope + live stale flag)
//   remediation   - CR4-C remediation slice (board payload + verification certificate;
//                   render-only derivation from the artifact pipeline)
//   selection     - selected finding index / artifact id / graph node / evidence record
//   notifications - transient toasts
//   transport     - connection state + last sequence
// Every component subscribes to the slices it renders and writes back through the
// store. No component owns truth; nothing mutates state directly.

// CR3 §5.4 mirror of `freshnessState`: is this projection already behind the snapshot
// versions the client knows about? When a source snapshot moves but the re-derived render
// is interrupted and never arrives, the honest overlay is the freshness computation
// (`earlier snapshot` / `partially derived`), never a stuck transient `updating`.
function _isStale(envelope, snapshotVersions) {
  const env = envelope || {};
  if (env.partial_reason) return true;
  const snap = env.snapshot || {};
  const latest = snapshotVersions || {};
  for (const kind of Object.keys(snap)) {
    if (snap[kind] < (latest[kind] || 0)) return true;
  }
  return false;
}

export class WorkspaceStore {
  constructor() {
    this._state = {
      conversation: [],
      context: { asset: null, session_id: null, thread: 'greeting', defaults: {},
                 pins: {}, execution: null, modes: [], session_error: null },
      sessions: [],
      reports: [],
      view: { id: 'dashboard' },
      capabilities: [],
      participants: [],
      mode: { id: null, active_mode: null, modes: [] },
      artifacts: [],
      assessment: { findings: [], risk: null, attack: null, narrative: null },
      evidence: { records: [], capped: false, envelope: null, snapshot_versions: null,
                  state: 'idle' },
      graph: { nodes: [], edges: [], root: null, truncated: false,
               provenance: null, envelope: null, snapshot_versions: null,
               state: 'idle' },
      plan: { plan: null, snapshot_versions: null, stale: false, state: 'idle' },
      remediation: { board: null, certificate: null, fixPlan: null, state: 'idle' },
      run: { state: 'idle', stage: null, stage_text: '', findings: 0,
             activity: [], started_at: null, last_activity_at: null, gate_open: false },
      features: { sse: false, workspace: true, investigate: false, plan: false,
                  agents: false, remediate: false },
      app: { booted: false, status: 'loading', deps: null, degraded: false,
             busy: false, error: null },
      selection: { finding_index: null, artifact_id: null, node_id: null, evid_id: null },
      notifications: [],
      transport: { connected: false, reconnecting: false, since: 0 },
    };
    this._listeners = new Set();
  }

  getState() { return this._state; }

  get(slice) { return this._state[slice]; }

  // Partial update; only the provided top-level slices change identity.
  // Also accepts dot paths: set('context.session_id', value).
  set(partial, value) {
    if (typeof partial === 'string') {
      const parts = partial.split('.');
      let target = this._state;
      for (let i = 0; i < parts.length - 1; i++) target = target[parts[i]] ?? {};
      target[parts[parts.length - 1]] = value;
    } else {
      for (const key of Object.keys(partial)) {
        if (key in this._state) this._state[key] = partial[key];
      }
    }
    this._emit();
  }

  patch(slice, fields) {
    this.set({ [slice]: { ...this._state[slice], ...fields } });
  }

  // ---- CR3 investigation slices ----
  setEvidence(resp) {
    const r = resp || {};
    this.set({ evidence: {
      records: r.evidence || [],
      capped: !!r.capped,
      envelope: r.envelope || null,
      snapshot_versions: r.snapshot_versions || null,
      state: 'idle',
    } });
  }

  setGraph(resp) {
    const g = resp || {};
    this.set({ graph: {
      nodes: g.nodes || [],
      edges: g.edges || [],
      root: g.root || null,
      truncated: !!g.truncated,
      provenance: g.provenance || null,
      envelope: g.envelope || null,
      snapshot_versions: g.snapshot_versions || null,
      state: 'idle',
    } });
  }

  // CR4 planning slice (contract §9/§10): plan record + the freshness envelope it was
  // proposed against + the live stale flag computed server-side on read.
  setPlan(resp) {
    const r = resp || {};
    this.set({ plan: {
      plan: r.plan || null,
      snapshot_versions: (r.plan && r.plan.envelope && r.plan.envelope.snapshot) || null,
      stale: !!r.stale,
      state: 'idle',
    } });
  }

  // CR4-B participant registry (contract §6): REST snapshot of aegis.participants.
  // Flag-gated server-side; when FEATURE_AGENTS is off the endpoint 404s and main.js
  // hides the panel, so this slice stays honest-empty.
  setParticipants(resp) {
    const r = resp || {};
    this.set({ participants: r.participants || [] });
  }

  // CR4-C remediation slice (contract §9/§10, D7): the board + certificate are render-only
  // derivations of the `remediation_board` / `verification_certificate` artifacts from the
  // existing artifact pipeline. The panel that subscribes to this slice never writes back;
  // no board endpoint exists. `fixPlan` is the exact-match `fix_plan` artifact list
  // (one entry per finding) produced by the /fix turn, used by the finding detail view.
  setRemediation({ board = null, certificate = null, fixPlan = null } = {}) {
    this.set({ remediation: { board, certificate, fixPlan, state: 'idle' } });
  }

  subscribe(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  _emit() {
    for (const fn of this._listeners) fn(this._state);
  }

  // ---- helpers ----
  notify(message, kind = 'info') {
    const item = typeof message === 'object'
      ? { id: `n${Date.now()}${Math.random()}`, ...message }
      : { id: `n${Date.now()}${Math.random()}`, message, kind };
    this.set({ notifications: [...this._state.notifications, item] });
    setTimeout(() => {
      this.set({ notifications: this._state.notifications.filter(n => n.id !== item.id) });
    }, 5000);
  }

  reset() {
    this.set({
      conversation: [],
      context: { asset: null, session_id: null, thread: 'greeting', defaults: {},
                 pins: {}, execution: null, modes: [], session_error: null },
      sessions: [],
      reports: [],
      view: { id: 'dashboard' },
      capabilities: [],
      participants: [],
      mode: { id: null, active_mode: null, modes: [] },
      artifacts: [],
      assessment: { findings: [], risk: null, attack: null, narrative: null },
      evidence: { records: [], capped: false, envelope: null, snapshot_versions: null,
                  state: 'idle' },
      graph: { nodes: [], edges: [], root: null, truncated: false,
               provenance: null, envelope: null, snapshot_versions: null,
               state: 'idle' },
      plan: { plan: null, snapshot_versions: null, stale: false, state: 'idle' },
      remediation: { board: null, certificate: null, fixPlan: null, state: 'idle' },
      run: { state: 'idle', stage: null, stage_text: '', findings: 0,
             activity: [], started_at: null, last_activity_at: null, gate_open: false },
      features: { sse: false, workspace: true, investigate: false, plan: false,
                  agents: false, remediate: false },
      app: { booted: false, status: 'loading', deps: null, degraded: false,
             busy: false, error: null },
      selection: { finding_index: null, artifact_id: null, node_id: null, evid_id: null },
      transport: { connected: false, reconnecting: false, since: 0 },
    });
  }

  // ---- app shell slice (P1) ----
  // `app` carries the product-shell state that spans sessions: boot progress, the
  // derived application status (idle/loading/running/success/empty/error/unauthorized/
  // consent-required/not-configured), and the dependency probe surface. `degraded`
  // is true when any configured dependency (storage writability, LLM reachability,
  // scan engines) is missing or down - surfaced as a banner, never a hard block.
  setApp(fields) {
    this.patch('app', fields);
  }

  // ---- golden-path run slice ----
  // Derived strictly from the SSE envelope stream (stage.* / assessment.* /
  // finding.discovered / prompt.*), so the live status panel needs no new endpoint.
  resetRun() {
    this.set({ run: { state: 'idle', stage: null, stage_text: '', findings: 0,
                      activity: [], started_at: null, last_activity_at: null, gate_open: false } });
  }

  // Seed transient run/assessment state from the persisted session inventory before SSE
  // replay begins. This ensures all panels show consistent summary data immediately:
  //   ContextPanel  → reads sessions inventory (always correct)
  //   LiveRunPanel  → reads run.findings (seeded here, enriched by replay)
  //   AssessmentPanel → reads assessment.findings (empty until replay delivers objects)
  //
  // The SSE replay then overwrites with actual finding objects, evidence, graph, etc.
  // After replay completes all projections converge on the same canonical data.
  hydrateSessionSummary(session) {
    if (!session) return;
    // Backend timestamps (ts, finished_at) are epoch seconds; frontend uses milliseconds.
    // Normalize to ms so elapsed calculations produce correct durations.
    const ts = session.ts ? (session.ts < 1e12 ? session.ts * 1000 : session.ts) : null;
    const fin = session.finished_at
      ? (session.finished_at < 1e12 ? session.finished_at * 1000 : session.finished_at)
      : null;
    this.patch('run', {
      state: session.state || 'idle',
      findings: session.findings || 0,
      started_at: ts,
      last_activity_at: fin || ts,
      gate_open: false,
    });
  }

  _runActivity(line) {
    const run = this._state.run;
    const activity = [...(run.activity || []), line];
    return activity.slice(-60);
  }

  // Fold one aegis.events.v1 envelope into the slices it owns. The renderer may
  // independently turn the same envelope into DOM; the store never touches the DOM.
  dispatch(env) {
    const s = this._state;
    s.conversation = [...s.conversation, env];

    // ---- Terminal state lock ----
    // Once an assessment reaches a terminal state (done/error/interrupted), NO later
    // event may resurrect it to running. A stopped scan emits `interrupted` then a
    // trailing legacy `done`/`stage.started` frame; a failed scan may receive late
    // engine progress. The terminal state is authoritative — lock it in.
    const _terminal = s.run && (s.run.state === 'done' || s.run.state === 'error'
                                || s.run.state === 'interrupted');

    // Engine-progress envelopes keep the live timestamp the stall check uses. Prompt
    // frames and user frames deliberately do not - a gate awaiting an answer is
    // "waiting on the user", not stalled engine activity.
    if (['stage.started', 'stage.completed', 'stage.progress', 'assessment.started',
         'assessment.completed', 'assessment.failed', 'assessment.interrupted',
         'finding.discovered', 'evidence.updated', 'attack_graph.updated',
         'artifact.updated'].includes(env.type)) {
      this.patch('run', { last_activity_at: Date.now() });
    }
    const p = env.payload || {};
    switch (env.type) {
      case 'finding.discovered':
        if (Array.isArray(p.data)) {
          this.set({ assessment: { ...s.assessment, findings: p.data } });
          this.patch('run', { findings: p.data.length });
          this.set({ evidence: {
            ...s.evidence,
            state: _isStale(s.evidence.envelope, s.evidence.snapshot_versions)
              ? 'idle' : 'updating',
          } });
          this.set({ graph: {
            ...s.graph,
            state: _isStale(s.graph.envelope, s.graph.snapshot_versions)
              ? 'idle' : 'updating',
          } });
        }
        break;
      case 'artifact.updated':
        if (p.kind === 'data:risk') this.set({ assessment: { ...s.assessment, risk: p.data } });
        else if (p.kind === 'data:attack') {
          this.set({ assessment: { ...s.assessment, attack: p.data } });
          this.set({ graph: {
            ...s.graph,
            state: _isStale(s.graph.envelope, s.graph.snapshot_versions)
              ? 'idle' : 'updating',
          } });
        }
        else if (p.kind === 'data:narrative') this.set({ assessment: { ...s.assessment, narrative: p.data } });
        break;
      case 'evidence.updated':
        this.set({ evidence: {
          records: (p.data && p.data.evidence) || [],
          capped: !!(p.data && p.data.capped),
          envelope: (p.data && p.data.envelope) || null,
          snapshot_versions: s.evidence.snapshot_versions,
          state: 'idle',
        } });
        break;
      case 'attack_graph.updated':
        this.set({ graph: {
          nodes: (p.data && p.data.nodes) || [],
          edges: (p.data && p.data.edges) || [],
          root: (p.data && p.data.root) || null,
          truncated: !!(p.data && p.data.truncated),
          provenance: (p.data && p.data.provenance) || null,
          envelope: (p.data && p.data.envelope) || null,
          snapshot_versions: s.graph.snapshot_versions,
          state: 'idle',
        } });
        break;
      case 'plan.proposed':
      case 'plan.approved':
      case 'plan.rejected':
      case 'plan.step.consent':
      case 'plan.step.started':
      case 'plan.step.completed':
      case 'plan.step.aborted':
      case 'plan.completed':
      case 'plan.canceled':
      case 'plan.stale':
        if (p.plan) {
          this.set({ plan: {
            plan: p.plan,
            snapshot_versions: (p.plan.envelope && p.plan.envelope.snapshot) || null,
            stale: env.type === 'plan.stale',
            state: 'idle',
          } });
        }
        break;
      case 'stage.started':
        // Terminal lock: never resurrect a completed/failed assessment to running.
        if (_terminal) break;
        if (!s.context.execution) {
          this.set('context.execution', { state: 'running', active_stage: null });
        }
        this.set('context.execution.active_stage', env.stage || null);
        this.patch('run', {
          state: 'running',
          stage: env.stage || null,
          stage_text: (env.payload && env.payload.text) || '',
          activity: this._runActivity({
            kind: 'stage', text: (env.payload && env.payload.text) || env.stage || 'stage',
          }),
        });
        break;
      case 'stage.completed':
        this.patch('run', {
          activity: this._runActivity({
            kind: 'ok', text: 'Complete: ' + ((env.payload && env.payload.text) || env.stage || 'stage'),
          }),
        });
        break;
      case 'stage.progress':
        this.patch('run', {
          activity: this._runActivity({
            kind: (env.payload && env.payload.kind) || 'info',
            text: (env.payload && env.payload.text) || '',
          }),
        });
        break;
      case 'assessment.started':
        if (_terminal) break;
        this.patch('run', {
          state: 'running',
          started_at: Date.now(),
          activity: this._runActivity({
            kind: 'start', text: (env.payload && env.payload.text) || 'Assessment started',
          }),
        });
        break;
      case 'assessment.completed':
        // Interrupted is the authoritative terminal signal — never let a trailing
        // complete downgrade it. Once terminal, stays terminal.
        if (s.run.state !== 'interrupted') this.patch('run', { state: 'done' });
        break;
      case 'assessment.failed':
        this.patch('run', { state: 'error' });
        break;
      case 'assessment.interrupted':
        this.patch('run', { state: 'interrupted', interrupted: true });
        break;
      case 'prompt.asked':
        this.patch('run', { gate_open: true });
        break;
      case 'prompt.answered':
        this.patch('run', { gate_open: false });
        break;
      case 'session.resumed':
        this.set('context.thread', p.text || s.context.thread);
        break;
      case 'session.closed':
        this.set('context.session_id', null);
        this.set('transport.connected', false);
        this.set('transport.reconnecting', false);
        break;
    }
  }
}

export const store = new WorkspaceStore();

// P1 application status model. Single derived status, computed from the shell state:
//   loading          - bootstrap in progress
//   unauthorized     - an API call returned 401/403 (loopback-trust would gate here)
//   backend          - bootstrap failed against an unreachable/misbehaving backend
//   not-configured   - no bound session and a required dependency is degraded
//   empty            - no bound session, healthy
//   consent-required - a gate prompt is awaiting an answer
//   running          - assessment executing
//   success          - assessment completed
//   error            - assessment failed or was interrupted
//   idle             - session bound, no execution yet
// Session-bound states take priority over not-configured so a scan is never hidden by
// a degraded dependency banner; degradation surfaces as a banner instead.
export function deriveStatus(s) {
  const app = s.app || {};
  if (!app.booted) return 'loading';
  if (app.error === 'unauthorized') return 'unauthorized';
  if (app.error === 'backend') return 'backend';
  const deps = app.deps || null;
  const degraded = !!(deps && deps.storage && deps.storage.writable === false) ||
    !!(deps && deps.llm && deps.llm.reachable === false) ||
    !!(deps && deps.engines && !Object.values(deps.engines).some(Boolean));
  if (!s.context.session_id) return degraded ? 'not-configured' : 'empty';
  // Terminal states outrank a stale gate: an interrupted/failed scan with a gate
  // still flagged open must report the terminal state, not consent-required.
  if (s.run && (s.run.state === 'error' || s.run.state === 'interrupted')) return 'error';
  if (s.run && s.run.state === 'done') return 'success';
  if (s.run && s.run.gate_open) return 'consent-required';
  if (s.run && s.run.state === 'running') return 'running';
  return 'idle';
}
