"""PR-6 conformance drills (docs/specs/observability_contract_v1.md §14).

OBS-D1..OBS-D8 + R-D1/R-D2. Every drill uses an isolated log file under tmp_path
(outside DATA_DIR, OBS-7) and re-configures the aegis logger via the lenient,
idempotent `obs_setup`; the server lifespan's own `obs_setup` call is re-asserted
inside `TestClient` blocks so the drill's deterministic config wins.
"""
import json
import logging
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.conversation import TurnWorker
from aegis.web import bus
from aegis.web.driver import Session
from aegis.web.server import app
from aegis.intel import engines
from aegis.observability import (
    get_logger, setup as obs_setup, shutdown as obs_shutdown,
    suspend, resume, sync, flush,
)


def _lines(path):
    text = Path(path).read_text(encoding="utf-8").strip()
    return [json.loads(l) for l in text.splitlines()] if text else []


def _events(path, event):
    return [r for r in _lines(path) if r["event"] == event]


def wait_for(predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def obs(tmp_path):
    path = tmp_path / "obs.log"
    obs_setup(fmt="json", file_path=str(path), routes=None, alert_window=60)
    yield path
    obs_shutdown()


# ---------------------------------------------------------------------------
# OBS-D1 — structured logging: schema + closed taxonomy + static msg
# ---------------------------------------------------------------------------
TAXONOMY = [
    "server.started", "server.stopped",
    "storage.lock.acquired", "storage.lock.released", "storage.lock.refused",
    "request.started", "request.completed",
    "engine.started", "engine.completed", "engine.failed",
    "turn.started", "turn.completed", "turn.error",
    "llm.failed", "config.invalid", "alert.fired",
]
SCHEMA_KEYS = {"ts", "level", "logger", "msg", "request_id", "session_id",
               "event", "fields"}


def test_obs_d1_schema_and_taxonomy(obs):
    _log = get_logger("aegis.tests.d1")
    for event in TAXONOMY:
        _log.emit(event, f"{event} fired", logging.INFO, {"value": 1})
    sync()
    records = _lines(obs)
    assert len(records) >= len(TAXONOMY)
    emitted = {r["event"] for r in records}
    assert emitted >= set(TAXONOMY)
    for r in records:
        assert SCHEMA_KEYS == set(r.keys())           # every key, every record
        assert r["level"] in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
        assert r["logger"] == "aegis.tests.d1"
        assert r["msg"] == f"{r['event']} fired"      # static template round-trips
        assert "value" in r["fields"] and str(r["fields"]["value"]) not in r["msg"]
        assert isinstance(r["request_id"], str) and isinstance(r["session_id"], str)


# ---------------------------------------------------------------------------
# OBS-D2 — request/session correlation
# ---------------------------------------------------------------------------
def test_obs_d2_request_correlation(obs):
    with TestClient(app) as client:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        client.get("/api/health")
        client.get("/api/sessions/nope/events")       # 404, still correlated
    sync()
    started = _events(obs, "request.started")
    completed = _events(obs, "request.completed")
    assert len(started) == 2 and len(completed) == 2  # exactly one completed per request
    by_rid = {}
    for r in started + completed:
        by_rid.setdefault(r["request_id"], []).append(r["event"])
    assert all(len(v) == 2 for v in by_rid.values())  # both records share one request_id
    assert all(rid.startswith("req-") for rid in by_rid)


def test_obs_d2_turn_session_correlation(obs):
    s = Session("d2turn", "http://example.test")
    w = TurnWorker()
    w.submit(s, message="hello", intent="explain")
    assert wait_for(lambda: any(ev.get("kind") == "chat" for ev in s.events))
    sync()
    for ev in ("turn.started", "turn.completed"):
        recs = _events(obs, ev)
        assert recs, ev
        assert all(r["session_id"] == "d2turn" for r in recs)
        assert all(r["fields"]["session_id"] == "d2turn" for r in recs)


# ---------------------------------------------------------------------------
# OBS-D3 — health separation
# ---------------------------------------------------------------------------
def test_obs_d3_dependencies_schema_and_separation(obs, monkeypatch):
    monkeypatch.setitem(settings.PATHS, "httpx", Path("C:/definitely/missing/httpx.exe"))
    with TestClient(app) as client:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        health = client.get("/api/health")
        deps = client.get("/api/health/dependencies")
    assert health.status_code == 200 and health.json()["ok"] is True
    data = deps.json()
    assert set(data) == {"process", "storage", "llm", "engines", "reported_at"}
    assert set(data["process"]) == {"ok", "uptime_s", "pid"}
    assert data["process"]["ok"] is True
    assert set(data["storage"]) == {"writable", "lock_owner", "sessions_ok",
                                    "artifacts_ok"}
    assert set(data["llm"]) == {"provider", "reachable", "model_ok"}
    assert set(data["engines"]) == {"httpx", "ffuf", "sqlmap", "nuclei"}
    assert data["engines"]["httpx"] is False            # deliberately missing
    assert isinstance(data["reported_at"], str) and data["reported_at"].endswith("Z")
    sync()
    # the missing binary is reported false while /api/health stays ok:True — no
    # health.dependency_down alert either (passive + alerting off by default).
    assert not _events(obs, "health.dependency_down")


# ---------------------------------------------------------------------------
# OBS-D4 — error telemetry via existing seams
# ---------------------------------------------------------------------------
def test_obs_d4_engine_failed_seam(obs):
    engines._run(["C:/definitely/missing/scanner.exe", "-u", "http://x"], timeout=5)
    sync()
    failed = _events(obs, "engine.failed")
    assert len(failed) == 1
    assert set(failed[0]["fields"]) == {"engine", "exit_code", "duration_ms", "error"}
    assert failed[0]["fields"]["engine"] == "scanner"
    assert failed[0]["fields"]["exit_code"] is None
    assert isinstance(failed[0]["fields"]["error"], str)


class _BoomBuilder:
    def build(self, **kwargs):
        raise RuntimeError("boom-d4")


def test_obs_d4_turn_error_seam(obs):
    s = Session("d4turn", "http://example.test")
    w = TurnWorker(builder=_BoomBuilder())
    w.submit(s, message="x", intent="explain")
    assert wait_for(lambda: any(
        ev.get("kind") == "llm" and ev.get("state") == "error" for ev in s.events))
    sync()
    errors = _events(obs, "turn.error")
    assert len(errors) == 1
    assert errors[0]["session_id"] == "d4turn"
    assert "boom-d4" in errors[0]["fields"]["error"]
    # authoritative session semantics unchanged: error event + llm.error state
    kinds = [ev.get("kind") for ev in s.events]
    assert "error" in kinds
    llm_states = [ev.get("state") for ev in s.events if ev.get("kind") == "llm"]
    assert "error" in llm_states


# ---------------------------------------------------------------------------
# OBS-D5 — alert dedup / rate limit / default-off
# ---------------------------------------------------------------------------
def test_obs_d5_three_in_window_one_alert(obs):
    obs_setup(fmt="json", file_path=str(obs), routes="console", alert_window=0.5)
    _log = get_logger("aegis.tests.d5")
    for _ in range(3):
        _log.error("engine.failed", "engine failed", {"engine": "sqlmap", "exit_code": 1})
    sync()
    time.sleep(0.6)
    flush()
    sync()
    alerts = _events(obs, "alert.fired")
    assert len(alerts) == 1
    f = alerts[0]["fields"]
    assert f["alert"] == "engine.failed"
    assert f["dedup_key"] == "engine.failed|sqlmap"
    assert f["count"] == 3


def test_obs_d5_two_sessions_two_alerts(obs):
    from aegis.observability.trace import set_session_id, reset_session_id
    obs_setup(fmt="json", file_path=str(obs), routes="console", alert_window=0.5)
    _log = get_logger("aegis.tests.d5")
    for sid in ("sess-a", "sess-b"):
        token = set_session_id(sid)           # OBS-2: turn context carries session_id
        _log.warning("turn.error", "turn error", {"session_id": sid, "error": "x"})
        reset_session_id(token)
    sync()
    time.sleep(0.6)
    flush()
    sync()
    alerts = _events(obs, "alert.fired")
    assert len(alerts) == 2
    keys = {a["fields"]["dedup_key"] for a in alerts}
    assert keys == {"turn.error|sess-a", "turn.error|sess-b"}


def test_obs_d5_window_zero_every_occurrence(obs):
    obs_setup(fmt="json", file_path=str(obs), routes="console", alert_window=0)
    _log = get_logger("aegis.tests.d5")
    for _ in range(2):
        _log.error("engine.failed", "engine failed", {"engine": "ffuf", "exit_code": 1})
    sync()
    alerts = _events(obs, "alert.fired")
    assert len(alerts) == 2
    assert all(a["fields"]["count"] == 1 for a in alerts)


def test_obs_d5_routes_unset_zero_alerts(obs):
    obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=0.5)
    _log = get_logger("aegis.tests.d5")
    for _ in range(3):
        _log.error("engine.failed", "engine failed", {"engine": "sqlmap", "exit_code": 1})
    sync()
    time.sleep(0.6)
    flush()
    sync()
    assert not _events(obs, "alert.fired")


# ---------------------------------------------------------------------------
# OBS-D6 — non-blocking budgets
# ---------------------------------------------------------------------------
def _bench(fn, n=1000, reps=5):
    for _ in range(2):                          # warm-up: amortize CPU/GC noise
        for _ in range(n):
            fn()
    best = float("inf")
    for _ in range(reps):
        t0 = time.perf_counter()
        for _ in range(n):
            fn()
        best = min(best, time.perf_counter() - t0)
    return best * 1000.0


def test_obs_d6_thread_1000_records_under_100ms(obs):
    suspend()
    done = threading.Event()
    _log = get_logger("aegis.tests.d6")

    def emit_1000():
        for _ in range(1000):
            _log.info("turn.completed", "turn completed",
                      {"session_id": "s", "duration_ms": 1})
        done.set()

    t0 = time.perf_counter()
    t = threading.Thread(target=emit_1000)
    t.start()
    t.join(timeout=5)
    elapsed = (time.perf_counter() - t0) * 1000.0
    assert done.is_set()                      # thread completed (enqueue-only)
    assert elapsed < 100.0
    resume()
    sync()


def test_obs_d6_turn_budget_under_5ms(obs):
    suspend()
    _log = get_logger("aegis.tests.d6")
    control = _bench(lambda: None)
    instrumented = _bench(lambda: _log.info(
        "turn.completed", "turn completed", {"session_id": "s", "duration_ms": 1}))
    assert instrumented - control < 5.0
    resume()
    sync()


def test_obs_d6_saturation_never_raises(obs):
    suspend()
    _log = get_logger("aegis.tests.d6")
    for _ in range(5000):                     # no raise/block under saturation
        _log.info("turn.completed", "turn completed", {"session_id": "s"})
    resume()
    sync()
    assert len(_lines(obs)) >= 5000


# ---------------------------------------------------------------------------
# OBS-D7 — no parallel execution / no second persistence
# ---------------------------------------------------------------------------
def _tree_snapshot(root):
    root = Path(root)
    snap = {}
    for p in root.rglob("*"):
        if p.is_file():
            st = p.stat()
            snap[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    return snap


def test_obs_d7_data_dir_untouched_after_request_and_turn(obs):
    with TestClient(app) as client:
        obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
        before = _tree_snapshot(settings.DATA_DIR)
        client.get("/api/health")
        s = Session("d7turn", "http://example.test")
        w = TurnWorker()
        w.submit(s, message="hello", intent="explain")
        assert wait_for(lambda: any(ev.get("kind") == "chat" for ev in s.events))
        sync()
        assert _tree_snapshot(settings.DATA_DIR) == before   # OBS-7: no store writes
    # the log file lives outside DATA_DIR
    assert not str(obs).startswith(str(settings.DATA_DIR))


def test_obs_d7_taxonomy_frozen(obs):
    assert "obs." not in bus.TYPE_BY_KIND
    assert "telemetry." not in bus.TYPE_BY_KIND
    assert not any(t.startswith(("obs.", "telemetry."))
                   for t in bus.REGISTERED_NOT_EMITTED)


def test_obs_d7_session_events_gain_only_existing_semantics(obs):
    s = Session("d7evt", "http://example.test")
    s.emit("info", "legacy text")
    s.emit_data("findings", [{"severity": "high", "name": "X", "matched_at": "/y"}])
    s.emit("error", "legacy error")
    sync()
    allowed = {"user", "intent", "llm", "chat", "error", "warn", "info", "ok", "fail",
               "promo", "data:findings", "done", "header", "compacted", "resumed",
               "closed", "interrupted", "artifact"}
    kinds = {ev.get("kind") for ev in s.events}
    assert kinds <= allowed
    assert not any(k.startswith(("obs.", "telemetry.")) for k in kinds)


# ---------------------------------------------------------------------------
# OBS-D8 — scoped config, lenient validation
# ---------------------------------------------------------------------------
def test_obs_d8_json_format(obs):
    obs_setup(fmt="json", file_path=str(obs), routes=None)
    get_logger("aegis.tests.d8").info("server.started", "server started", {})
    sync()
    for r in _lines(obs):                       # every line parses as JSON
        assert r["event"] == "server.started"
    assert r["ts"].endswith("Z")


def test_obs_d8_file_sink(obs):
    assert Path(obs).exists()
    obs_setup(fmt="json", file_path=str(obs), routes=None)
    get_logger("aegis.tests.d8").info("server.started", "server started", {})
    sync()
    assert _events(obs, "server.started")       # records land in the file, not stdout


def test_obs_d8_lenient_invalid_config(obs, monkeypatch):
    monkeypatch.setattr(settings, "LOG_LEVEL", "BOGUS")
    monkeypatch.setattr(settings, "PR6_INVALID", [("AEGIS_LOG_LEVEL", "BOGUS")])
    obs_setup(fmt="json", file_path=str(obs), routes=None)   # no level override
    _log = get_logger("aegis.tests.d8")
    _log.info("server.started", "server started", {})        # process still starts
    sync()
    invalid = _events(obs, "config.invalid")
    assert len(invalid) == 1
    assert invalid[0]["fields"] == {"var": "AEGIS_LOG_LEVEL", "value": "BOGUS"}
    assert _events(obs, "server.started")       # safe default (INFO) used


def test_obs_d8_defaults_off(obs):
    obs_setup(fmt="json", file_path=str(obs), routes=None, alert_window=60)
    _log = get_logger("aegis.tests.d8")
    _log.error("engine.failed", "engine failed", {"engine": "sqlmap", "exit_code": 1})
    sync()
    flush()
    sync()
    assert not _events(obs, "alert.fired")      # alerting off by default
    assert not _events(obs, "config.invalid")   # nothing invalid by default


# ---------------------------------------------------------------------------
# R-D1 — deterministic redaction (idempotent)
# ---------------------------------------------------------------------------
def test_r_d1_secrets_never_emitted(obs, monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-SECRETVALUE123")
    monkeypatch.setattr(settings, "DVWA_PASS", "password")
    _log = get_logger("aegis.tests.r1")
    fields = {
        "api_key": "sk-SECRETVALUE123",
        "config": {"LLM_API_KEY": "sk-SECRETVALUE123",
                   "dvwa": {"pass": "password"}},
    }
    msg = "Authorization: Bearer sk-SECRETVALUE123"
    for _ in range(2):                          # run twice — idempotent
        _log.emit("llm.failed", msg, logging.WARNING, fields)
    sync()
    records = _lines(obs)
    assert len(records) == 2
    stable = [{k: v for k, v in r.items() if k != "ts"} for r in records]
    assert stable[0] == stable[1]               # deterministic, idempotent
    for r in records:
        assert r["msg"] == "Authorization: ***"
        assert r["fields"]["api_key"] == "***"
        assert r["fields"]["config"]["LLM_API_KEY"] == "***"
        assert r["fields"]["config"]["dvwa"]["pass"] == "***"
    raw = Path(obs).read_text(encoding="utf-8")
    assert "sk-SECRETVALUE123" not in raw       # raw secret bytes never present
    assert "password" not in raw


def test_r_d1_alert_fields_redacted(obs):
    obs_setup(fmt="json", file_path=str(obs), routes="console", alert_window=0)
    _log = get_logger("aegis.tests.r1")
    _log.error("engine.failed", "engine failed",
               {"engine": "sqlmap", "exit_code": None,
                "error": "Authorization: Bearer sk-LEAKEDVALUE999"})
    sync()
    alerts = _events(obs, "alert.fired")
    assert len(alerts) == 1
    raw = Path(obs).read_text(encoding="utf-8")
    assert "sk-LEAKEDVALUE999" not in raw
    assert "***" in raw


# ---------------------------------------------------------------------------
# R-D2 — session-sensitive data policy
# ---------------------------------------------------------------------------
def test_r_d2_no_finding_or_target_bodies(obs):
    s = Session("r2sid", "http://example.test/scan?q=secret&x=1")
    s.data["findings"] = [
        {"severity": "critical", "name": "SQLi-UNIQUE-42",
         "evidence": "evidence-payload-UNIQUE",
         "info": "some internal body UNIQUE", "matched_at": "/api/users?id=1"},
    ]
    _log = get_logger("aegis.tests.r2")
    _log.info("engine.completed", "engine completed",
              {"engine": "nuclei", "exit_code": 0, "findings": 1,
               "target_host": "example.test"})
    _log.info("turn.completed", "turn completed",
              {"session_id": s.sid, "duration_ms": 12.5})
    sync()
    raw = Path(obs).read_text(encoding="utf-8")
    assert "example.test" in raw                # target_host allowed (hostname only)
    for forbidden in ("SQLi-UNIQUE-42", "evidence-payload-UNIQUE",
                      "/scan?q=secret", "/api/users?id=1",
                      "some internal body UNIQUE"):
        assert forbidden not in raw             # no finding name/evidence/query bodies
