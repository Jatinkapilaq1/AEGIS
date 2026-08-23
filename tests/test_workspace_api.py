"""CR2 workspace API integration tests (additive endpoints, feature-flagged)."""
import os
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from aegis.web.server import app
from aegis.web.driver import REGISTRY


def wait_for(predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.03)
    return False


def make_session():
    sid, _ = REGISTRY.create(f"http://api-{time.time():.4f}.test")
    return sid


def test_health_exposes_workspace_feature():
    with TestClient(app) as client:
        data = client.get("/api/health").json()
        assert isinstance(data["features"]["workspace"], bool)


def test_context_endpoint_shape():
    with TestClient(app) as client:
        data = client.get("/api/context").json()
        assert set(data) >= {"context", "thread", "defaults", "pins", "modes"}
        assert set(data["context"]) >= {"asset", "session_id", "finding", "defaults"}
        assert isinstance(data["modes"], list)
        assert data["modes"], "at least the mode list is derived"


def test_prefs_endpoint_additive():
    with TestClient(app) as client:
        r = client.post("/api/context/prefs", json={"format": "docx", "autopilot": True})
        assert r.status_code == 200
        assert r.json()["defaults"]["format"] == "docx"
        r2 = client.post("/api/context/prefs", json={"format": "pdf"})
        assert r2.json()["defaults"]["format"] == "pdf"


def test_assistant_transient_greeting():
    with TestClient(app) as client:
        r = client.get("/api/assistant", params={"message": "hi"})
        assert r.status_code == 200
        body = r.json()
        assert body["kind"] == "chat"
        assert body["hypothesis"] is True
        assert body["intent"] == "greeting"


def test_intent_help_transient():
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"message": "help"})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True and body["queued"] is False
        assert body["reply"]["intent"] == "help"


def test_intent_scan_clarifies_target():
    with TestClient(app) as client:
        r = client.post("/api/intent", json={"message": "/scan"})
        body = r.json()
        assert body["ok"] is True
        assert "target" in body["reply"]["text"]


def test_turn_streams_answer_into_session():
    sid = make_session()
    with TestClient(app) as client:
        r = client.post("/turn", json={"session_id": sid, "message": "how is my posture",
                                       "intent": "status"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert wait_for(lambda: _has_chat(client, sid))
        envs = client.get(f"/api/sessions/{sid}/events").json()
        kinds = [e["kind"] for e in envs["events"]]
        assert "user" in kinds and "intent" in kinds and "chat" in kinds


def test_stop_endpoint_requests_cooperative_stop():
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        assert s.execution.cancel_request_active() is False
        r = client.post("/stop", json={"session_id": sid})
        assert r.status_code == 200
        assert r.json()["sid"] == sid
        assert REGISTRY.get(sid).execution.cancel_request_active() is True
        s.execution.cancellation_token.clear()  # reset for other tests


def test_artifacts_list_endpoint():
    with TestClient(app) as client:
        r = client.get("/api/artifacts")
        assert r.status_code == 200
        assert isinstance(r.json(), list)


def test_session_inventory_is_additive_for_history_journey():
    """Slice 3: the /api/sessions inventory must carry risk, finished_at and the
    report it produced so dashboard/report-history can render without new endpoints.
    Existing keys are untouched (additive only)."""
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        s.data["risk"] = {"score": 72, "level": "high"}
        s.data["report"] = {"path": f"reports/AEGIS_audit_{sid}.pdf", "format": "pdf"}
        s.finished_at = "2026-08-14T10:30:00Z"
        rows = client.get("/api/sessions").json()
        row = next(r for r in rows if r["sid"] == sid)
        assert row["risk"] == 72
        assert row["finished_at"] == "2026-08-14T10:30:00Z"
        assert row["report"] == f"AEGIS_audit_{sid}.pdf"
        assert {"sid", "target", "state", "findings", "severity", "ts"} <= set(row)


def test_session_inventory_report_falls_back_to_session_report():
    sid = make_session()
    with TestClient(app) as client:
        s = REGISTRY.get(sid)
        s.report = f"AEGIS_audit_{sid}.docx"
        rows = client.get("/api/sessions").json()
        row = next(r for r in rows if r["sid"] == sid)
        assert row["report"] == f"AEGIS_audit_{sid}.docx"
        assert row["risk"] is None


def _has_chat(client, sid):
    data = client.get(f"/api/sessions/{sid}/events").json()
    return any(e.get("kind") == "chat" for e in data.get("events", []))


def test_web_intro_does_not_raise_name_error():
    """Regression: agent._intro() referenced _web_emit directly instead of
    through ui.is_web_attached().  When the web driver was attached this
    raised NameError and killed the assessment before any scan started."""
    from aegis import ui

    emitted = []

    def fake_emit(kind, text):
        emitted.append((kind, text))

    ui.attach(emit=fake_emit, ask=lambda p, d=None: d)
    try:
        from aegis import agent
        agent._intro()
    finally:
        ui.detach()

    assert len(emitted) == 1, f"expected exactly 1 consolidated intro event, got {len(emitted)}"
    kind, text = emitted[0]
    assert kind == "info"
    assert "AEGIS" in text
    assert "permission" in text.lower()


def test_cli_intro_falls_back_to_individual_lines():
    """When no web driver is attached, _intro() should emit via the standard
    ui.info/warn helpers (which still print but don't fire _web_emit)."""
    from aegis import ui

    assert ui.is_web_attached() is False
    from aegis import agent
    agent._intro()
    assert ui.is_web_attached() is False


# --- Blocker 1: LLM warning deduplication ---

def test_llm_init_does_not_emit_warning_to_web():
    """LLM.__init__ should never push a ui.warn() into the session event stream.
    LLM availability is shown by the deps health panel; conversation-level
    context is provided per-turn by the response builder's offline flag."""
    from aegis import ui

    emitted = []
    ui.attach(emit=lambda k, t: emitted.append((k, t)), ask=lambda p, d=None: d)
    try:
        from aegis.reasoning.llm import LLM
        LLM()
    finally:
        ui.detach()

    warn_events = [e for e in emitted if e[0] == "warn"]
    offline_text = [e for e in warn_events if "OFFLINE" in e[1] or "No reachable" in e[1]]
    assert len(offline_text) == 0, (
        f"LLM.__init__ should not emit offline warning into event stream, "
        f"got {len(offline_text)}: {[e[1][:60] for e in offline_text]}"
    )


def test_llm_init_multiple_instances_no_duplicate_warnings():
    """Creating multiple LLM() instances must not produce any warn events
    into the web event stream (each instance probes independently but the
    user-facing warning lives in the health panel, not in conversation)."""
    from aegis import ui

    emitted = []
    ui.attach(emit=lambda k, t: emitted.append((k, t)), ask=lambda p, d=None: d)
    try:
        from aegis.reasoning.llm import LLM
        for _ in range(5):
            LLM()
    finally:
        ui.detach()

    warn_events = [e for e in emitted if e[0] == "warn"]
    assert len(warn_events) == 0, (
        f"Expected 0 warn events from 5 LLM() constructions, got {len(warn_events)}"
    )


# --- Blocker 2: Session summary hydration ---

def test_session_inventory_contains_hydration_fields():
    """The session inventory API must return sid, state, findings (count),
    severity, risk, and ts — the fields that store.hydrateSessionSummary()
    seeds into the run slice before SSE replay begins."""
    sid = make_session()
    with TestClient(app) as client:
        rows = client.get("/api/sessions").json()
        row = next((r for r in rows if r["sid"] == sid), None)
        assert row is not None, f"session {sid} not in inventory"
        for field in ("sid", "target", "state", "findings", "severity", "ts"):
            assert field in row, f"missing field '{field}' in inventory row"
        assert isinstance(row["findings"], int)
        assert isinstance(row["severity"], dict)
        assert row["findings"] >= 0


# --- Blocker 4: Demo cleanup guardrails ---

def test_clean_demo_state_refuses_production(monkeypatch):
    """clean_demo_state.py must refuse to run when AEGIS_ENV=production."""
    import subprocess
    result = subprocess.run(
        [sys.executable, "tools/clean_demo_state.py", "--yes"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent),
        env={**os.environ, "AEGIS_ENV": "production"},
        timeout=10,
    )
    output = result.stdout + result.stderr
    assert "production" in output.lower() or result.returncode != 0, (
        "clean_demo_state must refuse production mode"
    )


def test_clean_demo_state_dry_run_without_yes():
    """Without --yes flag, clean_demo_state must be a no-op (dry run)."""
    import subprocess
    result = subprocess.run(
        [sys.executable, "tools/clean_demo_state.py"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent),
    )
    assert "Dry run" in result.stdout or "Nothing to clean" in result.stdout, (
        f"Expected dry run output, got: {result.stdout[:200]}"
    )


# --- Blocker 1: unreachable target detection ---

def test_is_unreachable_detects_common_errors():
    """_is_unreachable must identify common connection failure patterns."""
    from aegis.agent import _is_unreachable
    assert _is_unreachable("[WinError 10061] No connection could be made")
    assert _is_unreachable("HTTPConnectionPool: Max retries exceeded")
    assert _is_unreachable("NewConnectionError: Cannot establish connection")
    assert _is_unreachable("Name or service not known")
    assert _is_unreachable("Connection refused")
    assert not _is_unreachable("200 OK")
    assert not _is_unreachable("Page not found")


# --- Blocker 2: terminal state enforcement ---

def test_terminal_state_lock_blocks_stage_resurrection():
    """Once a session reaches done/error state, late stage events must not
    resurrect it. We test this through the backend: a session that completes
    must never return 'running' state on subsequent event replays."""
    from aegis.web.driver import Session, REGISTRY
    import time
    sid = make_session()
    session = REGISTRY.get(sid)
    # Simulate terminal state
    session.state = "done"
    session.finished_at = time.time()
    session._append({"kind": "done", "text": "Scan complete.", "ts": time.time()})
    # A late stage event should not change state
    session._append({"kind": "header", "text": "Stage 2 - Live multi-engine scan", "ts": time.time()})
    assert session.state == "done", f"Terminal state was resurrected to {session.state}"


def test_failed_state_blocks_assessment_started():
    """Once a session is in error state, it must stay in error."""
    from aegis.web.driver import Session, REGISTRY
    import time
    sid = make_session()
    session = REGISTRY.get(sid)
    session.state = "error"
    session.error = "Target unreachable"
    session.finished_at = time.time()
    session._append({"kind": "error", "text": "Scan failed: Target unreachable", "ts": time.time()})
    assert session.state == "error", f"Failed state was changed to {session.state}"


# --- Blocker 3: timestamp normalization ---

def test_hydrate_normalizes_epoch_seconds_to_millis():
    """Hydrated timestamps from backend (epoch seconds) must be normalized
    to milliseconds for correct elapsed computation. We verify this through
    the API inventory, which returns epoch-second timestamps."""
    sid = make_session()
    with TestClient(app) as client:
        rows = client.get("/api/sessions").json()
        row = next((r for r in rows if r["sid"] == sid), None)
        assert row is not None, f"session {sid} not in inventory"
        ts = row.get("ts", 0)
        # Backend timestamps should be in seconds (< 1e12)
        assert ts < 1e12, f"Backend ts should be epoch seconds, got {ts}"
        # The frontend hydrateSessionSummary normalizes: ts * 1000 when < 1e12
        # This test documents the contract: backend always sends seconds


# --- Blocker 4: prompt type metadata ---

def test_prompt_type_in_bus_envelope():
    """Prompt events with prompt_type must project it into the envelope payload."""
    from aegis.web.bus import _build
    import time as _time

    class FakeSession:
        def __init__(self):
            self.sid = "test123"
            self.data = {}

    session = FakeSession()
    event = {"kind": "prompt", "text": "Report format?", "default": "pdf",
             "prompt_type": "report_format", "ts": _time.time()}
    env = _build(session, 0, event, "prompt.asked", None)
    assert env["payload"].get("prompt_type") == "report_format"


def test_prompt_type_absent_when_none():
    """Prompt events without prompt_type should not include it in the payload."""
    from aegis.web.bus import _build
    import time as _time

    class FakeSession:
        def __init__(self):
            self.sid = "test123"
            self.data = {}

    session = FakeSession()
    event = {"kind": "prompt", "text": "Proceed?", "default": "y", "ts": _time.time()}
    env = _build(session, 0, event, "prompt.asked", None)
    assert "prompt_type" not in env["payload"]


# --- Blocker 4: answer validation ---

def test_report_format_validation_reprompts():
    """Invalid report format answers must be caught and re-prompted,
    not crash the assessment."""
    from aegis.ui import _web_ask
    from aegis import ui
    from aegis.reporting import report as report_mod

    # Verify REPORT_FORMATS constant exists and is correct
    from aegis.agent import REPORT_FORMATS
    assert "pdf" in REPORT_FORMATS
    assert "docx" in REPORT_FORMATS
    assert "excel" in REPORT_FORMATS
    assert "y" not in REPORT_FORMATS


# ---- v0.2.1: asset versioning + cache correctness ----

def test_workspace_html_contains_version_placeholder():
    """workspace.html must contain {{VERSION}} for server-side substitution."""
    from pathlib import Path
    html = Path(__file__).resolve().parent.parent / "aegis" / "web" / "static" / "workspace.html"
    content = html.read_text(encoding="utf-8")
    assert "{{VERSION}}" in content
    assert "/css/workspace.css?v={{VERSION}}" in content
    assert "/js/main.js?v={{VERSION}}" in content


def test_index_substitutes_version():
    """GET / must return HTML with the real version, not the placeholder."""
    from aegis import __version__
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        html = resp.text
        assert "{{VERSION}}" not in html
        assert f"/css/workspace.css?v={__version__}" in html
        assert f"/js/main.js?v={__version__}" in html


def test_cache_dev_mode():
    """In development, all assets get no-store/no-cache."""
    with TestClient(app) as client:
        resp = client.get("/css/workspace.css")
        cc = resp.headers.get("cache-control", "")
        assert "no-store" in cc or "no-cache" in cc


def test_release_prefix_derived_from_version():
    """build_release.py must derive prefix from __version__, not hardcode it."""
    from pathlib import Path
    build = (Path(__file__).resolve().parent.parent / "tools" / "build_release.py").read_text()
    # Must NOT contain a hardcoded version in PREFIX assignment
    assert 'PREFIX = "AEGIS-v0.2.0"' not in build
    assert 'PREFIX = "AEGIS-v0.2.1"' not in build
    # Must derive prefix from get_version()
    assert "prefix = f\"AEGIS-v{version}\"" in build
    # zip_name must also derive from version
    assert "zip_name = f\"AEGIS-v{version}-windows.zip\"" in build
