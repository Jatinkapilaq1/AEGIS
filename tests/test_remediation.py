"""CR4-C remediation workflow conformance tests (docs/specs/remediation_contract_v1.md
R-A1..R-A12).

Locks the tracked fix-it -> prove-it workflow: the additive `session.data["remediation"]`
slice (R-A2), the per-finding work-item schema and the open/in_progress/fixed/verified
state machine (R-A1), exact-match Fix-KB provenance (R-A3), proof-only `verified`
(R-A4), no second execution system (R-A5), consent gates preserved (R-A7), honest
engine handling (R-A8), compatibility/flag-off byte-identity (R-A9/R-A12), security
boundary + render-only board (R-A10), and one-item-per-finding bounds (R-A11).

R-A6 (the `remediation` participant record) is covered in test_participants.py /
test_participant_api.py / test_author.py; this file covers the record's capability
classification contract (P-A15) and the flag-off inertness surface.
"""
import inspect
import time
import uuid

import pytest

from config import settings
from aegis import fixes as fixes_mod
from aegis.fixes import (REMEDIATION_VERSION, WORK_STATUSES, advance_work_status,
                         apply_verification, board_payload, certificate, ensure_work_items,
                         finding_ref, generate_fix, verify_fixes)
from aegis.commands.handlers import Services, handle_fix, handle_verify
from aegis.context import Context, ContextResolver
from aegis.web.driver import REGISTRY, Session
from aegis.artifacts import ArtifactRegistry
from aegis.capabilities import get_capability
from aegis.conversation import TurnWorker
from aegis.intel import scanner as scanner_mod


@pytest.fixture
def remediate_on():
    was = settings.FEATURE_REMEDIATE
    settings.FEATURE_REMEDIATE = True
    yield
    settings.FEATURE_REMEDIATE = was


def make_session(findings=None):
    sid, _ = REGISTRY.create(f"http://remediation-{uuid.uuid4().hex}.test")
    s = REGISTRY.get(sid)
    if findings:
        s.data["findings"] = findings
    return s


def findings(n=3):
    return [
        {"template_id": f"tid-{i}", "name": f"Finding {i}",
         "severity": "high" if i == 0 else "medium", "matched_at": "/x",
         "info": "detected sql injection" if i == 0 else "detected"}
        for i in range(n)
    ]


@pytest.fixture
def services(tmp_path):
    arts = ArtifactRegistry(root=tmp_path / "artifacts")
    return Services(registry=None, artifacts=arts, worker=TurnWorker())


def ctx(session, author="aegis"):
    return Context(session=session, session_id=session.sid, author=author,
                   asset=session.target)


def slice_of(session):
    return session.data.get("remediation")


# ---------------------------------------------------------------------------
# R-A1 - work-item schema + state machine (pure, no engine/session)
# ---------------------------------------------------------------------------

def test_ensure_work_items_one_per_finding():
    items = ensure_work_items(findings(3), "s1")
    assert len(items) == 3
    for i, it in enumerate(items):
        assert it["finding_ref"] == finding_ref("s1", i)
        assert it["template_id"] == f"tid-{i}"
        assert it["name"] == f"Finding {i}"
        assert it["status"] == "open"
        assert it["plan_ref"] is None
        assert it["verify_ref"] is None
        assert it["author"] == "aegis"
        assert set(it) == {"finding_ref", "template_id", "name", "severity", "category",
                           "status", "plan_ref", "verify_ref", "author", "updated"}
    assert WORK_STATUSES == ("open", "in_progress", "fixed", "verified")


def test_advance_work_status_is_the_single_user_ack_step():
    assert advance_work_status("open") == "in_progress"
    assert advance_work_status("in_progress") == "fixed"
    # fixed/verified are terminal to the /fix turn; only a certificate moves fixed->verified
    assert advance_work_status("fixed") == "fixed"
    assert advance_work_status("verified") == "verified"


def test_apply_verification_only_fixed_and_resolved():
    items = [
        {"finding_ref": "r0", "template_id": "t0", "status": "fixed"},
        {"finding_ref": "r1", "template_id": "t1", "status": "open"},
        {"finding_ref": "r2", "template_id": "t2", "status": "in_progress"},
        {"finding_ref": "r3", "template_id": "t3", "status": "fixed"},
        {"finding_ref": "r4", "template_id": "t4", "status": "verified"},
    ]
    results = [
        {"template_id": "t0", "resolved": True},
        {"template_id": "t1", "resolved": True},   # open: must not verify
        {"template_id": "t2", "resolved": True},   # in_progress: must not verify
        {"template_id": "t3", "resolved": False},  # still present: stays fixed
        {"template_id": "t4", "resolved": True},   # already verified: unchanged
    ]
    verified = apply_verification(items, results, "cert:v1", author="remediation")
    refs = {it["finding_ref"] for it in verified}
    assert refs == {"r0"}
    assert items[0]["status"] == "verified"
    assert items[0]["verify_ref"] == "cert:v1"
    assert items[0]["author"] == "remediation"
    assert items[1]["status"] == "open"
    assert items[2]["status"] == "in_progress"
    assert items[3]["status"] == "fixed"
    assert items[4]["status"] == "verified"


def test_verified_never_demoted():
    items = [{"finding_ref": "r0", "template_id": "t0", "status": "verified"}]
    # a later certificate that no longer resolves must not demote an already-verified item
    apply_verification(items, [{"template_id": "t0", "resolved": False}], "cert:v2")
    assert items[0]["status"] == "verified"


# ---------------------------------------------------------------------------
# R-A2 - additive session schema + persistence
# ---------------------------------------------------------------------------

def test_slice_absent_until_remediation_turn():
    s = make_session(findings(2))
    assert "remediation" not in s.data


def test_to_dict_from_dict_round_trips_slice():
    s = make_session(findings(2))
    s.data["remediation"] = {"version": REMEDIATION_VERSION,
                             "items": ensure_work_items(findings(2), s.sid)}
    payload = s.to_dict()
    restored = Session.from_dict(payload)
    assert restored.data["remediation"] == s.data["remediation"]
    assert restored.data["remediation"]["version"] == REMEDIATION_VERSION


def test_registry_persist_durable_write(tmp_path, remediate_on):
    store = tmp_path / "sessions"
    store.mkdir()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setitem(settings.PATHS, "sessions", store)
    try:
        s = make_session(findings(2))
        r = handle_fix({}, ctx(s), Services(registry=REGISTRY, artifacts=None, worker=None))
        assert r["type"] == "conversation"
        assert slice_of(s)["version"] == REMEDIATION_VERSION
        assert REGISTRY.persist(s.sid) is True
        blob = (store / f"{s.sid}.json").read_text(encoding="utf-8")
        import json
        payload = json.loads(blob)
        assert payload["data"]["remediation"]["version"] == REMEDIATION_VERSION
        assert len(payload["data"]["remediation"]["items"]) == 2
    finally:
        monkeypatch.undo()


def test_persist_unknown_sid_is_noop():
    assert REGISTRY.persist("no-such-session") is False


# ---------------------------------------------------------------------------
# R-A3 - exact-match Fix-KB provenance
# ---------------------------------------------------------------------------

def test_generate_fix_provenance_exact_offline():
    f = {"name": "SQLi", "severity": "high", "matched_at": "/login",
         "info": "sql injection detected", "template_id": "t0"}
    fx = generate_fix(f)
    base = fixes_mod.FIX_KB["sql-injection"]
    assert fx["steps"] == base["steps"]
    assert fx["commands"] == base["commands"]
    assert fx["verify"] == base["verify"]
    assert fx["summary"] == base["summary"]
    assert fx["category"] == "sql-injection"
    assert fx["llm_note"] == ""  # honest-empty offline (AEGIS_LLM_API_KEY empty)


def test_generate_fix_llm_text_only_in_note(monkeypatch):
    f = {"name": "X", "severity": "medium", "matched_at": "/x",
         "info": "generic issue", "template_id": "t0"}
    base = fixes_mod.FIX_KB["generic"]
    before_steps = list(base["steps"])
    before_commands = list(base["commands"])

    class FakeLLM:
        enabled = True

        def chat(self, system, user, max_tokens=600):
            return "LLM enriched guidance that must not leak into steps"

    monkeypatch.setattr(fixes_mod, "LLM", FakeLLM)
    fx = generate_fix(f)
    assert fx["llm_note"] == "LLM enriched guidance that must not leak into steps"
    assert fx["steps"] == before_steps
    assert fx["commands"] == before_commands
    assert fx["steps"] != [fx["llm_note"]]


def test_generate_fix_returns_kb_copies():
    f = {"name": "SQLi", "severity": "high", "matched_at": "/login",
         "info": "sql injection detected", "template_id": "t0"}
    fx = generate_fix(f)
    fx["steps"].append("mutated")
    assert "mutated" not in fixes_mod.FIX_KB["sql-injection"]["steps"]


# ---------------------------------------------------------------------------
# R-A4 - proof-only verified through the /fix + /verify turn pair
# ---------------------------------------------------------------------------

def test_fix_turns_create_and_advance_work_items(remediate_on, services):
    s = make_session(findings(2))
    first = handle_fix({}, ctx(s), services)
    assert first["type"] == "conversation"
    items = slice_of(s)["items"]
    assert len(items) == 2
    assert all(it["status"] == "in_progress" for it in items)
    assert all(it["plan_ref"] for it in items)
    assert all(it["author"] == "aegis" for it in items)
    assert first["artifacts"] == [f"artifact:{s.sid}:fix_plan:v1",
                                  f"artifact:{s.sid}:remediation_board:v1"]
    second = handle_fix({}, ctx(s), services)
    assert all(it["status"] == "fixed" for it in slice_of(s)["items"])
    assert second["artifacts"][-1] == f"artifact:{s.sid}:remediation_board:v2"


def test_verify_unavailable_engine_changes_no_work_item(remediate_on, services, monkeypatch):
    # Explicitly mark nuclei as unavailable (do not rely on path resolution)
    monkeypatch.setattr("aegis.intel.engines._tool", lambda name: None)
    s = make_session(findings(2))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    assert all(it["status"] == "fixed" for it in slice_of(s)["items"])
    r = handle_verify({}, ctx(s), services)
    assert r["type"] == "conversation"
    assert all(it["status"] == "fixed" for it in slice_of(s)["items"])
    assert "engine unavailable" in r["handler_text"]
    cert = services.artifacts.load_payload(
        f"{s.sid}:verification_certificate:v1")
    assert "FAIL" in cert["status"]
    assert cert["engine"] == "unavailable"


def test_verify_completed_engine_verifies_fixed_items(remediate_on, services,
                                                      tmp_path, monkeypatch):
    monkeypatch.setitem(settings.PATHS, "nuclei", str(tmp_path / "nuclei.exe"))
    (tmp_path / "nuclei.exe").touch()
    monkeypatch.setattr(scanner_mod, "run_nuclei", lambda target, timeout=300: [])

    s = make_session(findings(2))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    assert all(it["status"] == "fixed" for it in slice_of(s)["items"])
    r = handle_verify({}, ctx(s), services)
    assert "work-item(s) proven verified" in r["handler_text"]
    items = slice_of(s)["items"]
    assert all(it["status"] == "verified" for it in items)
    assert all(it["verify_ref"] for it in items)
    cert = services.artifacts.load_payload(f"{s.sid}:verification_certificate:v1")
    assert cert["status"].startswith("PASS")
    assert cert["engine"] == "completed"
    assert all(res["resolved"] is True for res in cert["results"])
    assert "remediation_board" in r["artifacts"][-1]


def test_verify_partial_keeps_unresolved_fixed(remediate_on, services,
                                               tmp_path, monkeypatch):
    monkeypatch.setitem(settings.PATHS, "nuclei", str(tmp_path / "nuclei.exe"))
    (tmp_path / "nuclei.exe").touch()
    # finding 0 still present after the re-scan; finding 1 gone
    monkeypatch.setattr(scanner_mod, "run_nuclei",
                        lambda target, timeout=300: [findings(2)[0]])

    s = make_session(findings(2))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    r = handle_verify({}, ctx(s), services)
    items = slice_of(s)["items"]
    assert items[0]["status"] == "fixed"
    assert items[1]["status"] == "verified"
    assert "PARTIAL" in r["handler_text"]
    cert = services.artifacts.load_payload(f"{s.sid}:verification_certificate:v1")
    assert cert["status"].startswith("PARTIAL")
    assert cert["results"][0]["resolved"] is False
    assert cert["results"][1]["resolved"] is True


# ---------------------------------------------------------------------------
# R-A5 - no second execution system
# ---------------------------------------------------------------------------

def test_remediation_helpers_have_no_execution_machinery():
    banned = ("threading", "multiprocessing", "subprocess", "Popen", "os.system",
              "eval(", "exec(", "scheduler")
    for fn in (fixes_mod.ensure_work_items, fixes_mod.advance_work_status,
               fixes_mod.apply_verification, fixes_mod.board_payload):
        assert not any(b in inspect.getsource(fn) for b in banned), fn.__name__
    from aegis.commands import handlers as handlers_mod
    for name in ("_track_fix_turn", "_verify_remediated", "_board_artifact",
                 "_persist_remediation"):
        assert not any(b in inspect.getsource(getattr(handlers_mod, name)) for b in banned), name


def test_verify_remediated_reuses_the_existing_verify_fixes(remediate_on, services,
                                                            monkeypatch):
    calls = {}

    def fake_verify(target, before_ids, timeout=300, items=None):
        calls["items"] = items
        return {"before_count": len(before_ids), "after_count": 0, "fixed_ids": [],
                "remaining": [], "fully_resolved": True,
                "timestamp": "t", "engine": "completed",
                "results": [{"template_id": it["template_id"], "name": it["name"],
                             "resolved": True} for it in (items or [])]}

    monkeypatch.setattr(fixes_mod, "verify_fixes", fake_verify)
    s = make_session(findings(1))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    handle_verify({}, ctx(s), services)
    assert calls["items"] is not None  # the same whole-session re-scan, diffed per item


# ---------------------------------------------------------------------------
# R-A7 - consent: fix stays suggestion-only; verify keeps its gate; autopilot untouched
# ---------------------------------------------------------------------------

def test_fix_is_not_target_changing_and_verify_is():
    assert get_capability("fix")["target_changing"] is False
    assert get_capability("verify")["target_changing"] is True


def test_remediation_turns_never_touch_autopilot(remediate_on, services):
    from aegis.context import ContextResolver
    resolver = ContextResolver()
    before = resolver.defaults()
    s = make_session(findings(1))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    handle_verify({}, ctx(s), services)
    assert resolver.defaults() == before
    assert "plan" not in s.data  # no plan activity was authorized


# ---------------------------------------------------------------------------
# R-A8 - failure honesty (unavailable engine: nothing changes, honest cert)
# ---------------------------------------------------------------------------

def test_unavailable_engine_certificate_is_honest_fail(remediate_on, services):
    s = make_session(findings(1))
    handle_fix({}, ctx(s), services)
    handle_fix({}, ctx(s), services)
    r = handle_verify({}, ctx(s), services)
    assert "FAIL - re-scan could not run" in r["handler_text"]
    assert slice_of(s)["items"][0]["status"] == "fixed"
    assert "verified" not in [it["status"] for it in slice_of(s)["items"]]


# ---------------------------------------------------------------------------
# R-A9 - compatibility: CR4 planning untouched, no new endpoints
# ---------------------------------------------------------------------------

def test_plan_module_has_no_remediation_coupling():
    # CR4 planning is untouched by CR4-C (compat, R-A9): the plan module never imports
    # the remediation code path, reads the work-item slice, or flips on the flag. (The
    # word "remediation" in a capability description string is prose, not coupling.)
    import aegis.conversation.plan as plan_mod
    src = inspect.getsource(plan_mod)
    assert "FEATURE_REMEDIATE" not in src
    assert 'data["remediation"]' not in src
    assert "from aegis.fixes" not in src
    assert "import aegis.fixes" not in src


def test_no_remediation_endpoint_registered():
    from aegis.web.server import app
    paths = [getattr(r, "path", "") for r in app.routes]
    assert not any("remediation" in p for p in paths)


# ---------------------------------------------------------------------------
# R-A10 - security boundary + render-only board
# ---------------------------------------------------------------------------

def test_board_payload_is_render_only():
    s = make_session(findings(2))
    items = ensure_work_items(findings(2), s.sid)
    items[0]["status"] = "fixed"
    payload = board_payload(s, items)
    assert payload["counts"] == {"open": 1, "in_progress": 0, "fixed": 1, "verified": 0}
    assert payload["items"] is items  # derived projection, no copy/mutation
    # replay is deterministic and side-effect-free
    assert board_payload(s, items)["counts"] == payload["counts"]
    assert [it["status"] for it in items] == ["fixed", "open"]


def test_board_artifact_rides_the_turn(remediate_on, services):
    s = make_session(findings(2))
    handle_fix({}, ctx(s), services)
    arts = services.artifacts.list_for(s.sid)
    board = [a for a in arts if a["type"] == "remediation_board"]
    assert board and board[0]["version"] == 1
    payload = services.artifacts.load_payload(board[0]["id"])
    assert payload["version"] == REMEDIATION_VERSION
    assert payload["sid"] == s.sid
    assert payload["counts"]["in_progress"] == 2
    assert payload["items"][0]["status"] == "in_progress"


# ---------------------------------------------------------------------------
# R-A11 - bounds: one item per finding, stable across turns
# ---------------------------------------------------------------------------

def test_one_item_per_finding_across_many_turns(remediate_on, services):
    s = make_session(findings(3))
    for _ in range(4):
        handle_fix({}, ctx(s), services)
    items = slice_of(s)["items"]
    assert len(items) == 3  # never duplicated
    assert {it["finding_ref"] for it in items} == \
        {finding_ref(s.sid, i) for i in range(3)}
    assert all(it["status"] == "fixed" for it in items)


# ---------------------------------------------------------------------------
# R-A12 - flag-off: byte-identical fix/verify, no slice, no board
# ---------------------------------------------------------------------------

def _assert_clean_off(s, r, expect_artifacts):
    assert "remediation" not in s.data
    assert r["type"] == "conversation"
    assert r["artifacts"] == expect_artifacts
    assert set(r) == {"type", "grounding", "recommendations", "artifacts",
                      "handler_text", "force_hypothesis", "error"}


def test_flag_off_fix_leaves_no_remediation_trace(services):
    s = make_session(findings(2))
    r = handle_fix({}, ctx(s), services)
    _assert_clean_off(s, r, [f"artifact:{s.sid}:fix_plan:v1"])
    # fix_plan payload is exactly the pre-CR4-C playbook (no work-item additions)
    payload = services.artifacts.load_payload(f"{s.sid}:fix_plan:v1")
    assert payload == [generate_fix(f) for f in findings(2)[:5]]


def test_flag_off_verify_keeps_pre_cr4_c_shape(services):
    s = make_session(findings(1))
    r = handle_verify({}, ctx(s), services)
    _assert_clean_off(s, r, [f"artifact:{s.sid}:verification_certificate:v1"])
    cert = services.artifacts.load_payload(f"{s.sid}:verification_certificate:v1")
    assert set(cert) == {"status", "target", "timestamp", "before", "after", "remaining"}
    assert "engine" not in cert and "results" not in cert


def test_flag_off_fix_is_deterministic_across_calls(services):
    s = make_session(findings(1))
    first = handle_fix({}, ctx(s), services)
    second = handle_fix({}, ctx(s), services)
    assert first == second  # no hidden remediation state accumulates
    assert "remediation" not in s.data
