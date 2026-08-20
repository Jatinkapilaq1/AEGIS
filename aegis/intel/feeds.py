import json
import time

import requests

from config import settings


def _cache_path(name):
    return settings.PATHS["feeds_cache"] / f"{name}.json"


def _cache_valid(name):
    path = _cache_path(name)
    if not path.exists():
        return None
    age = time.time() - path.stat().st_mtime
    if age > settings.FEED_CACHE_TTL:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _cache_write(name, data):
    _cache_path(name).write_text(json.dumps(data, indent=2), encoding="utf-8")


def nvd_cves_for_product(product, version=None, max_results=50):
    cached = _cache_valid(f"nvd_{product}_{version or 'any'}")
    if cached is not None:
        return cached

    params = {"keywordSearch": product, "resultsPerPage": max_results}
    if version:
        params["keywordSearch"] = f"{product} {version}"
    params["keywordExactMatch"] = True

    out = []
    try:
        resp = requests.get(settings.NVD_API, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        for vuln in data.get("vulnerabilities", []):
            cve = vuln.get("cve", {})
            descriptions = cve.get("descriptions", [])
            desc = next((d["value"] for d in descriptions if d.get("lang") == "en"), "")
            metrics = cve.get("metrics", {})
            score = _extract_cvss(metrics)
            out.append({
                "id": cve.get("id"),
                "published": cve.get("published"),
                "description": desc[:400],
                "cvss_score": score,
                "source": "NVD",
            })
        _cache_write(f"nvd_{product}_{version or 'any'}", out)
    except requests.RequestException:
        pass
    return out


def _extract_cvss(metrics):
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        if metrics.get(key):
            node = metrics[key][0]
            return node.get("cvssData", {}).get("baseScore")
    return None


def known_exploited_vulnerabilities():
    cached = _cache_valid("kev")
    if cached is not None:
        return cached

    vulns = []
    try:
        resp = requests.get(settings.KEV_URL, timeout=30)
        resp.raise_for_status()
        for item in resp.json().get("vulnerabilities", []):
            vulns.append({
                "id": item.get("cveID"),
                "vendor": item.get("vendorProject"),
                "product": item.get("product"),
                "name": item.get("vulnerabilityName"),
                "date": item.get("dateAdded"),
                "source": "CISA-KEV",
            })
        _cache_write("kev", vulns)
    except requests.RequestException:
        pass
    return vulns


def enrich_with_feeds(findings, products):
    kev = {v["id"] for v in known_exploited_vulnerabilities()}
    feed_cves = []
    for prod in products:
        for cve in nvd_cves_for_product(prod.get("product"), prod.get("version")):
            cve["exploited"] = cve["id"] in kev
            feed_cves.append(cve)

    by_id = {f.get("template_id") or f.get("name"): f for f in findings}
    for cve in feed_cves:
        if cve["exploited"]:
            by_id.setdefault(cve["id"], {
                "template_id": cve["id"],
                "name": cve["id"],
                "severity": "critical" if (cve.get("cvss_score") or 0) >= 9 else "high",
                "info": cve["description"],
                "source": cve["source"],
                "exploited": True,
                "in_kev": True,
            })
    return list(by_id.values())
