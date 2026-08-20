"""Context resolver (docs/product/17_CONTEXT_ENGINE.md, conversation contract §6).

Resolution order: explicit > recent > pinned > default > empty. Never guesses — an
unresolvable slot stays None and is either filled by one clarification question or handled
gracefully by the caller. The resolved stack is the subject every AI response references.

CR3 (§7, §13.6): `node`/`evid` deep-link refs resolve through the same stack, against the
bound session only. A structurally valid ref that cannot resolve (wrong session, or gone
from the latest projection) is reported as tier `hypothesis` — never fabricated into an
observed/derived tier.
"""
from dataclasses import dataclass, field

from aegis.intel import refs as refs_mod
from aegis.web.auth import effective_owner

DEFAULT_FORMAT = "pdf"
DEFAULT_DEPTH = "normal"


@dataclass
class Context:
    """The resolved context stack for one turn. `session` is the live Session object;
    the dict form (to_dict) is what GET /api/context returns to the client."""
    asset: str = None
    session_id: str = None
    session: object = None
    report: str = None
    finding: dict = None
    finding_index: int = None
    node: dict = None
    node_tier: str = None
    evid: dict = None
    evid_tier: str = None
    defaults: dict = field(default_factory=dict)
    pinned: dict = field(default_factory=dict)
    # CR4-B: the producing participant for this turn (participant contract §3). Set by
    # the routing context; artifact-producing handlers stamp manifests from it. Default
    # `aegis`; never null.
    author: str = "aegis"

    def to_dict(self):
        finding = self.finding or {}
        node = self.node or {}
        evid = self.evid or {}
        return {
            "asset": self.asset,
            "session_id": self.session_id,
            "report": self.report,
            "finding_index": self.finding_index,
            "finding": {
                "name": finding.get("name"),
                "severity": finding.get("severity"),
                "matched_at": finding.get("matched_at"),
            } if finding else None,
            "node": {
                "id": node.get("id"),
                "kind": node.get("kind"),
                "label": node.get("label"),
                "tier": node.get("tier"),
            } if node else None,
            "node_tier": self.node_tier,
            "evid": {
                "id": evid.get("id"),
                "engine": evid.get("engine"),
                "seq": evid.get("seq"),
                "matched_at": evid.get("matched_at"),
            } if evid else None,
            "evid_tier": self.evid_tier,
            "defaults": dict(self.defaults),
            "pinned": dict(self.pinned),
        }

    def __bool__(self):
        return bool(self.asset or self.session_id or self.report or self.finding)


def normalize_asset(url):
    """Normalize a target/asset to its hostname for matching (https://x/y -> x)."""
    if not url:
        return ""
    value = (url or "").strip().lower().rstrip("/")
    if "://" in value:
        value = value.split("://", 1)[1]
    return value.split("/")[0].split(":")[0].rstrip(".")


class ContextResolver:
    def __init__(self, registry=None, defaults=None):
        self._registry = registry
        self._pins = {}
        self._defaults = defaults or {
            "format": DEFAULT_FORMAT,
            "depth": DEFAULT_DEPTH,
            "autopilot": False,
        }

    # ---- persisted pins / preferences ----
    def set_pins(self, pins):
        if pins:
            self._pins = {k: v for k, v in pins.items() if v}

    def pins(self):
        return dict(self._pins)

    def set_defaults(self, defaults):
        merged = dict(self._defaults)
        merged.update({k: v for k, v in (defaults or {}).items() if v is not None})
        self._defaults = merged

    def defaults(self):
        return dict(self._defaults)

    # ---- resolution ----
    def resolve(self, asset=None, session_id=None, report=None, finding_index=None,
                node=None, evid=None, registry=None, owner=None):
        """Resolve the context stack. PR-SEC-02 (§5.6): when `owner` is given, every
        candidate session (bound, asset-match, pinned, latest) must be owned by it —
        defaults can never cross an identity boundary. `owner=None` (or "anonymous" in
        anonymous mode) resolves exactly as pre-PR-SEC-02."""
        registry = registry or self._registry

        def _usable(s):
            if owner is None:
                return True
            return effective_owner(s) == owner

        sessions = registry.list() if registry else []
        if owner is not None:
            sessions = [e for e in sessions
                        if registry.get(e["sid"]) is not None
                        and _usable(registry.get(e["sid"]))]
        latest = sessions[0] if sessions else None

        # asset: explicit > pinned > (bound session target) > latest session target
        resolved_asset = asset or self._pins.get("asset")
        bound = None
        if session_id and registry:
            bound = registry.get(session_id)
            if bound is not None and not _usable(bound):
                bound = None

        if resolved_asset is None and bound is not None:
            resolved_asset = bound.target
        if resolved_asset is None and latest is not None:
            resolved_asset = latest["target"]

        # session: explicit > asset match (most recent) > pinned > latest
        session = bound
        if session is None and resolved_asset:
            key = normalize_asset(resolved_asset)
            cand = [s for s in sessions
                    if normalize_asset(s["target"]) == key]
            if cand:
                session = registry.get(cand[0]["sid"]) if registry else None
        if session is None and self._pins.get("session_id") and registry:
            _pinned = registry.get(self._pins["session_id"])
            if _pinned is not None and _usable(_pinned):
                session = _pinned
        if session is None and latest is not None and registry:
            session = registry.get(latest["sid"])

        # report: explicit > (session.report / data.report) > pinned > latest report file
        resolved_report = report or self._pins.get("report")
        if resolved_report is None and session is not None:
            resolved_report = session.report or (session.data.get("report") or {}).get("path")

        # finding: explicit index only — never guessed
        resolved_finding = None
        resolved_finding_index = finding_index
        if session is not None and finding_index is not None:
            findings = session.data.get("findings") or []
            try:
                resolved_finding = findings[int(finding_index)]
            except (ValueError, TypeError, IndexError):
                resolved_finding_index = None

        # CR3 (§7, §13.6): node/evid deep-link refs resolve against the bound session.
        # Unresolvable (wrong session, invalid, or gone from the latest projection) is
        # reported as tier `hypothesis` — never fabricated into an observed/derived tier.
        resolved_node, node_tier = None, None
        if node is not None:
            n = refs_mod.resolve_node(session, node) if session is not None else None
            if n is not None:
                resolved_node, node_tier = n, n.get("tier") or "hypothesis"
            else:
                node_tier = "hypothesis"
        resolved_evid, evid_tier = None, None
        if evid is not None:
            e = refs_mod.resolve_evid(session, evid) if session is not None else None
            if e is not None:
                resolved_evid, evid_tier = e, "observed"
            else:
                evid_tier = "hypothesis"

        return Context(
            asset=resolved_asset,
            session_id=session.sid if session else None,
            session=session,
            report=resolved_report,
            finding=resolved_finding,
            finding_index=resolved_finding_index,
            node=resolved_node,
            node_tier=node_tier,
            evid=resolved_evid,
            evid_tier=evid_tier,
            defaults=dict(self._defaults),
            pinned=dict(self._pins),
        )
