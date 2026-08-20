"""PR-4 storage contract v1 drills D1-D9 (docs/specs/storage_contract_v1.md §8/§11).

D1 corrupt registry -> rebuild        D2 missing payload -> warn          D3 orphan payload -> warn
D4 torn session at boot               D5 atomic session write             D6 backup/restore round-trip
D7 ownership lock (refuse/reclaim)    D8 lock reentrancy                  D9 AEGIS_DATA_DIR isolation
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from config import settings
from aegis import ui
from aegis import storage
from aegis.artifacts import ArtifactRegistry
from aegis.storage import backup as backup_mod
from aegis.web.driver import Registry, Session, persist

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def warn_log(monkeypatch):
    recorded = []
    monkeypatch.setattr(ui, "warn", lambda text: recorded.append(str(text)))
    return recorded


# ---- D1: corrupt registry -> rebuild from payload files ----
def test_d1_corrupt_registry_rebuilds(tmp_path, warn_log):
    root = tmp_path / "artifacts"
    reg = ArtifactRegistry(root)
    a1 = reg.create("s1", "attack_path", {"steps": []})
    a2 = reg.create("s2", "fix_plan", {"n": 1})
    (root / "registry.json").write_text("{not-json", encoding="utf-8")
    rebuilt = ArtifactRegistry(root)
    assert len(rebuilt.manifests()) == 2
    assert rebuilt.load_payload(a1["id"]) == {"steps": []}
    assert rebuilt.load_payload(a2["id"]) == {"n": 1}
    assert any("rebuild" in w.lower() for w in warn_log)


# ---- D2: valid registry, missing payload -> warn; record kept; load_payload None ----
def test_d2_missing_payload_warns(tmp_path, warn_log):
    root = tmp_path / "artifacts"
    reg = ArtifactRegistry(root)
    a1 = reg.create("s1", "attack_path", {"steps": []})
    payload_path = root / "s1" / "attack_path" / "v1.json"
    assert payload_path.exists()
    payload_path.unlink()
    reloaded = ArtifactRegistry(root)
    assert reloaded.manifest(a1["id"]) is not None       # record still listed
    assert reloaded.load_payload(a1["id"]) is None       # never a silent load
    assert any("payload missing" in w.lower() for w in warn_log)


# ---- D3: orphan payload file -> warning, not auto-added ----
def test_d3_orphan_payload_warns(tmp_path, warn_log):
    root = tmp_path / "artifacts"
    reg = ArtifactRegistry(root)
    reg.create("s1", "attack_path", {"ok": 1})
    orphan_dir = root / "s9" / "risk_dashboard"
    orphan_dir.mkdir(parents=True)
    (orphan_dir / "v1.json").write_text('{"score": 42}', encoding="utf-8")
    reloaded = ArtifactRegistry(root)
    assert reloaded.manifests(sids=["s9"]) == []         # not auto-added
    assert any("orphan" in w.lower() for w in warn_log)


# ---- D4: torn session JSON at boot -> skipped + reported; siblings load ----
def test_d4_torn_session_skipped_and_warned(tmp_path, monkeypatch, warn_log):
    monkeypatch.setitem(settings.PATHS, "sessions", tmp_path)
    persist(Session("d4good", "http://a.test"))
    (tmp_path / "d4torn.json").write_text("{broken", encoding="utf-8")
    reg = Registry()
    assert "d4good" in reg.sessions
    assert "d4torn" not in reg.sessions
    assert any("torn" in w.lower() for w in warn_log)


# ---- D5: atomic session write survives a mid-write failure ----
def test_d5_atomic_session_write(tmp_path, monkeypatch, warn_log):
    monkeypatch.setitem(settings.PATHS, "sessions", tmp_path)
    s = Session("d5sid", "http://b.test")
    persist(s)
    target = tmp_path / "d5sid.json"
    first = target.read_text(encoding="utf-8")

    def _boom(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", _boom)
    s._append({"kind": "info", "text": "extra", "ts": 1.0})
    persist(s)
    assert target.read_text(encoding="utf-8") == first   # previous complete file survives
    store = list(tmp_path.glob("*.json"))                # no torn file lands in the store
    assert store == [target]
    assert any("Could not persist" in w for w in warn_log)


# ---- D6: backup/restore round-trip ----
def test_d6_backup_restore_roundtrip(tmp_path):
    root = tmp_path / "data"
    (root / "sessions").mkdir(parents=True)
    (root / "artifacts").mkdir(parents=True)
    (root / "reports").mkdir(parents=True)
    reg = ArtifactRegistry(root / "artifacts")
    a1 = reg.create("s1", "attack_path", {"steps": []})
    snap = backup_mod.backup(root)
    assert (snap / "sessions").is_dir()
    assert (snap / "artifacts").is_dir()
    # corrupt the live store, then restore
    (root / "artifacts" / "registry.json").write_text("{bad", encoding="utf-8")
    backup_mod.restore(snap, root)
    reg2 = ArtifactRegistry(root / "artifacts")
    assert reg2.load_payload(a1["id"]) == {"steps": []}
    assert (root / "sessions").is_dir()


# ---- D7: ownership lock refuses a live owner; reclaims a stale lock ----
def test_d7_writer_lock_refuses_and_reclaims(tmp_path):
    root = str(tmp_path / "data")
    os.makedirs(root, exist_ok=True)
    code = (
        "import sys, time\n"
        f"sys.path.insert(0, {str(REPO)!r})\n"
        "from aegis import storage\n"
        f"storage.acquire({root!r})\n"
        "time.sleep(10)\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", code])
    try:
        refused = False
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                storage.acquire(root)
                storage.release(root)
                time.sleep(0.1)
            except storage.WriterLockError:
                refused = True
                break
        assert refused, "expected WriterLockError while a live subprocess holds the lock"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    # the killed subprocess left a stale lock -> reclaimed
    assert storage.acquire(root) is True
    storage.release(root)
    assert not (Path(root) / ".writer").exists()


# ---- D8: lock is per-process reentrant ----
def test_d8_writer_lock_reentrant(tmp_path):
    root = tmp_path / "data"
    os.makedirs(root, exist_ok=True)
    assert storage.acquire(root) is True
    assert storage.acquire(root) is True          # reentrant, no error
    assert (root / ".writer").exists()
    storage.release(root)
    assert (root / ".writer").exists()            # still held
    storage.release(root)
    assert not (root / ".writer").exists()


# ---- D9: AEGIS_DATA_DIR isolation ----
def test_d9_data_dir_isolation(tmp_path):
    iso = tmp_path / "iso"
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO)!r})\n"
        "from config import settings\n"
        "print(settings.PATHS['sessions'])\n"
        "print(settings.PATHS['artifacts'])\n"
        "print(settings.PATHS['reports'])\n"
        "print(settings.DATA_DIR)\n"
    )
    env = dict(os.environ, AEGIS_DATA_DIR=str(iso))
    out = subprocess.run([sys.executable, "-c", code], env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    lines = [line for line in out.stdout.strip().splitlines() if line]
    assert len(lines) == 4, lines
    for line in lines:
        assert str(Path(line).resolve()).startswith(str(iso.resolve())), line
    env2 = {k: v for k, v in os.environ.items() if k != "AEGIS_DATA_DIR"}
    out2 = subprocess.run([sys.executable, "-c", code], env=env2,
                          capture_output=True, text=True, timeout=120)
    assert out2.returncode == 0, out2.stderr
    lines2 = [line for line in out2.stdout.strip().splitlines() if line]
    assert lines2 == [str(REPO / "data" / "sessions"),
                      str(REPO / "data" / "artifacts"),
                      str(REPO / "reports"),
                      str(REPO / "data")]
