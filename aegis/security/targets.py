"""Target Authorization Contract v1 (PR-SEC-01) - single choke-point target validation.

docs/specs/target_authorization_contract_v1.md. Stdlib only. Every target URL that can
reach an AEGIS engine passes through validate_target(): the three entry gates (POST
/api/sessions, the /scan handler, the CLI _collect_target) and, under enforcement, the
discovered-URL scope before engine launch (agent._stage_scan -> filter_scope).

Enforcement is config-driven (settings.TARGET_ENFORCEMENT). Record-only - the default in
development - never blocks, so demo behavior stays byte-identical, but it still emits the
authorization decision record on every assessment. Fail closed: unresolvable, malformed
or ambiguous targets are denied under enforcement.
"""
import ipaddress
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlsplit

from config import settings

POLICY_VERSION = "1"

_SCHEMES = ("http", "https")

# Contract 3.2 blocklist, plus IPv4-compatible/NAT64/Teredo IPv6 forms that embed or
# translate to IPv4 (security-hardening additions at implementation; recorded in the
# close note of the spec).
_BLOCKED_NETS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("::"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::ffff:0:0/96"),
    ipaddress.ip_network("::/96"),
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("2001::/32"),
]

# B-06: well-known cloud-metadata / internal alias hostnames. Denied by the blocklist via
# resolution too, but pinned here so a future resolver change cannot silently open them.
_METADATA_ALIASES = frozenset({
    "169.254.169.254.nip.io",
    "metadata.google.internal",
    "metadata.internal",
    "instance-data",
})

_BAD_HOST_CHARS = re.compile(r"[^0-9a-z:\-\.]")
_IPV6_BRACKETS = re.compile(r"^\[(.*)\]$")


class TargetDenied(Exception):
    """Internal control flow for a deny verdict. `reason` is safe to surface/log."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _iso_now():
    return datetime.now(tz=timezone.utc).isoformat(timespec="milliseconds")\
        .replace("+00:00", "Z")


def _resolve_host(host):
    """Resolve a hostname to its IPv4/IPv6 literal strings (A + AAAA records).

    Unresolvable -> []. Deterministic tests inject a fake resolver via validate_target().
    """
    try:
        infos = socket.getaddrinfo(host, 80)
    except OSError:
        return []
    seen, out = set(), []
    for info in infos:
        addr = info[4][0]
        if addr not in seen:
            seen.add(addr)
            out.append(addr)
    return out


def _parse_ip(text):
    """Strict IP parse. Rejects non-canonical encodings (hex/octal/integer forms, IPv6
    zone-ids) and returns None so the caller fails closed."""
    try:
        return ipaddress.ip_address(text.strip())
    except ValueError:
        return None


def _blocked(ip):
    """True when an IP address falls in a blocked range (contract 3.2). IPv4-mapped IPv6
    addresses are decoded and re-classified (B-09)."""
    candidates = [ip]
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        candidates.append(ip.ipv4_mapped)
    for candidate in candidates:
        for net in _BLOCKED_NETS:
            if candidate in net:
                return True
    return False


def _normalize_host(raw_host):
    """Lowercase, strip IPv6 brackets + trailing dot, punycode IDNs, and reject any
    remaining non-ASCII or ambiguous characters."""
    host = (raw_host or "").lower().strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    host = host.rstrip(".")
    if not host:
        raise TargetDenied("empty host")
    try:
        host = host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError) as exc:
        raise TargetDenied("host is not a valid internationalized name") from exc
    if _BAD_HOST_CHARS.search(host):
        raise TargetDenied("host contains invalid characters")
    return host


def _port_of(u):
    try:
        port = u.port
    except ValueError as exc:
        raise TargetDenied("invalid port") from exc
    if port is None:
        return 443 if u.scheme.lower() == "https" else 80
    return port


def _parse_allowlist_entry(entry):
    """('host', port|None) from an ALLOWED_TARGETS entry (host[:port], or [ipv6]:port)."""
    try:
        u = urlsplit("http://" + entry.strip())
        host = _normalize_host(u.hostname or "")
        return host, u.port
    except (TargetDenied, ValueError):
        return None


def _parse_allowlist():
    out = []
    for entry in settings.ALLOWED_TARGETS:
        parsed = _parse_allowlist_entry(entry)
        if parsed:
            out.append(parsed)
    return out


def _allowlist_match(host, port, allowlist):
    """Exact normalized-host match (subdomains are NOT implied). A bare entry requires a
    default-allowed port; host:port requires the exact port."""
    for allowed_host, allowed_port in allowlist:
        if host != allowed_host:
            continue
        if allowed_port is None:
            if port in settings.ALLOWED_PORTS:
                return True
        elif port == allowed_port:
            return True
    return False


def validate_target(raw_url, *, enforced=None, resolver=None, now=None):
    """Validate one target URL against the authorization policy (contract 3).

    Returns a TargetDecision record:
        allowed, verdict ("allow"/"deny"), enforced, reason, host_normalized, port,
        resolved_ips, policy_version, checked_at
    `allowed` is the outcome for this run: under enforcement a deny verdict blocks it;
    in record-only mode the run proceeds but `verdict` still records the policy decision.
    Never raises for caller input; fails closed on anything unexpected.
    """
    enforced = settings.TARGET_ENFORCEMENT if enforced is None else enforced
    resolver = resolver or _resolve_host
    record = {
        "allowed": True, "verdict": "allow", "enforced": enforced,
        "reason": "", "host_normalized": "", "port": None,
        "resolved_ips": [], "policy_version": POLICY_VERSION,
        "checked_at": now or _iso_now(),
    }

    def deny(reason, *, host=None, port=None, ips=None):
        record.update(allowed=(not enforced), verdict="deny", reason=reason)
        if host is not None:
            record["host_normalized"] = host
        if port is not None:
            record["port"] = port
        if ips is not None:
            record["resolved_ips"] = list(ips)

    try:
        u = urlsplit((raw_url or "").strip())
        scheme = u.scheme.lower()
        if scheme not in _SCHEMES:
            deny(f"scheme '{scheme or 'none'}' is not allowed (http/https only)")
            return record
        if u.username is not None or u.password is not None:
            deny("target URL carries credentials (userinfo); use the bare host",
                 host=(u.hostname or "").lower())
            return record
        host = _normalize_host(u.hostname)
        port = _port_of(u)
        record["host_normalized"] = host
        record["port"] = port

        if _allowlist_match(host, port, _parse_allowlist()):
            record["reason"] = "authorized target (allowlist)"
            return record

        if port not in settings.ALLOWED_PORTS:
            deny(f"port {port} is not in the allowed set "
                 f"{sorted(settings.ALLOWED_PORTS)}", host=host, port=port)
            return record

        if host in _METADATA_ALIASES:
            deny("host is a known internal/metadata alias", host=host, port=port)
            return record

        ip = _parse_ip(host)
        if ip is not None:
            if _blocked(ip):
                deny(f"target is in a blocked range: {ip}", host=host, port=port,
                     ips=[str(ip)])
            else:
                record["reason"] = "public IP target"
                record["resolved_ips"] = [str(ip)]
            return record

        ips = resolver(host)
        if not ips:
            deny("target could not be resolved", host=host, port=port)
            return record
        parsed, blocked = [], []
        for address in ips:
            ip_obj = _parse_ip(address)
            if ip_obj is None:
                deny(f"resolved address is not parseable: {address}", host=host,
                     port=port, ips=ips)
                return record
            parsed.append(ip_obj)
            if _blocked(ip_obj):
                blocked.append(str(ip_obj))
        record["resolved_ips"] = [str(p) for p in parsed]
        if blocked:
            deny(f"hostname resolves to a blocked address: {', '.join(blocked)}",
                 host=host, port=port, ips=ips)
            return record
        record["reason"] = "public target"
        return record
    except TargetDenied as exc:
        deny(exc.reason)
        return record
    except Exception as exc:  # fail closed: unexpected input never opens the gate
        deny(f"target could not be validated: {type(exc).__name__}")
        return record


def filter_scope(urls):
    """Split a discovered/redirected URL scope into (kept, dropped) under enforcement.

    Record-only keeps everything (byte-identical demo). Dropped entries carry the deny
    reason so the assessment can record what was excluded (contract 3.3, TA-7)."""
    if not settings.TARGET_ENFORCEMENT:
        return list(urls), []
    kept, dropped = [], []
    for url in urls:
        decision = validate_target(url)
        if decision["allowed"]:
            kept.append(url)
        else:
            dropped.append({"url": url, "reason": decision["reason"],
                            "verdict": decision["verdict"]})
    return kept, dropped
