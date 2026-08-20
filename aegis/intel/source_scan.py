"""Source-code audit for git repository targets (e.g. GitHub URLs).

Clones the repo shallowly and scans for secrets, hardcoded credentials and
insecure coding patterns, reporting file:line evidence.
"""
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from config import settings
from aegis import ui

SECRET_PATTERNS = [
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key leaked", "credentials", "critical"),
    (r"\bghp_[A-Za-z0-9]{30,}\b", "GitHub personal access token leaked", "credentials", "critical"),
    (r"\bgithub_pat_[A-Za-z0-9_]{20,}\b", "GitHub fine-grained token leaked", "credentials", "critical"),
    (r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b", "Slack token leaked", "credentials", "critical"),
    (r"AIza[0-9A-Za-z_-]{35}\b", "Google API key leaked", "credentials", "high"),
    (r"sk-[A-Za-z0-9]{20,}", "OpenAI API key leaked", "credentials", "critical"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "Private key committed to repository",
     "credentials", "critical"),
    (r"(?i)(password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*[\"'][^\"']{6,}[\"']",
     "Hardcoded credential", "credentials", "medium"),
    (r"(?i)(password|passwd|pwd|secret|api[_-]?key|token)\s*[:=]\s*[A-Za-z0-9@#$%^&*_.-]{8,}",
     "Possible hardcoded credential", "credentials", "low"),
]

INSECURE_PATTERNS = [
    (r"\b(eval|exec|system|passthru|shell_exec|os\.system)\s*\(", "Dangerous code execution call", "rce", "high"),
    (r"\bshell\s*=\s*True\b", "shell=True enables command injection", "rce", "high"),
    (r"(?i)(SELECT|INSERT|UPDATE|DELETE)[\s\S]{0,120}\"?\s*\+\s*\w+", "String-concatenated SQL query", "sqli", "high"),
    (r"mysql_query\s*\(|mysqli_query\s*\(|->query\s*\(\s*[\"']", "Raw SQL query (possible injection)", "sqli", "medium"),
    (r"dangerouslySetInnerHTML", "Unsafe React HTML injection", "xss", "high"),
    (r"\.innerHTML\s*=", "innerHTML assignment (XSS risk)", "xss", "low"),
    (r"document\.write\s*\(", "document.write (XSS risk)", "xss", "low"),
    (r"subprocess\.(run|Popen|call)\s*\(", "Subprocess invocation (injection risk)", "rce", "medium"),
]

SKIP_DIRS = {".git", "node_modules", "vendor", "venv", ".venv", "__pycache__", "dist", "build",
             ".next", ".nuxt", "coverage", ".idea", ".vscode", "site-packages"}
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".jar", ".exe",
               ".dll", ".woff", ".woff2", ".ttf", ".eot", ".svg", ".mp4", ".mp3", ".lock",
               ".min.js", ".min.css", ".map", ".bin", ".class", ".pyc"}


def is_source_target(url):
    host = (urlparse(url).netloc or "").lower()
    return host in ("github.com", "www.github.com", "gitlab.com", "bitbucket.org")


def repo_url(url):
    """Normalize a GitHub URL into a cloneable https://github.com/owner/repo URL."""
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    repo = repo.rstrip(".git").split(".")[0]
    return f"https://github.com/{owner}/{repo}"


def scan_repo(url):
    clone = repo_url(url)
    if not clone:
        return []
    target_dir = settings.PATHS["source_scans"] / (re.sub(r"[^a-zA-Z0-9_-]", "_", clone) or "repo")
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    ui.info(f"Cloning {clone} for source analysis...")
    try:
        subprocess.run(["git", "clone", "--depth", "1", "--quiet", clone, str(target_dir)],
                       capture_output=True, text=True, timeout=300)
    except (subprocess.TimeoutExpired, OSError) as exc:
        ui.warn(f"git clone failed: {exc}")
        return []

    findings = []
    for path in _walk(target_dir):
        findings.extend(_scan_file(path, target_dir))
    return findings


def _walk(root):
    for path in root.rglob("*"):
        if path.is_file() and _is_text(path):
            yield path


def _is_text(path):
    if any(part in SKIP_DIRS for part in path.parts):
        return False
    if path.suffix.lower() in BINARY_EXTS:
        return False
    try:
        return b"\x00" not in path.read_bytes()[:2048]
    except OSError:
        return False


def _scan_file(path, root):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    findings = []
    rel = path.relative_to(root).as_posix()
    if not rel or rel.startswith(".git/"):
        return findings

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        for regex, name, tag, sev in SECRET_PATTERNS:
            m = re.search(regex, line)
            if m:
                findings.append(_f(f"src-secret", name, sev,
                                   f"Secret-like string in {rel}:{i}.", rel, [tag, "source-code"],
                                   evidence=f"{rel}:{i}  {_clip(line, 120)}"))
                break
        for regex, name, tag, sev in INSECURE_PATTERNS:
            m = re.search(regex, line)
            if m:
                findings.append(_f(f"src-{tag}", name, sev,
                                   f"Insecure pattern in {rel}:{i}.", rel, [tag, "source-code"],
                                   evidence=f"{rel}:{i}  {_clip(line, 140)}"))
                break
    return findings


def _clip(text, n):
    text = text.strip()
    return text if len(text) <= n else text[:n] + "..."


def _f(template_id, name, severity, info, url, tags, source="AEGIS SourceScan", evidence=None):
    return {
        "template_id": template_id,
        "name": name,
        "severity": severity,
        "info": info,
        "matched_at": url,
        "tags": tags,
        "source": source,
        "exploited": False,
        "evidence": evidence,
    }
