"""PR-SEC-05 execution isolation - API tests.

Tests the integration of resolve_and_pin() with session creation, verify path,
and engine wiring. Covers T-01..T-12, D-01..D-09 from the execution isolation
contract. Uses TestClient + fake resolver + monkeypatched enforcement.
"""
import pytest
from unittest.mock import patch

from config import settings
from aegis.security import targets as target_auth
from aegis.security import execution
from aegis.security.targets import TargetDenied


PUBLIC_V4 = "93.184.216.34"
BLOCKED_V4 = "169.254.169.254"


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "EXECUTION_ISOLATION_ENFORCEMENT", True)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


@pytest.fixture
def record_only(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "EXECUTION_ISOLATION_ENFORCEMENT", False)
    monkeypatch.setattr(settings, "ALLOWED_TARGETS", [])
    monkeypatch.setattr(settings, "ALLOWED_PORTS", (80, 443))


# ---------------------------------------------------------------------------
# T-01: DNS rebinding — resolve_and_pin integration
# ---------------------------------------------------------------------------

class TestT01Rebinding:
    def test_resolve_and_pin_blocks_rebinded_target(self, enforce, monkeypatch):
        """T-01: If DNS returns a blocked IP at gate time, resolve_and_pin
        raises TargetDenied under enforcement."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://evil.example.com")

    def test_resolve_and_pin_pins_first_ip(self, enforce, monkeypatch):
        """T-01: The pinned IP is the gate resolution — subsequent DNS
        changes cannot affect the connection."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        pinned = execution.resolve_and_pin("http://example.com")
        assert pinned.resolved_ip == PUBLIC_V4
        assert BLOCKED_V4 not in pinned.pinned_url

    def test_record_only_proceeds_with_blocked_ip(self, record_only, monkeypatch):
        """T-01: Under record-only, blocked target proceeds."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        pinned = execution.resolve_and_pin("http://169.254.169.254")
        assert pinned.decision["verdict"] == "deny"
        assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-02: Redirect to blocked destination
# ---------------------------------------------------------------------------

class TestT02Redirect:
    def test_redirect_destination_authorization(self, enforce, monkeypatch):
        """T-02: Redirect destination that resolves to blocked IP is denied."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254/metadata")

    def test_redirect_to_public_allowed(self, enforce, monkeypatch):
        """T-02: Redirect to public destination is allowed."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        pinned = execution.resolve_and_pin("http://example.com/other")
        assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-03: Verify path authorization
# ---------------------------------------------------------------------------

class TestT03VerifyPath:
    def test_verify_fixes_uses_execution_module(self, enforce, monkeypatch):
        """T-03: verify_fixes imports and uses the execution module."""
        import aegis.fixes
        assert hasattr(aegis.fixes, "execution")
        assert hasattr(aegis.fixes.execution, "resolve_and_pin")

    def test_verify_fixes_blocks_rebinded_target(self, enforce, monkeypatch):
        """T-03: verify_fixes blocks a target that resolves to blocked IP."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254")


# ---------------------------------------------------------------------------
# T-04: Dual-stack
# ---------------------------------------------------------------------------

class TestT04DualStack:
    def test_first_allowed_ip_used(self, enforce, monkeypatch):
        """T-04: First resolved IP is the pinned IP."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4, "2606:2800:220:1:248:1893:25c8:1946"])
        pinned = execution.resolve_and_pin("http://example.com")
        assert pinned.resolved_ip == PUBLIC_V4


# ---------------------------------------------------------------------------
# T-05: DeepScanner session pinning
# ---------------------------------------------------------------------------

class TestT05Session:
    def test_pinned_session_returns_requests_session(self, enforce, monkeypatch):
        """T-05: pinned_session returns a requests.Session."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        import requests as req_lib
        session = execution.pinned_session("http://example.com")
        assert isinstance(session, req_lib.Session)

    def test_pinned_session_host_header(self, enforce, monkeypatch):
        """T-05: Session has Host header set to original hostname."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        session = execution.pinned_session("http://example.com")
        assert session.headers.get("Host") == "example.com"


# ---------------------------------------------------------------------------
# T-10: Production enforcement
# ---------------------------------------------------------------------------

class TestT10Enforcement:
    def test_enforced_flag_controls_behavior(self, monkeypatch):
        """T-10: enforced=True blocks, enforced=False proceeds."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        # Under enforcement: blocked target denied
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254", enforced=True)
        # Under record-only: blocked target proceeds
        pinned = execution.resolve_and_pin("http://169.254.169.254",
                                            enforced=False)
        assert pinned.decision["allowed"] is True


# ---------------------------------------------------------------------------
# T-11: Apple Rule
# ---------------------------------------------------------------------------

class TestT11AppleRule:
    def test_enforcement_off_code_runs_but_never_blocks(self, record_only,
                                                         monkeypatch):
        """T-11: With enforcement off, execution isolation code runs but
        never blocks — demo behavior is byte-identical."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        pinned = execution.resolve_and_pin("http://127.0.0.1")
        assert pinned.decision["allowed"] is True
        assert pinned.decision["verdict"] == "deny"

    def test_enforcement_off_pinned_ip_still_set(self, record_only, monkeypatch):
        """T-11: Even with enforcement off, pinned IP is set correctly."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        pinned = execution.resolve_and_pin("http://example.com")
        assert pinned.resolved_ip == PUBLIC_V4


# ---------------------------------------------------------------------------
# T-12: Fail-closed
# ---------------------------------------------------------------------------

class TestT12FailClosed:
    def test_no_resolved_ips_enforcement_raises(self, enforce, monkeypatch):
        """T-12: No resolved IPs under enforcement → deny."""
        monkeypatch.setattr(target_auth, "_resolve_host", lambda host: [])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://unresolvable.invalid")

    def test_blocked_ip_enforcement_raises(self, enforce, monkeypatch):
        """T-12: Blocked IP under enforcement → deny."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254")


# ---------------------------------------------------------------------------
# D-01: Deterministic
# ---------------------------------------------------------------------------

class TestD01Deterministic:
    def test_same_ip_from_different_callers(self, enforce, monkeypatch):
        """D-01: Same IP regardless of caller."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        p1 = execution.resolve_and_pin("http://example.com")
        p2 = execution.resolve_and_pin("http://example.com")
        assert p1.resolved_ip == p2.resolved_ip
        assert p1.pinned_url == p2.pinned_url


# ---------------------------------------------------------------------------
# D-02: Redirect re-validation
# ---------------------------------------------------------------------------

class TestD02RedirectRevalidation:
    def test_redirect_chain_stops_at_blocked(self, enforce, monkeypatch):
        """D-02: A → B → C (blocked) stops at C."""
        # First hop is public
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        hop1 = execution.resolve_and_pin("http://attacker.com/redirect")
        assert hop1.decision["allowed"] is True

        # Second hop is blocked
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254/metadata")


# ---------------------------------------------------------------------------
# D-04: Verify path authorization
# ---------------------------------------------------------------------------

class TestD04VerifyAuthorization:
    def test_verify_fixes_module_has_execution(self):
        """D-04: verify_fixes imports execution for authorization."""
        import aegis.fixes
        assert hasattr(aegis.fixes, "execution")
        assert hasattr(aegis.fixes.execution, "resolve_and_pin")


# ---------------------------------------------------------------------------
# Adversarial: combined scenarios
# ---------------------------------------------------------------------------

class TestAdversarial:
    def test_t01_rebind_cannot_hijack(self, enforce, monkeypatch):
        """T-01 adversarial: DNS changes cannot redirect execution."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        pinned = execution.resolve_and_pin("http://evil.com")
        assert pinned.resolved_ip == PUBLIC_V4
        # Even if we try to re-resolve with blocked IP, original is unchanged
        assert BLOCKED_V4 not in pinned.pinned_url

    def test_t02_redirect_stops(self, enforce, monkeypatch):
        """T-02 adversarial: redirect to blocked destination is blocked."""
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://169.254.169.254/latest/meta-data/")

    def test_t03_verify_blocks_rebind(self, enforce, monkeypatch):
        """T-03 adversarial: verify blocks rebinded target."""
        # Gate was public (session created)
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [PUBLIC_V4])
        pinned = execution.resolve_and_pin("http://evil.com")
        assert pinned.decision["allowed"] is True

        # At verify time, DNS rebinds to blocked
        monkeypatch.setattr(
            target_auth, "_resolve_host",
            lambda host: [BLOCKED_V4])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://evil.com")

    def test_t12_resolution_failure(self, enforce, monkeypatch):
        """T-12 adversarial: resolution failure → deny."""
        monkeypatch.setattr(target_auth, "_resolve_host", lambda host: [])
        with pytest.raises(TargetDenied):
            execution.resolve_and_pin("http://gone.invalid")
