// panels.js - shell view components: Sidebar, ContextPanel, ArtifactPanel,
// AssessmentPanel, Notifications. Each is a thin subscriber of the store: it renders
// a slice and re-renders when that slice changes. No component owns truth.
import { store } from './store.js';
import { esc, STATE_LABELS } from './renderer.js';
import { api } from './api.js';

function empty(text) {
  const d = document.createElement('div');
  d.className = 'panel-empty';
  d.textContent = text;
  return d;
}

const SEV_ORDER = ['critical', 'high', 'medium', 'low', 'info'];
const SEV_LABELS = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', info: 'Info' };

function sevClass(sev) {
  return SEV_ORDER.includes(sev) ? sev : 'info';
}

function sevCounts(findings) {
  const counts = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
  for (const f of findings || []) {
    const k = sevClass(f.severity);
    counts[k] = (counts[k] || 0) + 1;
  }
  return counts;
}

// ---- Sidebar: sessions + model + auto-approve ----
export class Sidebar {
  constructor(container, { onSelect, onNew, onToggleAuto }) {
    this.el = container;
    this.onSelect = onSelect || (() => {});
    this.onNew = onNew || (() => {});
    this.onToggleAuto = onToggleAuto || (() => {});
    this.sessions = [];
    store.subscribe((s) => this._render(s));
  }

  setSessions(list) { this.sessions = list || []; }

  _render(state) {
    const list = state.sessions || [];
    const selectedSid = state.context?.session_id;
    const html = list.length
      ? list.map((s) => {
          const active = s.sid === selectedSid ? ' active' : '';
          // The backend persists a stopped scan as `done` (driver state on the
          // StopRequested path), but the SSE stream already told us `interrupted`.
          // Prefer the honest live state for the bound session so the dot never lies.
          const live = (s.sid === selectedSid && state.run && state.run.state === 'interrupted')
            ? 'interrupted' : s.state;
          const riskText = s.risk != null ? ` · risk ${s.risk}` : '';
          return `<button class="sess${active}" data-sid="${esc(s.sid)}">
            <span class="dot ${esc(live)}"></span>
            <span class="t"><span class="url">${esc(s.target)}</span>
            <span class="meta">${esc(STATE_LABELS[live] || live)}${riskText} · ${s.findings} findings</span></span>
            <span class="count">${esc(sevCount(s.severity))}</span></button>`;
        }).join('')
      : '<div class="panel-empty">No assessments yet</div>';
    this.el.innerHTML = html;
    this.el.querySelectorAll('.sess').forEach((b) => {
      b.onclick = () => this.onSelect(b.dataset.sid);
    });
  }
}

function sevCount(sev) {
  const out = [];
  for (const k of ['critical', 'high', 'medium', 'low']) {
    if (sev && sev[k]) out.push(`${sev[k]}${k[0]}`);
  }
  return out.join(' ');
}

// ---- ContextPanel: thread state, asset, execution, modes ----
export class ContextPanel {
  constructor(container, { onMode, onSetPrefs }) {
    this.el = container;
    this.onMode = onMode || (() => {});
    this.onSetPrefs = onSetPrefs || (() => {});
    store.subscribe((s) => this._render(s));
  }

  _render(state) {
    const ctx = state.context;
    const host = document.createElement('div');
    host.innerHTML = `<div class="panel-block">
        <div class="panel-label">Thread</div>
        <div class="thread-pill">${esc(ctx.thread || 'greeting')}</div>
      </div>`;
    const asset = host.querySelector('.panel-block').cloneNode(true);
    asset.innerHTML = `<div class="panel-label">Target</div>
      <div class="mono" title="${esc(ctx.asset || '')}">${esc(ctx.asset || 'no bound target')}</div>`;
    host.appendChild(asset);

    const exec = host.querySelector('.panel-block').cloneNode(true);
    const execState = ctx.execution
      ? `${STATE_LABELS[ctx.execution.state] || ctx.execution.state}${ctx.execution.cancel_reason ? ' (stop requested)' : ''}` : 'none';
    exec.innerHTML = `<div class="panel-label">Execution</div>
      <div class="mono">${esc(execState)}</div>`;
    host.appendChild(exec);

    const modesBlock = host.querySelector('.panel-block').cloneNode(true);
    const modes = (state.mode.modes || []).length
      ? state.mode.modes.map((m) =>
          `<button class="mode-chip${m.active ? ' active' : ''}" data-mode="${esc(m.id)}">${esc(m.label)}</button>`).join('')
      : '<div class="panel-empty">No modes yet</div>';
    modesBlock.innerHTML = `<div class="panel-label">Modes</div><div class="mode-row">${modes}</div>`;
    host.appendChild(modesBlock);

    const defaultsBlock = host.querySelector('.panel-block').cloneNode(true);
    const defaults = ctx.defaults || {};
    defaultsBlock.innerHTML = `<div class="panel-label">Defaults</div>
      <div class="mono">format: ${esc(defaults.format || 'pdf')} · autopilot: ${defaults.autopilot ? 'on' : 'off'}</div>`;
    host.appendChild(defaultsBlock);

    this.el.textContent = '';
    this.el.appendChild(host);
    this.el.querySelectorAll('.mode-chip').forEach((b) => {
      b.onclick = () => this.onMode(b.dataset.mode);
    });
  }
}

// ---- ArtifactPanel: self-describing manifests ----
export class ArtifactPanel {
  constructor(container, { onOpen }) {
    this.el = container;
    this.onOpen = onOpen || (() => {});
    store.subscribe((s) => this._render(s));
  }

  _render(state) {
    const artifacts = state.artifacts || [];
    if (!artifacts.length) { this.el.textContent = ''; this.el.appendChild(empty('No artifacts yet')); return; }
    const wrap = document.createElement('div');
    wrap.className = 'artifact-list';
    for (const a of artifacts.slice(0, 8)) {
      const card = document.createElement('button');
      card.className = 'artifact-item';
      card.innerHTML = `<span class="ai-title">${esc(a.title || a.type)}</span>
        <span class="ai-type">${esc(a.type)} · v${a.version}</span>
        ${a.summary ? `<span class="ai-summary">${esc(a.summary)}</span>` : ''}`;
      card.onclick = () => this.onOpen(a);
      wrap.appendChild(card);
    }
    this.el.textContent = '';
    this.el.appendChild(wrap);
  }
}

// ---- AssessmentPanel: findings + risk + finding detail + remediation actions ----
export class AssessmentPanel {
  constructor(container, { onSelectFinding, onFix, onVerify, onPlan, onExplain, onReport } = {}) {
    this.el = container;
    this.onSelectFinding = onSelectFinding || (() => {});
    this.onFix = onFix || (() => {});
    this.onVerify = onVerify || (() => {});
    this.onPlan = onPlan || (() => {});
    this.onExplain = onExplain || (() => {});
    this.onReport = onReport || (() => {});
    this._findings = [];
    this._risk = null;
    store.subscribe((s) => {
      this._findings = s.assessment.findings || [];
      this._risk = s.assessment.risk || null;
      this._selected = s.selection.finding_index;
      this._sid = (s.context || {}).session_id || null;
      this._features = s.features || {};
      this._board = (s.remediation || {}).board || null;
      this._fixPlan = (s.remediation || {}).fixPlan || null;
      const run = s.run || {};
      // A stale gate flag must not block a finished run: interrupted/error/done are
      // terminal regardless of a leftover `gate_open` from a live prompt.asked.
      this._gateOpen = !!run.gate_open && !(run.state === 'interrupted' || run.state === 'error' || run.state === 'done');
      this._busy = !!(s.app || {}).busy;
      this._render();
    });
  }

  _workItem(idx) {
    const items = (this._board && this._board.items) || [];
    return items.find((it) => it.finding_ref === `finding:${this._sid}:${idx}`) || null;
  }

  _fixEntry(idx) {
    return (Array.isArray(this._fixPlan) && this._fixPlan[idx]) || null;
  }

  _render() {
    this.el.textContent = '';
    if (this._risk) this.el.appendChild(this._riskCard());

    if (this._selected != null && this._findings[this._selected]) {
      this.el.appendChild(this._detail(this._findings[this._selected], this._selected));
      return;
    }

    const head = document.createElement('div');
    head.className = 'inv-head';
    const title = document.createElement('span');
    title.className = 'inv-title';
    title.textContent = 'Findings';
    head.appendChild(title);
    const meta = document.createElement('span');
    meta.className = 'inv-meta';
    meta.textContent = `${this._findings.length} finding${this._findings.length === 1 ? '' : 's'}`;
    head.appendChild(meta);
    this.el.appendChild(head);

    if (this._features.plan && this._findings.length) {
      const actions = document.createElement('div');
      actions.className = 'panel-block';
      const planBtn = document.createElement('button');
      planBtn.className = 'btn small';
      planBtn.textContent = 'Plan follow-up steps';
      planBtn.onclick = () => this.onPlan();
      actions.appendChild(planBtn);
      this.el.appendChild(actions);
    }

    if (!this._findings.length) { this.el.appendChild(empty('No findings yet.')); return; }

    const counts = sevCounts(this._findings);
    const legend = document.createElement('div');
    legend.className = 'fd-sev-legend';
    for (const k of SEV_ORDER) {
      if (!counts[k]) continue;
      const chip = el('span', `sev-chip sev-${k}`, `${SEV_LABELS[k]} ${counts[k]}`);
      legend.appendChild(chip);
    }
    this.el.appendChild(legend);

    const list = document.createElement('div');
    list.className = 'finding-list';
    this._findings.forEach((f, i) => {
      const cls = sevClass(f.severity);
      const row = document.createElement('button');
      row.className = `finding-item sev-${cls}` + (i === this._selected ? ' selected' : '');
      const tags = Array.isArray(f.tags) ? f.tags.slice(0, 3) : [];
      const tagHtml = tags.map((t) => `<span class="f-tag">${esc(t)}</span>`).join('');
      row.innerHTML = `<span class="f-sev sev-${esc(cls)}"></span>
        <span class="f-main"><span class="fname">${esc(f.name)}</span>
        <span class="f-loc">${esc(f.matched_at || '')}</span></span>
        <span class="f-side"><span class="f-tags">${tagHtml}</span>
        <span class="f-exploited${f.exploited ? ' hit' : ''}">${f.exploited ? 'exploited' : ''}</span></span>`;
      row.onclick = () => this.onSelectFinding(i);
      list.appendChild(row);
    });
    this.el.appendChild(list);
  }

  _riskCard() {
    const r = this._risk || {};
    const score = Number(r.score || 0);
    const pct = Number(r.probability || 0);
    const loss = Number(r.expected_loss || 0);
    const confidence = r.confidence || '—';
    const gcol = score >= 70 ? 'var(--critical)' : score >= 40 ? 'var(--high)' : score >= 20 ? 'var(--medium)' : 'var(--low)';

    const card = document.createElement('div');
    card.className = 'risk-card';

    const scoreEl = document.createElement('div');
    scoreEl.className = 'risk-score';
    scoreEl.style.color = gcol;
    scoreEl.textContent = score;
    const scoreWrap = document.createElement('div');
    scoreWrap.className = 'risk-score-wrap';
    scoreWrap.appendChild(scoreEl);
    scoreWrap.appendChild(el('div', 'risk-score-cap', confidence));
    card.appendChild(scoreWrap);

    const body = document.createElement('div');
    body.className = 'risk-body';
    const labels = document.createElement('div');
    labels.className = 'risk-labels';
    labels.appendChild(el('span', 'risk-label', `breach ${pct}%`));
    labels.appendChild(el('span', 'risk-label', `loss $${loss.toLocaleString()}`));
    body.appendChild(labels);
    const bar = document.createElement('div');
    bar.className = 'risk-bar';
    const fill = document.createElement('div');
    fill.className = 'risk-bar-fill';
    fill.style.width = `${Math.max(2, Math.min(100, score))}%`;
    fill.style.background = gcol;
    bar.appendChild(fill);
    body.appendChild(bar);

    const brk = (r.severity_breakdown || {});
    const total = SEV_ORDER.reduce((acc, k) => acc + Number(brk[k] || 0), 0);
    if (total) {
      const stack = document.createElement('div');
      stack.className = 'risk-sev-stack';
      let consumed = 0;
      for (const k of SEV_ORDER) {
        const n = Number(brk[k] || 0);
        if (!n) continue;
        const seg = document.createElement('div');
        seg.className = `risk-sev-seg sev-${k}`;
        seg.style.width = `${(n / total) * 100}%`;
        stack.appendChild(seg);
        consumed += n;
      }
      body.appendChild(stack);
    }
    card.appendChild(body);

    if (r.top_risk) {
      const tr = document.createElement('div');
      tr.className = 'risk-top';
      tr.appendChild(el('span', 'risk-top-label', 'Top risk'));
      tr.appendChild(el('span', 'risk-top-name', esc(r.top_risk)));
      card.appendChild(tr);
    }

    const drivers = Array.isArray(r.drivers) ? r.drivers.slice(0, 5) : [];
    if (drivers.length) {
      const dl = document.createElement('div');
      dl.className = 'risk-drivers';
      dl.appendChild(el('div', 'panel-label', 'Drivers'));
      for (const d of drivers) {
        const dcls = sevClass(d.severity);
        const w = Number(d.weight_pct || 0);
        const row = document.createElement('div');
        row.className = 'risk-driver';
        const nm = document.createElement('div');
        nm.className = 'risk-driver-name';
        nm.appendChild(el('span', `sev-dot sev-${dcls}`));
        nm.appendChild(el('span', 'risk-driver-text', esc(d.name)));
        row.appendChild(nm);
        const trk = document.createElement('div');
        trk.className = 'risk-driver-track';
        const fill2 = document.createElement('div');
        fill2.className = `risk-driver-fill sev-${dcls}`;
        fill2.style.width = `${Math.max(2, Math.min(100, w))}%`;
        trk.appendChild(fill2);
        row.appendChild(trk);
        row.appendChild(el('span', 'risk-driver-w', `${Math.round(w)}%`));
        dl.appendChild(row);
      }
      card.appendChild(dl);
    }
    return card;
  }

  _detail(f, idx) {
    const host = document.createElement('div');
    const head = document.createElement('div');
    head.className = 'inv-head';
    const back = document.createElement('button');
    back.className = 'btn small ghost';
    back.textContent = '← all findings';
    back.onclick = () => this.onSelectFinding(null);
    head.appendChild(back);
    const meta = document.createElement('span');
    meta.className = 'inv-meta';
    meta.textContent = `finding #${idx}`;
    head.appendChild(meta);
    host.appendChild(head);

    const card = document.createElement('div');
    const cls = sevClass(f.severity);
    card.className = `fd-card sev-${cls}`;
    const top = document.createElement('div');
    top.className = 'fd-top';
    const title = document.createElement('div');
    title.className = 'fd-title';
    title.textContent = f.name || 'Finding';
    top.appendChild(title);
    top.appendChild(span(`badge ${esc(cls)}`, esc(SEV_LABELS[cls] || f.severity)));
    if (f.exploited) top.appendChild(span('badge exploited', 'exploited'));
    card.appendChild(top);

    const item = this._workItem(idx);
    const fixEntry = this._fixEntry(idx);

    const rows = document.createElement('div');
    rows.className = 'fd-rows';
    addRow(rows, 'Target', f.matched_at || '—');
    addRow(rows, 'Engine', f.source || '—');
    if (item) addRow(rows, 'Status', item.status || '—');
    if (f.template_id) addRow(rows, 'Template', f.template_id);
    if (f.evidence) addRow(rows, 'Evidence', f.evidence);
    card.appendChild(rows);

    if (Array.isArray(f.tags) && f.tags.length) {
      const tags = document.createElement('div');
      tags.className = 'f-tag-row';
      for (const t of f.tags) tags.appendChild(el('span', 'f-tag', t));
      card.appendChild(tags);
    }

    if (f.info) {
      const desc = document.createElement('div');
      desc.className = 'fd-desc';
      desc.textContent = f.info;
      card.appendChild(desc);
    }

    if (Array.isArray(f.observations) && f.observations.length) {
      const obs = document.createElement('div');
      obs.className = 'fd-obs';
      obs.appendChild(el('div', 'panel-label', 'Observations'));
      for (const o of f.observations) obs.appendChild(el('div', 'fd-obs-item', String(o)));
      card.appendChild(obs);
    }

    if (Array.isArray(f.reference) && f.reference.length) {
      const refs = document.createElement('div');
      refs.className = 'refs';
      for (const r of f.reference) {
        const a = document.createElement('a');
        a.className = 'ref-chip';
        a.href = r;
        a.target = '_blank';
        a.rel = 'noopener';
        a.textContent = r;
        refs.appendChild(a);
      }
      card.appendChild(refs);
    }

    const rem = document.createElement('div');
    rem.className = 'fd-rem';
    const remTitle = document.createElement('div');
    remTitle.className = 'panel-label';
    remTitle.textContent = 'Remediation';
    rem.appendChild(remTitle);

    if (this._gateOpen) {
      const gate = document.createElement('div');
      gate.className = 'run-consent';
      gate.appendChild(span('badge warn', 'consent required'));
      gate.appendChild(document.createTextNode(' Answer the gate prompt in the conversation to continue.'));
      rem.appendChild(gate);
    }

    if (fixEntry) {
      if (fixEntry.summary) rem.appendChild(el('div', 'fd-rem-summary', fixEntry.summary));
      const steps = Array.isArray(fixEntry.steps) ? fixEntry.steps : [];
      if (steps.length) {
        const ol = document.createElement('ol');
        ol.className = 'fd-steps';
        for (const s of steps) {
          const li = document.createElement('li');
          li.textContent = s;
          ol.appendChild(li);
        }
        rem.appendChild(ol);
      }
      if (fixEntry.verify) addRow(rem, 'Verify', fixEntry.verify);
    } else {
      rem.appendChild(el('div', 'fd-rem-hint',
        'Run Fix to build an exact-match remediation plan for this finding, then Verify to re-assess and prove it.'));
    }

    const actions = document.createElement('div');
    actions.className = 'fd-actions';
    const blocked = this._busy || this._gateOpen;
    const fixBtn = document.createElement('button');
    fixBtn.className = 'btn small';
    fixBtn.textContent = 'Fix';
    fixBtn.disabled = blocked;
    fixBtn.title = blocked ? (this._busy ? 'An action is already running' : 'Answer the gate prompt first') : '';
    fixBtn.onclick = () => this.onFix(idx);
    const verifyBtn = document.createElement('button');
    verifyBtn.className = 'btn small ghost';
    verifyBtn.textContent = 'Verify';
    verifyBtn.disabled = blocked;
    verifyBtn.title = fixBtn.title;
    verifyBtn.onclick = () => this.onVerify(idx);
    const explainBtn = document.createElement('button');
    explainBtn.className = 'btn small ghost';
    explainBtn.textContent = 'Explain';
    explainBtn.disabled = blocked;
    explainBtn.title = fixBtn.title;
    explainBtn.onclick = () => this.onExplain(idx);
    actions.appendChild(fixBtn);
    actions.appendChild(verifyBtn);
    actions.appendChild(explainBtn);
    if (this._busy) actions.appendChild(el('span', 'run-busy-note', 'Running…'));
    rem.appendChild(actions);
    card.appendChild(rem);

    host.appendChild(card);
    return host;
  }
}

// ---- ReportPanel: generate + view/download the session's security report ----
export class ReportPanel {
  constructor(container, { onGenerate } = {}) {
    this.el = container;
    this.onGenerate = onGenerate || (async () => {});
    this._report = null;
    this._reportSid = null;   // the report shown belongs to exactly this session
    this._busy = false;
    this._error = null;
    store.subscribe((s) => {
      this._findings = (s.assessment && s.assessment.findings) || [];
      this._risk = (s.assessment && s.assessment.risk) || null;
      this._run = (s.run && s.run.state) || 'idle';
      this._sid = (s.context || {}).session_id || null;
      // Session-switch safety: a report (generated or inventory-derived) must never leak
      // across sessions. The inventory's additive `report` field tells us the bound
      // session already produced one, so an opened history session shows its report
      // immediately - no new endpoint, no re-generation.
      if (this._reportSid !== this._sid) {
        this._reportSid = this._sid;
        this._report = null;
        this._error = null;
        const bound = (s.sessions || []).find((x) => x.sid === this._sid);
        if (bound && bound.report) {
          const parts = String(bound.report).split('.');
          this._report = { name: bound.report, fmt: parts.length > 1 ? parts.pop() : 'pdf' };
        }
      }
      this._render();
    });
  }

  _render() {
    this.el.textContent = '';
    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Report'));
    const meta = document.createElement('span');
    meta.className = 'inv-meta';
    meta.textContent = this._report ? 'ready' : 'not generated';
    head.appendChild(meta);
    this.el.appendChild(head);

    if (this._run === 'done') {
      const risk = this._risk;
      const summary = document.createElement('div');
      summary.className = 'report-summary';
      const parts = [`${this._findings.length} finding${this._findings.length === 1 ? '' : 's'}`];
      if (risk && risk.score != null) parts.push(`risk score ${risk.score}`);
      summary.textContent = parts.join(' · ');
      this.el.appendChild(summary);
    }

    if (this._report) {
      const ok = document.createElement('div');
      ok.className = 'line ok';
      ok.textContent = `Report generated ✓ — ${this._report.name || 'report'}${this._report.fmt ? ` (${this._report.fmt.toUpperCase()})` : ''}`;
      this.el.appendChild(ok);
      const actions = document.createElement('div');
      actions.className = 'fd-actions';
      const view = document.createElement('a');
      view.className = 'btn small';
      view.href = api.reportDownload(this._report.name);
      view.target = '_blank';
      view.rel = 'noopener';
      view.textContent = 'View report';
      const dl = document.createElement('a');
      dl.className = 'btn small ghost';
      dl.href = api.reportDownload(this._report.name);
      dl.download = this._report.name;
      dl.textContent = 'Download PDF';
      actions.appendChild(view);
      actions.appendChild(dl);
      this.el.appendChild(actions);
    } else if (!this._findings.length) {
      this.el.appendChild(empty('A report can be generated once the assessment finds issues.'));
    } else {
      if (this._error) {
        const err = document.createElement('div');
        err.className = 'run-error';
        err.appendChild(el('span', 'badge run-error', 'failed'));
        err.appendChild(el('span', 'run-error-text', esc(this._error)));
        this.el.appendChild(err);
      }
      const btn = document.createElement('button');
      btn.className = 'btn block';
      btn.textContent = 'Generate security report';
      if (this._busy) { btn.disabled = true; btn.textContent = 'Generating…'; }
      btn.onclick = async () => {
        this._busy = true;
        this._error = null;
        this._render();
        try {
          const r = await this.onGenerate();
          if (r) { this._report = r; this._reportSid = this._sid; }
        } catch (e) {
          // Inline honest failure: the panel says what went wrong and keeps the button
          // enabled so the user can retry. main.js also toasts the error.
          this._error = e.message || 'Report generation failed';
        }
        this._busy = false;
        this._render();
      };
      this.el.appendChild(btn);
    }
  }
}

// ---- DepsPanel: dependency/config visibility (OBS-3 probe, read-only) ----
// Engines/LLM/storage status from /api/health/dependencies. Collapses to a single
// muted line when everything is healthy; expands to chips when anything is degraded.
export class DepsPanel {
  constructor(container) {
    this.el = container;
    store.subscribe((s) => this._render(s));
    this._render(store.getState());
  }

  _render(state) {
    const deps = (state.app && state.app.deps) || null;
    this.el.textContent = '';
    if (!deps) {
      this.el.appendChild(empty('System status not available.'));
      return;
    }
    const host = document.createElement('div');
    const problems = [];
    const engines = deps.engines || {};
    for (const [name, ok] of Object.entries(engines)) {
      if (!ok) problems.push(name);
    }
    if (deps.llm && deps.llm.reachable === false) problems.push('llm');
    if (deps.storage && deps.storage.writable === false) problems.push('storage');

    if (!problems.length) {
      const line = document.createElement('div');
      line.className = 'deps-ok-line';
      line.innerHTML = '<span class="chip deps-ok">systems operational</span>';
      host.appendChild(line);
      this.el.appendChild(host);
      return;
    }

    const head = document.createElement('div');
    head.className = 'deps-problem-head';
    head.appendChild(document.createTextNode('Something needs attention'));
    host.appendChild(head);
    const chips = document.createElement('div');
    chips.className = 'deps-chips';
    for (const name of problems) {
      chips.appendChild(el('span', 'chip deps-fail', name));
    }
    host.appendChild(chips);
    const note = document.createElement('div');
    note.className = 'deps-note';
    note.textContent = 'Assessment may be limited until these are fixed.';
    host.appendChild(note);
    this.el.appendChild(host);
  }
}

function addRow(container, label, value) {
  const row = document.createElement('div');
  row.className = 'fd-row';
  const l = document.createElement('span');
  l.className = 'fd-row-label';
  l.textContent = label;
  const v = document.createElement('span');
  v.className = 'fd-row-value';
  v.textContent = value;
  row.appendChild(l);
  row.appendChild(v);
  container.appendChild(row);
}

function span(className, text) {
  const n = document.createElement('span');
  n.className = className;
  n.textContent = text;
  return n;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// ---- Notifications ----
export class Notifications {
  constructor(container) {
    this.el = container;
    store.subscribe((s) => this._render(s.notifications));
  }

  _render(items) {
    this.el.textContent = '';
    for (const n of items) {
      const toast = document.createElement('div');
      toast.className = `toast ${esc(n.kind)}`;
      toast.textContent = n.message;
      this.el.appendChild(toast);
    }
  }
}
