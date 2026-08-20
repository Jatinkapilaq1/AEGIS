// api.js - thin fetch wrappers over the AEGIS workspace API.
// All JSON, all additive; never touches the DOM. Errors surface via throw so the
// store can notify.

async function _json(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (e) { /* noop */ }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const api = {
  health: () => _json('/api/health'),
  healthDeps: () => _json('/api/health/dependencies'),
  metrics: () => _json('/api/metrics'),
  capabilities: () => _json('/api/capabilities'),
  sessions: () => _json('/api/sessions'),
  reports: () => _json('/api/reports'),
  context: () => _json('/api/context'),
  prefs: (body) => _json('/api/context/prefs', { method: 'POST', body: JSON.stringify(body) }),
  intent: (message, session_id = '') =>
    _json('/api/intent', { method: 'POST',
      body: JSON.stringify(session_id ? { message, session_id } : { message }) }),
  turn: (session_id, message, intent = '', slots = {}, finding_index = null) =>
    _json('/turn', { method: 'POST', body: JSON.stringify({ session_id, message, intent, slots, finding_index }) }),
  stop: (session_id) =>
    _json('/stop', { method: 'POST', body: JSON.stringify({ session_id }) }),
  createSession: (target) =>
    _json('/api/sessions', { method: 'POST', body: JSON.stringify({ target }) }),
  artifacts: (sid = '') => _json(`/api/artifacts${sid ? `?sid=${encodeURIComponent(sid)}` : ''}`),
  artifact: (aid) => _json(`/api/artifacts/${encodeURIComponent(aid)}`),
  events: (sid, since = 0) => _json(`/api/sessions/${encodeURIComponent(sid)}/events?since=${since}`),
  answer: (sid, answer) =>
    _json(`/api/sessions/${encodeURIComponent(sid)}/answer`, {
      method: 'POST', body: JSON.stringify({ answer }),
    }),
  evidence: (sid) => _json(`/api/sessions/${encodeURIComponent(sid)}/evidence`),
  graph: (sid) => _json(`/api/sessions/${encodeURIComponent(sid)}/graph`),
  plan: (sid) => _json(`/api/sessions/${encodeURIComponent(sid)}/plan`),
  planById: (pid) => _json(`/api/plans/${encodeURIComponent(pid)}`),
  planDecision: (pid, decision, autopilot) =>
    _json(`/api/plans/${encodeURIComponent(pid)}/decision`, {
      method: 'POST', body: JSON.stringify({ decision, autopilot: autopilot ?? null }),
    }),
  planStepDecision: (pid, index, decision) =>
    _json(`/api/plans/${encodeURIComponent(pid)}/steps/${index}/decision`, {
      method: 'POST', body: JSON.stringify({ decision }),
    }),
  planRestart: (pid) =>
    _json(`/api/plans/${encodeURIComponent(pid)}/restart`, { method: 'POST' }),
  rederive: (sid) =>
    _json(`/api/sessions/${encodeURIComponent(sid)}/graph/rederive`, {
      method: 'POST', body: JSON.stringify({}),
    }),
  report: (sid, fmt = 'pdf') => `/api/sessions/${encodeURIComponent(sid)}/report?fmt=${fmt}`,
  generateReport: (sid, fmt = 'pdf') =>
    _json(`/api/sessions/${encodeURIComponent(sid)}/report?fmt=${fmt}`, { method: 'POST' }),
  reportDownload: (name) => `/api/reports/${encodeURIComponent(name)}`,
  assistant: (message) =>
    _json(`/api/assistant?message=${encodeURIComponent(message)}`),
  // CR4-B participants (flag-gated server-side; 404 when FEATURE_AGENTS is off).
  participants: () => _json('/api/participants'),
  delegate: (pid, session_id, message, capability = '') =>
    _json(`/api/participants/${encodeURIComponent(pid)}/delegate`, {
      method: 'POST', body: JSON.stringify({ session_id, message, capability }),
    }),
};
