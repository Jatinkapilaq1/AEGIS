// CommandPalette (Architectural Correction #1, frontend shell component).
//
// A small command palette over the capability registry + quick actions. It is a pure
// view component: it takes the capability list and a run() callback, renders a modal,
// and never owns application state.
import { esc } from './renderer.js';

export class CommandPalette {
  constructor({ capabilities, run, onClose }) {
    this.capabilities = capabilities || [];
    this.run = run || (() => {});
    this.onClose = onClose || (() => {});
    this.overlay = null;
    this.input = null;
    this.listEl = null;
    this.results = [];
    this.index = -1;
  }

  toggle() {
    if (this.overlay) this.close();
    else this.open();
  }

  open() {
    const overlay = document.createElement('div');
    overlay.className = 'palette-overlay';
    overlay.innerHTML = `
      <div class="palette">
        <input class="palette-input" type="text" placeholder="Type a command…  (e.g. /scan, /report, help)" spellcheck="false" />
        <div class="palette-list"></div>
      </div>`;
    overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) this.close(); });
    document.body.appendChild(overlay);
    this.overlay = overlay;
    this.input = overlay.querySelector('.palette-input');
    this.listEl = overlay.querySelector('.palette-list');
    this.input.addEventListener('input', () => this._render());
    this.input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { this.close(); return; }
      if (e.key === 'ArrowDown') { e.preventDefault(); this._move(1); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); this._move(-1); return; }
      if (e.key === 'Enter') { e.preventDefault(); this._pick(this.index >= 0 ? this.index : 0); }
    });
    this._render();
    this.input.focus();
  }

  close() {
    if (this.overlay) { this.overlay.remove(); this.overlay = null; }
    this.onClose();
  }

  _items(query) {
    const q = (query || '').trim().toLowerCase();
    const items = [];
    for (const cap of this.capabilities) {
      const label = `/${cap.name}`;
      const meta = `${cap.mode} via ${cap.provider}`;
      if (!q || label.includes(q) || cap.name.includes(q) || meta.includes(q)) {
        items.push({ label, meta, kind: 'capability', value: cap.name });
      }
    }
    if (!q || 'help'.includes(q)) {
      items.push({ label: '/help', meta: 'general guidance', kind: 'capability', value: 'help' });
    }
    return items.slice(0, 12);
  }

  _render() {
    this.results = this._items(this.input.value);
    this.listEl.textContent = '';
    if (!this.results.length) {
      this.listEl.appendChild(Object.assign(document.createElement('div'),
        { className: 'palette-empty', textContent: 'No matching commands' }));
      this.index = -1;
      return;
    }
    this.index = 0;
    for (const item of this.results) {
      const row = document.createElement('button');
      row.className = 'palette-item';
      row.innerHTML = `<span class="pi-label">${esc(item.label)}</span><span class="pi-meta">${esc(item.meta)}</span>`;
      row.onclick = () => this._pick(this.results.indexOf(item));
      this.listEl.appendChild(row);
    }
    this._highlight();
  }

  _move(delta) {
    if (!this.results.length) return;
    this.index = (this.index + delta + this.results.length) % this.results.length;
    this._highlight();
  }

  _highlight() {
    [...this.listEl.children].forEach((child, i) => {
      child.classList.toggle('active', i === this.index);
    });
  }

  _pick(idx) {
    const item = this.results[idx];
    if (!item) return;
    this.close();
    this.run(item.label);
  }
}
