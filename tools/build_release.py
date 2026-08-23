"""
Build AEGIS release artifact.
Direct-to-ZIP — no staging directory needed for speed.

Usage:
    python tools/build_release.py

Produces:
    dist/AEGIS-v<VERSION>-windows.zip
    dist/AEGIS-v<VERSION>-windows.zip.sha256
"""

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def get_version():
    ns = {}
    exec((ROOT / "aegis" / "__init__.py").read_text(), ns)
    return ns["__version__"]


SKIP_NAMES = {"__pycache__", ".pytest_cache", ".git", "tests", "dist", "scan_tmp",
              ".coverage", ".gitignore", ".env", ".env.local", ".env.prod"}

SKIP_SUFFIXES = (".pyc",)


def want_file(rel: str) -> bool:
    parts = Path(rel).parts
    for p in parts:
        if p in SKIP_NAMES:
            return False
        if any(p.endswith(s) for s in SKIP_SUFFIXES):
            return False
    return True


TOOLS_KEEP = {
    "httpx": {"httpx.exe", "LICENSE.md"},
    "ffuf": {"ffuf.exe", "LICENSE"},
    "wordlists": {"webcommon.txt"},
}


def want_tool(rel: str) -> bool:
    parts = Path(rel).parts
    if len(parts) < 3:
        return False
    tool_dir = parts[1]
    fname = parts[-1]
    if tool_dir in TOOLS_KEEP:
        return fname in TOOLS_KEEP[tool_dir]
    return False


TOP_FILES = ["web.py", "requirements.txt", "README.md", "LICENSE", "CHANGELOG.md", ".env.example"]
TOP_TOOLS = ["tools/clean_demo_state.py"]


def main():
    version = get_version()
    prefix = f"AEGIS-v{version}"
    zip_name = f"AEGIS-v{version}-windows.zip"
    zip_path = DIST / zip_name
    sha_path = DIST / f"{zip_name}.sha256"

    print(f"Building {zip_name}...")
    DIST.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        count = 0

        # 1. Top-level files
        for fname in TOP_FILES:
            f = ROOT / fname
            if f.exists():
                zf.write(f, f"{prefix}/{fname}")
                count += 1

        # 1b. Top-level tools scripts
        for fname in TOP_TOOLS:
            f = ROOT / fname
            if f.exists():
                zf.write(f, f"{prefix}/{fname}")
                count += 1

        # 2. aegis/ package
        for f in (ROOT / "aegis").rglob("*"):
            if f.is_file() and want_file(str(f.relative_to(ROOT))):
                zf.write(f, f"{prefix}/{f.relative_to(ROOT)}")
                count += 1
                if count % 500 == 0:
                    print(f"  {count} files...")

        # 3. config/
        cfg = ROOT / "config"
        if cfg.exists():
            for f in cfg.rglob("*"):
                if f.is_file() and want_file(str(f.relative_to(ROOT))):
                    zf.write(f, f"{prefix}/{f.relative_to(ROOT)}")
                    count += 1

        # 4. data/templates/
        tpl = ROOT / "data" / "templates"
        if tpl.exists():
            for f in tpl.rglob("*"):
                if f.is_file():
                    arc = f"{prefix}/data/templates/{f.relative_to(tpl)}"
                    zf.write(f, arc, compress_type=zipfile.ZIP_STORED)
                    count += 1
                    if count % 2000 == 0:
                        print(f"  {count} files...")

        # 5. tools/ — allowed scripts + binaries + licenses
        tools = ROOT / "tools"
        if tools.exists():
            for f in tools.rglob("*"):
                if f.is_file():
                    rel = f.relative_to(ROOT)
                    if want_tool(str(rel)):
                        try:
                            zf.write(f, f"{prefix}/{rel}")
                            count += 1
                        except OSError:
                            # AV scanner may delete the file during read
                            print(f"  SKIP (deleted by AV): {rel}")

    # SHA-256
    sha = hashlib.sha256()
    with open(zip_path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            sha.update(chunk)
    sha_hex = sha.hexdigest()
    sha_path.write_text(f"{sha_hex}  {zip_name}\n")

    size_mb = zip_path.stat().st_size / 1_000_000
    print(f"\n  {zip_name}  ({size_mb:.1f} MB, {count} files)")
    print(f"  SHA-256: {sha_hex}")
    print(f"  {zip_path}")
    print(f"  {sha_path}")


if __name__ == "__main__":
    main()
