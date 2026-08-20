"""AEGIS server entry point.

PR-SEC-08 (D-01/D-02): host, port and worker count are env-driven via
config.settings. Production refuses to boot with WORKERS > 1 (D-01).

LAUNCH-08: `python web.py --check` runs a diagnostic without starting the server.
"""
import sys
import os
import urllib.request
import urllib.error

import uvicorn

from config import settings


def _check_env():
    """Validate the Python environment and required packages."""
    issues = []
    required = [
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn"),
        ("pydantic", "pydantic"),
        ("starlette", "starlette"),
        ("httpx", "httpx"),
        ("requests", "requests"),
        ("yaml", "PyYAML"),
        ("dotenv", "python-dotenv"),
    ]
    for module, package in required:
        try:
            __import__(module)
        except ImportError:
            issues.append(f"missing package: {package} (pip install {package})")
    return issues


def _check_llm():
    """Check LLM reachability and report clear instructions."""
    provider = settings.LLM_PROVIDER
    base_url = settings.LLM_BASE_URL
    model = settings.LLM_MODEL

    if provider == "ollama":
        try:
            req = urllib.request.Request(f"{base_url}/models")
            resp = urllib.request.urlopen(req, timeout=5)
            data = resp.read().decode()
            if resp.status == 200 and '"data"' in data:
                import json
                models = json.loads(data).get("data", [])
                names = [m.get("id", "") for m in models]
                if model in names or any(model.split(":")[0] in n for n in names):
                    return True, f"Ollama reachable, model '{model}' found"
                else:
                    avail = ", ".join(names[:5]) if names else "(none)"
                    return False, (
                        f"Ollama reachable but model '{model}' not found. "
                        f"Available: {avail}\n"
                        f"  Fix: ollama pull {model}"
                    )
            return False, f"Ollama responded but status was {resp.status}"
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return False, (
                f"Ollama not reachable at {base_url}\n"
                f"  Fix: Start Ollama with 'ollama serve' or install from https://ollama.com\n"
                f"  Then: ollama pull {model}\n"
                f"  Error: {exc}"
            )
    else:
        from aegis.secrets import llm_key
        key = llm_key()
        if not key:
            return False, (
                f"Provider '{provider}' requires an API key but none is configured\n"
                f"  Fix: Set AEGIS_LLM_API_KEY in .env or environment\n"
                f"  Get a key from your provider's dashboard"
            )
        return True, f"Provider '{provider}' configured with API key"


def _check_storage():
    """Check that the data directory is writable."""
    try:
        test_file = settings.DATA_DIR / ".write_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink()
        return True, f"Storage writable at {settings.DATA_DIR}"
    except Exception as exc:
        return False, f"Storage not writable at {settings.DATA_DIR}: {exc}"


def _check_deployment():
    """Check deployment configuration warnings (non-fatal)."""
    warnings = []
    if settings.AEGIS_ENV == "production":
        if settings.AUTH and not settings.API_KEYS:
            warnings.append("auth enabled but no API keys configured (all requests will 401)")
        if not settings.RATE_LIMIT:
            warnings.append("rate limiting is off in production (recommended: AEGIS_RATE_LIMIT=on)")
    if settings.BIND_HOST not in ("127.0.0.1", "localhost"):
        warnings.append(f"binding to {settings.BIND_HOST} (not 127.0.0.1 — ensure firewall is configured)")
    if settings.WORKERS > 1 and settings.AEGIS_ENV == "production":
        warnings.append(f"AEGIS_WORKERS={settings.WORKERS} in production (must be 1)")
    return warnings


def check():
    """Run diagnostics and report results without starting the server."""
    print("AEGIS Configuration Check")
    print("=" * 40)
    all_ok = True

    # Environment
    issues = _check_env()
    if issues:
        print("\n[FAIL] Environment:")
        for i in issues:
            print(f"  - {i}")
        all_ok = False
    else:
        print("[OK]   Environment: all required packages present")

    # Storage
    ok, msg = _check_storage()
    print(f"[{'OK' if ok else 'FAIL'}]   Storage: {msg}")
    if not ok:
        all_ok = False

    # LLM
    ok, msg = _check_llm()
    print(f"[{'OK' if ok else 'WARN'}]   LLM: {msg}")
    if not ok:
        all_ok = False

    # Engines
    engines_ok = True
    for name, key, env_var in [
        ("nuclei", "nuclei", "AEGIS_NUCLEI_BIN"),
        ("httpx", "httpx", "AEGIS_HTTPX_BIN"),
        ("ffuf", "ffuf", "AEGIS_FFUF_BIN"),
        ("sqlmap", "sqlmap", "AEGIS_SQLMAP_BIN"),
    ]:
        path = settings.PATHS.get(key)
        if path:
            print(f"[OK]   Engine {name}: {path}")
        else:
            print(f"[WARN] Engine {name}: not found")
            print(f"         Install {name} or set {env_var}=/path/to/{name}")
            engines_ok = False

    # Deployment warnings
    warnings = _check_deployment()
    if warnings:
        print("\n[WARN] Deployment:")
        for w in warnings:
            print(f"  - {w}")

    # Summary
    print()
    if all_ok and engines_ok:
        print("All checks passed. Run 'python web.py' to start AEGIS.")
    elif all_ok:
        print("Core checks passed. Some engines are missing — scans will skip those phases.")
        print("Run 'python web.py' to start AEGIS (assessments will still work).")
    else:
        print("Some checks failed. Fix the issues above, then re-run 'python web.py --check'.")

    return 0 if all_ok else 1


def main():
    # LAUNCH-08: --check diagnostic mode
    if "--check" in sys.argv:
        sys.exit(check())

    # D-01: single-worker enforcement — refuse to start with multiple workers
    if settings.AEGIS_ENV == "production" and settings.WORKERS > 1:
        raise SystemExit(
            f"AEGIS_WORKERS={settings.WORKERS} but production requires single-worker. "
            f"Set AEGIS_WORKERS=1 or omit the variable."
        )

    workers = max(1, settings.WORKERS)
    log_level = "debug" if settings.AEGIS_ENV == "development" else "warning"

    uvicorn.run(
        "aegis.web.server:app",
        host=settings.BIND_HOST,
        port=settings.BIND_PORT,
        workers=workers,
        log_level=log_level,
    )


if __name__ == "__main__":
    main()
