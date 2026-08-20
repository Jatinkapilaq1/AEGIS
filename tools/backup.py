"""PR-4 storage backup/restore CLI (docs/specs/storage_contract_v1.md, SR-5).

Usage:
    python tools/backup.py backup [--data-dir PATH] [--keep N]
    python tools/backup.py restore <snapshot> [--data-dir PATH]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aegis.storage import WriterLockError  # noqa: E402
from aegis.storage.backup import backup, restore  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(prog="backup.py", description="PR-4 storage backup/restore")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup", help="snapshot the data root")
    b.add_argument("--data-dir", default=None, help="data root (default: settings.DATA_DIR)")
    b.add_argument("--keep", type=int, default=5, help="retention (default: 5)")
    r = sub.add_parser("restore", help="restore the data root from a snapshot")
    r.add_argument("snapshot", help="path to a backup-<UTC> snapshot")
    r.add_argument("--data-dir", default=None, help="data root (default: settings.DATA_DIR)")
    args = p.parse_args(argv)
    try:
        if args.cmd == "backup":
            backup(args.data_dir, keep=args.keep)
        else:
            restore(args.snapshot, args.data_dir)
    except WriterLockError as exc:
        sys.stderr.write(f"[x] {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
