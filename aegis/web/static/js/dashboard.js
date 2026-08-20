// dashboard.js - Dashboard: the landing surface shown when no session is bound.
//
// Owns the product identity + value proposition, the New Assessment CTA, the previous
// sessions list (severity counts ride the existing /api/sessions snapshot), an aggregate
// severity overview, and the dependency/config strip (the read-only /api/health/
// dependencies probe, OBS-3). Slice 3 additions, all additive over existing endpoints:
//   - history rows carry the inventory's risk score, absolute date/time and report link
//   - a first-time CTA in the empty state
//   - an honest banner when a requested session no longer exists (context.session_error)
//   - a compact "current session" card when a session is bound but the dashboard view
//     is open (its actions reuse the existing select/report flows)
// Entirely render-only; the only actions are "start a new assessment" (the same modal
// flow as the sidebar) and "resume a past session".
import { store } from './store.js';
import { esc, STATE_LABELS } from './renderer.js';
import { api } from './api.js';

const ENGINE_LABEL = {
  httpx: 'HTTP client', ffuf: 'fuzzer', sqlmap: 'sqlmap', nuclei: 'nuclei',
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function timeAgo(ts) {
  if (!ts) return '';
  const s = Math.max(0, Math.floor((Date.now() - ts * 1000) / 1000));
  if (s < 60) return 'just now';
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

function absTime(ts) {
  if (!ts) return '';
  const d = new Date(Number(ts) * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export class Dashboard {
  constructor(container, { onNew, onSelectSession, onRetry } = {}) {
    this.el = container;
    this.onNew = onNew || (() => {});
    this.onSelectSession = onSelectSession || (() => {});
    this.onRetry = onRetry || (() => {});
    store.subscribe((s) => this._render(s));
    this._render(store.getState());
  }

  _render(state) {
    const host = document.createElement('div');
    host.className = 'dash';
    const app = state.app || {};
    const sessions = state.sessions || [];

    const hero = el('div', 'dash-hero');
    const mark = el('div', 'dash-mark', 'A');
    const heroText = el('div', 'dash-hero-text');
    heroText.appendChild(el('div', 'dash-name', 'AEGIS'));
    heroText.appendChild(el('div', 'dash-tag',
      'Open-source security assessment for the targets you own — it explains what it '
      + 'finds and proves the fixes, from reconnaissance to a signed verification certificate and report.'));
    hero.appendChild(mark);
    hero.appendChild(heroText);
    host.appendChild(hero);

    const cta = el('div', 'dash-cta');
    const start = el('button', 'btn primary dash-cta-main', 'New assessment');
    start.onclick = () => this.onNew();
    cta.appendChild(start);
    cta.appendChild(el('span', 'dash-cta-hint',
      'Paste a URL you own — AEGIS does the rest. No commands needed.'));
    host.appendChild(cta);

    if (state.context && state.context.session_error) {
      const err = banner('warn', state.context.session_error);
      err.classList.add('dash-session-error');
      host.appendChild(err);
    }

    const current = this._currentSession(state, sessions);
    if (current) host.appendChild(current);

    host.appendChild(this._howItWorks());
    host.appendChild(this._authNote());

    if (app.status === 'unauthorized') {
      host.appendChild(banner('warn',
        'This workspace could not be authorized. Requests are being rejected (401/403) — '
        + 'the server may require configuration or a trusted connection.'));
    } else if (app.status === 'not-configured') {
      host.appendChild(this._configBanner(state));
    } else if (app.status === 'backend') {
      host.appendChild(this._backendBanner());
    }

    host.appendChild(this._depsStrip(state));

    if (app.status === 'loading') {
      const sk = el('div', 'dash-skeleton');
      for (let i = 0; i < 4; i++) sk.appendChild(el('div', 'dash-skeleton-row'));
      host.appendChild(sk);
    } else if (app.status !== 'backend') {
      host.appendChild(this._sessions(state, sessions));
    }

    this.el.textContent = '';
    this.el.appendChild(host);
  }

  // Compact "current session" card for the dashboard view when a session is bound:
  // the nav bar keeps this view reachable, so it must still show where you are and
  // offer the same open flows the session views use. No new endpoint is consulted.
  _currentSession(state, sessions) {
    const sid = state.context && state.context.session_id;
    if (!sid) return null;
    const s = (sessions || []).find((x) => x.sid === sid);
    const box = el('div', 'dash-current');
    box.appendChild(el('div', 'dash-section-title', 'Current assessment'));
    const card = el('div', 'dash-current-card');
    if (!s) {
      card.appendChild(el('div', 'dash-empty', 'This session is not in the inventory. Open it from the sidebar.'));
      box.appendChild(card);
      return box;
    }
    const left = el('div', 'dash-current-main');
    left.appendChild(el('span', `dot ${esc(s.state)}`));
    const mid = el('div', 'dash-current-text');
    mid.appendChild(el('div', 'dash-current-url', s.target));
    const parts = [`${STATE_LABELS[s.state] || s.state}`];
    if (s.risk != null) parts.push(`risk score ${s.risk}`);
    parts.push(`${s.findings} findings`);
    mid.appendChild(el('div', 'dash-current-meta', parts.join(' · ')));
    left.appendChild(mid);
    card.appendChild(left);
    const actions = el('div', 'dash-current-actions');
    if (s.report) {
      const r = el('a', 'btn small', 'View report');
      r.href = api.reportDownload(s.report);
      r.target = '_blank';
      r.rel = 'noopener';
      actions.appendChild(r);
    }
    const open = el('button', 'btn primary small', 'Open assessment');
    open.onclick = () => this.onSelectSession(s.sid);
    actions.appendChild(open);
    card.appendChild(actions);
    box.appendChild(card);
    return box;
  }

  _howItWorks() {
    const strip = el('div', 'dash-how');
    const steps = [
      ['1 · Assess', 'AEGIS runs reconnaissance, targeted checks and deep analysis against the URL you provide — then explains each finding in plain language.'],
      ['2 · Fix', 'Every finding gets an exact remediation plan. Approve the fixes and AEGIS re-checks to verify them.'],
      ['3 · Prove', 'A written report and a verification certificate show what was found and what was fixed.'],
    ];
    for (const [title, body] of steps) {
      const step = el('div', 'dash-how-step');
      step.appendChild(el('div', 'dash-how-title', title));
      step.appendChild(el('div', 'dash-how-body', body));
      strip.appendChild(step);
    }
    return strip;
  }

  // DEMO-1: first-time-viewer honesty. State plainly what is scanned and the consent
  // boundary - a demo user must know the allowlist without hunting for it.
  _authNote() {
    const note = el('div', 'dash-authnote');
    note.appendChild(el('span', 'dash-authnote-label', 'What can you assess?'));
    note.appendChild(el('div', 'dash-authnote-text',
      'Only targets you own or are authorized to test. AEGIS respects the consent gates '
      + 'it shows you — it will pause and ask before proceeding. Assess the local demo '
      + 'target, never anything you do not control.'));
    return note;
  }

  _configBanner(state) {
    const deps = (state.app && state.app.deps) || {};
    const problems = [];
    if (deps.storage && deps.storage.writable === false) problems.push('storage is not writable');
    if (deps.llm && deps.llm.reachable === false) problems.push(`LLM unreachable (${deps.llm.provider || 'unknown'}${deps.llm.model_ok ? '' : ''})`);
    if (deps.engines && !Object.values(deps.engines).some(Boolean)) problems.push('no scan engines detected');
    const b = banner('warn', 'AEGIS is missing something before it can do its best work:');
    const list = el('ul', 'dash-config-list');
    for (const p of problems) list.appendChild(el('li', '', p));
    b.appendChild(list);
    b.appendChild(el('div', 'dash-config-note',
      'Assessment may still be limited. Fix the dependency, then reload.'));
    return b;
  }

  _backendBanner() {
    const b = banner('warn', 'AEGIS could not reach its backend. The workspace failed to load '
      + '— the server may be down or misconfigured.');
    const retry = el('button', 'btn small', 'Retry');
    retry.onclick = () => this.onRetry();
    b.appendChild(retry);
    return b;
  }

  _depsStrip(state) {
    const deps = (state.app && state.app.deps) || {};
    const strip = el('div', 'deps-strip');
    strip.appendChild(el('div', 'deps-title', 'System status'));
    const wrap = el('div', 'deps-chips');

    const engineNames = deps.engines ? Object.keys(deps.engines) : [];
    if (engineNames.length) {
      for (const name of engineNames) {
        const ok = !!deps.engines[name];
        wrap.appendChild(el('span', `chip deps-${ok ? 'ok' : 'fail'}`,
          `${ENGINE_LABEL[name] || name} ${ok ? 'ready' : 'missing'}`));
      }
    } else {
      wrap.appendChild(el('span', 'chip deps-muted', 'engines not probed'));
    }

    const llmOk = !!(deps.llm && deps.llm.reachable);
    const llmLabel = deps.llm ? `${deps.llm.provider || 'llm'} ${llmOk ? 'ready' : 'unreachable'}` : 'llm not probed';
    wrap.appendChild(el('span', `chip deps-${llmOk ? 'ok' : 'fail'}`, llmLabel));

    const storageOk = !!(deps.storage && deps.storage.writable);
    wrap.appendChild(el('span', `chip deps-${storageOk ? 'ok' : 'fail'}`, storageOk ? 'storage writable' : 'storage not writable'));

    strip.appendChild(wrap);
    return strip;
  }

  _sessions(state, sessions) {
    const box = el('div', 'dash-sessions');
    const head = el('div', 'dash-section-head');
    head.appendChild(el('span', 'dash-section-title', 'Previous assessments'));
    box.appendChild(head);

    if (!sessions.length) {
      const empty = el('div', 'dash-welcome');
      empty.appendChild(el('div', 'dash-welcome-title', 'Welcome to AEGIS'));
      empty.appendChild(el('div', 'dash-welcome-sub',
        'Run your first authorized security assessment.'));
      empty.appendChild(el('div', 'dash-welcome-desc',
        'Enter a target you own or have explicit permission to test. '
        + 'AEGIS will guide you through reconnaissance, findings, risk, '
        + 'remediation, verification, and reporting.'));
      const cta = el('button', 'btn primary dash-welcome-cta', 'New Assessment');
      cta.onclick = () => this.onNew();
      empty.appendChild(cta);
      const steps = el('div', 'dash-welcome-steps');
      const items = [
        'Add an authorized target',
        'Review findings and risk',
        'Investigate, remediate, and generate a report',
      ];
      for (let i = 0; i < items.length; i++) {
        steps.appendChild(el('div', 'dash-welcome-step', `${i + 1}. ${items[i]}`));
      }
      empty.appendChild(steps);
      empty.appendChild(el('div', 'dash-welcome-note',
        'Only assess systems you own or are explicitly authorized to test.'));
      box.appendChild(empty);
      return box;
    }

    const sevTotals = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
    for (const s of sessions) {
      const sev = s.severity || {};
      for (const k of Object.keys(sevTotals)) sevTotals[k] += sev[k] || 0;
    }
    const overview = el('div', 'dash-sev');
    overview.appendChild(el('div', 'dash-sev-title', 'Severity across your targets'));
    const bar = el('div', 'dash-sev-bar');
    for (const k of ['critical', 'high', 'medium', 'low', 'info']) {
      const count = sevTotals[k];
      if (!count) continue;
      const seg = el('span', `dash-sev-seg sev-${k}`, `${count} ${k}`);
      bar.appendChild(seg);
    }
    overview.appendChild(bar);
    box.appendChild(overview);

    const list = el('div', 'dash-session-list');
    for (const s of sessions.slice(0, 8)) {
      const row = el('button', 'dash-session');
      const stateText = esc(STATE_LABELS[s.state] || s.state);
      const riskText = s.risk != null ? ` · risk ${s.risk}` : '';
      const dateText = absTime(s.ts);
      const relText = timeAgo(s.ts);
      row.innerHTML = `
        <span class="dot ${esc(s.state)}"></span>
        <span class="ds-main">
          <span class="ds-url">${esc(s.target)}</span>
          <span class="ds-meta">${stateText}${riskText} · ${s.findings} findings</span>
          <span class="ds-time">${esc(dateText)}${relText ? ` (${esc(relText)})` : ''}</span>
          ${s.report ? `<span class="ds-report">report: <span class="ds-report-name">${esc(s.report)}</span></span>` : ''}
        </span>
        <span class="ds-sev">${sevChips(s.severity)}</span>
        <span class="ds-open">open →</span>`;
      row.onclick = () => this.onSelectSession(s.sid);
      list.appendChild(row);
    }
    box.appendChild(list);
    return box;
  }
}

function sevChips(sev) {
  if (!sev) return '';
  const parts = [];
  for (const k of ['critical', 'high', 'medium', 'low']) {
    if (sev[k]) parts.push(`<span class="sev-chip sev-${k}">${sev[k]}${k[0]}</span>`);
  }
  return parts.join('');
}

function banner(kind, text) {
  const b = el('div', `dash-banner ${kind}`);
  b.appendChild(el('span', 'dash-banner-label', kind === 'warn' ? 'configuration' : 'notice'));
  b.appendChild(el('div', 'dash-banner-text', text));
  return b;
}
