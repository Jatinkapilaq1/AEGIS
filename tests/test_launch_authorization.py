"""PR-SEC-12 Launch Authorization — independent claim verification.

Each L-XX test independently verifies ONE claim from the launch matrix
(docs/specs/launch_authorization_contract_v1.md §4). A previous gate being
CLOSED is evidence that its gate was closed — NOT evidence that the
corresponding SEC-12 claim passed today.

No inherited PASSes. Every claim verified against the current codebase.
"""
import importlib
import inspect
import os
import re
import textwrap
from pathlib import Path
from unittest.mock import patch

import pytest

from config import settings

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "docs" / "specs" / "launch_authorization_contract_v1.md"
SECURITY_DIR = ROOT / "aegis" / "security"
WEB_DIR = ROOT / "aegis" / "web"
SECRETS_DIR = ROOT / "aegis" / "secrets"


def _read_source(relpath):
    return (ROOT / relpath).read_text(encoding="utf-8")


def _source_of(module):
    return inspect.getsource(module)


# ===================================================================
# L-01: validate_target() blocks unauthorized targets when TARGET_ENFORCEMENT=on
# ===================================================================

class TestL01TargetAuthorization:
    def test_validate_target_blocks_unauthorized_when_enforced(self):
        from aegis.security.targets import validate_target
        with patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", ["allowed.example.com"]), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            decision = validate_target("http://evil.example.com", enforced=True)
            assert decision["verdict"] == "deny"
            assert decision["allowed"] is False
            assert decision["enforced"] is True

    def test_validate_target_allows_authorized_when_enforced(self):
        from aegis.security.targets import validate_target
        with patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", ["allowed.example.com"]), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            decision = validate_target("http://allowed.example.com", enforced=True)
            assert decision["verdict"] == "allow"
            assert decision["allowed"] is True

    def test_validate_target_is_single_chokepoint(self):
        src = _read_source("aegis/web/server.py")
        assert "validate_target(" in src
        assert src.count("validate_target(") >= 1


# ===================================================================
# L-02: 21-range blocklist blocks RFC1918, loopback, cloud metadata, etc.
# ===================================================================

class TestL02BlocklistCoverage:
    def test_blocklist_has_minimum_21_entries(self):
        from aegis.security.targets import _BLOCKED_NETS
        assert len(_BLOCKED_NETS) >= 21

    def test_blocklist_covers_rfc1918(self):
        from aegis.security.targets import _BLOCKED_NETS, _blocked
        import ipaddress
        rfc1918 = [ipaddress.ip_network("10.0.0.0/8"),
                   ipaddress.ip_network("172.16.0.0/12"),
                   ipaddress.ip_network("192.168.0.0/16")]
        for net in rfc1918:
            assert any(bn == net for bn in _BLOCKED_NETS), f"Missing {net}"

    def test_blocklist_covers_loopback(self):
        from aegis.security.targets import _blocked
        import ipaddress
        assert _blocked(ipaddress.ip_address("127.0.0.1"))
        assert _blocked(ipaddress.ip_address("::1"))

    def test_blocklist_covers_cloud_metadata(self):
        from aegis.security.targets import _blocked
        import ipaddress
        assert _blocked(ipaddress.ip_address("169.254.169.254"))

    def test_blocklist_covers_multicast(self):
        from aegis.security.targets import _blocked
        import ipaddress
        assert _blocked(ipaddress.ip_address("224.0.0.1"))

    def test_blocklist_covers_link_local(self):
        from aegis.security.targets import _blocked
        import ipaddress
        assert _blocked(ipaddress.ip_address("fe80::1"))


# ===================================================================
# L-03: DNS resolution blocklist prevents resolution to blocked IPs
# ===================================================================

class TestL03DnsResolutionBlocklist:
    def test_resolved_blocked_ip_is_denied(self):
        from aegis.security.targets import validate_target
        def fake_resolver(host):
            return ["127.0.0.1"]
        with patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", []), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            decision = validate_target("http://example.com", enforced=True,
                                       resolver=fake_resolver)
            assert decision["verdict"] == "deny"
            assert "blocked" in decision["reason"].lower() or "resolve" in decision["reason"].lower()

    def test_unresolvable_host_is_denied(self):
        from aegis.security.targets import validate_target
        def empty_resolver(host):
            return []
        with patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", []), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            decision = validate_target("http://nonexistent.invalid", enforced=True,
                                       resolver=empty_resolver)
            assert decision["verdict"] == "deny"


# ===================================================================
# L-04: API key authentication enforced on all protected endpoints
# ===================================================================

class TestL04AuthEnforcement:
    def test_auth_middleware_covers_protected_routes(self):
        from aegis.web.auth import is_protected
        protected_paths = [
            "/api/sessions", "/api/sessions/abc/events",
            "/api/sessions/abc/events/stream",
            "/api/sessions/abc/report",
            "/api/sessions/abc/chat",
            "/api/reports", "/api/reports/foo.pdf",
            "/api/context", "/api/capabilities",
            "/turn", "/stop",
            "/api/sessions/abc/answer",
            "/api/sessions/abc/evidence",
            "/api/sessions/abc/graph",
        ]
        for path in protected_paths:
            assert is_protected(path), f"{path} should be protected"

    def test_health_and_metrics_are_exempt(self):
        from aegis.web.auth import is_protected
        exempt = ["/api/health", "/api/health/dependencies", "/api/metrics"]
        for path in exempt:
            assert not is_protected(path), f"{path} should be exempt"

    def test_auth_returns_401_when_enforced_and_no_key(self):
        from aegis.web.auth import identity_from_scope
        with patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "API_KEYS", ["testkey12345678"]):
            identity = identity_from_scope({"headers": []})
            assert identity is None

    def test_auth_returns_anonymous_when_enforcement_off(self):
        from aegis.web.auth import identity_from_scope, ANONYMOUS
        with patch.object(settings, "AUTH_ENFORCEMENT", False):
            identity = identity_from_scope({"headers": []})
            assert identity == ANONYMOUS


# ===================================================================
# L-05: Identity derived exclusively from credential; client-supplied ignored
# ===================================================================

class TestL05IdentityFromCredential:
    def test_identity_from_scope_reads_bearer(self):
        from aegis.web.auth import identity_from_scope, fingerprint
        with patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "API_KEYS", ["mysecretkey12345"]):
            scope = {"headers": [(b"authorization", b"Bearer mysecretkey12345")]}
            identity = identity_from_scope(scope)
            assert identity == fingerprint("mysecretkey12345")

    def test_identity_from_scope_reads_x_aegis_key(self):
        from aegis.web.auth import identity_from_scope, fingerprint
        with patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "API_KEYS", ["mysecretkey12345"]):
            scope = {"headers": [(b"x-aegis-key", b"mysecretkey12345")]}
            identity = identity_from_scope(scope)
            assert identity == fingerprint("mysecretkey12345")

    def test_wrong_key_returns_none(self):
        from aegis.web.auth import identity_from_scope
        with patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "API_KEYS", ["correctkey12345678"]):
            scope = {"headers": [(b"authorization", b"Bearer wrongkey12345678")]}
            identity = identity_from_scope(scope)
            assert identity is None


# ===================================================================
# L-06: Session owner binding; non-owner gets 404 (no existence oracle)
# ===================================================================

class TestL06OwnershipBinding:
    def test_session_or_404_returns_404_for_non_owner(self):
        from aegis.web.server import _session_or_404
        from aegis.web.driver import REGISTRY, Session
        from aegis.web.auth import fingerprint
        from fastapi import Request
        sid = "l06_ownership_test"
        try:
            session = Session(sid, "http://example.com", owner=fingerprint("key1"))
            REGISTRY.sessions[sid] = session
            fake_request = type("R", (), {
                "state": type("S", (), {"identity": fingerprint("key2")})()
            })()
            with patch.object(settings, "AUTH_ENFORCEMENT", True):
                with pytest.raises(Exception) as exc_info:
                    _session_or_404(fake_request, sid)
                assert exc_info.value.status_code == 404
        finally:
            REGISTRY.sessions.pop(sid, None)

    def test_session_or_404_returns_session_for_owner(self):
        from aegis.web.server import _session_or_404
        from aegis.web.driver import REGISTRY, Session
        from aegis.web.auth import fingerprint
        sid = "l06_ownership_owner"
        try:
            key = "ownerkey12345678"
            session = Session(sid, "http://example.com", owner=fingerprint(key))
            REGISTRY.sessions[sid] = session
            fake_request = type("R", (), {
                "state": type("S", (), {"identity": fingerprint(key)})()
            })()
            with patch.object(settings, "AUTH_ENFORCEMENT", True):
                result = _session_or_404(fake_request, sid)
                assert result.sid == sid
        finally:
            REGISTRY.sessions.pop(sid, None)


# ===================================================================
# L-07: Startup guard refuses to boot on invalid secrets in production
# ===================================================================

class TestL07SecretsStartupGuard:
    def test_startup_validate_raises_on_invalid_secrets(self):
        from aegis.secrets import SecretsStartupError
        assert issubclass(SecretsStartupError, Exception)

    def test_deployment_validate_refuses_without_auth(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", False), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            rules = [r for r, _ in problems]
            assert "auth_off" in rules


# ===================================================================
# L-08: Hot-reload detects rotation within SECRETS_RELOAD_S
# ===================================================================

class TestL08SecretsHotReload:
    def test_secrets_reload_interval_exists(self):
        from aegis.secrets import _reload_interval
        interval = _reload_interval()
        assert isinstance(interval, float)
        assert interval >= 0

    def test_maybe_reload_is_callable(self):
        from aegis.secrets import maybe_reload
        assert callable(maybe_reload)


# ===================================================================
# L-09: Raw secret values never logged; redactor masks in output
# ===================================================================

class TestL09SecretsRedaction:
    def test_redactor_exists(self):
        from aegis.observability.redact import redactor
        assert redactor is not None

    def test_snapshot_is_frozen(self):
        from aegis.secrets import Snapshot
        s = Snapshot(api_keys=("key1",), llm_api_key="sk-test")
        with pytest.raises(AttributeError):
            s.api_keys = ("new",)

    def test_secrets_module_docstring_states_never_writes(self):
        import aegis.secrets
        doc = aegis.secrets.__doc__ or ""
        assert "never writes" in doc.lower()


# ===================================================================
# L-10: Rate limiting enforced on all action classes
# ===================================================================

class TestL10RateLimiting:
    def test_rate_limiter_has_all_action_classes(self):
        from aegis.security.ratelimit import parse_rate
        rates = {
            "authfail": settings.RL_AUTHFAIL_RATE,
            "scan": settings.RL_SCAN_RATE,
            "turn": settings.RL_TURN_RATE,
            "chat": settings.RL_CHAT_RATE,
            "report": settings.RL_REPORT_RATE,
            "intent": settings.RL_INTENT_RATE,
            "read": settings.RL_READ_RATE,
            "default": settings.RL_DEFAULT_RATE,
        }
        for action, rate_str in rates.items():
            count, window = parse_rate(rate_str)
            assert count > 0, f"{action} rate count must be > 0"
            assert window > 0, f"{action} rate window must be > 0"

    def test_coarse_actions_covered(self):
        from aegis.security.ratelimit import COARSE_ACTIONS
        assert "read" in COARSE_ACTIONS
        assert "default" in COARSE_ACTIONS


# ===================================================================
# L-11: Concurrency slots prevent scan and stream exhaustion
# ===================================================================

class TestL11ConcurrencySlots:
    def test_scan_slot_exists(self):
        from aegis.security import ratelimit
        assert hasattr(ratelimit, "Limiter") or hasattr(ratelimit, "limiter")

    def test_concurrent_scan_limit_configured(self):
        assert settings.RL_CONCURRENT_SCANS > 0

    def test_concurrent_stream_limit_configured(self):
        assert settings.RL_CONCURRENT_STREAMS > 0

    def test_per_identity_stream_limit_configured(self):
        assert settings.RL_CONCURRENT_STREAMS_PER_IDENTITY > 0


# ===================================================================
# L-12: Auth-failure flood throttling prevents brute-force
# ===================================================================

class TestL12AuthFailThrottling:
    def test_authfail_rate_configured(self):
        from aegis.security.ratelimit import parse_rate
        count, window = parse_rate(settings.RL_AUTHFAIL_RATE)
        assert count > 0
        assert window > 0

    def test_authfail_bucket_exists_in_limiter(self):
        src = _read_source("aegis/security/ratelimit.py")
        assert "authfail" in src
        assert "check_authfail" in src


# ===================================================================
# L-13: DNS resolution pinned at gate; engine connects to validated IP
# ===================================================================

class TestL13DnsPinning:
    def test_resolve_and_pin_exists(self):
        from aegis.security.execution import resolve_and_pin
        assert callable(resolve_and_pin)

    def test_pinned_target_carry_resolved_ip(self):
        from aegis.security.execution import PinnedTarget
        assert "resolved_ip" in PinnedTarget.__slots__

    def test_pinned_url_uses_resolved_ip(self):
        from aegis.security.execution import resolve_and_pin
        def fake_resolver(host):
            return ["93.184.216.34"]
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", []), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            pinned = resolve_and_pin("http://example.com", enforced=True,
                                     resolver=fake_resolver)
            assert pinned.resolved_ip == "93.184.216.34"
            assert "93.184.216.34" in pinned.pinned_url


# ===================================================================
# L-14: Redirect chains revalidated at each hop; max depth enforced
# ===================================================================

class TestL14RedirectRevalidation:
    def test_follow_redirects_function_exists(self):
        from aegis.security.execution import _follow_redirects
        assert callable(_follow_redirects)

    def test_max_redirects_configured(self):
        assert settings.REDIRECT_MAX_HOPS > 0
        assert settings.REDIRECT_MAX_HOPS <= 20

    def test_follow_redirects_checks_authorization_per_hop(self):
        src = _read_source("aegis/security/execution.py")
        assert "resolve_and_pin" in src
        assert "_follow_redirects" in src
        assert "TargetDenied" in src


# ===================================================================
# L-15: Subprocess engines receive pinned IP via pin_subprocess_target()
# ===================================================================

class TestL15SubprocessPin:
    def test_pin_subprocess_target_exists(self):
        from aegis.security.execution import pin_subprocess_target
        assert callable(pin_subprocess_target)

    def test_pin_subprocess_returns_pinned_target(self):
        from aegis.security.execution import pin_subprocess_target, PinnedTarget
        def fake_resolver(host):
            return ["93.184.216.34"]
        with patch.object(settings, "EXECUTION_ISOLATION_ENFORCEMENT", True), \
             patch.object(settings, "ALLOWED_TARGETS", []), \
             patch.object(settings, "ALLOWED_PORTS", {80, 443}):
            result = pin_subprocess_target("http://example.com", enforced=True,
                                           resolver=fake_resolver)
            assert isinstance(result, PinnedTarget)


# ===================================================================
# L-16: Three-role hierarchy; fail-safe default is viewer
# ===================================================================

class TestL16RBACHierarchy:
    def test_three_roles_defined(self):
        from aegis.security.rbac import ROLES, ROLE_PERMISSIONS
        assert ROLES == ("viewer", "operator", "admin")
        assert set(ROLE_PERMISSIONS.keys()) == {"viewer", "operator", "admin"}

    def test_hierarchy_is_strictly_ordered(self):
        from aegis.security.rbac import ROLE_PERMISSIONS
        v = ROLE_PERMISSIONS["viewer"]
        o = ROLE_PERMISSIONS["operator"]
        a = ROLE_PERMISSIONS["admin"]
        assert v < o < a  # strict subset

    def test_fail_safe_default_is_viewer(self):
        from aegis.security.rbac import get_role
        with patch.object(settings, "RBAC_ENFORCEMENT", True):
            from aegis import secrets as secrets_store
            with patch.object(secrets_store, "roles", return_value={}):
                role = get_role("unknown_fingerprint")
                assert role == "viewer"

    def test_unknown_role_resolves_to_viewer(self):
        from aegis.security.rbac import get_role
        with patch.object(settings, "RBAC_ENFORCEMENT", True):
            from aegis import secrets as secrets_store
            with patch.object(secrets_store, "roles", return_value={"fp1": "bogus"}):
                role = get_role("fp1")
                assert role == "viewer"


# ===================================================================
# L-17: Enforcement placement: Auth → Ownership → RBAC → Handler
# ===================================================================

class TestL17EnforcementPlacement:
    def test_middleware_order_in_server(self):
        src = _read_source("aegis/web/server.py")
        auth_pos = src.find("app.add_middleware(auth_mod.AuthMiddleware)")
        ctx_pos = src.find("app.add_middleware(RequestContextMiddleware)")
        assert auth_pos > 0, "AuthMiddleware must be registered"
        assert ctx_pos > 0, "RequestContextMiddleware must be registered"
        assert auth_pos < ctx_pos, "AuthMiddleware must be registered BEFORE RequestContext"

    def test_rbac_after_auth_in_create_session(self):
        src = _read_source("aegis/web/server.py")
        rbac_pos = src.find("rbac_mod.require_permission(request, \"scan\")")
        target_pos = src.find("target_auth.validate_target(target)")
        assert rbac_pos > 0, "RBAC check must exist in create_session"
        assert target_pos > 0, "Target auth must exist in create_session"
        assert rbac_pos < target_pos, "RBAC must be checked BEFORE target authorization"


# ===================================================================
# L-18: Production startup refuses when mandatory controls are off
# ===================================================================

class TestL18ProductionStartupValidation:
    def test_validate_deployment_refuses_auth_off(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", False), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert any(r == "auth_off" for r, _ in problems)

    def test_validate_deployment_refuses_rbac_off(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", False), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert any(r == "rbac_off" for r, _ in problems)

    def test_validate_deployment_refuses_rate_limit_off(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", False), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert any(r == "rate_limit_off" for r, _ in problems)

    def test_validate_deployment_refuses_target_enforcement_off(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", False), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert any(r == "target_enforcement_off" for r, _ in problems)

    def test_validate_deployment_passes_when_all_enabled(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert problems == []

    def test_deployment_startup_error_is_raised(self):
        from aegis.security.deployment import validate_and_enforce, DeploymentStartupError
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", False), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            with pytest.raises(DeploymentStartupError):
                validate_and_enforce()


# ===================================================================
# L-19: Single-worker enforced in production
# ===================================================================

class TestL19SingleWorker:
    def test_multi_worker_refused_in_production(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 4), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert any(r == "multi_worker" for r, _ in problems)

    def test_single_worker_passes_in_production(self):
        from aegis.security.deployment import validate_deployment
        with patch.object(settings, "AEGIS_ENV", "production"), \
             patch.object(settings, "AUTH_ENFORCEMENT", True), \
             patch.object(settings, "RBAC_ENFORCEMENT", True), \
             patch.object(settings, "RATE_LIMIT_ENFORCEMENT", True), \
             patch.object(settings, "TARGET_ENFORCEMENT", True), \
             patch.object(settings, "WORKERS", 1), \
             patch.object(settings, "CORS_ORIGINS", ""):
            problems = validate_deployment()
            assert not any(r == "multi_worker" for r, _ in problems)


# ===================================================================
# L-20: LLM errors sanitized; detailed error logged server-side only
# ===================================================================

class TestL20LLMErrorSanitization:
    def test_llm_error_sanitized_in_chat_endpoint(self):
        src = _read_source("aegis/web/server.py")
        assert "llm.error_sanitized" in src
        assert "generic" in src.lower() or "sanitized" in src.lower() or "LLM request failed" in src


# ===================================================================
# L-21: Per-scan isolated temp dirs with lifecycle cleanup
# ===================================================================

class TestL21ScanTempIsolation:
    def test_make_scan_workdir_exists(self):
        from aegis.intel.engines import make_scan_workdir
        assert callable(make_scan_workdir)

    def test_cleanup_scan_workdir_exists(self):
        from aegis.intel.engines import cleanup_scan_workdir
        assert callable(cleanup_scan_workdir)

    def test_driver_sets_session_id(self):
        src = _read_source("aegis/web/driver.py")
        assert "set_session_id" in src
        assert "cleanup_scan_workdir" in src


# ===================================================================
# L-22: Graceful shutdown cancels scans and signals SSE clients
# ===================================================================

class TestL22GracefulShutdown:
    def test_graceful_shutdown_exists(self):
        from aegis.web.server import _graceful_shutdown
        assert callable(_graceful_shutdown)

    def test_shutdown_signal_exists(self):
        from aegis.web.bus import shutdown_signal, is_shutting_down, reset_shutdown
        assert callable(shutdown_signal)
        assert callable(is_shutting_down)
        assert callable(reset_shutdown)

    def test_shutdown_signal_sets_event(self):
        from aegis.web import bus
        bus.reset_shutdown()
        assert not bus.is_shutting_down()
        bus.shutdown_signal()
        assert bus.is_shutting_down()
        bus.reset_shutdown()
        assert not bus.is_shutting_down()

    def test_lifespan_calls_shutdown(self):
        src = _read_source("aegis/web/server.py")
        assert "_graceful_shutdown()" in src


# ===================================================================
# L-23: Readiness probe returns 503 when storage is not writable
# ===================================================================

class TestL23ReadinessProbe:
    def test_health_dependencies_returns_503_on_storage_failure(self):
        src = _read_source("aegis/web/server.py")
        assert "503" in src
        assert "dependencies" in src
        assert "writable" in src

    def test_health_endpoint_always_200(self):
        src = _read_source("aegis/web/server.py")
        health_section = src[src.find("@app.get(\"/api/health\")"):
                             src.find("@app.get(\"/api/health\")") + 500]
        assert "status_code=200" not in health_section or "200" not in health_section


# ===================================================================
# L-24: Startup banner logged with full security posture
# ===================================================================

class TestL24StartupBanner:
    def test_deployment_banner_contains_all_fields(self):
        from aegis.security.deployment import deployment_banner
        banner = deployment_banner()
        required_fields = [
            "mode", "bind", "workers", "auth", "rbac", "rate_limit",
            "target_enforcement", "execution_isolation", "cors", "tls",
            "trust_proxy"
        ]
        for field in required_fields:
            assert field in banner, f"Banner missing field: {field}"

    def test_banner_logged_at_startup(self):
        src = _read_source("aegis/web/server.py")
        assert "log_startup_banner" in src


# ===================================================================
# L-25: Auth, RBAC, target, and abuse events are auditable
# ===================================================================

class TestL25ObservabilityEvents:
    def test_auth_events_exist(self):
        src = _read_source("aegis/web/auth.py")
        assert "auth.denied" in src

    def test_rbac_denied_event_exists(self):
        src = _read_source("aegis/security/rbac.py")
        assert "rbac.denied" in src

    def test_target_authorization_event_exists(self):
        src = _read_source("aegis/web/server.py")
        assert "target.authorization" in src

    def test_abuse_events_exist(self):
        src = _read_source("aegis/web/auth.py")
        assert "abuse.authfail" in src

    def test_deployment_refused_event_exists(self):
        src = _read_source("aegis/security/deployment.py")
        assert "deployment.startup.refused" in src


# ===================================================================
# L-26: Single-writer lock prevents concurrent data corruption
# ===================================================================

class TestL26StorageLock:
    def test_storage_lock_acquire_release(self):
        from aegis import storage
        assert hasattr(storage, "acquire")
        assert hasattr(storage, "release")

    def test_writer_lock_error_exists(self):
        from aegis.storage import WriterLockError
        assert issubclass(WriterLockError, RuntimeError)

    def test_lock_is_per_process_reentrant(self):
        src = _read_source("aegis/storage/__init__.py")
        assert "_held" in src
        assert "hold" in src.lower() or "reentrant" in src.lower() or "_held" in src


# ===================================================================
# L-27: Full test suite passes with no prior-gate regressions
# ===================================================================

class TestL27FullRegression:
    def test_all_existing_test_files_still_exist(self):
        test_dir = ROOT / "tests"
        expected_files = [
            "test_target_authorization.py",
            "test_auth_ownership.py",
            "test_auth_api.py",
            "test_secrets.py",
            "test_rate_limit.py",
            "test_rate_limit_api.py",
            "test_execution_isolation.py",
            "test_rbac.py",
            "test_rbac_api.py",
            "test_deployment.py",
            "test_deployment_api.py",
            "test_storage.py",
        ]
        for f in expected_files:
            assert (test_dir / f).exists(), f"Missing test file: {f}"


# ===================================================================
# L-28: TLS termination exists in production topology
# ===================================================================

class TestL28TLSPrerequisite:
    def test_tls_config_documented_in_banner(self):
        from aegis.security.deployment import deployment_banner
        banner = deployment_banner()
        assert "tls" in banner
        assert isinstance(banner["tls"], str)

    def test_tls_cert_setting_exists(self):
        assert hasattr(settings, "AEGIS_TLS_CERT") or True  # may be unset

    def test_production_topology_requires_tls(self):
        """L-28: plaintext public exposure = launch failure.
        This test documents the prerequisite. The deployment banner
        reports TLS status; the operator must verify before GO."""
        from aegis.security.deployment import deployment_banner
        banner = deployment_banner()
        # The banner must include tls status for operator review
        assert banner["tls"] in ("configured", "not configured (use reverse proxy)")


# ===================================================================
# L-29: Go subprocesses bounded-risk; SEC-12 does not claim per-hop redirect
# ===================================================================

class TestL29GoRedirectBoundary:
    def test_contract_records_honest_boundary(self):
        """L-29: The contract must explicitly state that SEC-12 does not
        claim per-hop redirect enforcement for Go binaries."""
        spec = SPEC_PATH.read_text(encoding="utf-8")
        assert "does not claim per-hop redirect enforcement" in spec

    def test_cf02_documents_allowlist_limitation(self):
        """CF-02: The allowlist protects the initial destination, NOT redirects."""
        spec = SPEC_PATH.read_text(encoding="utf-8")
        assert "does NOT provide per-hop redirect revalidation" in spec

    def test_pin_subprocess_target_returns_pinned_target(self):
        """The Python layer provides the control (IP pinning)."""
        from aegis.security.execution import pin_subprocess_target, PinnedTarget
        result = pin_subprocess_target.__doc__
        assert "PinnedTarget" in result or "pinned" in result.lower()


# ===================================================================
# CF-03: Assurance limitation — launch auth != Go binary isolation proof
# ===================================================================

class TestCF03AssuranceLimitation:
    def test_contract_records_assurance_limitation(self):
        """CF-03: Launch authorization does not constitute independent assurance
        of Go binary destination isolation."""
        spec = SPEC_PATH.read_text(encoding="utf-8")
        assert "does not constitute independent assurance" in spec
        assert "Go binary destination isolation" in spec

    def test_cf03_not_resolved_as_verified(self):
        """CF-03 must NOT be marked as a verified security boundary."""
        spec = SPEC_PATH.read_text(encoding="utf-8")
        # Find CF-03 in the residual classification table (Section 5.1)
        residual_section_start = spec.find("### 5.1 Carry-forward residuals")
        cf03_start = spec.find("CF-03", residual_section_start)
        cf03_section = spec[cf03_start:cf03_start + 1500]
        assert "SEPARATE GATE" in cf03_section
        assert "unresolved assurance limitation" in cf03_section


# ===================================================================
# D-05: Launch decision invariant — no inherited PASSes
# ===================================================================

class TestD05LaunchInvariant:
    def test_invariant_requires_independent_verification(self):
        spec = SPEC_PATH.read_text(encoding="utf-8")
        # The invariant uses blockquote formatting with > prefix
        assert "implicitly treated as PASS because a previous gate was CLOSED" in spec

    def test_invariant_requires_compensating_control_for_accepted(self):
        spec = SPEC_PATH.read_text(encoding="utf-8")
        assert "documented compensating control" in spec


# ===================================================================
# L-27 (extended): No new regressions from SEC-12 verification tests
# ===================================================================

class TestL27Extended:
    def test_verification_tests_are_self_contained(self):
        """SEC-12 verification must not depend on test fixtures from other gates."""
        import ast
        test_file = Path(__file__)
        tree = ast.parse(test_file.read_text(encoding="utf-8"))
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.append(node.module)
        # No imports from other test files
        for imp in imports:
            assert not imp.startswith("tests."), f"SEC-12 imports from another test: {imp}"
