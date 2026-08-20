// refs.js - CR3 deep-link resolution (client mirror of aegis/intel/refs.py §7).
//
// Pure functions, no DOM, no store import: resolveRef(state, ref) reads the store
// slices it is handed and returns an honest resolution descriptor. The renderer and
// panels consume the descriptor; nothing here mutates state. Resolution is deterministic
// and session-scoped: a structurally valid id that no longer exists resolves to
// `present: false` so the UI can honestly say "no longer present in the latest
// projection" (§7.5) instead of silently selecting something else.

const SID = '[A-Za-z0-9_-]{1,64}';
const NODE_RE = new RegExp(`^node:(${SID}):(entry|finding|step|impact|empty):(\\d+)$`);
const EVID_RE = new RegExp(`^evid:(${SID}):ev:(\\d+)$`);
const FINDING_RE = new RegExp(`^finding:(${SID}):(\\d+)$`);

export const KIND_LABELS = {
  node: 'node', evid: 'evidence', finding: 'finding',
};

// ---- structural parse (mirrors aegis.intel.refs.parse_*) ----
export function parseRef(ref) {
  if (typeof ref !== 'string' || !ref) return null;
  let m = NODE_RE.exec(ref);
  if (m) return { kind: 'node', sid: m[1], sub: m[2], index: Number(m[3]), id: ref };
  m = EVID_RE.exec(ref);
  if (m) return { kind: 'evid', sid: m[1], seq: Number(m[2]), id: ref };
  m = FINDING_RE.exec(ref);
  if (m) return { kind: 'finding', sid: m[1], index: Number(m[2]), id: ref };
  return null;
}

// A session/asset/artifact ref is a valid layer ref but not an investigation deep link;
// it renders inert, never as a selectable node/evidence/finding.
export function isContextRef(ref) {
  return typeof ref === 'string' &&
    (ref.startsWith('session:') || ref.startsWith('asset:') || ref.startsWith('artifact:'));
}

// ---- deterministic resolution against live store slices ----
// state: { context: {session_id}, assessment: {findings}, evidence: {records},
//         graph: {nodes} }.
// Returns { present, reason?, kind, tier, label, select, ref } where `select` is the
// store.selection patch that restores the exact context (§7.4/§9).
export function resolveRef(state, ref) {
  const parsed = parseRef(ref);
  if (!parsed) return { present: false, reason: 'invalid address', ref };
  const sid = state?.context?.session_id || null;
  if (parsed.sid !== sid) {
    return { present: false, reason: 'reference is from another session', ref,
             kind: parsed.kind };
  }
  switch (parsed.kind) {
    case 'finding': {
      const findings = state?.assessment?.findings || [];
      const f = findings[parsed.index];
      if (!f) return { present: false, reason: 'no longer present in the latest projection',
                       kind: 'finding', ref };
      // §9 coordination: a finding deep link also selects the finding's graph node so the
      // attack graph highlights it (the node carries `findings: [finding ref]`).
      const select = { finding_index: parsed.index };
      const nodes = state?.graph?.nodes || [];
      const match = nodes.find((n) => Array.isArray(n.findings) && n.findings.includes(ref));
      if (match) select.node_id = match.id;
      return { present: true, kind: 'finding', tier: 'observed', ref,
               label: f.name || `finding ${parsed.index}`, select };
    }
    case 'evid': {
      const records = state?.evidence?.records || [];
      const r = records.find((rec) => rec.id === ref);
      if (!r) return { present: false, reason: 'no longer present in the latest projection',
                       kind: 'evid', ref };
      return { present: true, kind: 'evid', tier: 'observed', ref,
               label: `${r.engine || 'engine'} · ev:${r.seq}`,
               select: { evid_id: r.id } };
    }
    case 'node': {
      const nodes = state?.graph?.nodes || [];
      const n = nodes.find((nd) => nd.id === ref);
      if (!n) return { present: false, reason: 'no longer present in the latest projection',
                       kind: 'node', ref };
      const select = { node_id: n.id };
      // §9 coordination: selecting a node also surfaces its first finding (if any).
      const fref = (n.findings || []).find((x) => FINDING_RE.test(x));
      if (fref) {
        const fm = FINDING_RE.exec(fref);
        if (fm && Number(fm[2]) < (state?.assessment?.findings || []).length) {
          select.finding_index = Number(fm[2]);
        }
      }
      return { present: true, kind: 'node', tier: n.tier || 'hypothesis', ref,
               label: `${n.kind || 'node'} · ${n.label || n.id}`,
               sub: n.kind, select };
    }
    default:
      return { present: false, reason: 'unknown reference kind', ref };
  }
}
