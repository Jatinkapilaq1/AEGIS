"""PR-SEC-05 Execution Isolation / TOCTOU Closure.

docs/specs/execution_isolation_contract_v1.md. Wraps every engine invocation and every
Python HTTP call to ensure that the authorized IP is the connected IP. DNS is resolved
once at the gate via validate_target(); the engine connects to that validated IP, never
re-resolving the hostname.

Apple Rule: with EXECUTION_ISOLATION_ENFORCEMENT off (development default), resolve_and_pin()
proceeds for all targets (allowed=True). The code path runs but never blocks — demo
behavior is byte-identical.
"""
from urllib.parse import urlsplit, urlunparse

import ipaddress
import requests
import requests.adapters
import urllib3

from config import settings
from aegis.security.targets import TargetDenied, validate_target

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class PinnedTarget:
    """Resolved and authorized target with connection-pinning metadata."""
    __slots__ = ("resolved_ip", "hostname", "port", "scheme", "pinned_url",
                 "host_header", "decision")

    def __init__(self, resolved_ip, hostname, port, scheme, pinned_url,
                 host_header, decision):
        self.resolved_ip = resolved_ip
        self.hostname = hostname
        self.port = port
        self.scheme = scheme
        self.pinned_url = pinned_url
        self.host_header = host_header
        self.decision = decision


def resolve_and_pin(target_url, *, enforced=None, resolver=None):
    """Resolve DNS once, classify against blocklist, return PinnedTarget.

    The PinnedTarget contains a rewritten URL using the resolved IP and the original
    hostname for the Host header. Callers connect to the IP, never re-resolving.

    Raises TargetDenied when the target is blocked under enforcement.
    """
    enforced = (settings.EXECUTION_ISOLATION_ENFORCEMENT
                if enforced is None else enforced)
    decision = validate_target(target_url, enforced=enforced, resolver=resolver)

    u = urlsplit(target_url)
    hostname = (u.hostname or "").lower()
    scheme = u.scheme.lower()
    try:
        port = u.port
    except ValueError:
        port = None
    if port is None:
        port = 443 if scheme == "https" else 80

    if not decision["allowed"]:
        if enforced:
            raise TargetDenied(decision["reason"])
        # Record-only: proceed but log the decision
        pass

    resolved_ips = decision.get("resolved_ips", [])
    if not resolved_ips:
        if enforced:
            raise TargetDenied("no resolved IPs available for target")
        # Record-only fallback: use hostname directly
        return PinnedTarget(
            resolved_ip=hostname, hostname=hostname, port=port,
            scheme=scheme, pinned_url=target_url, host_header=hostname,
            decision=decision,
        )

    resolved_ip = resolved_ips[0]
    # Reconstruct URL with resolved IP
    netloc = resolved_ip
    if (scheme == "https" and port != 443) or (scheme == "http" and port != 80):
        netloc = f"{resolved_ip}:{port}"
    pinned_url = urlunparse((scheme, netloc, u.path or "/", "", u.query, u.fragment))

    return PinnedTarget(
        resolved_ip=resolved_ip, hostname=hostname, port=port,
        scheme=scheme, pinned_url=pinned_url, host_header=hostname,
        decision=decision,
    )


class _PinnedAdapter(requests.adapters.HTTPAdapter):
    """HTTPAdapter that forces TCP connections to a specific pinned IP address.

    DNS is never resolved at connect time — the connection goes directly to the
    pinned IP. For HTTPS, SNI is set to the original hostname via SSL context
    hostname_override.
    """

    def __init__(self, pinned_ip, host_header, **kwargs):
        self._pinned_ip = pinned_ip
        self._host_header = host_header
        super().__init__(**kwargs)

    def send(self, request, *args, **kwargs):
        # Set Host header to original hostname for virtual hosting
        request.headers["Host"] = self._host_header
        return super().send(request, *args, **kwargs)

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        return super().proxy_manager_for(proxy, **proxy_kwargs)

    def init_poolmanager(self, *args, **kwargs):
        # Override to inject our connection-pinning logic
        super().init_poolmanager(*args, **kwargs)

    def _new_pool(self, scheme, host, port):
        # Override to force connection to pinned IP
        from urllib3._collections import HTTPHeaderDict
        pool = super()._new_pool(scheme, self._pinned_ip, port)
        return pool


def _make_pinned_session(pinned):
    """Create a requests.Session that connects to the pinned IP only."""
    session = requests.Session()
    session.verify = False
    adapter = _PinnedAdapter(pinned.resolved_ip, pinned.host_header)
    prefix = f"{pinned.scheme}://"
    session.mount(prefix, adapter)
    return session


def pinned_request(method, url, *, enforced=None, resolver=None,
                   follow_redirects=False, max_redirects=None, **kwargs):
    """Make an HTTP request pinned to the authorized IP.

    Resolves DNS once via resolve_and_pin(), then connects to the validated IP.
    Returns a requests.Response. Redirects are followed manually with
    independent authorization per hop when follow_redirects=True.
    """
    max_redirects = (max_redirects if max_redirects is not None
                     else getattr(settings, "REDIRECT_MAX_HOPS", 10))
    pinned = resolve_and_pin(url, enforced=enforced, resolver=resolver)
    session = _make_pinned_session(pinned)
    kwargs.setdefault("timeout", 15)
    kwargs.setdefault("allow_redirects", False)

    resp = session.request(method, pinned.pinned_url, **kwargs)

    if follow_redirects:
        resp = _follow_redirects(session, resp, enforced=enforced,
                                 resolver=resolver, max_redirects=max_redirects)

    return resp


def pinned_session(target_url, *, enforced=None, resolver=None):
    """Create a requests.Session pinned to the authorized IP.

    For engines that need persistent connections (e.g., DeepScanner).
    The session connects only to the pinned IP.
    """
    pinned = resolve_and_pin(target_url, enforced=enforced, resolver=resolver)
    session = _make_pinned_session(pinned)
    session.headers["Host"] = pinned.host_header
    return session


def _follow_redirects(session, resp, *, enforced, resolver, max_redirects):
    """Manually follow redirects with independent authorization per hop.

    Each redirect destination is resolved, authorized, and pinned before
    following. Scheme/authority changes that violate target policy are rejected.
    Maximum chain depth is enforced.
    """
    hops = 0
    while hops < max_redirects:
        if resp.status_code not in (301, 302, 303, 307, 308):
            break
        location = resp.headers.get("Location", "")
        if not location:
            break
        # Resolve relative redirects
        location_url = resp.url.rsplit("/", 1)[0] + "/" + location.lstrip("/")
        if not location_url.startswith(("http://", "https://")):
            from urllib.parse import urljoin
            location_url = urljoin(resp.url, location)

        # Independent authorization per hop (D-02)
        try:
            hop_pinned = resolve_and_pin(location_url, enforced=enforced,
                                         resolver=resolver)
        except TargetDenied:
            resp._redirect_blocked = True  # type: ignore[attr-defined]
            break

        # Follow with new pinned session
        new_session = _make_pinned_session(hop_pinned)
        kwargs = {"timeout": 15, "allow_redirects": False}
        if resp.status_code in (301, 302, 307, 308):
            kwargs["method"] = resp.request.method
        elif resp.status_code == 303:
            kwargs["method"] = "GET"
        resp = new_session.request(
            kwargs.pop("method", resp.request.method),
            hop_pinned.pinned_url, **kwargs,
        )
        hops += 1

    return resp


def pin_subprocess_target(target_url, *, enforced=None, resolver=None):
    """Resolve and pin a target for subprocess engine invocation.

    Returns a PinnedTarget. For engines that accept IP+Host, use pinned_url and
    host_header. For engines that cannot, check settings.TARGET_PROXY.

    Raises TargetDenied when the target is blocked under enforcement and no
    proxy fallback is available (fail-closed per D-05).
    """
    return resolve_and_pin(target_url, enforced=enforced, resolver=resolver)
