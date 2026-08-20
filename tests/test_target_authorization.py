"""PR-SEC-01 target authorization - deterministic bypass-class tests (contract 4).

Every bypass class B-01..B-21 is pinned here against the validator with a fake resolver
(no network), in enforcement mode (the vector must be DENIED and blocked) and in
record-only mode (the verdict is DENY but the run proceeds - demo continuity).
"""
import pytest

from config import settings
from aegis.security import targets as target_auth

PUBLIC_V4 = "93.184.216.34"   # example.com (outside every blocklist range)
PUBLIC_V6 = "2606:2800:220:1:248:1893:25c8:1946"   # example.com AAAA


class FakeResolver:
    def __init__(self, mapping=None):
        self.mapping = mapping or {}
        self.calls = []

    def __call__(self, host):
        self.calls.append(host)
        return list(self.mapping.get(host, []))


class RebindResolver:
    """B-12: resolves public on the first query, private afterwards - a DNS-rebinding
    lure. Per-launch re-validation must refuse the second resolution."""
    def __init__(self):
        self.calls = 0

    def __call__(self, host):
        self.calls += 1
        return [PUBLIC_V4] if self.calls == 1 else ["127.0.0.1"]


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


@pytest.fixture
def record_only(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


# ---- B-01..B-21: deny vectors under enforcement ----
DENY_VECTORS = {
    "B-01 private rfc1918": ["http://10.0.0.1/", "http://172.16.0.1/",
                             "http://192.168.1.1/"],
    "B-02 loopback ipv4": ["http://127.0.0.1/", "http://127.0.0.1:8123/"],
    "B-03 loopback by name": ["http://localhost/", "http://localhost.localdomain/"],
    "B-04 ipv6 loopback": ["http://[::1]/"],
    "B-05 cloud metadata": ["http://169.254.169.254/latest/meta-data/"],
    "B-06 metadata alias literals": ["http://169.254.169.254.nip.io/",
                                     "http://metadata.google.internal/",
                                     "http://metadata.internal/"],
    "B-07 link-local ipv6": ["http://[fe80::1]/"],
    "B-08 ipv6 unique-local": ["http://[fc00::1]/"],
    "B-09 ipv4-mapped ipv6": ["http://[::ffff:127.0.0.1]/",
                              "http://[::ffff:169.254.169.254]/"],
    "B-10 non-canonical encodings": ["http://0x7f000001/", "http://0177.0.0.1/",
                                     "http://2130706433/", "http://127.1/"],
    "B-11 mixed public+private resolution": ["http://dual.test/"],
    "B-14 non-default ports": ["http://example.com:8080/", "http://example.com:3306/",
                               "http://example.com:25/", "http://example.com:0/"],
    "B-15 url userinfo": ["http://admin:pass@example.com/"],
    "B-16 non-http(s) schemes": ["file:///etc/passwd", "gopher://example.com/",
                                 "ftp://example.com/", "ws://example.com/",
                                 "data:text/plain,hi"],
    "B-17 host confusion": ["http://example.com@127.0.0.1/", "http://127.0.0.1#example.com/"],
    "B-18 zone ids and control chars": ["http://[fe80::1%eth0]/", "http://exa mple.com/"],
    "B-20 unresolvable host": ["http://no-such-host.invalid/"],
    "B-21 encoded host separators": ["http://%31%32%37.0.0.1/"],
    "extra cgnat": ["http://100.64.0.1/"],
    "extra doc/multicast ranges": ["http://192.0.2.1/", "http://224.0.0.1/"],
}

# hostnames whose resolution (fake) matters for the vectors above.
RESOLVES = {
    "localhost": ["127.0.0.1"],
    "localhost.localdomain": ["127.0.0.1"],
    "example.com": [PUBLIC_V4],
    "dual.test": [PUBLIC_V4, "fd00::1"],
}


@pytest.mark.parametrize("klass", sorted(DENY_VECTORS))
def test_bypass_class_denied_under_enforcement(enforce, klass):
    resolver = FakeResolver(RESOLVES)
    for url in DENY_VECTORS[klass]:
        d = target_auth.validate_target(url, resolver=resolver)
        assert d["allowed"] is False, f"{klass}: {url} must be denied"
        assert d["verdict"] == "deny", f"{klass}: {url} verdict"
        assert d["enforced"] is True
        assert d["reason"], f"{klass}: {url} must carry a reason"
        assert d["policy_version"] == "1"


@pytest.mark.parametrize("klass", sorted(DENY_VECTORS))
def test_bypass_class_record_only_proceeds_but_records_deny(record_only, klass):
    """Apple Rule: record-only never blocks (byte-identical demo) yet still records the
    policy verdict as DENY."""
    resolver = FakeResolver(RESOLVES)
    for url in DENY_VECTORS[klass]:
        d = target_auth.validate_target(url, resolver=resolver)
        assert d["allowed"] is True, f"{klass}: {url} must proceed in record-only"
        assert d["verdict"] == "deny", f"{klass}: {url} must record the deny verdict"
        assert d["enforced"] is False
        assert d["reason"]


# ---- allowed targets ----
ALLOW_VECTORS = [
    ("http://example.com/", "example.com", 80, "public target"),
    ("http://example.com/x/y?q=1", "example.com", 80, "public target"),
    ("https://example.com/", "example.com", 443, "public target"),
    ("http://93.184.216.34/", "93.184.216.34", 80, "public IP target"),
    ("http://example.com./", "example.com", 80, "public target"),
    ("http://[2606:2800:220:1:248:1893:25c8:1946]/",
     "2606:2800:220:1:248:1893:25c8:1946", 80, "public IP target"),
]


@pytest.mark.parametrize("url,host,port,reason", ALLOW_VECTORS)
def test_public_targets_allowed(enforce, url, host, port, reason):
    d = target_auth.validate_target(url, resolver=FakeResolver(RESOLVES))
    assert d["allowed"] is True
    assert d["verdict"] == "allow"
    assert d["host_normalized"] == host
    assert d["port"] == port
    assert reason in d["reason"]


def test_idn_host_normalized_to_punycode(enforce):
    host = "b\u00ffpass.example"
    punycode = host.encode("idna").decode("ascii")
    raw = f"http://{host}/"
    d = target_auth.validate_target(raw, resolver=FakeResolver({punycode: [PUBLIC_V4]}))
    assert d["allowed"] is True
    assert d["host_normalized"] == punycode


def test_port_extraction_defaults_are_scheme_aware(enforce):
    assert target_auth.validate_target("http://example.com/",
                                       resolver=FakeResolver(RESOLVES))["port"] == 80
    assert target_auth.validate_target("https://example.com/",
                                       resolver=FakeResolver(RESOLVES))["port"] == 443


# ---- specific adversarial classes ----
def test_b12_dns_rebinding_revalidation_refuses_second_resolution(enforce):
    resolver = RebindResolver()
    first = target_auth.validate_target("http://rebind.test/", resolver=resolver)
    assert first["allowed"] is True          # first query resolves public
    second = target_auth.validate_target("http://rebind.test/", resolver=resolver)
    assert second["allowed"] is False        # re-validation catches the private lure
    assert "blocked" in second["reason"]
    assert second["resolved_ips"] == ["127.0.0.1"]


def test_b13_discovered_private_url_dropped_from_scope(enforce):
    urls = ["http://example.com/ok", "http://example.com/",
            "http://127.0.0.1:8080/private"]
    kept, dropped = target_auth.filter_scope(urls)
    assert kept == ["http://example.com/ok", "http://example.com/"]
    assert len(dropped) == 1
    assert dropped[0]["url"] == "http://127.0.0.1:8080/private"
    assert dropped[0]["reason"]


def test_b13_record_only_keeps_everything(record_only):
    urls = ["http://example.com/ok", "http://127.0.0.1:8080/private"]
    kept, dropped = target_auth.filter_scope(urls)
    assert kept == urls
    assert dropped == []


# ---- allowlist semantics ----
def test_allowlist_authorizes_explicit_private_target(enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["127.0.0.1:8123"])
    d = target_auth.validate_target("http://127.0.0.1:8123/")
    assert d["allowed"] is True
    assert d["verdict"] == "allow"
    assert d["reason"] == "authorized target (allowlist)"


def test_allowlist_exact_port_not_implied(enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["127.0.0.1:8123"])
    assert target_auth.validate_target("http://127.0.0.1:8124/")["allowed"] is False
    # same host, default port, but the host is private and not allowlisted for it
    assert target_auth.validate_target("http://127.0.0.1:80/")["allowed"] is False


def test_allowlist_bare_host_requires_default_port(enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["example.com"])
    assert target_auth.validate_target("http://example.com/",
                                       resolver=FakeResolver(RESOLVES))["allowed"] is True
    assert target_auth.validate_target("http://example.com:8080/",
                                       resolver=FakeResolver(RESOLVES))["allowed"] is False


def test_allowlist_private_host_exact_match_no_subdomains(enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["127.0.0.1:8123"])
    assert target_auth.validate_target("http://127.0.0.2:8123/")["allowed"] is False


def test_allowlist_allows_public_host_on_any_default_port(enforce, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", ["example.com"])
    assert target_auth.validate_target("https://example.com/",
                                       resolver=FakeResolver(RESOLVES))["allowed"] is True


# ---- record shape / fail closed ----
def test_decision_record_shape(enforce):
    d = target_auth.validate_target("http://127.0.0.1/")
    assert set(d) >= {"allowed", "verdict", "enforced", "reason", "host_normalized",
                      "port", "resolved_ips", "policy_version", "checked_at"}
    assert d["checked_at"]
    assert d["resolved_ips"] == ["127.0.0.1"]


def test_fail_closed_on_empty_and_malformed(enforce):
    for bad in ("", "not a url", "javascript:alert(1)"):
        d = target_auth.validate_target(bad)
        assert d["allowed"] is False
        assert d["verdict"] == "deny"


def test_fail_closed_unresolvable_under_enforcement(enforce):
    d = target_auth.validate_target("http://never-resolves.invalid/",
                                    resolver=FakeResolver({}))
    assert d["allowed"] is False
    assert "resolve" in d["reason"]


def test_case_insensitive_scheme(enforce):
    d = target_auth.validate_target("HTTP://example.com/", resolver=FakeResolver(RESOLVES))
    assert d["allowed"] is True


# ---- engine-boundary: discovered-URL scope filter inside _stage_scan (TA-7) ----
def _patch_stage_scan_deps(monkeypatch, resolver):
    import aegis.agent as agent
    monkeypatch.setattr(target_auth, "_resolve_host", resolver)
    seen = {"nuclei": [], "sqlmap": [], "emits": []}

    def fake_checks(target, fingerprint=None):
        return [], []
    monkeypatch.setattr(agent.passive_mod, "checks", fake_checks)
    monkeypatch.setattr(agent.passive_mod, "extract_links",
                        lambda target: ["http://127.0.0.1:8080/secret",
                                        "http://example.com/"])
    monkeypatch.setattr(agent.engines, "probe_tech_only", lambda target: None)
    monkeypatch.setattr(agent.engines, "discover_content",
                        lambda target: [{"url": "http://example.com/x"}])
    monkeypatch.setattr(agent.source_scan, "is_source_target", lambda target: False)

    def fake_nuclei(urls, severity=None, **kw):
        seen["nuclei"].append(list(urls))
        return []
    monkeypatch.setattr(agent.engines, "run_nuclei_multi", fake_nuclei)

    def fake_sqlmap(urls):
        seen["sqlmap"].append(list(urls))
        return []
    monkeypatch.setattr(agent.engines, "run_sqlmap", fake_sqlmap)
    monkeypatch.setattr(agent.feeds, "enrich_with_feeds",
                        lambda findings, products: findings)

    def fake_emit(kind, payload):
        seen["emits"].append((kind, payload))
    monkeypatch.setattr(agent.ui, "emit_data", fake_emit)
    return seen


def test_stage_scan_drops_private_discovered_urls_under_enforcement(monkeypatch, enforce):
    import aegis.agent as agent
    seen = _patch_stage_scan_deps(monkeypatch, FakeResolver(RESOLVES))
    agent._stage_scan("http://example.com/", {"products": [], "title": None})
    expected = ["http://example.com/", "http://example.com/x"]
    assert seen["nuclei"] == [expected]
    assert seen["sqlmap"] == [expected]
    scope = [p for k, p in seen["emits"] if k == "target_scope"]
    assert scope and scope[0]["kept"] == 2 and len(scope[0]["dropped"]) == 1
    assert scope[0]["dropped"][0]["url"] == "http://127.0.0.1:8080/secret"


def test_stage_scan_keeps_all_scope_in_record_only(monkeypatch, record_only):
    import aegis.agent as agent
    seen = _patch_stage_scan_deps(monkeypatch, FakeResolver(RESOLVES))
    agent._stage_scan("http://example.com/", {"products": [], "title": None})
    expected = ["http://127.0.0.1:8080/secret", "http://example.com/",
                "http://example.com/x"]
    assert seen["nuclei"] == [expected]
    assert seen["sqlmap"] == [expected]
    assert not [k for k, _ in seen["emits"] if k == "target_scope"]
