"""Engine subprocess regression lock (CR2 release candidate, gate §4 + honesty C6).

Protects the httpx scan-stall fix and the ENGINE_UNAVAILABLE vs ENGINE_COMPLETED
distinction:

- Every engine spawn passes stdin=subprocess.DEVNULL, so a child security engine can
  never block indefinitely on an inherited stdin pipe.
- The httpx probe command stays fully offline (-duc -auth=false -cdn=false, no bare -cdn)
  so the outbound update/CDN check cannot re-stall the scan.
- A missing engine records ENGINE_UNAVAILABLE and never ENGINE_COMPLETED.
- Session engine-status data accumulates (per-engine merge), so engines never clobber
  each other's recorded outcome.
"""
import subprocess

from config import settings
from aegis import ui
from aegis.intel import engines
from aegis.web.driver import Session


class _FakeProc:
    def __init__(self, stdout="", stderr=""):
        self.stdout = stdout
        self.stderr = stderr


def _make_tool(monkeypatch, tmp_path, name):
    exe = tmp_path / f"{name}.exe"
    exe.touch()
    monkeypatch.setattr(engines, "_tool", lambda key: exe if key == name else _missing(exe))
    return exe


def _missing(exe):
    return exe.with_name(exe.stem + "_missing.exe")


def test_run_passes_stdin_devnull(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured.update(kwargs)
        return _FakeProc()

    monkeypatch.setattr(engines.subprocess, "run", fake_run)
    proc = engines._run(["engine"], timeout=5)
    assert proc is not None
    assert captured.get("stdin") is subprocess.DEVNULL
    assert captured.get("timeout") == 5


def test_httpx_probe_command_stays_offline(monkeypatch, tmp_path):
    exe = _make_tool(monkeypatch, tmp_path, "httpx")
    monkeypatch.setattr(settings, "SCAN_WORKDIR", tmp_path)
    captured = {}

    def fake_run(cmd, timeout, env=None, cwd=None):
        captured["cmd"] = cmd
        return _FakeProc()

    monkeypatch.setattr(engines, "_run", fake_run)
    engines.probe_urls(["http://127.0.0.1:8090/"])
    cmd = captured["cmd"]
    assert "-duc" in cmd
    assert "-auth=false" in cmd
    assert "-cdn=false" in cmd
    assert "-cdn" not in cmd
    assert str(exe) in cmd


def test_missing_engine_records_unavailable_not_completed(monkeypatch, tmp_path):
    recorded = []
    monkeypatch.setattr(engines.ui, "emit_data",
                        lambda kind, payload: recorded.append((kind, payload)))
    monkeypatch.setattr(engines, "_tool",
                        lambda key: tmp_path / f"{key}.missing.exe")
    monkeypatch.setattr(settings, "SCAN_WORKDIR", tmp_path)

    out = engines.run_nuclei_multi(["http://127.0.0.1:8090/"])
    assert out == []
    assert ("engines", {"Nuclei": "unavailable"}) in recorded
    assert not any(p.get("Nuclei") == "completed" for _, p in recorded)

    out = engines.probe_urls(["http://127.0.0.1:8090/"])
    assert out == []
    assert ("engines", {"httpx": "unavailable"}) in recorded
    assert not any(p.get("httpx") == "completed" for _, p in recorded)


def test_present_engine_records_completed(monkeypatch, tmp_path):
    exe = tmp_path / "nuclei.exe"
    exe.touch()
    monkeypatch.setattr(engines, "_tool", lambda key: exe)
    monkeypatch.setattr(settings, "SCAN_WORKDIR", tmp_path)
    monkeypatch.setitem(settings.PATHS, "templates", tmp_path / "templates")
    monkeypatch.setitem(settings.PATHS, "nuclei_cache", tmp_path / "nuclei_cache")

    recorded = []
    monkeypatch.setattr(engines.ui, "emit_data",
                        lambda kind, payload: recorded.append((kind, payload)))
    monkeypatch.setattr(engines, "_run", lambda cmd, timeout, env=None, cwd=None: _FakeProc())

    out = engines.run_nuclei_multi(["http://127.0.0.1:8090/"])
    assert out == []
    assert ("engines", {"Nuclei": "completed"}) in recorded


def test_session_engine_status_accumulates(monkeypatch):
    session = Session("rc-merge-test", "http://127.0.0.1:8090/")
    session.emit_data("engines", {"httpx": "completed"})
    session.emit_data("engines", {"Nuclei": "unavailable"})
    session.emit_data("engines", {"ffuf": "completed"})
    assert session.data["engines"] == {
        "httpx": "completed",
        "Nuclei": "unavailable",
        "ffuf": "completed",
    }
