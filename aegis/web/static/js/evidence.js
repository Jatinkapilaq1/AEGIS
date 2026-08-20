// evidence.js - CR3 EvidencePanel: the evidence index for the bound session.
// Thin store subscriber; renders `store.evidence` (records, capped flag, freshness
// envelope) and re-renders when it changes. No component owns truth.
import { store } from './store.js';
import { esc, freshnessState } from './renderer.js';

function empty(text) {
  const d = document.createElement('div');
  d.className = 'panel-empty';
  d.textContent = text;
  return d;
}

export class EvidencePanel {
  constructor(container, { onSelectRecord, onExplainRecord } = {}) {
    this.el = container;
    this.onSelectRecord = onSelectRecord || ((id) => {});
    this.onExplainRecord = onExplainRecord || ((index) => {});
    store.subscribe((s) => this._render(s));
  }

  _render(state) {
    const ev = state.evidence || { records: [], capped: false, envelope: null };
    const freshness = ev.state === 'updating'
      ? 'updating'
      : freshnessState(ev.envelope, ev.snapshot_versions);
    const selectedId = state.selection && state.selection.evid_id;
    const host = document.createElement('div');

    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Evidence index'));
    const meta = el('span', 'inv-meta');
    meta.textContent = `${ev.records.length} record${ev.records.length === 1 ? '' : 's'}`;
    if (ev.capped) meta.appendChild(el('span', 'badge warn', 'capped'));
    meta.appendChild(el('span', `badge inv-${freshness}`, freshness));
    head.appendChild(meta);
    host.appendChild(head);

    const label = document.createElement('div');
    label.className = 'inv-note';
    label.textContent = 'Machine evidence captured verbatim from the verified engines; '
      + 'never authored or summarized by the AI.';
    host.appendChild(label);

    if (!ev.records.length) {
      host.appendChild(empty('No machine evidence yet.'));
      this.el.textContent = '';
      this.el.appendChild(host);
      return;
    }

    const list = document.createElement('div');
    list.className = 'evidence-list';
    for (const r of ev.records) {
      const item = document.createElement('div');
      item.className = 'evidence-item' + (r.id === selectedId ? ' selected' : '');
      item.title = r.id;
      item.onclick = () => this.onSelectRecord(r.id);

      const row = document.createElement('div');
      row.className = 'evidence-head';
      row.appendChild(el('span', 'evidence-engine', r.engine || 'engine'));
      row.appendChild(el('span', 'evidence-seq', `ev:${r.seq}`));
      if (r.matched_at) row.appendChild(el('span', 'evidence-at', r.matched_at));
      item.appendChild(row);

      const raw = document.createElement('div');
      raw.className = 'evidence-raw mono';
      raw.textContent = r.raw || '';
      item.appendChild(raw);

      // CR3 §5.5 loop: every evidence hop is addressable. Select -> inspect the record;
      // Explain -> drive the finding's explanation into the thread (provenance preserved
      // end-to-end: the response carries the same evid/node deep-link refs).
      const foot = document.createElement('div');
      foot.className = 'evidence-foot';
      if (r.finding_ref) {
        const refs = document.createElement('span');
        refs.className = 'refs';
        refs.appendChild(el('span', 'ref-chip', r.finding_ref));
        foot.appendChild(refs);
      }
      const fm = /^finding:[^:]+:(\d+)$/.exec(r.finding_ref || '');
      const explain = el('button', 'btn small ghost evidence-explain', 'Explain');
      explain.onclick = (e) => {
        e.stopPropagation();
        if (fm) this.onExplainRecord(Number(fm[1]));
      };
      foot.appendChild(explain);
      item.appendChild(foot);
      list.appendChild(item);
    }
    host.appendChild(list);
    this.el.textContent = '';
    this.el.appendChild(host);
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
