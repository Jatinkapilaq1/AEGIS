"""CR4-B author conformance tests (participant contract §3, §7, §10 — P-A1, P-A2, P-A6).

`author` is real on the conversation surface: produced at worker.submit (default
`aegis`), recorded on the `user`/`intent`/`chat` events the turn appends, projected
1:1 by the bus, and stamped onto artifact manifests from the producing turn. The bus
never synthesizes an author: an event without the key keeps its exact CR4 shape.
"""
import time
import uuid

import pytest

from aegis.web.driver import Session, REGISTRY
from aegis.web import bus
from aegis.conversation import TurnWorker
from aegis.conversation.response import ResponseBuilder
from aegis.commands import IntentRouter
from aegis.commands.handlers import Services
from aegis.artifacts import ArtifactRegistry
from aegis.context import Context


def make_session(target=None):
    sid, _ = REGISTRY.create(target or f"http://author-{uuid.uuid4().hex}.test")
    s = REGISTRY.get(sid)
    s.data["findings"] = [{"name": "SQLi", "severity": "high", "matched_at": "/x",
                           "info": "detected"}]
    return s


def wait_for(predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def turn_events(s):
    return [ev for ev in s.events if ev.get("kind") in ("user", "intent", "chat")]


def projected(s, kind):
    envs, _ = bus.next(s, 0)
    return [e for e in envs if e["payload"]["kind"] == kind]


# ---- P-A1: author present (default aegis, never null) on the three turn producers ----

def test_default_author_is_aegis_on_all_turn_events():
    worker = TurnWorker(builder=ResponseBuilder())
    s = make_session()
    worker.submit(s, message="/explain", intent="explain", slots={})
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    evs = turn_events(s)
    assert evs and all(ev.get("author") == "aegis" for ev in evs)


def test_delegation_sets_producing_participant_on_all_turn_events():
    worker = TurnWorker(builder=ResponseBuilder())
    s = make_session()
    worker.submit(s, message="/explain", intent="explain", slots={}, author="analysis")
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    evs = turn_events(s)
    assert evs and all(ev.get("author") == "analysis" for ev in evs)


def test_author_never_null_on_new_turn_events():
    worker = TurnWorker(builder=ResponseBuilder())
    s = make_session()
    worker.submit(s, message="/explain", intent="explain", slots={}, author=None)
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    evs = turn_events(s)
    assert evs and all(ev.get("author") == "aegis" for ev in evs)


def test_plain_chat_turn_defaults_to_aegis():
    worker = TurnWorker(builder=ResponseBuilder())
    s = make_session()
    worker.submit(s, message="hello")
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    assert all(e.get("author") == "aegis" for e in turn_events(s))


# ---- P-A2: bus projects additive author 1:1; legacy events byte-unchanged ----

def test_bus_projects_author_on_user_intent_chat():
    s = make_session()
    worker = TurnWorker(builder=ResponseBuilder())
    worker.submit(s, message="/explain", intent="explain", slots={}, author="analysis")
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    for kind in ("user", "intent", "chat"):
        envs = projected(s, kind)
        assert envs, kind
        assert all(e["payload"]["author"] == "analysis" for e in envs)


def test_bus_defaults_author_to_aegis():
    s = make_session()
    worker = TurnWorker(builder=ResponseBuilder())
    worker.submit(s, message="/explain", intent="explain", slots={})
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    for kind in ("user", "intent", "chat"):
        envs = projected(s, kind)
        assert envs, kind
        assert all(e["payload"]["author"] == "aegis" for e in envs)


def test_bus_never_synthesizes_author_on_legacy_events():
    # An event appended directly without an author key keeps its exact CR4 shape.
    s = make_session()
    s._append({"kind": "user", "text": "legacy", "ts": time.time()})
    envs, _ = bus.next(s, 0)
    user = [e for e in envs if e["type"] == "user.message"]
    assert user and "author" not in user[0]["payload"]
    # replay is render-only and side-effect-free: same result on a second projection
    envs2, _ = bus.next(s, 0)
    assert envs2 == envs


def test_bus_replay_side_effect_free_with_author():
    s = make_session()
    worker = TurnWorker(builder=ResponseBuilder())
    worker.submit(s, message="/explain", intent="explain", slots={}, author="analysis")
    assert wait_for(lambda: any(e.get("kind") == "chat" for e in s.events))
    envs, _ = bus.next(s, 0)
    envs2, _ = bus.next(s, 0)
    assert envs2 == envs


def test_plan_events_keep_plan_surface_author_only():
    # plan.* events are projected by their own branch; the conversation-surface author
    # addition must not leak into them, and the plan payload keeps its CR4 fields.
    s = make_session()
    s._append({"kind": "plan:proposed", "text": "plan", "ts": time.time(),
               "plan_id": "p1", "author": "aegis"})
    envs, _ = bus.next(s, 0)
    plan = [e for e in envs if e["payload"]["kind"] == "plan:proposed"][0]
    assert plan["payload"]["author"] == "aegis"
    assert plan["payload"]["plan_id"] == "p1"


# ---- P-A6: artifact author set from the producing turn; never a tier ----

def test_artifact_manifest_author_defaults_to_aegis(tmp_path):
    reg = ArtifactRegistry(root=tmp_path)
    reg.create("s1", "compliance_matrix", {"iso27001": 3})
    m = reg.manifest("s1:compliance_matrix:v1")
    assert m["author"] == "aegis"


def test_artifact_manifest_author_from_producing_turn(tmp_path):
    reg = ArtifactRegistry(root=tmp_path)
    reg.create("s1", "compliance_matrix", {"iso27001": 3}, author="compliance")
    m = reg.manifest("s1:compliance_matrix:v1")
    assert m["author"] == "compliance"


def test_artifact_author_never_a_tier(tmp_path):
    # `author` is attribution, orthogonal to provenance tier: tiers stay untouched.
    reg = ArtifactRegistry(root=tmp_path)
    rec = reg.create("s1", "attack_path", {"steps": []}, author="analysis")
    assert rec["author"] == "analysis"
    assert "tier" not in rec
    m = reg.manifest("s1:attack_path:v1")
    assert m["author"] == "analysis"
    assert "tier" not in m


def test_legacy_artifact_manifest_gets_author_default(tmp_path):
    reg = ArtifactRegistry(root=tmp_path)
    reg.create("s1", "fix_plan", {"steps": []})
    with reg._lock:
        rec = reg._data["artifacts"]["s1:fix_plan:v1"]
        rec.pop("author", None)
    m = reg.manifest("s1:fix_plan:v1")
    assert m["author"] == "aegis"


def test_handler_artifact_gets_context_author_via_router():
    # End-to-end (P-A1/P-A6): the router threads author onto the context, so the
    # artifact-producing handler stamps the manifest with the producing participant.
    from aegis.context import ContextResolver
    reg = ArtifactRegistry(root=tmp_path_for_reg())
    s = make_session()
    router = IntentRouter(artifacts=reg, resolver=ContextResolver(REGISTRY),
                          registry_=REGISTRY, worker=TurnWorker(builder=ResponseBuilder()))
    # simulate a delegated turn: route with an explicit author
    plan = router._route_path("/compliance", session_id=s.sid, author="compliance")
    assert plan["type"] == "conversation"
    arts = reg.list_for(s.sid)
    assert arts and arts[0]["author"] == "compliance"


def test_remediation_work_items_stamped_with_producing_author():
    # CR4-C (remediation contract §2/§3): a delegated /fix turn stamps every work-item
    # with the producing participant - the remediation specialist is attribution, never
    # a second execution system (R-A5), and author flows through the existing router path.
    from aegis.context import ContextResolver
    from config import settings
    was = settings.FEATURE_REMEDIATE
    settings.FEATURE_REMEDIATE = True
    try:
        reg = ArtifactRegistry(root=tmp_path_for_reg())
        s = make_session()
        s.data["findings"] = [{"name": "SQLi", "severity": "high", "matched_at": "/x",
                               "info": "detected", "template_id": "t0"}]
        router = IntentRouter(artifacts=reg, resolver=ContextResolver(REGISTRY),
                              registry_=REGISTRY,
                              worker=TurnWorker(builder=ResponseBuilder()))
        plan = router._route_path("/fix", session_id=s.sid, author="remediation")
        assert plan["type"] == "conversation"
        items = s.data["remediation"]["items"]
        assert len(items) == 1
        assert items[0]["author"] == "remediation"
        assert items[0]["status"] == "in_progress"
        board = reg.latest(s.sid, "remediation_board")
        assert board["author"] == "remediation"
    finally:
        settings.FEATURE_REMEDIATE = was


def tmp_path_for_reg():
    import tempfile
    return tempfile.mkdtemp()
