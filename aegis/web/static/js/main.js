// main.js - workspace bootstrap. Wires store -> transport -> renderer -> view.
// Pure frontend wiring; no app logic lives here. Runs only when FEATURE_WORKSPACE is on.
import { store, deriveStatus } from './store.js';
import { api } from './api.js';
import { SessionTransport } from './transport.js';
import { renderEnvelope } from './renderer.js';
import { resolveRef, isContextRef } from './refs.js';
import { Sidebar, ContextPanel, ArtifactPanel, AssessmentPanel, Notifications, ReportPanel, DepsPanel } from './panels.js';
import { EvidencePanel } from './evidence.js';
import { GraphPanel } from './graph.js';
import { PlanPanel } from './plan.js';
import { ParticipantsPanel } from './participants.js';
import { RemediationPanel } from './remediation.js';
import { CommandPalette } from './palette.js';
import { AssessmentModal } from './newAssessment.js';
import { LiveRunPanel } from './runStatus.js';
import { Dashboard } from './dashboard.js';
import { ReportHistoryPanel } from './reportHistory.js';

const state = store.getState();
const logEl = document.getElementById('conversation-log');
const completionEl = document.getElementById('completion-summary');
const input = document.getElementById('composer-input');

// Deterministic completion summary: renders above the conversation when a completed
// session is selected. No AI required — uses persisted inventory + hydrated assessment.
function syncCompletionSummary(s) {
  if (!completionEl) return;
  const sid = s.context && s.context.session_id;
  if (!sid) { completionEl.textContent = ''; return; }
  const sessions = s.sessions || [];
  const bound = sessions.find((x) => x.sid === sid);
  if (!bound || bound.state !== 'done') { completionEl.textContent = ''; return; }

  const findings = s.assessment && s.assessment.findings ? s.assessment.findings : [];
  const risk = s.assessment && s.assessment.risk;
  const count = bound.findings || findings.length || 0;

  const wrap = document.createElement('div');

  // Header
  const head = document.createElement('div');
  head.className = 'cs-head';
  head.innerHTML = `<span class="cs-badge">✓ Complete</span><span class="cs-title">Assessment complete</span>`;
  wrap.appendChild(head);

  // Finding count
  const countEl = document.createElement('div');
  countEl.className = 'cs-count';
  countEl.textContent = count === 1 ? '1 finding discovered' : `${count} findings discovered`;
  wrap.appendChild(countEl);

  // Severity breakdown from inventory
  const sev = bound.severity || {};
  const sevOrder = ['critical', 'high', 'medium', 'low', 'info'];
  const sevLabels = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', info: 'Info' };
  const hasSev = sevOrder.some((k) => (sev[k] || 0) > 0);
  if (hasSev) {
    const sevRow = document.createElement('div');
    sevRow.className = 'cs-findings';
    for (const k of sevOrder) {
      if (!sev[k]) continue;
      const row = document.createElement('div');
      row.className = 'cs-finding';
      row.innerHTML = `<span class="sev-chip sev-${k}">${sevLabels[k]}</span><span class="cs-finding-name">${sev[k]} finding${sev[k] === 1 ? '' : 's'}</span>`;
      sevRow.appendChild(row);
    }
    wrap.appendChild(sevRow);
  }

  // Risk
  if (risk != null) {
    const riskEl = document.createElement('div');
    riskEl.className = 'cs-risk';
    riskEl.textContent = `Risk score: ${risk}/100`;
    wrap.appendChild(riskEl);
  }

  // Actions
  const actions = document.createElement('div');
  actions.className = 'cs-actions';
  const viewFindingsBtn = document.createElement('button');
  viewFindingsBtn.className = 'btn small';
  viewFindingsBtn.textContent = 'Review findings';
  viewFindingsBtn.onclick = () => store.set('view.id', 'findings');
  actions.appendChild(viewFindingsBtn);
  if (bound.report) {
    const reportBtn = document.createElement('button');
    reportBtn.className = 'btn small ghost';
    reportBtn.textContent = 'View report';
    reportBtn.onclick = () => store.set('view.id', 'report');
    actions.appendChild(reportBtn);
  }
  wrap.appendChild(actions);

  completionEl.textContent = '';
  completionEl.appendChild(wrap);
}
store.subscribe(syncCompletionSummary);

// Slice 3: session selection is the single hydrate path. `selectSession` validates the
// sid against the real backend (the inventory is deduped one-per-target, so a run may
// be absent from the list yet still live on disk), rebinds context, and re-runs the
// full refresh so stream + investigation + plan + remediation + reports follow the
// chosen session. It never creates a duplicate session - selection is read-only.
async function selectSession(sid, { goAssessment = true } = {}) {
  if (!sid) return;
  const st = store.getState();
  if (st.context.session_id === sid) {
    if (goAssessment) store.set('view.id', 'assessment');
    return;
  }
  store.set('context.session_error', null);
  try {
    await api.events(sid);          // existence probe; 404 -> honest empty/error state
  } catch (e) {
    if (transport) { transport.close(); transport = null; }
    store.resetRun();
    store.set('context.session_id', null);
    store.set('context.session_error',
      `Session ${sid} is no longer available — it may have been pruned from the workspace.`);
    syncUrl(null);
    syncStatus();
    return;
  }
  store.resetRun();
  store.set('context.session_id', sid);
  if (goAssessment) store.set('view.id', 'assessment');
  syncUrl(sid);
  await refresh({ preserveSid: sid });
}

// Exported for the Slice 3 DOM-stub harness: this is the exact user path when a history
// row or sidebar session is opened, so the harness drives the real journey (validate ->
// hydrate -> URL) instead of re-implementing it. No runtime behavior change.
export { selectSession };

// ?sid= survives a refresh: the selected session is re-applied after bootstrap so a
// reload lands on the same assessment instead of silently falling back to the latest.
function syncUrl(sid) {
  try {
    const u = new URL(window.location.href);
    if (sid) u.searchParams.set('sid', sid); else u.searchParams.delete('sid');
    if (u.href !== window.location.href) window.history.replaceState({}, '', u);
  } catch (e) { /* non-browser harness: no URL host */ }
}

const assessmentModal = new AssessmentModal(document.getElementById('assessment-modal'), {
  onCreate: async (target) => {
    try {
      const created = await api.createSession(target);
      if (!created || !created.sid) throw new Error('no session was returned');
      store.resetRun();
      store.set('context.session_id', created.sid);
      store.set('context.asset', created.target || target);
      store.set('context.session_error', null);
      document.getElementById('target-chip').textContent = created.target || target;
      store.set('view.id', 'assessment');
      syncUrl(created.sid);
      // preserveSid guards against a resolver race where the brand-new session is not
      // yet the "latest" the /api/context resolver reports back.
      await refresh({ preserveSid: created.sid });
      // Honest starting phase: refresh() reset the run slice and opened the stream, but
      // if no progress envelope has landed yet the session is bound and waiting to report
      // in - say so, rather than implying nothing is happening. The first stage/assessment
      // envelope moves it to `running`; a replay that already streamed wins.
      if (!store.getState().run.state || store.getState().run.state === 'idle') {
        store.patch('run', { state: 'starting', started_at: Date.now() });
      }
      if (created.reused) {
        store.notify({ kind: 'warn', message: `An assessment for ${created.target} is already running — continuing that session.` });
      } else {
        store.notify(`Assessment started for ${created.target}.`);
      }
      return created;
    } catch (e) {
      store.notify({ kind: 'error', message: `Could not start the assessment: ${e.message}` });
      throw e;
    }
  },
});

const sessionPanel = new Sidebar(document.getElementById('sidebar-sessions'), {
  onSelect: async (sid) => {
    await selectSession(sid, { goAssessment: false });
  },
  onNew: () => { assessmentModal.open(); },
});

const dashboardEl = document.getElementById('dashboard');
const dashboard = dashboardEl && new Dashboard(dashboardEl, {
  onNew: (url) => {
    if (url) {
      assessmentModal.open();
      setTimeout(() => {
        const input = document.getElementById('am-target');
        if (input) { input.value = url; input.dispatchEvent(new Event('input')); }
      }, 50);
    } else {
      assessmentModal.open();
    }
  },
  onSelectSession: (sid) => { selectSession(sid); },
  onRetry: () => boot(),
  onSuggest: (prompt) => { submit(prompt); },
});

// Slice 3 view system. The nav bar owns which main-column surface is visible:
// Dashboard / Current Assessment / Findings / Remediation / Report. When no session is
// bound there is nothing to navigate between - the dashboard owns the column and the
// nav is hidden. The active button tracks `store.view.id` (clean active state); a
// refresh never resets it because the slice survives and `?sid=` re-applies the session.
const VIEW_IDS = ['dashboard', 'assessment', 'findings', 'remediation', 'report'];

function setVisible(el, on) {
  if (el) el.style.display = on ? '' : 'none';
}

function syncViewNav(state) {
  const nav = document.getElementById('view-nav');
  if (!nav) return;
  const bound = !!state.context.session_id;
  setVisible(nav, bound && state.app.booted);
  const view = bound ? (state.view && state.view.id) || 'assessment' : 'dashboard';
  nav.querySelectorAll('.view-nav-btn').forEach((b) => {
    // Slice 4: a nav item for a feature whose flag is off is hidden, never a dead
    // destination - mirrors the rail panel that main.js hides off-flag.
    if (b.dataset.view === 'remediation') {
      setVisible(b, !!(state.features && state.features.remediate));
    }
    b.classList.toggle('active', b.dataset.view === view);
  });
}

function syncMainColumn(state) {
  const bound = !!state.context.session_id;
  const hasLog = logEl && logEl.children.length > 0;
  const view = bound ? (state.view && state.view.id) || 'assessment'
    : hasLog ? 'assessment' : 'dashboard';
  setVisible(document.getElementById('dashboard'), view === 'dashboard');
  setVisible(document.getElementById('conversation-section'), view === 'assessment');
  setVisible(document.getElementById('view-findings'), view === 'findings');
  setVisible(document.getElementById('view-remediation'), view === 'remediation');
  setVisible(document.getElementById('view-report'), view === 'report');
}

document.querySelectorAll('.view-nav-btn').forEach((b) => {
  b.onclick = () => store.set('view.id', b.dataset.view);
});

// The landing dashboard owns the main column until a session is bound; the nav then
// takes over. Both are children of the same flex row.
store.subscribe((s) => {
  syncViewNav(s);
  syncMainColumn(s);
});

const depsPanel = document.getElementById('deps-panel') && new DepsPanel(
  document.getElementById('deps-panel'));

const liveRunPanel = document.getElementById('run-panel') && new LiveRunPanel(
  document.getElementById('run-panel'));

// Reports: the directory inventory is refreshed on every session refresh and after a
// generation, so the report-history panel always shows the current set.
async function refreshReports() {
  try {
    store.set('reports', (await api.reports()) || []);
  } catch (e) {
    store.notify({ kind: 'error', message: `Report history failed: ${e.message}` });
  }
}

const generateReportAction = async () => {
  const sid = store.getState().context.session_id;
  if (!sid) throw new Error('No assessment is bound.');
  try {
    const r = await api.generateReport(sid, 'pdf');
    store.notify('Security report generated.');
    refreshReports();
    return r;
  } catch (e) {
    store.notify({ kind: 'error', message: `Report generation failed: ${e.message}` });
    throw e;
  }
};

const reportPanel = document.getElementById('report-panel') && new ReportPanel(
  document.getElementById('report-panel'),
  { onGenerate: generateReportAction });

// Report view: the current session's report plus the full report history.
const reportViewPanel = document.getElementById('view-report-panel') && new ReportPanel(
  document.getElementById('view-report-panel'),
  { onGenerate: generateReportAction });

const reportHistoryPanel = document.getElementById('view-report-history') && new ReportHistoryPanel(
  document.getElementById('view-report-history'),
  { onOpenSession: (sid) => selectSession(sid) });

const contextPanel = new ContextPanel(document.getElementById('context-panel'), {
  onMode: (modeId) => { store.set('mode.active_mode', modeId); },
});

const artifactPanel = new ArtifactPanel(document.getElementById('artifact-panel'), {
  onOpen: (manifest) => { store.notify(`Open ${manifest.title}`); },
});
// P1: Artifacts are accessed through the active assessment, not the global sidebar.
const artifactWrap = document.getElementById('sidebar-foot');
if (artifactWrap) artifactWrap.style.display = 'none';

const assessmentPanel = new AssessmentPanel(document.getElementById('assessment-panel'), {
  onSelectFinding: (i) => store.set('selection.finding_index', i),
  onFix: () => runCommand('/fix'),
  onVerify: () => runCommand('/verify'),
  onPlan: () => runCommand('/plan'),
  onExplain: () => runCommand('/explain'),
});

// Findings view (main column): a second AssessmentPanel instance renders the same store
// slice, so the rail overview and the full-page destination never disagree.
const findingsViewPanel = document.getElementById('view-findings-panel') && new AssessmentPanel(
  document.getElementById('view-findings-panel'),
  {
    onSelectFinding: (i) => store.set('selection.finding_index', i),
    onFix: () => runCommand('/fix'),
    onVerify: () => runCommand('/verify'),
    onPlan: () => runCommand('/plan'),
    onExplain: () => runCommand('/explain'),
  });

const evidencePanel = new EvidencePanel(document.getElementById('evidence-panel'), {
  onSelectRecord: (id) => store.set('selection.evid_id', id),
  onExplainRecord: (findingIndex) => submit(`/explain ${findingIndex}`),
});

const graphPanel = new GraphPanel(document.getElementById('graph-panel'), {
  onSelectNode: (id) => store.set('selection.node_id', id),
  onRederive: async () => {
    const sid = store.getState().context.session_id;
    if (!sid) return;
    store.patch('graph', { state: 'updating' });
    try {
      await api.rederive(sid);
      await refreshInvestigation(sid);
      store.notify('Attack graph re-derived');
    } catch (e) {
      store.notify({ kind: 'error', message: `Re-derive failed: ${e.message}` });
    }
  },
});

// CR4: PlanPanel is instantiated only when FEATURE_PLAN is on (main.js boot guard below),
// mirroring the investigate gate. Decisions ride the authorization-only endpoints; a
// step approve offers consent for the step the runner is actually awaiting.
const planPanel = document.getElementById('plan-panel') && new PlanPanel(
  document.getElementById('plan-panel'),
  {
    onDecide: async (pid, decision, autopilot) => {
      try { await api.planDecision(pid, decision, autopilot); }
      catch (e) { store.notify({ kind: 'error', message: `Plan ${decision} failed: ${e.message}` }); }
    },
    onStepDecide: async (pid, index, decision) => {
      try { await api.planStepDecision(pid, index, decision); }
      catch (e) { store.notify({ kind: 'error', message: `Step ${decision} failed: ${e.message}` }); }
    },
    onRestart: async (pid) => {
      try {
        await api.planRestart(pid);
        store.notify('Fresh plan proposed — review and re-consent.');
      } catch (e) { store.notify({ kind: 'error', message: `Re-proposal failed: ${e.message}` }); }
    },
  });

// CR4-B: ParticipantsPanel renders only when FEATURE_AGENTS is on (refresh() gates the
// container below); delegation rides the authorization-only /delegate endpoint. The panel
// re-renders only on registry/session changes, so an open delegate form is preserved.
const participantsPanel = document.getElementById('participants-panel') && new ParticipantsPanel(
  document.getElementById('participants-panel'),
  {
    onDelegate: async (pid, sid, message, capability) => {
      try {
        const r = await api.delegate(pid, sid, message, capability);
        store.notify(`Delegated to ${r.participant} — ${r.capability}${r.queued ? ' (queued)' : ''}`);
      } catch (e) { store.notify({ kind: 'error', message: `Delegation failed: ${e.message}` }); }
    },
  });

// CR4-C: RemediationPanel is render-only (contract D7) — it subscribes to the
// `store.remediation` slice that main.js derives from the `remediation_board` /
// `verification_certificate` artifacts after every fix/verify turn. It offers no
// controls and no local writes; all transitions come from the /fix and /verify turns.
const remediationPanel = document.getElementById('remediation-panel') && new RemediationPanel(
  document.getElementById('remediation-panel'));

// Remediation view (main column): render-only, same subscription model as the rail.
const remediationViewPanel = document.getElementById('view-remediation-panel') && new RemediationPanel(
  document.getElementById('view-remediation-panel'));

new Notifications(document.getElementById('notifications'));

const palette = new CommandPalette({
  capabilities: state.capabilities || [],
  run: (label) => submit(label),
});

// --- transport ---
let transport = null;

// New assessment opens the target-capture modal (P0); the old decorative button that
// posted with no target is gone.
document.getElementById('new-session').onclick = () => assessmentModal.open();
document.getElementById('palette-btn').onclick = () => palette.toggle();

// Connection pill in the topbar follows the transport slice, and says the truth about
// an automatic retry: connected / reconnecting… / offline. `reconnecting` is set by the
// transport itself (EventSource is in CONNECTING) so the pill never claims connected
// while the stream is down.
store.subscribe((s) => {
  const dot = document.getElementById('conn-dot');
  if (!dot) return;
  const t = s.transport || {};
  const label = t.connected ? 'connected' : (t.reconnecting ? 'reconnecting…' : 'offline');
  const cls = t.connected ? 'on' : (t.reconnecting ? 'rec' : 'off');
  dot.textContent = label;
  dot.className = `conn ${cls}`;
});

// Composer Send is disabled while a turn/command is in flight so a busy action can
// never double-submit a duplicate turn (composer turns and Fix/Verify/Explain share
// the threaded worker through /turn).
store.subscribe((s) => {
  const btn = document.getElementById('composer-send');
  if (!btn) return;
  const busy = !!(s.app && s.app.busy);
  btn.disabled = busy;
  btn.title = busy ? 'An action is already running' : '';
});

// P1 application status: one derived status drives the shell (loading/unauthorized/
// not-configured/empty/consent-required/running/success/error/idle). Re-computed after
// every refresh and after every SSE envelope so panels and the dashboard stay in sync.
function syncStatus() {
  store.set('app.status', deriveStatus(store.getState()));
}

async function refresh({ preserveSid } = {}) {
  const [health, capabilities, context, sessions, artifacts, deps] = await Promise.all([
    api.health(), api.capabilities(), api.context(), api.sessions(), api.artifacts(),
    api.healthDeps(),
  ]);
  store.set('transport.connected', health && health.status === 'ok');
  store.set('features', {
    sse: !!(health.features && health.features.sse),
    workspace: !!(health.features && health.features.workspace),
    investigate: !!(health.features && health.features.investigate),
    plan: !!(health.features && health.features.plan),
    agents: !!(health.features && health.features.agents),
    remediate: !!(health.features && health.features.remediate),
  });
  store.setApp({ deps, booted: true, error: null });
  syncStatus();
  store.set('capabilities', capabilities);
  store.set('sessions', sessions.sessions || sessions || []);
  store.set('artifacts', artifacts.manifests || artifacts || []);
  // Reports are a global inventory; a refresh re-syncs them without blocking the rest
  // of the shell (a transient listing failure must not take the whole refresh down).
  refreshReports();
  // The resolver answers "which session does the workspace context point at" (latest
  // wins). A selected older session is deliberately chosen, so `preserveSid` keeps the
  // choice through the refresh instead of letting the resolver clobber it - this is how
  // opening a history session (and a reload restoring ?sid=) survives a refresh.
  const resolved = context.context?.session_id || context.session_id || null;
  const sid = preserveSid || resolved;
  store.set('context', {
    asset: context.context?.asset || null,
    session_id: sid,
    thread: context.thread || 'greeting',
    defaults: context.defaults || {},
    pins: context.pins || {},
    execution: context.execution || null,
    modes: context.modes || [],
    // Honest session-selection errors survive a refresh: they describe the previously
    // requested sid, not the resolver's latest.
    session_error: store.getState().context.session_error,
  });
  store.set('mode', { modes: context.modes || [], active_mode: null });

  const bound = (store.getState().sessions || []).find((x) => x.sid === sid);
  document.getElementById('target-chip').textContent =
    bound ? bound.target : (context.context?.asset || 'no target bound');
  if (bound) store.set('context.asset', bound.target);
  if (sid && (!transport || transport.sid !== sid)) {
    if (transport) transport.close();
    store.resetRun();
    // Seed transient state from persisted inventory so all panels show consistent
    // summary data immediately (finding count, status). SSE replay enriches with
    // actual finding objects, evidence, graph, etc.
    if (bound) store.hydrateSessionSummary(bound);
    transport = new SessionTransport(sid, onEnvelope, onError,
      (patch) => store.set('transport', { ...store.getState().transport, ...patch }));
    transport.open();
  }
  if (sid && health.features?.investigate) {
    await refreshInvestigation(sid).catch((e) => {
      store.notify({ kind: 'error', message: `Investigation data failed: ${e.message}` });
    });
  }
  if (sid && health.features?.plan && planPanel) {
    await refreshPlan(sid).catch((e) => {
      store.notify({ kind: 'error', message: `Plan data failed: ${e.message}` });
    });
  }
  // CR4-B: no participant UI when FEATURE_AGENTS is off — the container is hidden and
  // the registry is never fetched (the endpoint 404s off-flag, P-A16).
  const agentsOn = !!health.features?.agents;
  const participantsWrap = document.getElementById('participants-panel-wrap');
  if (participantsWrap) participantsWrap.style.display = agentsOn ? '' : 'none';
  if (agentsOn && participantsPanel) {
    await refreshParticipants().catch((e) => {
      store.notify({ kind: 'error', message: `Participants failed: ${e.message}` });
    });
  }
  // CR4-C: no remediation UI when FEATURE_REMEDIATE is off — the container is hidden
  // and the slice is never populated (contract §13; flag-off leaves the workspace
  // byte-identical). Board + certificate are render-only derivations of the artifact
  // pipeline; no board endpoint exists (D7).
  const remediateOn = !!health.features?.remediate;
  const remediationWrap = document.getElementById('remediation-panel-wrap');
  if (remediationWrap) remediationWrap.style.display = remediateOn ? '' : 'none';
  if (remediateOn && remediationPanel && sid) {
    await refreshRemediation(sid).catch((e) => {
      store.notify({ kind: 'error', message: `Remediation board failed: ${e.message}` });
    });
  }
}

async function refreshInvestigation(sid) {
  const [evidence, graph] = await Promise.all([api.evidence(sid), api.graph(sid)]);
  store.setEvidence(evidence);
  store.setGraph(graph);
}

async function refreshPlan(sid) {
  const resp = await api.plan(sid);
  store.setPlan({ plan: resp.plan, stale: (resp.plan && resp.plan.freshness)
    ? resp.plan.freshness.stale : false });
}

async function refreshParticipants() {
  const resp = await api.participants();
  store.setParticipants(resp);
}

// CR4-C: derive the render-only remediation slice from the artifact pipeline. The
// board is the latest `remediation_board` manifest + payload for the session; the
// certificate is the latest `verification_certificate`. Manifest freshness comes from
// the REST snapshot (the same list ArtifactPanel renders), so the board and artifact
// list can never disagree about which version is current.
async function refreshRemediation(sid) {
  const arts = await api.artifacts();
  const manifests = arts.manifests || arts || [];
  store.set('artifacts', manifests);
  const sessionArts = manifests.filter((a) => a.sid === sid);
  const latest = (type) => sessionArts.filter((a) => a.type === type)[0] || null;
  const boardManifest = latest('remediation_board');
  const certManifest = latest('verification_certificate');
  const fixPlanManifest = latest('fix_plan');
  const [board, certificate, fixPlan] = await Promise.all([
    boardManifest ? api.artifact(boardManifest.id) : null,
    certManifest ? api.artifact(certManifest.id) : null,
    fixPlanManifest ? api.artifact(fixPlanManifest.id) : null,
  ]);
  store.setRemediation({ board, certificate });
  store.set('remediation.fixPlan', fixPlan || []);
}

function onEnvelope(env) {
  store.dispatch(env);
  syncStatus();
  // CR4-C: when a fix/verify turn lands with a remediation artifact, re-derive the
  // board + certificate from the artifact pipeline so the panel tracks the turn without
  // any board endpoint (render-only derivation, D7). Inert off-flag: such artifacts only
  // exist when FEATURE_REMEDIATE is on.
  if (env.type === 'ai.response') {
    const refs = (env.payload && env.payload.artifacts) || [];
    const hit = refs.some((r) => /(remediation_board|verification_certificate|fix_plan)/.test(r || ''));
    if (hit) {
      const sid = store.getState().context.session_id;
      if (sid && remediationPanel) {
        refreshRemediation(sid).catch((e) => {
          store.notify({ kind: 'error', message: `Remediation board failed: ${e.message}` });
        });
      }
    }
  }
  const node = renderEnvelope(env, {
    onSelectFinding: (i) => store.set('selection.finding_index', i),
    onAnswer: async (value, e) => {
      // The bus projects each prompt event once from the reader's cursor; answering
      // mutates the event in place at an index the live stream has already consumed,
      // so `prompt.answered` is only visible on replay. On a successful POST the gate
      // is genuinely closed - close it locally so the live UI never sticks on
      // consent-required / disabled actions.
      try {
        await api.answer(store.getState().context.session_id, value);
        store.patch('run', { gate_open: false });
      } catch (err) {
        store.notify({ kind: 'error', message: `Gate answer failed: ${err.message}` });
      }
    },
    refInfo: (ref) => refInfo(ref),
    onSelectRef: (ref, info) => onSelectRef(ref, info),
    artifactFor: (ref) => artifactFor(ref),
    latestArtifact: () => store.getState().artifacts?.[0] || null,
    onOpenArtifact: (manifest) => { store.notify(`Open ${manifest.title}`); },
  });
  if (node) logEl.appendChild(node);
  logEl.scrollTop = logEl.scrollHeight;
  if (env.type === 'session.closed' && transport) transport.close();
}

// CR3 deep-link resolution (§7): resolve a layer ref against the live store and restore
// the exact investigation context. A session/asset/artifact ref renders inert; a
// structurally valid id that no longer exists fails honestly - it is never silently
// re-routed to something else.
function refInfo(ref) {
  if (isContextRef(ref)) return null;          // valid layer ref, not a deep link
  return resolveRef(store.getState(), ref);
}

function onSelectRef(ref, info) {
  if (!info || !info.present) {
    const reason = info && info.reason ? info.reason : 'reference cannot be resolved';
    store.notify({ kind: 'warn', message: `${ref} — ${reason}` });
    return;
  }
  store.patch('selection', { ...store.getState().selection, ...info.select });
}

// CR3 §7 deep-link restore: read the winning anchor from the address bar after the
// bootstrap refresh has populated the investigation projections, then apply the exact
// selection. `?node=`/`?evid=`/`?finding=` imply Investigate mode (§7.4). A structurally
// valid id that no longer exists is reported honestly — never silently re-routed (§7.5).
function applyDeepLink() {
  const params = new URLSearchParams(window.location.search);
  const node = params.get('node');
  const evid = params.get('evid');
  const finding = params.get('finding');
  if (!(node || evid || finding)) return;
  const state = store.getState();
  const sid = state.context.session_id;
  if (!sid) return;
  const ref = node || evid || `finding:${sid}:${finding}`;
  let attempts = 0;
  const tryApply = () => {
    const current = store.getState();
    const info = resolveRef(current, ref);
    if (info && info.present) {
      store.set('mode.active_mode', 'investigate');
      store.patch('selection', { ...current.selection, ...info.select });
      return;
    }
    // A finding deep link can arrive before the SSE replay populates the findings
    // assessment (graph/evidence are REST-backed and awaited; findings stream in).
    // Retry briefly so a present ref is restored exactly, never silently re-routed.
    if (++attempts <= 40 && info && info.kind === 'finding') {
      setTimeout(tryApply, 200);
      return;
    }
    store.notify({ kind: 'warn',
      message: `${ref} — ${(info && info.reason) || 'no longer present in the latest projection'}` });
  };
  tryApply();
}

function onError(message) {
  // Distinguish connection lifecycle (expected) from actual errors. A completed
  // session reconnecting is not an error and should not produce a red toast that
  // could be confused with assessment failure.
  const isConnection = /disconnect|reconnect|Event stream disconnected/i.test(message || '');
  const kind = isConnection ? 'info' : 'error';
  store.notify({ kind, message: message || 'Event stream error' });
}

function artifactFor(ref) {
  const m = /^artifact:([^:]+):([^:]+)(?::([^:]+))?$/.exec(ref || '');
  if (!m) return null;
  const sid = m[1], type = m[2], ver = m[3];
  const list = store.getState().artifacts || [];
  return list.find((a) => a.sid === sid && a.type === type && (!ver || a.version === ver)) || null;
}

// --- composer ---
// Single choke point, per CR2 §5.6: no bound session (greeting) or a slash command goes
// through /api/intent, which classifies and can CREATE a session (e.g. scan intent).
// A bound session with natural language goes through /turn for the threaded worker.
// After any intent that may create/bind a session, re-resolve context so the stream opens.
async function submit(raw) {
  const text = (raw || input.value).trim();
  if (!text) return;
  if (store.getState().app && store.getState().app.busy) {
    store.notify({ kind: 'warn', message: 'An action is already running — wait for it to finish.' });
    return;
  }
  const sid = store.getState().context.session_id;
  const cmd = /^\//.test(text);
  const route = cmd || !sid ? () => api.intent(text, sid) : () => api.turn(sid, text);
  try {
    const resp = await route();
    input.value = '';
    if (resp && resp.reply && !resp.queued) {
      renderTransientExchange(text, resp.reply);
    }
    if (!cmd || !sid) await refresh();
  } catch (e) {
    markAuthError(e);
    store.notify({ kind: 'error', message: `Request failed: ${e.message}` });
  }
}

function renderTransientExchange(userText, replyPayload) {
  const userEnv = { type: 'user.message', payload: { text: userText } };
  const userNode = renderEnvelope(userEnv);
  if (userNode) { logEl.appendChild(userNode); }
  const aiEnv = { type: 'ai.response', payload: replyPayload };
  const aiNode = renderEnvelope(aiEnv, {
    onSelectFinding: (i) => store.set('selection.finding_index', i),
  });
  if (aiNode) { logEl.appendChild(aiNode); }
  logEl.scrollTop = logEl.scrollHeight;
  if (!store.getState().context.session_id) {
    store.set('view.id', 'assessment');
  }
}

// P0: the Fix / Verify / Plan buttons ride the threaded worker with the selected
// finding pinned via `finding_index` (additive /turn field, default null = whole-session
// review as before). After the turn, re-resolve context and re-derive the remediation
// slice from the artifact pipeline so board/certificate/fix plan track the turn.
async function runCommand(cmd) {
  const sid = store.getState().context.session_id;
  if (!sid) return;
  const finding = store.getState().selection.finding_index;
  const intent = { '/fix': 'fix', '/verify': 'verify', '/plan': 'plan', '/explain': 'explain' }[cmd] || '';
  const label = { '/fix': 'Fix', '/verify': 'Verify', '/plan': 'Plan', '/explain': 'Explain' }[cmd] || cmd;
  store.setApp({ busy: true });
  try {
    await api.turn(sid, cmd, intent, {}, Number.isInteger(finding) ? finding : null);
    // The turn is accepted and now streams asynchronously through the event bus; the
    // live assessment panel reports its real progress. Say it was requested, never
    // that it finished.
    store.notify({ kind: 'ok', message: `${label} turn requested — watch the live assessment.` });
    await refresh();
    const st = store.getState();
    if (st.context.session_id && st.features.remediate && remediationPanel) {
      await refreshRemediation(st.context.session_id).catch(() => {});
    }
  } catch (e) {
    markAuthError(e);
    store.notify({ kind: 'error', message: `${cmd} failed: ${e.message}` });
  } finally {
    store.setApp({ busy: false });
  }
}

// 401/403 anywhere flips the shell into `unauthorized` so the UI says so instead of
// repeating per-call failures. Anything else stays a normal surfaced error.
function markAuthError(e) {
  if (e && (e.status === 401 || e.status === 403)) {
    store.setApp({ error: 'unauthorized' });
    syncStatus();
  }
}

// Composer: auto-resize textarea, shift+Enter for newline
input.addEventListener('input', () => {
  input.style.height = 'auto';
  input.style.height = Math.min(input.scrollHeight, 160) + 'px';
});

document.getElementById('composer-send').onclick = () => submit();
input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); }
});
document.getElementById('composer-stop').onclick = () => {
  const sid = store.getState().context.session_id;
  if (sid) api.stop(sid).catch((e) => store.notify({ kind: 'error', message: `Stop failed: ${e.message}` }));
};

// Session search filter
const sessSearch = document.getElementById('sess-search');
if (sessSearch) {
  sessSearch.addEventListener('input', () => {
    const q = sessSearch.value.toLowerCase();
    const items = document.querySelectorAll('#sidebar-sessions .sess');
    items.forEach((item) => {
      const text = (item.textContent || '').toLowerCase();
      item.style.display = text.includes(q) ? '' : 'none';
    });
  });
}

// --- global keys ---
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); palette.toggle(); }
  if (e.key === 'Escape') palette.close();
});

// --- boot ---
// Shared by the initial load and the dashboard Retry button. A non-auth bootstrap
// failure flips the shell into the honest `backend` status (deriveStatus) instead of
// leaving the UI stuck on `loading` forever; the dashboard then offers Retry.
async function boot() {
  try {
    await refresh();
    // Slice 3 refresh resilience: a reload keeps the selected session (via ?sid=) and
    // lands back on it instead of silently dropping to the resolver's latest. Without
    // an explicit sid, a bound session (restored by /api/context) opens its assessment.
    const urlSid = new URLSearchParams(window.location.search).get('sid');
    const current = store.getState().context.session_id;
    if (urlSid) {
      if (current !== urlSid) await selectSession(urlSid);
      store.set('view.id', 'assessment');
    } else if (current) {
      store.set('view.id', 'assessment');
    }
    applyDeepLink();
  } catch (e) {
    if (e && (e.status === 401 || e.status === 403)) {
      store.setApp({ error: 'unauthorized' });
      syncStatus();
    } else {
      store.setApp({ booted: true, error: 'backend' });
      syncStatus();
    }
    store.notify({ kind: 'error', message: `Bootstrap failed: ${e.message}` });
  }
}

store.notify('Workspace online');
boot();
