"""Conversation memory (docs/product/16 §5, conversation contract §6).

The AI's prompt is bounded by construction: resolved context stack + findings digest +
rolling summary + last N raw turns — never the full transcript. Older turns compact into
`memory.compacted` events with a deterministic, offline summary (topics/decisions, no
fabrication). Pinned artifacts are exempt from compaction. The log stays append-only; only
what a prompt includes changes.
"""
import time

from aegis.artifacts import REGISTRY as artifact_registry

MAX_RAW_TURNS = 12
MAX_DIGEST_LINES = 10
MAX_PROMPT_TOKENS = 3200
COMPACT_THRESHOLD = 2 * MAX_RAW_TURNS

TURN_KINDS = ("user", "intent", "chat", "llm")


def approx_tokens(text):
    return len(text or "") // 4


def build_digest(session, cap=MAX_DIGEST_LINES):
    findings = session.data.get("findings") if session else None
    if not findings:
        return []
    lines = []
    for idx, f in enumerate(findings[:cap]):
        sev = f.get("severity", "?")
        lines.append(
            f"[{idx}] [{sev}] {f.get('name')} at {f.get('matched_at', '')}: "
            f"{(f.get('info') or '')[:180]}")
    return lines


def rolling_summary(session):
    if not session:
        return None
    for ev in reversed(session.events):
        if ev.get("kind") == "compacted":
            return ev.get("text")
    return None


def _compaction_boundary(session):
    """Index after the last compacted event (default 0)."""
    boundary = 0
    for ev in session.events:
        if ev.get("kind") == "compacted":
            boundary = int(ev.get("compacted_until") or 0)
    return boundary


def _turn_lines(session, after=0):
    """Turn events (role, text) after an index. llm.* metadata is not a message."""
    out = []
    for ev in session.events[after:]:
        kind = ev.get("kind")
        if kind in ("user", "chat", "intent"):
            role = "user" if kind == "user" else "assistant"
            out.append((role, ev.get("text") or "", ev))
    return out


def last_raw_turns(session, n=MAX_RAW_TURNS, after=0):
    return [{"role": r, "text": t} for r, t, _ in _turn_lines(session, after)[-n:]]


def compact(session):
    """Compact all turn events older than the last N into one `memory.compacted` event.

    Deterministic and offline: the summary lists, per compacted message, the role and the
    first 80 characters. Turn events that reference a pinned artifact are exempt and stay
    raw. Returns the new event, or None if there is nothing to compact.
    """
    if not session:
        return None
    boundary = _compaction_boundary(session)
    turns = _turn_lines(session, boundary)
    if len(turns) <= COMPACT_THRESHOLD:
        return None

    keep = turns[-MAX_RAW_TURNS:]
    compacted = turns[:-MAX_RAW_TURNS]

    # exempt turns that reference a pinned artifact (stay raw)
    exempt = []
    for role, text, ev in compacted:
        for ref in (ev.get("artifacts") or []):
            aid = ref.split(":", 1)[1] if ref.startswith("artifact:") else None
            if aid and artifact_registry.is_pinned(aid):
                exempt.append(ev)
                break
    compacted = [t for t in compacted if t[2] not in exempt]

    summary_lines = []
    for role, text, ev in compacted:
        snippet = (text or "").replace("\n", " ").strip()[:80]
        if snippet:
            summary_lines.append(f"[{role}] {snippet}")
    if not summary_lines:
        return None

    keep_evs = [t[2] for t in keep] + exempt
    keep_first = min(session.events.index(ev) for ev in keep_evs)
    until = keep_first
    event = {
        "kind": "compacted",
        "text": (f"({len(compacted)} earlier turns compacted) "
                 + " | ".join(summary_lines)),
        "compacted_until": until,
        "ts": time.time(),
    }
    session._append(event)
    return event


def build_prompt_context(session, context, message=None, n=MAX_RAW_TURNS):
    """Assemble the bounded prompt inputs for one turn. Returns a dict with `stack`,
    `digest`, `summary`, `turns`, and `tokens`. Never includes the full transcript."""
    turns = last_raw_turns(session, n=n, after=_compaction_boundary(session))
    digest = build_digest(session)
    summary = rolling_summary(session)
    stack = context.to_dict() if context else {}
    assembled = {
        "stack": stack,
        "digest": digest,
        "summary": summary,
        "turns": turns,
    }
    prompt = _render_prompt(assembled, message=message)
    assembled["tokens"] = approx_tokens(prompt)
    return assembled


def _render_prompt(ctx, message=None):
    parts = []
    stack = ctx["stack"]
    if stack:
        parts.append("Context: " + _compact_json(stack))
    if ctx["digest"]:
        parts.append("Findings digest:\n" + "\n".join(ctx["digest"]))
    if ctx["summary"]:
        parts.append("Earlier conversation summary:\n" + ctx["summary"])
    if ctx["turns"]:
        parts.append("Recent conversation:\n" + "\n".join(
            f"{t['role']}: {t['text'][:400]}" for t in ctx["turns"]))
    if message:
        parts.append(f"User question: {message}")
    return "\n\n".join(parts)


def _compact_json(obj):
    import json
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
