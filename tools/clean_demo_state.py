"""Clean demo/development runtime state for AEGIS.

Only removes generated runtime artifacts.  Preserves templates, configuration,
and source code.  Refuses to run in production mode.

Usage:
    python tools/clean_demo_state.py --yes
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

# Resolve project root (one level up from tools/)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import settings

# Directories that contain generated runtime state (safe to delete)
CLEANABLE = [
    "sessions",
    "artifacts",
    "scan_tmp",
    "source_scans",
]

# Directories that are caches (safe to delete, will rebuild)
CACHEABLE = [
    "feeds_cache",
    "nuclei_cache",
]

# Must NEVER be touched
PRESERVED = [
    "templates",
]


def _dir_size(path):
    """Return approximate file count + total bytes in a directory."""
    count = 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            count += 1
            total += f.stat().st_size
    return count, total


def _fmt_size(nbytes):
    if nbytes < 1024:
        return f"{nbytes} B"
    if nbytes < 1024 * 1024:
        return f"{nbytes / 1024:.1f} KB"
    return f"{nbytes / (1024 * 1024):.1f} MB"


def clean(data_dir, yes=False):
    env = getattr(settings, "AEGIS_ENV", "development")
    if env == "production":
        print("REFUSED: AEGIS_ENV is 'production'. This tool only runs in development mode.")
        sys.exit(1)

    print(f"AEGIS environment: {env}")
    print(f"Data directory:    {data_dir}")
    print()

    targets = []
    for name in CLEANABLE + CACHEABLE:
        p = data_dir / name
        if p.exists():
            count, nbytes = _dir_size(p)
            targets.append((p, name, count, nbytes))

    if not targets:
        print("Nothing to clean — all target directories are empty or missing.")
        return

    print("Directories to clean:")
    total_count = 0
    total_bytes = 0
    for path, name, count, nbytes in targets:
        tag = " (cache)" if name in CACHEABLE else ""
        print(f"  {name}/{tag:12s}  {count} files, {_fmt_size(nbytes)}")
        total_count += count
        total_bytes += nbytes
    print()
    print(f"Total: {total_count} files, {_fmt_size(total_bytes)}")
    print()

    # List preserved directories
    for name in PRESERVED:
        p = data_dir / name
        if p.exists():
            count, _ = _dir_size(p)
            print(f"  PRESERVED: {name}/ ({count} files)")

    print()
    if not yes:
        print("Dry run. To actually clean, pass --yes:")
        print("  python tools/clean_demo_state.py --yes")
        return

    print("Cleaning...")
    for path, name, count, nbytes in targets:
        if path.exists():
            shutil.rmtree(path)
            # Recreate empty directory so the app doesn't crash
            path.mkdir(parents=True, exist_ok=True)
            print(f"  [OK] {name}/ removed ({count} files, {_fmt_size(nbytes)})")

    # Remove the writer lock file if present (safe in dev — only the running server holds it)
    writer_file = data_dir / ".writer"
    if writer_file.exists():
        try:
            writer_file.unlink()
            print(f"  [OK] .writer lock removed")
        except OSError:
            print(f"  [!] .writer lock could not be removed (server may be running)")

    print()
    print("Demo state cleaned. History should now be empty.")


def main():
    parser = argparse.ArgumentParser(
        description="Clean AEGIS demo/development runtime state.")
    parser.add_argument("--yes", action="store_true",
                        help="Actually perform the cleanup (dry run without this flag).")
    args = parser.parse_args()

    data_dir = Path(getattr(settings, "DATA_DIR", ROOT / "data"))
    if not data_dir.exists():
        print(f"Data directory does not exist: {data_dir}")
        sys.exit(0)

    clean(data_dir, yes=args.yes)


if __name__ == "__main__":
    main()
