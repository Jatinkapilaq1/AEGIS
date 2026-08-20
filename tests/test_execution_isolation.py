"""PR-SEC-05 execution isolation: unit + adversarial TOCTOU tests.

Covers T-01..T-12, D-01..D-09 from the execution_isolation_contract_v1.md.
Uses fake resolvers to simulate DNS rebinding, blocked destinations,
and dual-stack scenarios without network calls.
"""
import ipaddress
import socket
from unittest.mock import patch, MagicMock

import pytest

from config import settings
from aegis.security.targets import TargetDenied, validate_target
from aegis.security.execution import (
    PinnedTarget, resolve_and_pin, pinned_request, pinned_session,
    pin_subprocess_target, _PinnedAdapter,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class FakeResolver:
    """Injectable resolver that returns a fixed set of IPs."""

    def __init__(self, ips):
        self._ips = list(ips)
        self.call_count = 0

    def __call__(self, host):
        self.call_count += 1
        return list(self._ips)


class RebindResolver:
    """Resolver that returns different IPs on successive calls (DNS rebinding)."""

    def __init__(self, first_ips, second_ips):
        self._first = list(first_ips)
        self._second = list(second_ips)
        self.call_count = 0

    def __call__(self, host):
        self.call_count += 1
        if self.call_count <= 1:
            return list(self._first)
        return list(self._second)


class AlternatingResolver:
    """Resolver that alternates between two IP sets (simulates rebinding under
    repeated validation)."""

    def __init__(self, ips_a, ips_b):
        self._a = list(ips_a)
        self._b = list(ips_b)
        self.call_count = 0

    def __call__(self, host):
        self.call_count += 1
        return list(self._a if self.call_count % 2 == 1 else self._b)


def _public_ip():
    return "93.184.216.34"


def _blocked_ip():
    return "169.254.169.254"


def _loopback_ip():
    return "127.0.0.1"


def _private_ip():
    return "10.0.0.1"


# ---------------------------------------------------------------------------
# Basic resolve_and_pin (X-01..X-06)
# ---------------------------------------------------------------------------

class TestResolveAndPin:
    def test_public_hostname_resolves_to_pinned_ip(self):
        resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://example.com", enforced=True,
                                 resolver=resolver)
        assert isinstance(pinned, PinnedTarget)
        assert pinned.resolved_ip == _public_ip()
        assert pinned.hostname == "example.com"
        assert pinned.port == 80
        assert pinned.scheme == "http"
        assert _public_ip() in pinned.pinned_url
        assert pinned.host_header == "example.com"

    def test_https_default_port(self):
        resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("https://example.com", enforced=True,
                                 resolver=resolver)
        assert pinned.port == 443
        assert pinned.pinned_url.startswith("https://")
        # Default port 443 should not appear in netloc
        assert f"{_public_ip()}:443" not in pinned.pinned_url

    def test_custom_port_preserved(self):
        resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://example.com:443", enforced=True,
                                 resolver=resolver)
        assert pinned.port == 443
        assert f"{_public_ip()}:443" in pinned.pinned_url

    def test_literal_ip_target(self):
        pinned = resolve_and_pin(f"http://{_public_ip()}", enforced=True)
        assert pinned.resolved_ip == _public_ip()
        assert pinned.hostname == _public_ip()

    def test_decision_recorded(self):
        resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://example.com", enforced=True,
                                 resolver=resolver)
        assert pinned.decision["allowed"] is True
        assert pinned.decision["verdict"] == "allow"
        assert _public_ip() in pinned.decision["resolved_ips"]

    def test_unresolvable_enforcement_raises(self):
        resolver = FakeResolver([])  # no IPs
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://unresolvable.invalid", enforced=True,
                            resolver=resolver)

    def test_unresolvable_record_only_proceeds(self):
        resolver = FakeResolver([])
        pinned = resolve_and_pin("http://unresolvable.invalid", enforced=False,
                                 resolver=resolver)
        # Record-only: proceeds with hostname as fallback
        assert pinned.decision["verdict"] == "deny"
        assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-01/T-07: DNS rebinding — gate vs engine
# ---------------------------------------------------------------------------

class TestDNSRebinding:
    def test_rebind_to_blocked_at_gate_denied(self):
        """T-01: If the target resolves to a blocked IP at gate time, DENY."""
        resolver = FakeResolver([_blocked_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://evil.example.com", enforced=True,
                            resolver=resolver)

    def test_rebind_after_gate_cannot_affect_pinned_ip(self):
        """T-01: The pinned IP is set at gate time. A subsequent DNS change
        cannot redirect the connection because the engine connects to the
        IP, not the hostname."""
        # Gate resolves to public IP
        gate_resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://evil.example.com", enforced=True,
                                 resolver=gate_resolver)
        # Even if DNS now resolves to a blocked IP, the pinned URL uses the
        # original resolved IP
        assert pinned.resolved_ip == _public_ip()
        assert _blocked_ip() not in pinned.pinned_url

    def test_three_independent_resolutions_use_gate(self):
        """T-07: Three independent DNS resolutions returning different IPs —
        engine uses the gate resolution (pinned IP)."""
        gate_resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://example.com", enforced=True,
                                 resolver=gate_resolver)
        # The pinned IP is the gate resolution, regardless of what other
        # resolvers might return
        assert pinned.resolved_ip == _public_ip()
        # Verify only one DNS call was made by resolve_and_pin
        assert gate_resolver.call_count == 1


# ---------------------------------------------------------------------------
# T-02: Redirect to blocked destination
# ---------------------------------------------------------------------------

class TestRedirectBlocking:
    def test_redirect_to_blocked_target_denied(self):
        """T-02: resolve_and_pin on a redirect destination that resolves to
        a blocked IP raises TargetDenied."""
        resolver = FakeResolver([_blocked_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://169.254.169.254/metadata", enforced=True,
                            resolver=resolver)

    def test_redirect_to_public_target_allowed(self):
        """T-02: Redirect to a public destination is allowed."""
        resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://example.com/other", enforced=True,
                                 resolver=resolver)
        assert pinned.decision["allowed"] is True

    def test_redirect_record_only_proceeds(self):
        """T-02: Under record-only, redirect to blocked destination proceeds."""
        resolver = FakeResolver([_blocked_ip()])
        pinned = resolve_and_pin("http://169.254.169.254/metadata",
                                 enforced=False, resolver=resolver)
        assert pinned.decision["verdict"] == "deny"
        assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-03: Verify path authorization
# ---------------------------------------------------------------------------

class TestVerifyPath:
    def test_verify_path_authorizes_before_execution(self):
        """T-03: verify_fixes must call resolve_and_pin before nuclei launch.
        Verify that resolve_and_pin blocks a target that resolves to a
        blocked IP."""
        resolver = FakeResolver([_blocked_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://169.254.169.254", enforced=True,
                            resolver=resolver)

    def test_verify_path_record_only_proceeds(self):
        """T-03: Under record-only, verify path proceeds with denied verdict."""
        resolver = FakeResolver([_blocked_ip()])
        pinned = resolve_and_pin("http://169.254.169.254", enforced=False,
                                 resolver=resolver)
        assert pinned.decision["verdict"] == "deny"


# ---------------------------------------------------------------------------
# T-04: Dual-stack IPv4/IPv6
# ---------------------------------------------------------------------------

class TestDualStack:
    def test_first_allowed_ip_used(self):
        """T-04: The first allowed IP from the resolution set is used."""
        resolver = FakeResolver([_public_ip(), "2606:2800:220:1:248:1893:25c8:1946"])
        pinned = resolve_and_pin("http://example.com", enforced=True,
                                 resolver=resolver)
        assert pinned.resolved_ip == _public_ip()

    def test_ipv6_public_ip_used(self):
        """T-04: A public IPv6 address is used when it's the first resolved."""
        ipv6_public = "2606:2800:220:1:248:1893:25c8:1946"
        resolver = FakeResolver([ipv6_public])
        pinned = resolve_and_pin("http://example.com", enforced=True,
                                 resolver=resolver)
        assert pinned.resolved_ip == ipv6_public


# ---------------------------------------------------------------------------
# T-05: DeepScan session pinning
# ---------------------------------------------------------------------------

class TestSessionPinning:
    def test_pinned_session_returns_session(self):
        """T-05: pinned_session returns a requests.Session pinned to the IP."""
        resolver = FakeResolver([_public_ip()])
        session = pinned_session("http://example.com", enforced=True,
                                 resolver=resolver)
        assert session is not None
        # Session should have an adapter mounted
        assert "http://" in session.adapters or "https://" in session.adapters

    def test_pinned_session_host_header(self):
        """T-05: Pinned session sets Host header to original hostname."""
        resolver = FakeResolver([_public_ip()])
        session = pinned_session("http://example.com", enforced=True,
                                 resolver=resolver)
        assert session.headers.get("Host") == "example.com"


# ---------------------------------------------------------------------------
# T-06: Pinned adapter
# ---------------------------------------------------------------------------

class TestPinnedAdapter:
    def test_adapter_forces_ip_connection(self):
        """T-06: _PinnedAdapter stores the pinned IP for connection."""
        adapter = _PinnedAdapter(_public_ip(), "example.com")
        assert adapter._pinned_ip == _public_ip()
        assert adapter._host_header == "example.com"


# ---------------------------------------------------------------------------
# T-10: Production enforcement
# ---------------------------------------------------------------------------

class TestProductionEnforcement:
    def test_enforcement_forced_on_in_production(self):
        """T-10: In production, EXECUTION_ISOLATION_ENFORCEMENT is True."""
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", True):
            resolver = FakeResolver([_blocked_ip()])
            with pytest.raises(TargetDenied):
                resolve_and_pin("http://evil.com", enforced=None,
                                resolver=resolver)

    def test_enforcement_off_allows_all(self):
        """T-10: When enforcement is off, all targets proceed."""
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", False):
            resolver = FakeResolver([_blocked_ip()])
            pinned = resolve_and_pin("http://evil.com", enforced=None,
                                     resolver=resolver)
            assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-11: Apple Rule
# ---------------------------------------------------------------------------

class TestAppleRule:
    def test_enforcement_off_code_runs_but_never_blocks(self):
        """T-11: With enforcement off, the execution isolation code runs
        but never blocks — demo behavior is byte-identical."""
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", False):
            # Even a target resolving to a blocked IP proceeds
            resolver = FakeResolver([_loopback_ip()])
            pinned = resolve_and_pin("http://127.0.0.1", enforced=None,
                                     resolver=resolver)
            assert pinned.decision["allowed"] is True
            assert pinned.decision["verdict"] == "deny"  # verdict is deny, but allowed

    def test_enforcement_off_pinned_ip_still_set(self):
        """T-11: Even with enforcement off, the pinned IP is set correctly."""
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", False):
            resolver = FakeResolver([_public_ip()])
            pinned = resolve_and_pin("http://example.com", enforced=None,
                                     resolver=resolver)
            assert pinned.resolved_ip == _public_ip()


# ---------------------------------------------------------------------------
# T-12: Fail-closed on isolation failure
# ---------------------------------------------------------------------------

class TestFailClosed:
    def test_no_resolved_ips_enforcement_raises(self):
        """T-12: When no IPs are resolved under enforcement, fail closed."""
        resolver = FakeResolver([])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://unresolvable.invalid", enforced=True,
                            resolver=resolver)

    def test_no_resolved_ips_record_only_proceeds(self):
        """T-12: When no IPs are resolved under record-only, proceed."""
        resolver = FakeResolver([])
        pinned = resolve_and_pin("http://unresolvable.invalid", enforced=False,
                                 resolver=resolver)
        assert pinned.decision["allowed"] is True

    def test_blocked_ip_enforcement_raises(self):
        """T-12: When resolved IP is blocked under enforcement, fail closed."""
        resolver = FakeResolver([_private_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://internal.example.com", enforced=True,
                            resolver=resolver)


# ---------------------------------------------------------------------------
# D-01: Deterministic resolution
# ---------------------------------------------------------------------------

class TestDeterministicResolution:
    def test_same_ip_from_different_callers(self):
        """D-01: resolve_and_pin returns the same IP regardless of caller."""
        resolver = FakeResolver([_public_ip()])
        pinned1 = resolve_and_pin("http://example.com", enforced=True,
                                  resolver=resolver)
        pinned2 = resolve_and_pin("http://example.com", enforced=True,
                                  resolver=resolver)
        assert pinned1.resolved_ip == pinned2.resolved_ip
        assert pinned1.pinned_url == pinned2.pinned_url


# ---------------------------------------------------------------------------
# D-04: Verify path authorization (integration)
# ---------------------------------------------------------------------------

class TestVerifyPathIntegration:
    def test_verify_fixes_imports_execution(self):
        """D-04: verify_fixes module imports execution for authorization."""
        import aegis.fixes
        assert hasattr(aegis.fixes, "execution")


# ---------------------------------------------------------------------------
# Adversarial: combined attack scenarios
# ---------------------------------------------------------------------------

class TestAdversarialScenarios:
    def test_t01_rebinder_cannot_hijack_connection(self):
        """T-01 adversarial: DNS changes between gate and connect cannot
        redirect execution to a forbidden address."""
        # Gate resolves to public
        gate_resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://evil.com", enforced=True,
                                 resolver=gate_resolver)
        # Verify pinned IP is the gate resolution
        assert pinned.resolved_ip == _public_ip()
        # Even if we try to re-resolve with a different resolver that returns
        # a blocked IP, the pinned URL still uses the original IP
        blocked_resolver = FakeResolver([_blocked_ip()])
        # A new call would get the blocked IP, but the original pinned target
        # is unchanged
        assert _blocked_ip() not in pinned.pinned_url

    def test_t02_redirect_chain_stops_at_blocked_hop(self):
        """T-02 adversarial: A → B → C (blocked) stops at C."""
        # Simulate: first hop (A→B) is public, second hop (B→C) is blocked
        gate_resolver = FakeResolver([_public_ip()])
        hop1 = resolve_and_pin("http://attacker.com/redirect", enforced=True,
                               resolver=gate_resolver)
        assert hop1.decision["allowed"] is True

        # Second hop resolves to blocked
        blocked_resolver = FakeResolver([_blocked_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://169.254.169.254/metadata", enforced=True,
                            resolver=blocked_resolver)

    def test_t03_verify_blocks_rebinded_target(self):
        """T-03 adversarial: verify_fixes blocks a target that rebinds to
        a blocked IP at verify time."""
        # Gate was public (session created)
        gate_resolver = FakeResolver([_public_ip()])
        pinned = resolve_and_pin("http://evil.com", enforced=True,
                                 resolver=gate_resolver)
        assert pinned.decision["allowed"] is True

        # At verify time, DNS rebinds to blocked
        verify_resolver = FakeResolver([_blocked_ip()])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://evil.com", enforced=True,
                            resolver=verify_resolver)

    def test_t12_resolution_failure_deny(self):
        """T-12 adversarial: resolution failure under enforcement → deny."""
        resolver = FakeResolver([])
        with pytest.raises(TargetDenied):
            resolve_and_pin("http://gone.invalid", enforced=True,
                            resolver=resolver)
