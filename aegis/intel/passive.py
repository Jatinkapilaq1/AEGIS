"""Passive / semi-active checks: security headers, cookie flags, TLS,
exposed files, directory listing and in-page link extraction.

These produce low/info findings that give real-world targets substance
and feed hardening advice, without aggressive exploitation.
"""
import re
import ssl
from urllib.parse import urljoin, urlparse

import requests
import urllib3

from aegis.security.execution import pinned_request

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 AegisScan/0.2"
TIMEOUT = 15

HEADER_CHECKS = [
    ("strict-transport-security", "Missing HSTS header",
     "Strict-Transport-Security is not set; browsers may connect over plain HTTP.",
     "hsts", "security-header", "medium"),
    ("content-security-policy", "Missing Content-Security-Policy",
     "No CSP is set, increasing the blast radius of any XSS that slips through.",
     "csp", "security-header", "low"),
    ("x-content-type-options", "Missing X-Content-Type-Options",
     "MIME-sniffing is not prevented (nosniff missing).",
     "x-content-type-options", "security-header", "low"),
    ("x-frame-options", "Missing X-Frame-Options / CSP frame-ancestors",
     "Page does not declare clickjacking protection.",
     "x-frame-options", "clickjacking", "low"),
    ("referrer-policy", "Missing Referrer-Policy",
     "Referrer-Policy is not set; sensitive URLs may leak via the Referer header.",
     "referrer-policy", "privacy", "low"),
    ("permissions-policy", "Missing Permissions-Policy",
     "Permissions-Policy is not set; features (camera, geolocation...) remain available.",
     "permissions-policy", "privacy", "info"),
]

COOKIE_FLAGS = [
    ("secure", "Cookie without Secure flag", "cookie", "session-security", "medium"),
    ("httponly", "Cookie without HttpOnly flag", "cookie", "xss", "medium"),
    ("samesite", "Cookie without SameSite attribute", "cookie", "csrf", "low"),
]

SENSITIVE_PATHS = [
    ("/.git/config", r"\[remote|\[core", "Exposed Git repository metadata",
     "git", "source-code", "critical"),
    ("/.git/HEAD", r"ref:", "Exposed Git HEAD marker", "git", "source-code", "critical"),
    ("/.env", r"(KEY|TOKEN|PASS|SECRET)\s*=", "Exposed environment file",
     "env", "credentials", "critical"),
    ("/backup.zip", None, "Backup archive exposed", "backup", "exposure", "high"),
    ("/backup.sql", None, "Database dump exposed", "backup", "exposure", "high"),
    ("/db.sql", None, "Database dump exposed", "backup", "exposure", "high"),
    ("/config.php.bak", None, "Source/config backup exposed", "backup", "exposure", "high"),
    ("/phpinfo.php", r"phpinfo\(\)|PHP Version", "phpinfo() exposed",
     "phpinfo", "info-disclosure", "high"),
    ("/wp-config.php", r"DB_PASSWORD", "WordPress config exposed",
     "wordpress", "credentials", "critical"),
    ("/xmlrpc.php", r"XML-RPC", "XML-RPC endpoint exposed (brute-force vector)",
     "wordpress", "exposure", "low"),
    ("/security.txt", None, "security.txt present (positive)",
     "security", "disclosure", "info"),
]

DIRECTORY_PATHS = ["/", "/admin/", "/uploads/", "/backup/", "/logs/", "/tmp/"]


def _fetch(url):
    try:
        resp = pinned_request("GET", url, headers={"User-Agent": UA}, timeout=TIMEOUT,
                              allow_redirects=False, follow_redirects=False)
        return resp
    except Exception:
        return None


def checks(target, fingerprint=None):
    """Run passive checks. Returns (findings, observations)."""
    parsed = urlparse(target)
    scheme = parsed.scheme or "http"
    host = parsed.netloc
    base = f"{scheme}://{host}"

    findings = []
    observations = []

    resp = _fetch(base + "/")
    if resp is None:
        return findings, observations

    headers = {k.lower(): v for k, v in resp.headers.items()}

    # ---- security headers ----
    for key, name, desc, tag1, tag2, sev in HEADER_CHECKS:
        if key not in headers:
            findings.append(_f(f"hd-{key}", name, sev,
                               f"{desc} URL: {base}/", base + "/",
                               [tag1, tag2, "headers"], source="AEGIS Passive"))
    if "server" in headers:
        observations.append(f"Server header discloses: {headers['server']}")
    if "x-powered-by" in headers:
        observations.append(f"X-Powered-By discloses: {headers['x-powered-by']}")

    # ---- cookies ----
    set_cookie = resp.headers.get("set-cookie", "")
    if set_cookie:
        for part in _split_cookies(set_cookie):
            name = part.split("=", 1)[0].strip()
            low = part.lower()
            for flag, fname, tag1, tag2, sev in COOKIE_FLAGS:
                attr = "samesite" if flag == "samesite" else flag
                if flag == "samesite":
                    if "samesite" not in low:
                        findings.append(_f(f"ck-{name}-{flag}", fname, sev,
                                           f"Cookie '{name}' missing SameSite.",
                                           base + "/", [tag1, tag2, "cookie"], "AEGIS Passive"))
                elif attr + "=" not in low:
                    findings.append(_f(f"ck-{name}-{flag}", fname, sev,
                                       f"Cookie '{name}' missing the {flag.upper()} flag.",
                                       base + "/", [tag1, tag2, "cookie"], "AEGIS Passive"))

    # ---- sensitive / known files ----
    for path, magic, name, tag1, tag2, sev in SENSITIVE_PATHS:
        url = base + path
        r = _fetch(url)
        if r is None:
            continue
        if magic:
            if re.search(magic, r.text or "", re.IGNORECASE):
                findings.append(_f(f"exp-{tag1}", name, sev,
                                   f"{path} is reachable and matches an exposure signature.",
                                   url, [tag1, tag2, "exposure"], "AEGIS Passive",
                                   evidence=r.text[:200]))
        else:
            # binary-ish / archive content
            ct = (r.headers.get("content-type") or "")
            if r.status_code == 200 and ("text" not in ct or len(r.content or b"") < 4000):
                findings.append(_f(f"exp-{tag1}", name, sev,
                                   f"{path} responds with HTTP {r.status_code}.",
                                   url, [tag1, tag2, "exposure"], "AEGIS Passive"))

    # ---- directory listing ----
    for path in DIRECTORY_PATHS:
        url = base + path
        r = _fetch(url)
        if r is None or r.status_code not in (200, 301, 302, 403):
            continue
        low = (r.text or "").lower()
        if "index of /" in low or "directory listing for" in low:
            findings.append(_f("dir-listing", "Directory listing enabled", "medium",
                               f"{path} exposes an auto-generated file index.",
                               url, ["directory-listing", "exposure"], "AEGIS Passive",
                               evidence="Index of / ..."))
            break

    # ---- TLS / redirect posture ----
    if scheme == "https":
        plain = _fetch(f"http://{host}/")
        if plain is not None and plain.status_code in (200, 301, 302, 307):
            loc = (plain.headers.get("location") or "")
            if not loc.startswith("https"):
                findings.append(_f("tls-upgrade", "No forced HTTPS (HTTP to HTTPS redirect)",
                                   "low",
                                   "The site still serves content over plain HTTP instead of redirecting.",
                                   f"http://{host}/", ["tls", "config"], "AEGIS Passive"))
    else:
        findings.append(_f("tls-absent", "Serving over plain HTTP (no TLS)",
                           "medium",
                           "Traffic is unencrypted; credentials and session tokens travel in clear text.",
                           base + "/", ["tls", "encryption"], "AEGIS Passive"))

    return findings, observations


def extract_links(target):
    """Collect a shallow URL inventory: robots.txt, sitemap, in-page links."""
    urls = {target.rstrip("/")}
    parsed = urlparse(target)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    for path in ("/robots.txt", "/sitemap.xml"):
        r = _fetch(origin + path)
        if r is None or r.status_code != 200:
            continue
        text = r.text or ""
        for m in re.findall(r"https?://[^\s<>'\"]+", text):
            u = m.strip().rstrip(";,")
            if u.startswith(origin):
                urls.add(u)

    r = _fetch(target)
    if r is not None and r.text:
        for m in re.findall(r'href=["\']([^"\']+)["\']', r.text):
            u = urljoin(target, m)
            p = urlparse(u)
            if p.scheme in ("http", "https") and p.netloc == parsed.netloc \
                    and p.path not in (parsed.path, parsed.path + "/"):
                urls.add(u.split("#")[0])
    return sorted(u for u in urls if len(u) < 400)[:120]


def _split_cookies(set_cookie):
    # crude but robust-enough split for multiple Set-Cookie headers
    parts = re.split(r",(?=[a-zA-Z0-9_-]+=)", set_cookie)
    return [p for p in parts if "=" in p]


def _f(template_id, name, severity, info, url, tags, source, evidence=None):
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
