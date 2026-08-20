"""Multi-engine live scanning stack: httpx, ffuf, sqlmap, nuclei.

Each engine wraps an external binary and normalizes results into the
common finding schema used across AEGIS.

PR-SEC-08 D-05: per-scan temp isolation. Every scan gets a unique temp
directory under data/scan_tmp/{sid}/. Engine input/output files are written
per-scan, eliminating file clobbering between concurrent scans.
"""
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from config import settings
from aegis import ui
from aegis.observability import get_logger
from aegis.observability.trace import get_session_id

_log = get_logger(__name__)

# Most recent `_run` timing/exit per engine name for the completed-record seam
# (`_emit_completed` runs at the existing `_record_status(engine, "completed")` point,
# where the findings count is known). Scans run sequentially in one thread, so the
# latest invocation per engine is the one being reported.
_LAST_RUN = {}


def make_scan_workdir(sid):
    """D-05: create a per-scan temp directory under SCAN_WORKDIR/{sid}/.

    Returns the Path to the scan-specific workdir. Each scan gets its own
    isolated directory so concurrent scans never clobber each other's
    temp files (httpx_targets.txt, ffuf_out.json, etc.).
    """
    workdir = settings.SCAN_WORKDIR / sid
    workdir.mkdir(parents=True, exist_ok=True)
    return workdir


def cleanup_scan_workdir(sid):
    """D-05: remove a scan's temp directory after completion.

    Called from session lifecycle cleanup. Safe to call multiple times;
    no-op if the directory doesn't exist. Tolerates concurrent access
    (shutil.rmtree ignores missing files on Windows).
    """
    workdir = settings.SCAN_WORKDIR / sid
    if workdir.exists():
        try:
            shutil.rmtree(workdir, ignore_errors=True)
        except Exception:
            pass


def _engine_name(cmd):
    base = Path(cmd[0]).name.lower().removesuffix(".exe")
    return "Nuclei" if base == "nuclei" else base


def _clip(text):
    text = (text or "").strip()
    return text[:500] if len(text) > 500 else text


def _run(cmd, timeout, env=None, cwd=None):
    engine = _engine_name(cmd)
    _log.info("engine.started", "engine started",
              {"engine": engine, "cmd": Path(cmd[0]).name})
    started = time.time()
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=timeout, env=env, cwd=cwd, errors="replace",
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        _LAST_RUN[engine] = {"started": started, "exit_code": None}
        _log.error("engine.failed", "engine failed",
                   {"engine": engine, "exit_code": None,
                    "duration_ms": round((time.time() - started) * 1000.0, 1),
                    "error": _clip(str(exc))})
        ui.warn(f"Engine {cmd[0]} failed: {exc}")
        return None
    _LAST_RUN[engine] = {"started": started, "exit_code": getattr(proc, "returncode", 0)}
    if getattr(proc, "returncode", 0) != 0:
        _log.warning("engine.failed", "engine failed",
                     {"engine": engine, "exit_code": proc.returncode,
                      "duration_ms": round((time.time() - started) * 1000.0, 1),
                      "error": _clip((proc.stderr or proc.stdout or "")[:400])})
    return proc


def _emit_completed(engine, findings_count):
    """OBS-4 completed record: emitted at the existing "completed" outcome seam, where
    the findings count is known. Skipped when the invocation already recorded a failure
    (exception or non-zero exit) so each invocation yields exactly one outcome record."""
    info = _LAST_RUN.get(engine)
    if info is None or info["exit_code"] != 0:
        return
    _log.info("engine.completed", "engine completed",
              {"engine": engine, "exit_code": 0,
               "duration_ms": round((time.time() - info["started"]) * 1000.0, 1),
               "findings": findings_count})


def _tool(key):
    value = settings.PATHS.get(key)
    if not value:
        return None
    return Path(value)


def _record_status(engine, status):
    """Record a per-engine outcome on the session (ENGINE_UNAVAILABLE/COMPLETED/...).

    Stored under session.data["engines"] as a merged map, so a missing engine is
    never conflated with a completed one downstream (honesty matrix row C6).
    """
    ui.emit_data("engines", {engine: status})


# ---------------------------------------------------------------------------
# httpx — URL / technology probe
# ---------------------------------------------------------------------------
def probe_urls(urls, sid=None):
    """Probe a list of URLs with httpx (status, tech, title, server, ip).

    Returns normalized response records.

    PR-SEC-08 D-05: when `sid` is provided, uses a per-scan temp directory
    instead of the shared SCAN_WORKDIR, eliminating file clobbering.
    """
    exe = _tool("httpx")
    if not exe or not exe.exists():
        ui.warn("httpx engine not found — skipping URL probing.")
        _record_status("httpx", "unavailable")
        return []

    workdir = make_scan_workdir(sid or get_session_id()) if (sid or get_session_id()) else settings.SCAN_WORKDIR
    workdir.mkdir(parents=True, exist_ok=True)
    url_file = workdir / "httpx_targets.txt"
    url_file.write_text("\n".join(urls), encoding="utf-8")

    cmd = [
        str(exe), "-list", str(url_file),
        "-json", "-silent", "-no-color",
        # offline probes: no auto-update, no projectdiscovery cloud auth, no CDN lookup -
        # the default network calls can stall the scan for the full engine timeout.
        "-duc", "-auth=false", "-cdn=false",
        "-timeout", "20", "-retries", "1",
        "-status-code", "-title", "-tech-detect", "-web-server",
        "-content-length", "-location", "-ip",
    ]
    proc = _run(cmd, timeout=180)
    if proc is None:
        _record_status("httpx", "failed")
        return []

    records = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            continue
        records.append({
            "url": raw.get("url") or raw.get("input"),
            "status": raw.get("status_code"),
            "title": raw.get("title"),
            "server": raw.get("webserver"),
            "tech": raw.get("tech") or [],
            "content_length": raw.get("content_length"),
            "location": raw.get("location"),
            "ip": raw.get("host"),
            "cdn": raw.get("cdn"),
        })
    _emit_completed("httpx", len(records))
    _record_status("httpx", "completed")
    return records


def probe_tech_only(url):
    """Probe a single URL and return its tech/server record (for fingerprint)."""
    records = probe_urls([url])
    return records[0] if records else None


# ---------------------------------------------------------------------------
# ffuf — content discovery
# ---------------------------------------------------------------------------
def discover_content(target, sid=None):
    """Brute-force common paths with ffuf.

    Returns a list of discovered URLs with status + size.

    PR-SEC-08 D-05: when `sid` is provided, uses a per-scan temp directory.
    """
    exe = _tool("ffuf")
    wordlist = settings.PATHS["wordlists"] / "webcommon.txt"
    if not exe or not exe.exists() or not wordlist.exists():
        ui.warn("ffuf / wordlist missing — skipping content discovery.")
        _record_status("ffuf", "unavailable")
        return []

    base = target.rstrip("/")
    _scan_sid = sid or get_session_id()
    workdir = make_scan_workdir(_scan_sid) if _scan_sid else settings.SCAN_WORKDIR
    workdir.mkdir(parents=True, exist_ok=True)
    out_file = workdir / "ffuf_out.json"
    if out_file.exists():
        out_file.unlink()

    cmd = [
        str(exe),
        "-u", f"{base}/FUZZ",
        "-w", str(wordlist),
        "-mc", "200,204,301,302,307,308,401,403,500",
        "-ac", "-t", "20", "-timeout", "15",
        "-s", "-of", "json", "-o", str(out_file),
    ]
    proc = _run(cmd, timeout=240)
    found = []
    if proc is None:
        _record_status("ffuf", "failed")
    if out_file.exists():
        try:
            payload = json.loads(out_file.read_text(encoding="utf-8"))
            for r in payload.get("results", []):
                found.append({
                    "url": r.get("url", "").rstrip("/"),
                    "status": r.get("status"),
                    "length": r.get("length"),
                })
        except (json.JSONDecodeError, OSError) as exc:
            ui.warn(f"ffuf output unreadable: {exc}")
    # fallback: parse silent stdout lines (they contain the matched URLs)
    if not found and proc is not None:
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("http"):
                found.append({"url": line.rstrip("/"), "status": None, "length": None})
    if proc is not None:
        _emit_completed("ffuf", len(found))
        _record_status("ffuf", "completed")
    return found


# ---------------------------------------------------------------------------
# sqlmap — SQL injection detection
# ---------------------------------------------------------------------------
def run_sqlmap(urls, sid=None):
    """Detect SQL injection on parameterized GET URLs using sqlmap.

    Runs in batch/smart mode; capped for time. Returns findings.

    PR-SEC-08 D-05: when `sid` is provided, uses a per-scan temp directory.
    """
    exe = _tool("sqlmap")
    if not exe or not exe.exists():
        ui.warn("sqlmap engine not found — skipping SQLi detection.")
        _record_status("sqlmap", "unavailable")
        return []

    candidates = [u for u in urls if "?" in u][:6]
    if not candidates:
        _record_status("sqlmap", "not-applicable")
        return []

    findings = []
    _scan_sid = sid or get_session_id()
    workdir = (make_scan_workdir(_scan_sid) if _scan_sid else settings.SCAN_WORKDIR) / "sqlmap"
    workdir.mkdir(parents=True, exist_ok=True)
    ran = False

    for url in candidates:
        try:
            out_dir = tempfile.mkdtemp(prefix="sqlmap_", dir=str(workdir))
        except OSError:
            out_dir = str(workdir)
        cmd = [
            str(exe), "-u", url,
            "--batch", "--smart", "--level=1", "--risk=1",
            "--timeout=15", "--retries=1", "--threads=2",
            "--flush-session", "--output-dir", out_dir,
        ]
        ui.info(f"sqlmap probing {url}")
        proc = _run(cmd, timeout=120)
        if proc is None:
            continue
        ran = True
        text = (proc.stdout or "") + (proc.stderr or "")
        low = text.lower()
        if "identified the following injection point" in low \
                or "parameter" in low and "vulnerable" in low:
            param = _sqlmap_param(text)
            findings.append({
                "template_id": f"sqlmap-{param or 'param'}",
                "name": "SQL Injection (automated detection)",
                "severity": "critical",
                "info": (f"sqlmap confirmed an injectable parameter "
                         f"({param or 'unknown'}) via boolean-based/time-based checks."),
                "matched_at": url,
                "tags": ["sqli", "sqlmap", "injection"],
                "source": "sqlmap",
                "exploited": False,
                "evidence": f"injectable parameter: {param or 'unknown'}",
                "reference": ["https://sqlmap.org"],
            })
    if ran:
        _emit_completed("sqlmap", len(findings))
    _record_status("sqlmap", "completed" if ran else "failed")
    return findings


def _sqlmap_param(text):
    for line in text.splitlines():
        m = "parameter:"
        low = line.lower()
        if m in low and "(get)" in low or "(post)" in low:
            return line.split(":")[-1].strip().split(" ")[0].strip("'\"")
    return None


# ---------------------------------------------------------------------------
# nuclei — template-driven vulnerability scanning (all URLs)
# ---------------------------------------------------------------------------
def run_nuclei_multi(urls, tags=None, severity=None, timeout=420, sid=None):
    exe = _tool("nuclei")
    if not exe or not exe.exists():
        ui.warn("Nuclei engine not found — skipping active scan.")
        _record_status("Nuclei", "unavailable")
        return []

    _scan_sid = sid or get_session_id()
    workdir = make_scan_workdir(_scan_sid) if _scan_sid else settings.SCAN_WORKDIR
    workdir.mkdir(parents=True, exist_ok=True)
    url_file = workdir / "nuclei_targets.txt"
    url_file.write_text("\n".join(sorted(set(urls))), encoding="utf-8")

    cmd = [
        str(exe), "-list", str(url_file),
        "-ud", str(settings.PATHS["templates"]),
        "-jsonl", "-no-color", "-silent", "-nc", "-duc",
        "-rl", "150", "-c", "25", "-timeout", "20", "-retries", "1",
    ]
    if tags:
        cmd += ["-tags", ",".join(tags)]
    if severity:
        cmd += ["-severity", ",".join(severity)]

    env = {
        "NUCLEI_CONFIG_DIR": str(settings.PATHS["nuclei_cache"]),
        "NUCLEI_CACHE_DIR": str(settings.PATHS["nuclei_cache"]),
        "NUCLEI_TEMPLATES": str(settings.PATHS["templates"]),
    }
    ui.info("Launching Nuclei engine across all discovered URLs (this is the live probe phase)...")
    proc = _run(cmd, timeout=timeout, env=env)
    if proc is None:
        _record_status("Nuclei", "failed")
        return []

    findings = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            continue
        f = normalize_finding(raw)
        if f:
            findings.append(f)
    _emit_completed("Nuclei", len(findings))
    _record_status("Nuclei", "completed")
    return findings


def normalize_finding(raw):
    info = raw.get("info", {})
    return {
        "template_id": raw.get("template-id"),
        "name": info.get("name"),
        "severity": info.get("severity", "info"),
        "matched_at": raw.get("matched-at"),
        "info": info.get("description", ""),
        "tags": info.get("tags", []),
        "source": "Nuclei",
        "exploited": False,
        "reference": info.get("reference", [])[:3],
        "evidence": raw.get("matched-at", ""),
    }
