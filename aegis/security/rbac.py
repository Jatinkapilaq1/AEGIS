"""PR-SEC-06 RBAC / authorization roles (docs/specs/rbac_contract_v1.md).

Role-based access control layered on top of SEC-02 identity + ownership.
Three hierarchical roles: viewer → operator → admin. Enforcement is opt-in via
AEGIS_RBAC; production forces it on. When off, all permissions granted (Apple Rule).

Roles are declared in the secrets file, keyed by API key fingerprint. Unlisted keys
default to viewer (least privilege). Unknown role values resolve to viewer (fail-safe,
never escalate). Admin must always be explicit.

Enforcement placement: Auth (401) → Ownership (404) → RBAC (403) → Handler.
"""
from starlette.requests import Request
from starlette.exceptions import HTTPException

from config import settings
from aegis import secrets as secrets_store
from aegis.observability import log as log_mod

ROLES = ("viewer", "operator", "admin")

ROLE_PERMISSIONS = {
    "viewer":   frozenset({"read"}),
    "operator": frozenset({"read", "scan", "report"}),
    "admin":    frozenset({"read", "scan", "report", "admin"}),
}


def get_role(fingerprint):
    """Look up role for a fingerprint from the current secrets snapshot.

    Returns 'viewer' when not listed or when role value is unknown (fail-safe).
    When RBAC enforcement is off, returns 'admin' (Apple Rule: all permissions)."""
    if not settings.RBAC_ENFORCEMENT:
        return "admin"
    roles = secrets_store.roles()
    role = roles.get(fingerprint, "")
    if role not in ROLE_PERMISSIONS:
        return "viewer"
    return role


def has_permission(fingerprint, permission):
    """Check if the identity's role includes the permission.

    When RBAC is off, always returns True (Apple Rule)."""
    if not settings.RBAC_ENFORCEMENT:
        return True
    role = get_role(fingerprint)
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_permission(request, permission):
    """FastAPI-compatible check: raises HTTPException 403 if permission not held.

    No-op when RBAC is off. Reads identity from request state (set by AuthMiddleware)."""
    if not settings.RBAC_ENFORCEMENT:
        return
    try:
        identity = getattr(request.state, "identity", None) or "anonymous"
    except Exception:
        identity = "anonymous"
    if has_permission(identity, permission):
        return
    role = get_role(identity)
    log_mod.emit(
        "aegis.security.rbac",
        "rbac.denied",
        "authorization denied",
        fields={
            "identity": identity,
            "role": role,
            "required": permission,
            "path": request.url.path,
        },
    )
    raise HTTPException(
        status_code=403,
        detail=f"Forbidden: requires '{permission}' permission",
    )


def validate_roles(roles, *, production):
    """Validate the roles dict from a secrets snapshot.

    Returns a list of (rule, message) problems. Production refuses on any problem;
    development warns + applies. Unknown role names are problems; unknown fingerprints
    are not (they will resolve to viewer at runtime)."""
    problems = []
    if not isinstance(roles, dict):
        if roles:
            problems.append(("roles_not_dict", "roles must be a JSON object"))
        return problems
    for fp, role in roles.items():
        if role not in ROLES:
            problems.append(
                ("unknown_role", f"unknown role '{role}' for fingerprint {fp[:8]}...")
            )
    return problems
