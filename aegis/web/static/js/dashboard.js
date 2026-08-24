// dashboard.js - Conversational landing surface (ChatGPT-style).
//
// The dashboard is the main column surface when no session is bound or the user
// navigates to "Home". It shows:
//   1. Centered welcome with suggested prompts
//   2. Quick-start target input
//   3. Previous assessments list
//   4. System status strip
// All rendering is escaping-only; no new endpoints.
import { store } from './store.js';
import { esc, STATE_LABELS } from './renderer.js';
import { api } from './api.js';

function hostname(url) {
  try { return new URL(url).hostname || url; } catch { return url; }
}

const ENGINE_LABEL = {
  httpx: 'HTTP client', ffuf: 'fuzzer', sqlmap: 'sqlmap', nuclei: 'nuclei',
};

const SUGGESTED_PROMPTS = [
  { label: 'Scan my website for vulnerabilities', icon: '🔍', prompt: '/scan https://example.com' },
  { label: 'Run reconnaissance on a target', icon: '🎯', prompt: '/scan' },
  { label: 'Explain security risks in plain language', icon: '💡', prompt: 'Explain the security risks for my application in plain language.' },
  { label: 'How does AEGIS work?', icon: '📖', prompt: 'How does AEGIS work? Walk me through the assessment process.' },
];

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
  constructor(container, { onNew, onSelectSession, onRetry, onSuggest } = {}) {
    this.el = container;
    this.onNew = onNew || (() => {});
    this.onSelectSession = onSelectSession || (() => {});
    this.onRetry = onRetry || (() => {});
    this.onSuggest = onSuggest || (() => {});
    store.subscribe((s) => this._render(s));
    this._render(store.getState());
  }

  _render(state) {
    const host = document.createElement('div');
    host.className = 'dash';
    const app = state.app || {};
    const sessions = state.sessions || [];

    if (state.context && state.context.session_error) {
      const err = banner('warn', state.context.session_error);
      err.classList.add('dash-session-error');
      host.appendChild(err);
    }

    const current = this._currentSession(state, sessions);
    if (current) host.appendChild(current);

    if (app.status === 'unauthorized') {
      host.appendChild(banner('warn',
        'This workspace could not be authorized. Requests are being rejected (401/403) — '
        + 'the server may require configuration or a trusted connection.'));
    } else if (app.status === 'not-configured') {
      host.appendChild(this._configBanner(state));
    } else if (app.status === 'backend') {
      host.appendChild(this._backendBanner());
    }

    if (app.status === 'loading') {
      host.appendChild(this._loadingSkeleton());
    } else if (!current && app.status !== 'backend') {
      host.appendChild(this._welcome());
      host.appendChild(this._depsStrip(state));
    } else {
      host.appendChild(this._depsStrip(state));
    }

    if (!current && app.status !== 'backend') {
      host.appendChild(this._sessions(state, sessions));
    }

    this.el.textContent = '';
    this.el.appendChild(host);
  }

  _welcome() {
    const wrap = el('div', 'dash-welcome');

    const mark = el('div', 'dash-mark', 'A');
    wrap.appendChild(mark);

    wrap.appendChild(el('div', 'dash-welcome-title', 'What can I help you with?'));
    wrap.appendChild(el('div', 'dash-welcome-desc',
      'AEGIS is an AI security analyst. Ask a question or enter a target to begin.'));

    const inputWrap = el('div', 'dash-prompt-input-wrap');
    const input = el('input', 'am-input dash-prompt-input');
    input.type = 'text';
    input.spellcheck = false;
    input.placeholder = 'Ask AEGIS anything...';
    inputWrap.appendChild(input);
    const goBtn = el('button', 'btn primary', 'Send');
    goBtn.onclick = () => {
      const val = (input.value || '').trim();
      if (val) { this.onSuggest(val); input.value = ''; }
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        goBtn.click();
      }
    });
    inputWrap.appendChild(goBtn);
    wrap.appendChild(inputWrap);

    const suggestions = el('div', 'dash-suggestions');
    for (const s of SUGGESTED_PROMPTS) {
      const chip = el('button', 'dash-suggestion-chip');
      chip.innerHTML = `<span class="dash-suggestion-icon">${s.icon}</span> ${esc(s.label)}`;
      chip.onclick = () => this.onSuggest(s.prompt);
      suggestions.appendChild(chip);
    }
    wrap.appendChild(suggestions);

    return wrap;
  }

  _loadingSkeleton() {
    const sk = el('div', 'dash-skeleton');
    for (let i = 0; i < 4; i++) sk.appendChild(el('div', 'dash-skeleton-row'));
    return sk;
  }

  _currentSession(state, sessions) {
    const sid = state.context && state.context.session_id;
    if (!sid) return null;
    const s = (sessions || []).find((x) => x.sid === sid);
    const box = el('div', 'dash-current');
    box.appendChild(el('div', 'dash-section-title', 'Current assessment'));
    const card = el('div', 'dash-current-card');
    if (!s) {
      card.appendChild(el('div', 'dash-empty-text', 'This session is not in the inventory. Open it from the sidebar.'));
      box.appendChild(card);
      return box;
    }
    const left = el('div', 'dash-current-main');
    left.appendChild(el('span', `dot ${esc(s.state)}`));
    const mid = el('div', 'dash-current-text');
    mid.appendChild(el('div', 'dash-current-url', hostname(s.target)));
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
          <span class="ds-url">${esc(hostname(s.target))}</span>
          <span class="ds-meta">${stateText}${riskText} · ${s.findings} findings</span>
          <span class="ds-time">${esc(dateText)}${relText ? ` (${esc(relText)})` : ''}</span>
          ${s.report ? `<span class="ds-report">report: <span class="ds-report-name">${esc(s.report)}</span></span>` : ''}
        </span>
        <span class="ds-sev">${sevChips(s.severity)}</span>
        <span class="ds-open">open</span>`;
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
