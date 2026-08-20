"""SSE transport integration tests (route, framing, resume, 404s)."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from config import settings
from aegis.web.server import app
from aegis.web.driver import REGISTRY, Session
from aegis.web.bus import reset_shutdown


@pytest.fixture(autouse=True)
def _clear_shutdown():
    """Reset the D-09 shutdown signal before each test. Other tests' TestClient
    lifecycles may set it during teardown, polluting subsequent SSE tests."""
    reset_shutdown()
    yield
    reset_shutdown()


def parse_sse(body):
    frames = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        frame = {}
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            key, _, value = line.partition(":")
            frame[key] = value.lstrip(" ")
        frames.append(frame)
    return frames


def register(sid, state="running"):
    s = Session(sid, "http://example.test")
    s.state = state
    REGISTRY.sessions[sid] = s
    return s


def run_stream(sid, since=0, idle_s=None):
    """Open the stream, emit a scripted sequence, return (body, frames)."""
    s = REGISTRY.get(sid)

    def emitter():
        time.sleep(0.2)
        s.emit("banner", "AEGIS banner")
        s.emit("header", "Stage 1 - Reconnaissance & fingerprinting")
        s.emit("info", "probing...")
        s.emit_data("findings", [{"severity": "high", "name": "SQLi"}])
        s.state = "done"
        with s.cond:
            s.cond.notify_all()

    t = threading.Thread(target=emitter, daemon=True)
    t.start()
    orig_idle = settings.SSE_DONE_IDLE_S
    if idle_s is not None:
        settings.SSE_DONE_IDLE_S = idle_s
    try:
        with TestClient(app) as client:
            with client.stream("GET", f"/api/sessions/{sid}/events/stream?since={since}") as r:
                assert r.status_code == 200
                assert r.headers["content-type"].startswith("text/event-stream")
                assert r.headers["cache-control"] == "no-cache"
                body = "".join(r.iter_text())
        return body, parse_sse(body)
    finally:
        settings.SSE_DONE_IDLE_S = orig_idle
        # D-09: reset shutdown signal after TestClient teardown (lifespan sets it)
        reset_shutdown()


def test_stream_delivers_envelopes_in_order_and_terminates():
    sid = "stream_sid"
    try:
        register(sid)
        body, frames = run_stream(sid, idle_s=0.1)
        env_frames = [f for f in frames if f.get("event") == "aegis.events.v1"]
        # At least the 4 scripted events must be present (storage lock warnings
        # from the lifespan may prepend extra events).
        assert len(env_frames) >= 4
        import json
        envs = [json.loads(f["data"]) for f in env_frames]
        # Find the scripted events by their types
        types = [e["type"] for e in envs]
        assert "assessment.started" in types
        assert "stage.started" in types
        assert "finding.discovered" in types
        # The terminal frame must be stream.done
        assert frames[-1]["event"] == "stream.done"
        assert '"state": "done"' in frames[-1]["data"]
    finally:
        REGISTRY.sessions.pop(sid, None)


def test_stream_resumes_from_since():
    sid = "resume_sid"
    try:
        s = register(sid)
        s.emit("banner", "AEGIS banner")
        s.emit("header", "Stage 1 - Reconnaissance & fingerprinting")
        body, frames = run_stream(sid, since=2, idle_s=0.1)
        env_frames = [f for f in frames if f.get("event") == "aegis.events.v1"]
        assert env_frames
        import json
        envs = [json.loads(f["data"]) for f in env_frames]
        # replay starts at the requested cursor; stage context is carried across it
        assert envs[0]["sequence"] == 2
        assert envs[0]["stage"] == "recon"
        assert envs[-1]["type"] == "finding.discovered"
        assert frames[-1]["event"] == "stream.done"
    finally:
        REGISTRY.sessions.pop(sid, None)


def test_stream_404_when_disabled(monkeypatch):
    sid = "off_sid"
    try:
        register(sid)
        monkeypatch.setattr(settings, "FEATURE_SSE", False)
        with TestClient(app) as client:
            r = client.get(f"/api/sessions/{sid}/events/stream")
            assert r.status_code == 404
    finally:
        REGISTRY.sessions.pop(sid, None)


def test_stream_404_unknown_session():
    with TestClient(app) as client:
        r = client.get("/api/sessions/does-not-exist/events/stream")
        assert r.status_code == 404


def test_metrics_routes():
    with TestClient(app) as client:
        r = client.get("/api/metrics")
        assert r.status_code == 200
        data = r.json()
        assert "events_projected" in data
        assert "latency_ms" in data
        assert "fallback_count" in data
        r = client.post("/api/metrics/client",
                        json={"session_id": "metrics_sid", "fallback": 1})
        assert r.status_code == 200
        assert r.json()["ok"] is True
