import json
import subprocess
from pathlib import Path

from config import settings
from aegis import ui


def run_nuclei(url, tags=None, severity=None, timeout=300):
    nuclei = settings.PATHS.get("nuclei")
    if not nuclei:
        ui.warn("Nuclei engine not found — skipping active scan.")
        return []
    nuclei = Path(nuclei)
    if not nuclei.exists():
        ui.warn("Nuclei engine not found — skipping active scan.")
        return []

    cmd = [
        str(settings.PATHS["nuclei"]),
        "-u", url,
        "-ud", str(settings.PATHS["templates"]),
        "-jsonl",
        "-no-color",
        "-silent",
        "-nc",
        "-duc",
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

    ui.info("Launching Nuclei engine (this is the live probe phase)...")
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=timeout, env=env,
        )
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    except (subprocess.TimeoutExpired, OSError) as exc:
        ui.warn(f"Nuclei failed: {exc}")
        return []

    findings = []
    for line in lines:
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            continue
        findings.append(normalize_finding(raw))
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
    }
