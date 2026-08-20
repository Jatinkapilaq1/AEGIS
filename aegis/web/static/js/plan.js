// plan.js - CR4 PlanPanel: review / consent / step-consent surface for the bound
// session. Thin store subscriber; renders `store.plan` (record + envelope + stale
// flag) and re-renders when it changes. No component owns truth; every decision goes
// through the authorization-only endpoints (`/api/plans/.../decision`), never a local
// write. Replay of `plan.*` events is render-only (contract §10).
import { store } from './store.js';
import { esc } from './renderer.js';

const LABELS = {
  proposed: 'proposed', approved: 'approved', rejected: 'rejected',
  running: 'running', aborted: 'aborted', complete: 'complete',
};
const STEP_STATES = ['pending', 'awaiting_consent', 'running', 'completed', 'aborted'];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export class PlanPanel {
  constructor(container, { onDecide, onStepDecide, onRestart } = {}) {
    this.el = container;
    this.onDecide = onDecide || (() => {});
    this.onStepDecide = onStepDecide || (() => {});
    this.onRestart = onRestart || (() => {});
    store.subscribe((s) => this._render(s));
  }

  _render(state) {
    const slice = state.plan || { plan: null, stale: false };
    const plan = slice.plan;
    const host = document.createElement('div');

    const head = document.createElement('div');
    head.className = 'inv-head';
    head.appendChild(el('span', 'inv-title', 'Plan'));
    const meta = el('span', 'inv-meta');
    if (plan) {
      const status = plan.status || 'proposed';
      meta.appendChild(el('span', `badge inv-${status}`, LABELS[status] || status));
      meta.appendChild(el('span', 'plan-ver', `v${plan.version ?? 1}`));
      if (plan.author) meta.appendChild(el('span', 'plan-author', plan.author));
    }
    head.appendChild(meta);
    host.appendChild(head);

    if (!plan) {
      const empty = el('div', 'panel-empty',
        'No plan. Ask AEGIS with /plan after a scan to review the assessment as an '
        + 'approve-step-by-step sequence.');
      host.appendChild(empty);
      this._replace(host);
      return;
    }

    // Contract §9: a stale plan is labeled and offers re-proposal; it is never shown as
    // current, and it never runs. The REST snapshot computes staleness on read; a
    // `plan.stale` envelope also marks it here.
    const stale = !!slice.stale;
    if (stale) {
      const banner = el('div', 'plan-banner stale');
      banner.appendChild(el('span', 'plan-banner-title', 'Stale plan'));
      banner.appendChild(el('div', 'plan-banner-text',
        'The underlying assessment moved past this plan\u2019s snapshot. It is not '
        + 'executable and its approvals no longer apply.'));
      host.appendChild(banner);
    }

    const card = el('div', 'plan-card');
    const goal = el('div', 'plan-goal');
    goal.textContent = plan.goal || '';
    card.appendChild(goal);

    const metaRow = el('div', 'plan-meta');
    metaRow.appendChild(el('span', 'plan-field', `target: ${esc(plan.target || '')}`));
    metaRow.appendChild(el('span', 'plan-field',
      `autopilot: ${plan.autopilot ? 'on' : 'off'}`));
    metaRow.appendChild(el('span', 'plan-field', `hypothesis: ${plan.hypothesis ? 'yes' : 'no'}`));
    card.appendChild(metaRow);

    if (plan.decision && plan.decision.decision) {
      card.appendChild(el('div', 'plan-decision',
        `decision: ${plan.decision.decision} by ${plan.decision.by || 'user'}`));
    }

    const steps = Array.isArray(plan.steps) ? plan.steps : [];
    if (steps.length) {
      const list = el('div', 'plan-steps');
      steps.forEach((s, i) => {
        const row = el('div', `plan-step ${STEP_STATES.includes(s.state) ? s.state : 'pending'}`);
        const num = el('span', 'plan-step-n', String(i + 1));
        const body = el('div', 'plan-step-body');
        const top = el('div', 'plan-step-top');
        top.appendChild(el('span', 'plan-step-intent', s.intent || ''));
        top.appendChild(el('span', 'plan-step-state', s.state || 'pending'));
        if (s.target_changing) {
          top.appendChild(el('span', 'plan-step-tc', 'target-changing'));
        }
        body.appendChild(top);
        if (s.rationale) body.appendChild(el('div', 'plan-step-why', s.rationale));
        if (s.refs && s.refs.length) {
          const refs = el('div', 'refs');
          for (const ref of s.refs) {
            const label = typeof ref === 'string' ? ref
              : (ref && (ref.ref || ref.text)) || '';
            if (label) refs.appendChild(el('span', 'ref-chip', label));
          }
          body.appendChild(refs);
        }
        if (s.result) body.appendChild(el('div', 'plan-step-result', `result: ${s.result}`));
        row.appendChild(num);
        row.appendChild(body);

        // Consent affordance: only the step the runner is waiting on is offered for
        // approval (decision endpoint is authorization-only; execution flows from the
        // worker after the consent record exists). While running, the gated step is in
        // `awaiting_consent` (contract §4.3); autopilot steps skip it entirely.
        if (plan.status === 'running' && s.state === 'awaiting_consent'
            && this._awaitingIndex === i) {
          const actions = el('div', 'plan-step-actions');
          const approve = el('button', 'btn small', s.target_changing
            ? 'Approve step' : 'Approve step');
          approve.onclick = () => this.onStepDecide(plan.plan_id, s.index, 'approved');
          const reject = el('button', 'btn small ghost', 'Reject');
          reject.onclick = () => this.onStepDecide(plan.plan_id, s.index, 'aborted');
          actions.appendChild(approve);
          actions.appendChild(reject);
          body.appendChild(actions);
        }
        list.appendChild(row);
      });
      card.appendChild(list);
    } else {
      card.appendChild(el('div', 'panel-empty', 'No steps in this plan.'));
    }

    const actions = el('div', 'plan-actions');
    if (plan.status === 'proposed') {
      const approve = el('button', 'btn small primary', 'Approve plan');
      const reject = el('button', 'btn small ghost', 'Reject');
      const autoWrap = el('label', 'plan-autopilot');
      const auto = document.createElement('input');
      auto.type = 'checkbox';
      auto.id = `plan-auto-${plan.plan_id}`;
      autoWrap.appendChild(auto);
      autoWrap.appendChild(el('span', 'plan-autopilot-label',
        'autopilot (non-target-changing steps)'));
      approve.onclick = () => this.onDecide(plan.plan_id, 'approve', auto.checked);
      reject.onclick = () => this.onDecide(plan.plan_id, 'reject', null);
      actions.appendChild(autoWrap);
      actions.appendChild(approve);
      actions.appendChild(reject);
    } else if (plan.status === 'approved' || plan.status === 'running') {
      const cancel = el('button', 'btn small ghost', 'Cancel plan');
      cancel.onclick = () => this.onDecide(plan.plan_id, 'cancel', null);
      actions.appendChild(cancel);
    }
    // Contract §9/§10: stale or terminal plans offer re-proposal ("continue plan") —
    // a fresh plan_id with full re-consent; autopilot does not survive.
    if (stale || plan.status === 'complete' || plan.status === 'aborted'
        || plan.status === 'rejected') {
      const re = el('button', 'btn small', 'Continue plan');
      re.onclick = () => this.onRestart(plan.plan_id);
      actions.appendChild(re);
    }
    card.appendChild(actions);

    if (plan.envelope && plan.envelope.snapshot) {
      const snap = el('div', 'plan-envelope');
      const parts = Object.entries(plan.envelope.snapshot)
        .map(([k, v]) => `${k}:${v}`).join(' · ');
      snap.textContent = `envelope: ${parts}`;
      card.appendChild(snap);
    }

    host.appendChild(card);
    this._replace(host);
  }

  // The runner's pending gate is whichever step index the plan is asking about; we
  // resolve it by reading the latest plan status. When nothing is waiting for consent,
  // no step gets an approve affordance, so no plan-level consent can launder a step
  // approval.
  get _awaitingIndex() {
    const plan = (store.getState().plan || {}).plan;
    if (!plan || plan.status !== 'running') return -1;
    const awaiting = (plan.steps || []).filter((s) => s.state === 'awaiting_consent');
    const idx = (plan.steps || []).indexOf(awaiting[0]);
    return idx;
  }

  _replace(host) {
    this.el.textContent = '';
    this.el.appendChild(host);
  }
}
