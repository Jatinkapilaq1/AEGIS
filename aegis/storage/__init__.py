"""PR-4 storage contract v1 (docs/specs/storage_contract_v1.md, SR-1/SR-2): single-writer
data-dir ownership.

An advisory ownership lock at {DATA_DIR}/.writer enforces the single-writer model: at most
one live writer process holds a data dir at a time. The lock is per-process reentrant, so
one process may enter the same data dir repeatedly (e.g. sequential `with TestClient(app)`
lifespan cycles) without self-conflict; cross-process ownership is exclusive.

- A lock whose recorded pid is alive is refused honestly (WriterLockError) naming the owner.
- A lock whose recorded pid is dead is reclaimed with a warning (crash recovery).
- A lock on a foreign host is refused (a live owner we cannot probe).
- Missing/stale files never cause data loss; a torn lock file is treated as stale and
  reclaimed.

Stdlib only. Enforced by the AEGIS server lifespan; readers and the single-writer CLI
seeders are serialized by operating practice per the contract (§3).
"""
import json
import os
import socket
import time
from contextlib import contextmanager
from pathlib import Path

from aegis import ui


class WriterLockError(RuntimeError):
    """Another live process owns the data dir (SR-1 refusal)."""


# Per-process reentrancy: resolved data dir -> hold count.
_held = {}


def _pid_alive(pid):
    """True when the process `pid` is alive in this host's pid namespace.

    On POSIX uses os.kill(pid, 0). On Windows that call terminates the target, so the
    liveness probe uses OpenProcess/GetExitCodeProcess via ctypes (stdlib)."""
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        # ERROR_ACCESS_DENIED => the process exists but we cannot open it.
        return ctypes.get_last_error() == 5
    try:
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p,
                                                ctypes.POINTER(wintypes.DWORD)]
        code = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return code.value == 259  # STILL_ACTIVE
        return True
    finally:
        kernel32.CloseHandle(handle)


def lock_path(data_root):
    return Path(data_root).resolve() / ".writer"


def _read_lock(data_root):
    try:
        return json.loads(lock_path(data_root).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def live_owner(data_root):
    """Return the lock record of a live owner of the data dir, else None (SR-1/5 helper)."""
    info = _read_lock(data_root)
    if info and _pid_alive(info.get("pid")):
        return info
    return None


def acquire(data_root):
    """Acquire single-writer ownership of `data_root` (SR-1). Per-process reentrant.

    Creates {DATA_DIR}/.writer with O_CREAT|O_EXCL. Refuses (WriterLockError) while a live
    process owns the lock; reclaims a stale lock (dead pid or torn file) with a warning.
    """
    root = Path(data_root).resolve()
    if str(root) in _held:
        _held[str(root)] += 1
        return True
    root.mkdir(parents=True, exist_ok=True)
    info = {"pid": os.getpid(), "host": socket.gethostname(), "started_at": time.time()}
    lpath = lock_path(root)
    try:
        fd = os.open(lpath, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        owner = _read_lock(root)
        if owner and _pid_alive(owner.get("pid")):
            raise WriterLockError(
                f"data dir {root} is owned by live process {owner.get('pid')} "
                f"(host {owner.get('host')}, started {owner.get('started_at')}); "
                f"stop that writer first (SR-1).")
        if owner and owner.get("host") != info["host"]:
            raise WriterLockError(
                f"data dir {root} is locked by foreign host {owner.get('host')} "
                f"(pid {owner.get('pid')}); refusing to clobber a foreign owner (SR-1).")
        ui.warn(f"storage: reclaiming stale lock {lpath} (owner={owner or 'unknown'})")
        try:
            lpath.unlink()
        except OSError:
            pass
        fd = os.open(lpath, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, json.dumps(info, ensure_ascii=False).encode("utf-8"))
    finally:
        os.close(fd)
    _held[str(root)] = 1
    return True


def release(data_root):
    """Release a hold on `data_root`. Removes the lock file when the last hold drops."""
    root = Path(data_root).resolve()
    if str(root) not in _held:
        return
    _held[str(root)] -= 1
    if _held[str(root)] > 0:
        return
    del _held[str(root)]
    try:
        lock_path(root).unlink()
    except OSError:
        pass


@contextmanager
def writer(data_root):
    """Hold single-writer ownership of the data dir for the duration of the block."""
    acquire(data_root)
    try:
        yield
    finally:
        release(data_root)
