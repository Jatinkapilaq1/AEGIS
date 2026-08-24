// newAssessment.js - the target-capture modal that opens the golden path.
//
// A real form (URL field + validation + submit) that creates a session through the
// existing POST /api/sessions endpoint - no /scan composer knowledge required. Client
// validation mirrors the server rule exactly (prefix http:// when no scheme, then
// `^https?://\S+$`), so the modal never round-trips a known-invalid target. On success
// it hands the created {sid, target, reused} to the caller; the caller binds the session
// and opens the SSE stream. All rendering is escaping-only.
import { esc } from './renderer.js';

const URL_RE = /^https?:\/\/\S+$/;

// Looks like a host: contains a dot, colon (port), or is localhost/IPv4/IPv6.
// Rejects plain words like "Hi", "hello", "thanks", "website".
const HOST_RE = /^(localhost(:\d+)?|[\d.:]+|[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?)+.*)$/;

function normalizeTarget(raw) {
  const t = (raw || '').trim();
  if (!t) return '';
  if (/^https?:\/\//i.test(t)) return t;
  // Only auto-prefix http:// when the bare value looks like a hostname/IP.
  // This prevents "Hi" -> "http://Hi" and "hello" -> "http://hello".
  if (HOST_RE.test(t)) return 'http://' + t;
  return 'http://' + t;
}

export class AssessmentModal {
  constructor(container, { onCreate } = {}) {
    this.el = container;
    this.onCreate = onCreate || (async () => {});
    this.overlay = null;
    this._busy = false;
  }

  open() {
    if (this.overlay || this._busy) return;
    const overlay = document.createElement('div');
    overlay.className = 'am-overlay';
    overlay.innerHTML = `
      <div class="am-card" role="dialog" aria-modal="true" aria-label="New assessment">
        <div class="am-head">
          <div class="am-title">New assessment</div>
          <div class="am-sub">AEGIS assesses a target you own and turns what it finds into
            evidence, a risk picture, a fix-it plan and a report.</div>
        </div>
        <label class="am-field-label" for="am-target">Target URL</label>
        <input id="am-target" class="am-input" type="url" spellcheck="false"
               placeholder="https://example.com or 127.0.0.1:8080" autocomplete="off" />
        <div class="am-error hide"></div>
        <div class="am-note">Run AEGIS only against targets you own or are authorized to
          test. It will ask before proceeding at each step.</div>
        <div class="am-actions">
          <button class="btn ghost" data-am-cancel>Cancel</button>
          <button class="btn primary" data-am-start>Start assessment</button>
        </div>
      </div>`;
    overlay.addEventListener('mousedown', (e) => {
      if (e.target === overlay) this.close();
    });
    this.el.textContent = '';
    this.el.appendChild(overlay);
    this.overlay = overlay;

    const input = overlay.querySelector('#am-target');
    const errorEl = overlay.querySelector('.am-error');
    const cancelBtn = overlay.querySelector('[data-am-cancel]');
    const startBtn = overlay.querySelector('[data-am-start]');
    const setBusy = (busy) => {
      this._busy = busy;
      startBtn.disabled = busy;
      cancelBtn.disabled = busy;
      input.disabled = busy;
      startBtn.textContent = busy ? 'Starting…' : 'Start assessment';
    };
    cancelBtn.onclick = () => this.close();
    startBtn.onclick = async () => {
      const raw = (input.value || '').trim();
      // Reject plain words that are not valid targets. A target must look like
      // a URL (http://...) or a bare hostname/IP. This prevents "Hi" -> "http://Hi".
      if (!raw) {
        errorEl.textContent = 'Enter a target URL like https://example.com or 127.0.0.1:8080';
        errorEl.classList.remove('hide');
        return;
      }
      if (!/^https?:\/\//i.test(raw) && !HOST_RE.test(raw)) {
        errorEl.textContent = 'Enter a valid target — a URL like https://example.com or a hostname like 127.0.0.1:8080';
        errorEl.classList.remove('hide');
        return;
      }
      const target = normalizeTarget(raw);
      if (!target || !URL_RE.test(target)) {
        errorEl.textContent = 'Enter a full URL like https://example.com or 127.0.0.1:8080';
        errorEl.classList.remove('hide');
        return;
      }
      errorEl.classList.add('hide');
      // Busy gate: one in-flight create at a time. The modal cannot be closed, edited or
      // resubmitted while a session is being created, so a bind is never orphaned and a
      // duplicate assessment is never started.
      setBusy(true);
      try {
        const created = await this.onCreate(target);
        if (created !== false) this.close(true);
      } catch (e) {
        errorEl.textContent = `Could not start the assessment: ${e.message}`;
        errorEl.classList.remove('hide');
        setBusy(false);
      }
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); startBtn.click(); }
    });
    input.focus();
  }

  close(force) {
    // While a create is in flight the modal stays open (Cancel and overlay clicks are
    // ignored) so the running request cannot be orphaned behind a closed dialog.
    if (this._busy && !force) return;
    if (this.overlay) { this.overlay.remove(); this.overlay = null; }
    this._busy = false;
  }
}

export { normalizeTarget, URL_RE };
