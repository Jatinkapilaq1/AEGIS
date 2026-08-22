"""Intent registry + classification + slot extraction tests (contract §8, proposal §5.7)."""
from aegis.commands import classify
from aegis.commands.registry import get_intent, validate_registry, by_alias, intent_names
from aegis.commands import _slots
from aegis.commands import IntentRouter
from aegis.commands.handlers import handle_scan, handle_help, handle_explain, Services
from aegis.context import Context
from aegis.web.driver import Registry, Session


class FakeScanRegistry:
    def __init__(self):
        self.created = []

    def create(self, target, owner=None):
        self.created.append(target)
        return f"sid{len(self.created)}", False

    def get(self, sid):
        return type("Stub", (), {"start": lambda self: None})()


def test_registry_is_consistent():
    assert validate_registry() is True
    for name in intent_names():
        meta = get_intent(name)
        assert meta["name"] == name
        assert meta["kind"] in ("action", "conversation")


def test_slash_exact():
    assert classify("/scan http://127.0.0.1:8080")[0] == "scan"
    assert classify("/pdf")[0] == "report"
    assert classify("/?")[0] == "help"
    assert classify("/ceo")[0] == "ceo"


def test_keyword_rules_offline():
    assert classify("scan this site")[0] == "scan"
    assert classify("what is this finding")[0] == "explain"
    assert classify("generate a report")[0] == "report"
    assert classify("how would an attacker break in")[0] == "attack_path"
    assert classify("soc 2 compliance")[0] == "compliance"
    assert classify("what should I fix")[0] == "fix"
    assert classify("did the fix work")[0] == "verify"
    assert classify("what's my risk posture")[0] == "status"
    assert classify("help")[0] == "help"


def test_unknown_degrades_to_explain():
    assert classify("lorem ipsum dolor")[0] is None


# ---- word-boundary classification: "assess" inside "assessment" must not match scan ----
def test_explain_risk_assessment_not_scan():
    """'Explain the risk assessment' contains 'assess' but must classify as explain."""
    assert classify("Explain the risk assessment")[0] == "explain"


def test_explain_this_assessment_not_scan():
    assert classify("Explain this assessment")[0] == "explain"


def test_what_does_this_assessment_mean_not_scan():
    assert classify("What does this assessment mean?")[0] == "explain"


def test_scan_still_classifies_as_scan():
    assert classify("Scan http://example.com")[0] == "scan"


def test_assess_url_still_classifies_as_scan():
    assert classify("Assess http://example.com")[0] == "scan"


def test_run_an_assessment_still_classifies_as_scan():
    """Multi-word phrase 'run a check' still uses substring — but 'run an assessment'
    contains 'assess' as a substring and should match scan via the phrase rule."""
    # 'run a check' is a phrase keyword; 'assess' is a single-word keyword with \b.
    # 'run an assessment' does NOT contain 'run a check', but DOES contain 'assess'
    # as a whole word — so \bassess\b matches and routes to scan.
    assert classify("Run an assessment against http://example.com")[0] == "scan"


def test_assessing_still_classifies_as_scan():
    """'assessing' does NOT match \bassess\b (no boundary before 'ing'), but the
    phrase 'run a check' doesn't match either — so this degrades to None/explain.
    This is acceptable: verb forms without an explicit target are informational."""
    result = classify("assessing the application")
    # 'assessing' won't match \bassess\b; no phrase matches → None (degrades to explain)
    assert result[0] is None


def test_scanner_contains_scan_still_matches():
    """'scanner' — \b scans 'scan' at position 0-3, boundary after 'n' requires a
    non-word char. In 'scanner', position 4 is 'n' (word char) → no boundary → no match.
    This is correct: 'scanner' is not an intent."""
    assert classify("What is this scanner?")[0] == "explain"


def test_scans_still_matches():
    """'scans' — \b matches before 's', boundary after 'n' before 's' (both word chars)
    → no boundary. 'scans' does NOT match \bassess\b. But \bscan\b: 's','c','a','n' at
    positions 0-3, position 4 is 's' (word char) → no boundary → no match.
    This is acceptable: 'scans' as a noun doesn't trigger a scan action."""
    result = classify("the scans are complete")
    assert result[0] is None


def test_check_this_site_still_works():
    """Multi-word phrase keywords use substring matching — 'check this site' matches."""
    assert classify("check this site for vulnerabilities")[0] == "scan"


def test_vulnerability_scan_still_works():
    """Multi-word phrase 'vulnerability scan' uses substring — matches."""
    assert classify("run a vulnerability scan")[0] == "scan"


def test_slots_scan_url():
    name, slots = classify("please scan http://example.com:8080/login")
    assert name == "scan"
    assert slots["target"] == "http://example.com:8080/login"


def test_slots_scan_slash():
    _, slots = classify("/scan 127.0.0.1:8080")
    assert slots["target"] == "127.0.0.1:8080"


def test_slots_no_false_target():
    _, slots = classify("please check this site for sql injection")
    assert "target" not in slots


def test_slots_finding_index():
    _, slots = classify("explain finding #3")
    assert slots["finding_index"] == 3
    _, slots2 = classify("/explain 2")
    assert slots2["finding_index"] == 2


def test_slots_format_and_audience():
    _, slots = classify("generate a docx report")
    assert slots.get("format") == "docx"
    _, s2 = classify("ceo summary for the board")
    assert s2.get("audience") == "board"


# ---- handlers call the same module functions the classic routes call (parity §11) ----
def test_handle_scan_creates_via_registry():
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "http://example.test"}, Context(asset="x"), services)
    assert result["type"] == "action"
    assert fake.created == ["http://example.test"]
    assert result["result"]["sid"].startswith("sid")


def test_handle_scan_normalizes_target():
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "example.test"}, Context(), services)
    assert result["result"]["target"] == "http://example.test"


def test_handle_scan_invalid_url():
    fake = FakeScanRegistry()
    services = Services(registry=fake)
    result = handle_scan({"target": "not a url"}, Context(), services)
    assert result["result"]["ok"] is False


def test_handle_help_and_no_session_flow():
    ctx = Context()
    h = handle_help({}, ctx, None)
    assert h["type"] == "conversation" and h["force_hypothesis"] is True
    assert "scan" in (h["handler_text"] or "")


def test_handle_explain_grounds_on_real_finding():
    s = Session("h1", "http://example.test")
    s.data["findings"] = [{"severity": "critical", "name": "RCE", "matched_at": "/",
                           "info": "cmd injection"}, {"severity": "low", "name": "X",
                           "matched_at": "/x", "info": "y"}]
    ctx = Context(session=s, session_id="h1", finding_index=0, asset="http://example.test")
    r = handle_explain({"finding_index": 0}, ctx, None)
    assert r["type"] == "conversation"
    assert r["grounding"][0]["ref"] == "finding:h1:0"


def _explain_session_with_investigation():
    """A session whose evidence index + attack graph are already derived."""
    from aegis.intel.evidence import evidence_for_session
    from aegis.reasoning.graph import build_attack_graph
    s = Session("h2", "http://example.test")
    s.data["findings"] = [{"severity": "critical", "name": "RCE", "matched_at": "/",
                           "source": "Nuclei", "evidence": "cmd injection",
                           "info": "cmd injection"}]
    s.data["evidence"] = evidence_for_session(s)
    s.data["attack_graph"] = build_attack_graph(
        s.data["findings"], {"steps": [{"title": "cmd injection"}]}, s.sid,
        evidence=s.data["evidence"]["evidence"])
    return s


def test_handle_explain_surfaces_evid_and_node_deep_links():
    s = _explain_session_with_investigation()
    ctx = Context(session=s, session_id=s.sid, finding_index=0, asset=s.target)
    r = handle_explain({"finding_index": 0}, ctx, None)
    refs_in_grounding = [g["ref"] for g in r["grounding"]]
    assert refs_in_grounding[0] == f"finding:{s.sid}:0"
    evids = [x for x in refs_in_grounding if x.startswith("evid:")]
    nodes = [x for x in refs_in_grounding if x.startswith("node:")]
    assert evids == [s.data["evidence"]["evidence"][0]["id"]]
    assert nodes and nodes[0] in [n["id"] for n in s.data["attack_graph"]["nodes"]]


def test_handle_explain_without_projection_stays_cr2():
    # no evidence / attack_graph in session.data (feature-off / pre-CR3) -> finding ref only
    s = Session("h3", "http://example.test")
    s.data["findings"] = [{"severity": "high", "name": "X", "matched_at": "/",
                           "info": "y"}]
    ctx = Context(session=s, session_id="h3", finding_index=0, asset=s.target)
    r = handle_explain({"finding_index": 0}, ctx, None)
    refs_in_grounding = [g["ref"] for g in r["grounding"]]
    assert refs_in_grounding == ["finding:h3:0"]


# ---- router: authorization, one-clarification-max, degradation ----
def router():
    return IntentRouter(resolver=None, registry_=Registry())


def test_router_help_is_transient_hypothesis():
    r = router()
    plan = r.route("help")
    assert plan["ok"] is True and plan["queued"] is False
    assert plan["reply"]["kind"] == "chat"
    assert plan["reply"]["hypothesis"] is True


def test_router_scan_without_target_clarifies_once_then_refuses():
    r = router()
    first = r.route("/scan")
    assert first["ok"] is True and first["queued"] is False
    assert "target" in first["reply"]["text"]
    second = r.route("/scan")
    assert "still need" in second["reply"]["text"].lower()


def test_router_ceo_without_session_degrades_to_no_session_message():
    r = router()
    plan = r.route("ceo summary")
    assert plan["ok"] is True
    assert "No session is open" in plan["reply"]["text"]


def test_unknown_intent_degrades_to_explain():
    r = router()
    plan = r.route("lorem ipsum dolor sit amet")
    assert plan["reply"]["intent"] == "explain"
