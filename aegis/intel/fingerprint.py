import re
import urllib3

import requests

from aegis.security.execution import pinned_request

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

COMMON_SERVER_PATTERNS = [
    (r"nginx/([\d.]+)", "nginx"),
    (r"apache(?:/([\d.]+))?", "apache-http-server"),
    (r"openresty/([\d.]+)", "openresty"),
    (r"microsoft-iis/([\d.]+)", "iis"),
    (r"lighttpd/([\d.]+)", "lighttpd"),
    (r"cloudflare", "cloudflare"),
    (r"litespeed(?:/([\d.]+))?", "litespeed"),
    (r"caddy(?:/([\d.]+))?", "caddy"),
]

COMMON_POWERED_PATTERNS = [
    (r"php/([\d.]+)", "php"),
    (r"asp\.net(?:/([\d.]+))?", "asp.net"),
    (r"express", "node.js"),
    (r"python/|gunicorn|uvicorn", "python"),
    (r"ruby|passenger", "ruby-on-rails"),
    (r"django", "django"),
    (r"flask", "flask"),
]

GENERATOR_PATTERNS = [
    (r"WordPress ?([\d.]+)?", "wordpress"),
    (r"Joomla! ?([\d.]+)?", "joomla"),
    (r"Drupal ?([\d.]+)?", "drupal"),
    (r"Magento", "magento"),
    (r"Wix\.com", "wix"),
    (r"Squarespace", "squarespace"),
    (r"Shopify", "shopify"),
    (r"Blogger", "blogger"),
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 AegisScan/0.1"


def _match(patterns, text):
    hits = []
    for regex, name in patterns:
        m = re.search(regex, text, re.IGNORECASE)
        if m:
            version = m.group(1) if m.lastindex and m.group(1) else None
            hits.append({"product": name, "version": version, "evidence": m.group(0)})
    return hits


def fingerprint(url):
    result = {"products": [], "headers": {}, "cookies": [], "generator": None}
    try:
        resp = pinned_request("GET", url, headers={"User-Agent": UA}, timeout=15,
                              allow_redirects=False, follow_redirects=True)
    except Exception as exc:
        result["error"] = str(exc)
        return result

    headers = {k.lower(): v for k, v in resp.headers.items()}
    result["headers"] = headers
    result["status"] = resp.status_code
    result["final_url"] = resp.url
    result["title"] = _extract_title(resp.text)

    server = headers.get("server", "")
    powered = headers.get("x-powered-by", "")
    result["products"].extend(_match(COMMON_SERVER_PATTERNS, server))
    result["products"].extend(_match(COMMON_POWERED_PATTERNS, powered))

    generator = re.search(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', resp.text, re.IGNORECASE)
    if generator:
        result["generator"] = generator.group(1)
        result["products"].extend(_match(GENERATOR_PATTERNS, result["generator"]))

    result["cookies"] = [c.name for c in resp.cookies]

    if "set-cookie" in headers:
        for cookie in headers["set-cookie"].split(","):
            result["cookies"].append(cookie.split("=", 1)[0].strip())

    result["products"] = _dedupe(result["products"])
    return result


def _extract_title(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return m.group(1).strip()[:120] if m else None


def _dedupe(products):
    seen = set()
    out = []
    for p in products:
        key = (p["product"], p.get("version"))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out
