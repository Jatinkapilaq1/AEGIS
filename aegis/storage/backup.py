"""PR-4 storage contract v1 (docs/specs/storage_contract_v1.md, SR-5): backup and restore
for the AEGIS data root.

Backup copies sessions/artifacts/reports (plus the SR-1 lock file, if present) into
{DATA_DIR}/backups/backup-<UTC-timestamp> and prunes to the newest `keep` snapshots
(default 5). Restore validates the snapshot, refuses to run while a live writer holds the
data dir, swaps the three stores from the snapshot (moving the current stores aside to a
pre-restore rollback snapshot first), and drops the stale lock so the next writer acquires
freshly (a lock belongs to a process, never to a backup).
"""
import os
import shutil
import time
from pathlib import Path

from config import settings
from aegis import ui
from aegis.storage import WriterLockError, live_owner


def snapshot_dir(data_root):
    return Path(data_root) / "backups"


def backup(data_root=None, keep=5):
    """Snapshot the data root to {DATA_DIR}/backups/backup-<UTC>. Returns the snapshot path."""
    root = Path(data_root) if data_root else settings.DATA_DIR
    root = root.resolve()
    owner = live_owner(root)
    if owner:
        raise WriterLockError(
            f"cannot back up {root}: live writer {owner.get('pid')} is running; "
            f"stop the server first (SR-5).")
    root.mkdir(parents=True, exist_ok=True)
    snap = snapshot_dir(root) / f"backup-{time.strftime('%Y%m%d-%H%M%S')}"
    snap.mkdir(parents=True, exist_ok=True)
    names = ["sessions", "artifacts", "reports"]
    if (root / ".writer").exists():
        names.append(".writer")
    for name in names:
        src = root / name
        if src.exists():
            shutil.copytree(src, snap / name) if src.is_dir() \
                else shutil.copy2(src, snap / name)
    _prune_snapshots(snapshot_dir(root), keep)
    ui.ok(f"storage backup written to {snap}")
    return snap


def restore(snapshot, data_root=None):
    """Restore the data root from a snapshot. Validates the snapshot, refuses a live
    writer, swaps sessions/artifacts/reports, and drops the stale lock. Returns the root."""
    root = Path(data_root) if data_root else settings.DATA_DIR
    root = root.resolve()
    snap = Path(snapshot).resolve()
    if not (snap / "sessions").is_dir() or not (snap / "artifacts").is_dir():
        raise ValueError(f"{snap} is not a valid AEGIS backup (missing sessions/artifacts).")
    owner = live_owner(root)
    if owner:
        raise WriterLockError(
            f"cannot restore into {root}: live writer {owner.get('pid')} is running; "
            f"stop the server first (SR-5).")
    root.mkdir(parents=True, exist_ok=True)
    rollback = snapshot_dir(root) / f"pre-restore-{time.strftime('%Y%m%d-%H%M%S')}"
    rollback.mkdir(parents=True, exist_ok=True)
    for name in ("sessions", "artifacts", "reports"):
        dst = root / name
        if dst.exists():
            os.replace(dst, rollback / name)
        src = snap / name
        if src.exists():
            shutil.copytree(src, dst)
    try:
        (root / ".writer").unlink()
    except OSError:
        pass
    ui.ok(f"storage restored from {snap} into {root} (rollback kept at {rollback})")
    return root


def _prune_snapshots(backup_root, keep):
    snaps = sorted((p for p in backup_root.iterdir()
                    if p.is_dir() and p.name.startswith("backup-")), key=lambda p: p.name)
    stale = snaps[:-keep] if keep and keep > 0 else snaps
    for p in stale:
        shutil.rmtree(p, ignore_errors=True)
