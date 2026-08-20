// graph.js - CR3 GraphPanel: the deterministic attack graph for the bound session.
// Thin store subscriber; renders `store.graph` (nodes, edges, root, truncated flag,
// provenance, freshness envelope) and re-renders when it changes. The AI never authors
// this graph; `hypothesis` tiers are shown as such. No component owns truth.
import { store } from './store.js';
import { esc, freshnessState } from './renderer.js';

const TIERS = ['observed', 'derived', 'hypothesis'];
const KIND_LABELS = {
  entry: 'entry', finding: 'finding', step: 'step', impact: 'impact', empty: 'empty',
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function empty(text) {
  const d = document.createElement('div');
  d.className = 'panel-empty';
  d.textContent = text;
  return d;
}

export class GraphPanel {
  constructor(container, { onSelectNode, onRederive } = {}) {
    this.el = container;
    this.onSelectNode = onSelectNode || ((id) => {});
    this.onRederive = onRederive || (() => {});
    store.subscribe((s) => this._render(s));
  }

  _render(state) {
    const g = state.graph || { nodes: [], edges: [], truncated: false, envelope: null };
    const freshness = g.state === 'updating'
      ? 'updating'
      : freshnessState(g.envelope, g.snapshot_versions);
    const selectedNode = state.selection && state.selection.node_id;
    const host = document.createElement('div');

    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Attack graph'));
    const meta = el('span', 'inv-meta');
    meta.textContent = `${g.nodes.length} node${g.nodes.length === 1 ? '' : 's'} · `
      + `${g.edges.length} edge${g.edges.length === 1 ? '' : 's'}`;
    if (g.truncated) meta.appendChild(el('span', 'badge warn', 'truncated'));
    meta.appendChild(el('span', `badge inv-${freshness}`, freshness));
    head.appendChild(meta);
    host.appendChild(head);

    const note = document.createElement('div');
    note.className = 'inv-note';
    note.textContent = 'Deterministic projection. Observed (verified) and derived edges are '
      + 'engine-backed; hypothesis steps/chains are AI-authored and unverified.';
    host.appendChild(note);

    if (g.truncated) {
      const warn = document.createElement('div');
      warn.className = 'line warn';
      warn.textContent = 'Graph exceeded node/edge bounds and was truncated to its root.';
      host.appendChild(warn);
    }

    if (!g.nodes.length) {
      host.appendChild(empty('No attack graph yet.'));
    } else {
      const tiered = document.createElement('div');
      for (const tier of TIERS) {
        const tierNodes = g.nodes.filter((n) => n.tier === tier);
        if (!tierNodes.length) continue;
        const block = document.createElement('div');
        block.className = 'graph-tier';
        const tlabel = el('div', 'panel-label', `${tier} (${tierNodes.length})`);
        block.appendChild(tlabel);
        for (const n of tierNodes) {
          const row = document.createElement('button');
          row.className = 'graph-node' + (n.id === selectedNode ? ' selected' : '')
            + (n.tier === 'hypothesis' ? ' hypothesis' : '');
          row.title = n.id;
          row.onclick = () => this.onSelectNode(n.id);
          row.appendChild(el('span', 'graph-kind', KIND_LABELS[n.kind] || n.kind));
          if (n.severity) row.appendChild(el('span', `badge ${n.severity}`, n.severity));
          const label = el('span', 'graph-label', n.label || '');
          row.appendChild(label);
          if (n.tier === 'hypothesis') row.appendChild(el('span', 'badge hypothesis', 'hypothesis'));
          if (n.refs && n.refs.length) row.appendChild(el('span', 'graph-refs', n.refs.join(' ')));
          block.appendChild(row);
        }
        tiered.appendChild(block);
      }
      host.appendChild(tiered);

      if (g.edges.length) {
        const ehead = el('div', 'panel-label', `edges (${g.edges.length})`);
        host.appendChild(ehead);
        const edges = document.createElement('div');
        edges.className = 'graph-edges';
        for (const e of g.edges) {
          const incident = selectedNode && (e.source === selectedNode || e.target === selectedNode);
          const row = el('div', 'graph-edge' + (incident ? ' incident' : ''));
          row.appendChild(el('span', 'graph-edge-from', shortId(e.source)));
          row.appendChild(el('span', 'graph-edge-kind', e.kind));
          row.appendChild(el('span', 'graph-edge-to', shortId(e.target)));
          if (e.hypothesis) row.appendChild(el('span', 'badge', 'hypothesis'));
          edges.appendChild(row);
        }
        host.appendChild(edges);
      }
    }

    const actions = document.createElement('div');
    actions.className = 'panel-block';
    const btn = el('button', 'btn small ghost', 'Re-derive from latest data');
    btn.onclick = () => this.onRederive();
    actions.appendChild(btn);
    host.appendChild(actions);

    this.el.textContent = '';
    this.el.appendChild(host);
  }
}

function shortId(id) {
  const m = /^(?:node|edge):[^:]+:([^:]+(?::\d+)?|.*)$/.exec(id || '');
  return m ? m[1] : (id || '?');
}
