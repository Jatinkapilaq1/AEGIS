"""PR-SEC-06 RBAC — unit + adversarial tests (contract §8.1).

Tests role hierarchy, permission sets, get_role, has_permission, require_permission,
Apple Rule, malformed-role fail-safe, and the secrets store roles integration.
"""
import pytest
from unittest.mock import patch, MagicMock

from config import settings
from aegis.security import rbac
from aegis import secrets as secrets_store


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _rbac_off():
    """Apple Rule: RBAC off for all unit tests unless overridden."""
    with patch.object(settings, "RBAC_ENFORCEMENT", False):
        yield


@pytest.fixture
def rbac_on():
    """Enable RBAC enforcement for a specific test."""
    with patch.object(settings, "RBAC_ENFORCEMENT", True):
        yield


# ---------------------------------------------------------------------------
# R-01: Role hierarchy
# ---------------------------------------------------------------------------

class TestRoleHierarchy:
    def test_viewer_has_read(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_v": "viewer"}
            assert rbac.has_permission("fp_v", "read") is True

    def test_viewer_lacks_scan(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_v": "viewer"}
            assert rbac.has_permission("fp_v", "scan") is False

    def test_viewer_lacks_report(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_v": "viewer"}
            assert rbac.has_permission("fp_v", "report") is False

    def test_viewer_lacks_admin(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_v": "viewer"}
            assert rbac.has_permission("fp_v", "admin") is False

    def test_operator_has_read_scan_report(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_o": "operator"}
            assert rbac.has_permission("fp_o", "read") is True
            assert rbac.has_permission("fp_o", "scan") is True
            assert rbac.has_permission("fp_o", "report") is True

    def test_operator_lacks_admin(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_o": "operator"}
            assert rbac.has_permission("fp_o", "admin") is False

    def test_admin_has_all(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_a": "admin"}
            for perm in ("read", "scan", "report", "admin"):
                assert rbac.has_permission("fp_a", perm) is True


# ---------------------------------------------------------------------------
# R-07: Default role for unlisted keys
# ---------------------------------------------------------------------------

class TestDefaultRole:
    def test_unlisted_key_gets_viewer(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {}
            assert rbac.get_role("fp_unknown") == "viewer"

    def test_unlisted_key_has_read(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {}
            assert rbac.has_permission("fp_unknown", "read") is True

    def test_unlisted_key_lacks_scan(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {}
            assert rbac.has_permission("fp_unknown", "scan") is False


# ---------------------------------------------------------------------------
# R-11: Malformed-role fail-safe
# ---------------------------------------------------------------------------

class TestMalformedRoleFailSafe:
    def test_unknown_role_resolves_to_viewer(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_x": "superadmin"}
            assert rbac.get_role("fp_x") == "viewer"

    def test_unknown_role_has_read_only(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_x": "superadmin"}
            assert rbac.has_permission("fp_x", "read") is True
            assert rbac.has_permission("fp_x", "scan") is False
            assert rbac.has_permission("fp_x", "admin") is False

    def test_empty_role_resolves_to_viewer(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_x": ""}
            assert rbac.get_role("fp_x") == "viewer"

    def test_none_like_role_resolves_to_viewer(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_x": 123}
            assert rbac.get_role("fp_x") == "viewer"


# ---------------------------------------------------------------------------
# R-09: Apple Rule
# ---------------------------------------------------------------------------

class TestAppleRule:
    def test_rbac_off_has_permission_always_true(self):
        """When RBAC is off, all permissions granted."""
        for perm in ("read", "scan", "report", "admin"):
            assert rbac.has_permission("any_fingerprint", perm) is True

    def test_rbac_off_get_role_returns_admin(self):
        assert rbac.get_role("any_fingerprint") == "admin"


# ---------------------------------------------------------------------------
# R-05: require_permission
# ---------------------------------------------------------------------------

class TestRequirePermission:
    def test_noop_when_rbac_off(self):
        """require_permission is a no-op when RBAC is off."""
        request = MagicMock()
        request.state.identity = "anonymous"
        # Should not raise
        rbac.require_permission(request, "scan")

    def test_raises_403_when_permission_denied(self, rbac_on):
        from starlette.exceptions import HTTPException
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {}
            request = MagicMock()
            request.state.identity = "fp_viewer"
            request.url.path = "/api/sessions"
            with pytest.raises(HTTPException) as exc_info:
                rbac.require_permission(request, "scan")
            assert exc_info.value.status_code == 403
            assert "scan" in exc_info.value.detail

    def test_noop_when_permission_held(self, rbac_on):
        with patch("aegis.security.rbac.secrets_store") as mock:
            mock.roles.return_value = {"fp_op": "operator"}
            request = MagicMock()
            request.state.identity = "fp_op"
            request.url.path = "/api/sessions"
            # Should not raise
            rbac.require_permission(request, "scan")


# ---------------------------------------------------------------------------
# Secrets store integration
# ---------------------------------------------------------------------------

class TestSecretsStoreRoles:
    def test_roles_accessor_empty_when_unconfigured(self):
        secrets_store.reset_for_tests()
        assert secrets_store.roles() == {}

    def test_snapshot_default_roles_empty(self):
        snap = secrets_store.Snapshot(api_keys=("key1",))
        assert snap.roles == {}

    def test_validate_roles_unknown_name(self):
        from aegis.security.rbac import validate_roles
        problems = validate_roles({"fp1": "superadmin"}, production=False)
        assert any(p[0] == "unknown_role" for p in problems)

    def test_validate_roles_valid(self):
        from aegis.security.rbac import validate_roles
        problems = validate_roles({"fp1": "admin", "fp2": "viewer"}, production=False)
        assert problems == []

    def test_validate_roles_empty_is_ok(self):
        from aegis.security.rbac import validate_roles
        assert validate_roles({}, production=False) == []
        assert validate_roles(None, production=False) == []
