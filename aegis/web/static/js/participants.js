// participants.js - CR4-B ParticipantsPanel: read-only registry surface + D3 user-direct
// delegation affordance for the bound session (participant contract §5/§11).
//
// Thin store subscriber of `store.participants` and `store.context.session_id`; every
// delegation rides the authorization-only `/api/participants/{pid}/delegate` endpoint,
// never a local write and never a UI-side capability check — the server enforces the
// record (P-A5/P-A15). The container is hidden by main.js when FEATURE_AGENTS is off,
// so the panel never renders participant UI in flag-off mode.
import { store } from './store.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const ROLE_LABELS = { orchestrator: 'orchestrator', specialist: 'specialist', user: 'user' };

export class ParticipantsPanel {
  constructor(container, { onDelegate } = {}) {
    this.el = container;
    this.onDelegate = onDelegate || (() => {});
    this._lastParts = null;
    this._lastSid = null;
    // Targeted subscription: re-render only when the registry or the bound session
    // changes, so an open delegate form is never clobbered by conversation frames.
    store.subscribe((s) => this._maybeRender(s));
    this._maybeRender(store.getState());
  }

  _maybeRender(state) {
    const parts = state.participants;
    const sid = (state.context || {}).session_id || null;
    if (parts === this._lastParts && sid === this._lastSid) return;
    this._lastParts = parts;
    this._lastSid = sid;
    this._render(state);
  }

  _render(state) {
    const parts = state.participants || [];
    const host = document.createElement('div');

    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Participants'));
    head.appendChild(el('span', 'inv-meta', String(parts.length)));
    host.appendChild(head);

    if (!parts.length) {
      host.appendChild(el('div', 'panel-empty', 'No participants.'));
      this._replace(host);
      return;
    }

    const list = el('div', 'participant-list');
    for (const rec of parts) list.appendChild(this._participant(rec, state));
    host.appendChild(list);
    this._replace(host);
  }

  _participant(rec, state) {
    const id = rec.id || '';
    const row = el('div', `participant participant-${rec.role || 'user'}`);
    const top = el('div', 'participant-top');
    top.appendChild(el('span', 'participant-label', rec.label || id));
    top.appendChild(el('span', 'participant-id', id));
    if (rec.role) top.appendChild(el('span', 'participant-role',
      ROLE_LABELS[rec.role] || rec.role));
    row.appendChild(top);

    const caps = Array.isArray(rec.capabilities) ? rec.capabilities : [];
    if (caps.length) {
      const capRow = el('div', 'participant-caps');
      for (const cap of caps) capRow.appendChild(el('span', 'participant-cap', cap));
      row.appendChild(capRow);
    }

    // D3: only non-human participants are delegable — mirrors the endpoint's exact rule
    // (role "user" is denied server-side); authorization stays on the server.
    if (rec.role !== 'user') row.appendChild(this._delegateForm(rec, state));
    return row;
  }

  _delegateForm(rec, state) {
    const box = el('div', 'participant-delegate');
    const sid = (state.context || {}).session_id || null;
    if (!sid) {
      box.appendChild(el('div', 'participant-hint', 'Bind a session to delegate.'));
      return box;
    }

    const btn = el('button', 'btn small ghost', 'Delegate…');
    const expanded = el('div', 'participant-delegate-form');
    expanded.style.display = 'none';
    btn.onclick = () => {
      expanded.style.display = expanded.style.display === 'none' ? '' : 'none';
    };
    box.appendChild(btn);

    const goal = document.createElement('input');
    goal.type = 'text';
    goal.placeholder = 'goal, e.g. assess the target';
    goal.className = 'participant-goal';

    const cap = document.createElement('select');
    cap.className = 'participant-cap-select';
    const auto = document.createElement('option');
    auto.value = '';
    auto.textContent = 'auto (classify the goal)';
    cap.appendChild(auto);
    for (const c of (rec.capabilities || [])) {
      const opt = document.createElement('option');
      opt.value = c;
      opt.textContent = c;
      cap.appendChild(opt);
    }

    const send = el('button', 'btn small', 'Send');
    send.onclick = async () => {
      const message = goal.value.trim();
      if (!message) return;
      try {
        await this.onDelegate(rec.id, sid, message, cap.value);
        goal.value = '';
        expanded.style.display = 'none';
      } catch (e) { /* surfaced by main.js notify */ }
    };

    expanded.appendChild(goal);
    expanded.appendChild(cap);
    expanded.appendChild(send);
    box.appendChild(expanded);
    return box;
  }

  _replace(host) {
    this.el.textContent = '';
    this.el.appendChild(host);
  }
}
