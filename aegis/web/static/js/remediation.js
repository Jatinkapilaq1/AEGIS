// remediation.js - CR4-C RemediationPanel: the tracked fix-it -> prove-it board for
// the bound session. Thin store subscriber; renders `store.remediation` (board +
// verification certificate). The board is a render-only derivation of the
// `remediation_board` / `verification_certificate` artifacts from the existing
// artifact pipeline (contract D7) — no local writes, no board endpoint, no new
// dependencies. All state transitions come from the /fix and /verify turns, which
// stamp the artifacts this panel reads. main.js hides the container when
// AEGIS_FEATURE_REMEDIATE is off, so this panel never renders remediation UI
// flag-off (contract §13). Accessibility: board and certificate are text + status
// labels, never color-only (contract §14).
import { store } from './store.js';
import { esc } from './renderer.js';

const STATUS_LABELS = {
  open: 'open', in_progress: 'in progress', fixed: 'fixed', verified: 'verified',
};
const STATUS_ORDER = ['open', 'in_progress', 'fixed', 'verified'];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// "artifact:<sid>:fix_plan:v1" -> "fix_plan:v1"; anything else is shown as-is.
function shortRef(ref) {
  const parts = typeof ref === 'string' ? ref.split(':') : [];
  return parts.length >= 2 ? parts.slice(-2).join(':') : (ref || '');
}

export class RemediationPanel {
  constructor(container) {
    this.el = container;
    store.subscribe((s) => this._render(s));
    this._render(store.getState());
  }

  _render(state) {
    const slice = state.remediation || { board: null, certificate: null };
    const board = slice.board;
    const host = document.createElement('div');

    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Remediation'));
    const meta = el('span', 'inv-meta');
    if (board) {
      meta.appendChild(el('span', 'badge rem-count', this._countText(board.counts)));
      if (board.updated) meta.appendChild(el('span', 'rem-updated', `updated ${board.updated}`));
    }
    head.appendChild(meta);
    host.appendChild(head);

    if (!board) {
      const empty = el('div', 'panel-empty',
        'No remediation board. Run /fix to turn findings into tracked work-items, then '
        + '/verify to prove them with a verification certificate.');
      host.appendChild(empty);
      this._replace(host);
      return;
    }

    if (board.target) host.appendChild(el('div', 'rem-target', `target: ${esc(board.target)}`));

    const items = Array.isArray(board.items) ? board.items : [];
    if (items.length) {
      const list = el('div', 'rem-list');
      for (const item of items) list.appendChild(this._item(item));
      host.appendChild(list);
    } else {
      host.appendChild(el('div', 'panel-empty', 'No work-items on this board.'));
    }

    const cert = slice.certificate;
    if (cert) host.appendChild(this._certificate(cert));

    this._replace(host);
  }

  _item(item) {
    const status = STATUS_LABELS[item.status] || item.status || 'open';
    const row = el('div', `rem-item rem-${item.status || 'open'}`);
    const top = el('div', 'rem-item-top');
    top.appendChild(el('span', 'rem-item-name', esc(item.name || 'Unnamed finding')));
    const severity = item.severity || 'info';
    top.appendChild(el('span', `badge ${esc(severity)}`, severity));
    top.appendChild(el('span', 'rem-status', `status: ${status}`));
    row.appendChild(top);
    const meta = el('div', 'rem-item-meta');
    if (item.category) meta.appendChild(el('span', 'rem-chip', esc(item.category)));
    if (item.author) meta.appendChild(el('span', 'rem-chip', `by ${esc(item.author)}`));
    if (item.updated) meta.appendChild(el('span', 'rem-chip', `updated ${esc(item.updated)}`));
    row.appendChild(meta);
    if (item.plan_ref || item.verify_ref) {
      const refs = el('div', 'rem-item-refs');
      if (item.plan_ref) refs.appendChild(el('span', 'rem-ref', `plan: ${esc(shortRef(item.plan_ref))}`));
      if (item.verify_ref) refs.appendChild(el('span', 'rem-ref', `proof: ${esc(shortRef(item.verify_ref))}`));
      row.appendChild(refs);
    }
    return row;
  }

  _certificate(cert) {
    const card = el('div', 'rem-cert');
    card.appendChild(el('div', 'rem-cert-title', 'Verification certificate'));
    const status = cert.status || 'unknown';
    card.appendChild(el('div', `rem-cert-status rem-cert-${esc(status).toLowerCase()}`, status));
    const meta = el('div', 'rem-cert-meta');
    meta.appendChild(el('span', 'rem-cert-meta-item', `before: ${esc(cert.before ?? '-')}`));
    meta.appendChild(el('span', 'rem-cert-meta-item', `after: ${esc(cert.after ?? '-')}`));
    if (cert.engine) meta.appendChild(el('span', 'rem-cert-meta-item', `engine: ${esc(cert.engine)}`));
    if (cert.timestamp) meta.appendChild(el('span', 'rem-cert-meta-item', `verified: ${esc(cert.timestamp)}`));
    card.appendChild(meta);

    const results = Array.isArray(cert.results) ? cert.results : [];
    if (results.length) {
      const list = el('div', 'rem-results');
      for (const res of results) {
        const resolved = !!res.resolved;
        const row = el('div', `rem-result ${resolved ? 'ok' : 'no'}`);
        row.appendChild(el('span', 'rem-result-name', esc(res.name || '')));
        row.appendChild(el('span', `rem-result-state ${resolved ? 'resolved' : 'present'}`,
          resolved ? 'resolved' : 'still present'));
        list.appendChild(row);
      }
      card.appendChild(list);
    }

    const remaining = Array.isArray(cert.remaining) ? cert.remaining : [];
    if (remaining.length) {
      const rem = el('div', 'rem-cert-remaining');
      rem.appendChild(el('span', 'rem-cert-label', 'still open:'));
      for (const name of remaining) rem.appendChild(el('span', 'rem-chip', esc(name)));
      card.appendChild(rem);
    }
    return card;
  }

  _countText(counts = {}) {
    const parts = STATUS_ORDER
      .filter((k) => counts[k])
      .map((k) => `${counts[k]} ${STATUS_LABELS[k]}`);
    return parts.length ? parts.join(' · ') : 'no work-items';
  }

  _replace(host) {
    this.el.textContent = '';
    this.el.appendChild(host);
  }
}
