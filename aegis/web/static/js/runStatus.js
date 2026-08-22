// runStatus.js - LiveRunPanel: the "AEGIS is doing something" surface for the bound
// session. Derived entirely from the SSE envelope stream via the store `run` slice
// (stage.* / assessment.* / finding.discovered / prompt.*) - no new execution mechanism,
// no polling. Shows: assessment state, current stage, elapsed time, findings discovered,
// a capped activity feed (honest engine/progress lines as they stream), connection
// state, and a consent-required hint when a gate prompt is open.
import { store } from './store.js';
import { esc, STATE_LABELS } from './renderer.js';

const STALL_MS = 60000; // no engine activity for this long while running => stalled

// A running assessment with no engine activity for STALL_MS and no gate awaiting the
// user is a stalled stream. A gate open means the engine is legitimately waiting on the
// user, so that is never "stalled".
export function isStalled(run, now = Date.now()) {
  return !!(run && run.state === 'running' && !run.gate_open
    && run.last_activity_at && (now - run.last_activity_at > STALL_MS));
}

// Deterministic stage order mirrors the bus STAGE_TABLE (spec §3.3); friendly names
// turn the internal stage keys into product-facing labels without a new endpoint.
const STAGES = [
  ['recon', 'Reconnaissance & fingerprinting'],
  ['scan', 'Multi-engine scan'],
  ['deepscan', 'Deep authentication scan'],
  ['attack_path', 'Attack path reasoning'],
  ['risk', 'Risk assessment'],
  ['fix_loop', 'Fix-it loop'],
  ['verification', 'Verification'],
  ['compliance', 'Compliance evidence'],
  ['remediation', 'Remediation'],
  ['summary', 'Summary'],
];

function stageLabel(key) {
  const hit = STAGES.find(([k]) => k === key);
  return hit ? hit[1] : key;
}

function stageProgress(key) {
  if (!key) return null;
  const idx = STAGES.findIndex(([k]) => k === key);
  if (idx < 0) return null;
  return { index: idx + 1, total: STAGES.length };
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fmtElapsed(ms) {
  if (ms == null) return '0s';
  const s = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return m ? `${m}m ${r}s` : `${r}s`;
}

export class LiveRunPanel {
  constructor(container) {
    this.el = container;
    this._timer = null;
    store.subscribe((s) => this._render(s));
    this._render(store.getState());
  }

  _render(state) {
    const run = state.run || {};
    const sid = (state.context || {}).session_id;
    const t = state.transport || {};
    const connected = !!t.connected;
    const reconnecting = !!t.reconnecting;
    this._stallEl = null;
    const host = document.createElement('div');

    if (!sid) {
      host.appendChild(el('div', 'panel-empty',
        'No assessment bound. Start a new assessment to see live progress here.'));
      this._replace(host);
      return;
    }

    const head = el('div', 'inv-head');
    head.appendChild(el('span', 'inv-title', 'Live assessment'));
    const meta = el('span', 'inv-meta');
    meta.appendChild(el('span', `badge run-${run.state || 'idle'}`, STATE_LABELS[run.state] || run.state));
    meta.appendChild(el('span',
      connected ? 'conn on' : (reconnecting ? 'conn rec' : 'conn off'),
      connected ? 'connected' : (reconnecting ? 'reconnecting…' : 'offline')));
    head.appendChild(meta);
    host.appendChild(head);

    const status = el('div', `run-status run-${run.state || 'idle'}`);
    const stageKey = run.stage || null;
    const prog = stageProgress(stageKey);
    const stageText = run.state === 'starting'
      ? 'Waiting for the assessment to report in…'
      : (run.stage_text || (stageKey ? stageLabel(stageKey) : '—'));

    if (prog) {
      const progBar = el('div', 'run-prog-bar');
      const progFill = el('div', 'run-prog-fill');
      progFill.style.width = `${Math.round((prog.index / prog.total) * 100)}%`;
      progBar.appendChild(progFill);
      const progLabel = el('div', 'run-prog-label', `Stage ${prog.index} of ${prog.total} — ${stageText}`);
      status.appendChild(progBar);
      status.appendChild(progLabel);
    } else {
      const row1 = el('div', 'run-row');
      row1.appendChild(el('span', 'run-label', 'stage'));
      row1.appendChild(el('span', 'run-value', esc(stageText)));
      status.appendChild(row1);
    }

    const metaRow = el('div', 'run-meta-row');
    metaRow.appendChild(el('span', 'run-meta-item', `${run.findings || 0} findings`));
    const elapsed = el('span', 'run-meta-item', fmtElapsed(this._elapsedOf(run)));
    elapsed.dataset.elapsed = '1';
    metaRow.appendChild(elapsed);
    status.appendChild(metaRow);
    host.appendChild(status);

    // Stalled vs waiting: a gate awaiting an answer is "waiting for the user" (the
    // consent block below) - that is healthy. A running assessment with no engine
    // activity for STALL_MS is a stalled stream, which is a different, honest warning.
    if (run.state === 'running' && !run.gate_open) {
      const stall = el('div',
        `run-stall${isStalled(run) ? '' : ' hide'}`,
        'No stream activity for over a minute — the connection may have stalled.');
      this._stallEl = stall;
      status.appendChild(stall);
    }

    if (run.state === 'error' || run.state === 'interrupted') {
      const errText = this._lastErrorLine(run);
      const err = el('div', `run-error run-${run.state}`);
      err.appendChild(el('span', 'badge run-error', STATE_LABELS[run.state] || run.state));
      err.appendChild(el('span', 'run-error-text', esc(errText || 'The assessment did not complete. Partial results are preserved.')));
      host.appendChild(err);
    }

    if (run.gate_open) {
      const consent = el('div', 'run-consent');
      consent.appendChild(el('span', 'badge warn', 'waiting for approval'));
      consent.appendChild(el('div', 'run-consent-text',
        'Waiting for your approval — answer the gate prompt in the conversation below.'));
      host.appendChild(consent);
    }

    const feed = el('div', 'run-feed');
    const lines = run.activity || [];
    if (!lines.length) {
      feed.appendChild(el('div', 'panel-empty', 'No activity yet.'));
    } else {
      for (const line of lines.slice(-6)) {
        const row = el('div', `run-line ${line.kind || 'info'}`);
        row.appendChild(el('span', 'run-line-kind', line.kind || 'info'));
        row.appendChild(el('span', 'run-line-text', esc(line.text)));
        feed.appendChild(row);
      }
    }
    host.appendChild(feed);

    this._replace(host);
    this._ensureTimer(run.state);
  }

  _elapsedOf(run) {
    // For completed/failed/interrupted sessions, freeze at last_activity_at (which
    // was set from finished_at during hydration or from the last event during live).
    // For running sessions, tick against Date.now().
    if (!run.started_at) return 0;
    const end = (run.state === 'done' || run.state === 'error' || run.state === 'interrupted')
      ? (run.last_activity_at || run.started_at)
      : Date.now();
    return Math.max(0, end - run.started_at);
  }

  _lastErrorLine(run) {
    const lines = run.activity || [];
    for (let i = lines.length - 1; i >= 0; i--) {
      if (lines[i].kind === 'fail' || lines[i].kind === 'error') return lines[i].text;
    }
    return '';
  }

  _ensureTimer(state) {
    const running = state === 'running';
    if (running && !this._timer) {
      this._timer = setInterval(() => {
        const s = store.getState();
        const run = s.run || {};
        const el_ = this.el.querySelector('[data-elapsed]');
        if (el_) el_.textContent = fmtElapsed(this._elapsedOf(run));
        if (this._stallEl) {
          this._stallEl.className = isStalled(run) ? 'run-stall' : 'run-stall hide';
        }
      }, 1000);
    } else if (!running && this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  }

  _replace(host) {
    this.el.textContent = '';
    this.el.appendChild(host);
  }
}
