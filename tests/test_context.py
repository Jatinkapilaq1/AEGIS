"""Context resolver tests (contract §6, docs/product/17)."""
import time

from aegis.context import ContextResolver, normalize_asset
from aegis.web.driver import Session, Registry


def make_session(target, sid=None):
    return Session(sid or f"s_{abs(hash(target))}", target)


def empty_registry():
    """A Registry isolated from the live data/sessions directory."""
    reg = Registry()
    reg.sessions = {}
    return reg


def test_normalize_asset():
    assert normalize_asset("https://Example.com:8080/x/y") == "example.com"
    assert normalize_asset("http://a.b.c/") == "a.b.c"
    assert normalize_asset("") == ""
    assert normalize_asset(None) == ""


def test_resolution_explicit_beats_latest():
    reg = empty_registry()
    reg.sessions["s1"] = make_session("http://latest.test", "s1")
    reg.sessions["s2"] = make_session("http://explicit.test", "s2")
    r = ContextResolver(reg)
    ctx = r.resolve(asset="http://explicit.test", registry=reg)
    assert ctx.session_id == "s2"


def test_resolution_pinned_beats_latest():
    reg = empty_registry()
    reg.sessions["s1"] = make_session("http://first.test", "s1")
    reg.sessions["s2"] = make_session("http://second.test", "s2")
    r = ContextResolver(reg)
    r.set_pins({"asset": "http://first.test"})
    ctx = r.resolve(registry=reg)
    assert ctx.session_id == "s1"


def test_resolution_defaults_to_latest_session():
    reg = empty_registry()
    s1 = make_session("http://a.test", "s1")
    s2 = make_session("http://b.test", "s2")
    s1.created_at = time.time() - 100
    s2.created_at = time.time()
    reg.sessions["s1"] = s1
    reg.sessions["s2"] = s2
    r = ContextResolver(reg)
    ctx = r.resolve(registry=reg)
    assert ctx.session_id == "s2"
    assert ctx.asset == "http://b.test"


def test_finding_index_never_guessed():
    reg = empty_registry()
    s = make_session("http://a.test", "s1")
    s.data["findings"] = [{"severity": "high", "name": "X"}, {"severity": "low", "name": "Y"}]
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    ctx = r.resolve(session_id="s1", finding_index=1, registry=reg)
    assert ctx.finding_index == 1
    assert ctx.finding == s.data["findings"][1]
    ctx2 = r.resolve(session_id="s1", registry=reg)
    assert ctx2.finding is None and ctx2.finding_index is None
    ctx3 = r.resolve(session_id="s1", finding_index=99, registry=reg)
    assert ctx3.finding is None and ctx3.finding_index is None


def test_defaults_and_pins_roundtrip():
    r = ContextResolver(None)
    assert r.defaults()["format"] == "pdf"
    r.set_defaults({"format": "docx", "autopilot": True})
    assert r.defaults()["format"] == "docx"
    assert r.defaults()["autopilot"] is True
    r.set_defaults({"format": None})
    assert r.defaults()["format"] == "docx"


def test_context_to_dict_shape():
    reg = empty_registry()
    s = make_session("http://a.test", "s1")
    s.data["findings"] = [{"severity": "critical", "name": "RCE"}]
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    ctx = r.resolve(session_id="s1", finding_index=0, registry=reg)
    d = ctx.to_dict()
    assert set(d) >= {"asset", "session_id", "report", "finding_index", "finding",
                      "defaults", "pinned"}
    assert d["finding"]["name"] == "RCE"
    assert d["session_id"] == "s1"


# ---- CR3 §13.6: node/evid deep-link refs resolve through the context stack ----

def _investigation_session(sid="s1"):
    s = Session(sid, "http://a.test")
    s.data["findings"] = [
        {"severity": "high", "name": "SQLi", "matched_at": "https://a.test/x",
         "source": "Nuclei", "evidence": "sqli detected"},
        {"severity": "low", "name": "X", "matched_at": "https://a.test/y",
         "source": "Zap", "evidence": "weak header"},
    ]
    from aegis.intel.evidence import evidence_for_session
    s.data["evidence"] = evidence_for_session(s)
    from aegis.reasoning.graph import build_attack_graph
    s.data["attack_graph"] = build_attack_graph(
        s.data["findings"], {"steps": [{"title": "Exploit SQLi"}]}, sid,
        evidence=s.data["evidence"]["evidence"])
    return s


def test_node_ref_resolves_through_context_stack():
    reg = empty_registry()
    s = _investigation_session()
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    node = s.data["attack_graph"]["nodes"][0]
    ctx = r.resolve(session_id="s1", node=node["id"], registry=reg)
    assert ctx.node is not None
    assert ctx.node["id"] == node["id"]
    assert ctx.node_tier == node["tier"]


def test_evid_ref_resolves_through_context_stack():
    reg = empty_registry()
    s = _investigation_session()
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    rec = s.data["evidence"]["evidence"][0]
    ctx = r.resolve(session_id="s1", evid=rec["id"], registry=reg)
    assert ctx.evid is not None
    assert ctx.evid["id"] == rec["id"]
    assert ctx.evid_tier == "observed"


def test_unresolvable_node_is_hypothesis_never_fabricated():
    reg = empty_registry()
    s = _investigation_session()
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    ctx = r.resolve(session_id="s1", node=f"node:{s.sid}:step:99", registry=reg)
    assert ctx.node is None
    assert ctx.node_tier == "hypothesis"


def test_unresolvable_evid_is_hypothesis_never_fabricated():
    reg = empty_registry()
    s = _investigation_session()
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    ctx = r.resolve(session_id="s1", evid=f"evid:{s.sid}:ev:99", registry=reg)
    assert ctx.evid is None
    assert ctx.evid_tier == "hypothesis"


def test_cross_session_ref_is_hypothesis():
    reg = empty_registry()
    s = _investigation_session()
    reg.sessions["s1"] = s
    r = ContextResolver(reg)
    ctx = r.resolve(session_id="s1", node="node:other:entry:0", registry=reg)
    assert ctx.node is None and ctx.node_tier == "hypothesis"


def test_no_session_never_fabricates_tier():
    r = ContextResolver(None)
    ctx = r.resolve(registry=empty_registry(), node="node:s1:entry:0")
    assert ctx.node is None and ctx.node_tier == "hypothesis"
    ctx = r.resolve(registry=empty_registry(), evid="evid:s1:ev:0")
    assert ctx.evid is None and ctx.evid_tier == "hypothesis"

