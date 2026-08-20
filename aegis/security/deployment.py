"""PR-SEC-08 deployment hardening (docs/specs/deployment_hardening_contract_v1.md).

Production startup validation (D-03): fail-closed checks that refuse to boot when
mandatory security controls are disabled. All checks are no-ops in development mode
(Apple Rule).

This module is imported by the lifespan (_lifespan) after logging is wired, so
refusals are audited. It raises DeploymentStartupError (process refuses to bind)
when the configuration is unsafe.
"""
from config import settings
from aegis.observability import get_logger

_log = get_logger(__name__)


class DeploymentStartupError(Exception):
    """Production startup guard refusal (D-03). Message names rules, never values."""


def _is_production():
    return getattr(settings, "AEGIS_ENV", "development") == "production"


def validate_deployment():
    """Validate all deployment-critical settings for production mode.

    Returns a list of (rule, message) problems. In production, any refuse-level
    problem means the server must not start. In development, this is a no-op
    (returns empty list).

    Fail-closed (D-03): authentication, RBAC, rate limiting, and target
    authorization MUST all be enabled in production. No warning-only fallback.
    """
    if not _is_production():
        return []

    problems = []

    # D-01: Single-worker enforcement
    if settings.WORKERS > 1:
        problems.append((
            "multi_worker",
            f"AEGIS_WORKERS={settings.WORKERS} but production requires single-worker "
            f"(set AEGIS_WORKERS=1 or omit). Multi-worker horizontal scaling is a "
            f"future architectural decision."
        ))

    # D-03: Mandatory security controls
    if not settings.AUTH_ENFORCEMENT:
        problems.append((
            "auth_off",
            "authentication is disabled in production (set AEGIS_AUTH=on or "
            "AEGIS_ENV=production with AEGIS_API_KEYS configured)"
        ))

    if not settings.RBAC_ENFORCEMENT:
        problems.append((
            "rbac_off",
            "RBAC is disabled in production (set AEGIS_RBAC=on). "
            "Role-based access control is mandatory in production."
        ))

    if not settings.RATE_LIMIT_ENFORCEMENT:
        problems.append((
            "rate_limit_off",
            "rate limiting is disabled in production (set AEGIS_RATE_LIMIT=on). "
            "Abuse protection is mandatory in production."
        ))

    if not settings.TARGET_ENFORCEMENT:
        problems.append((
            "target_enforcement_off",
            "target authorization enforcement is disabled in production "
            "(set AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=on). "
            "Target authorization is mandatory in production."
        ))

    # D-06: CORS validation — production refuses wildcard
    cors_raw = getattr(settings, "CORS_ORIGINS", "")
    if cors_raw == "*":
        problems.append((
            "cors_wildcard",
            "CORS origins set to wildcard (*) in production. "
            "This allows any website to make cross-origin requests. "
            "Set AEGIS_CORS_ORIGINS to specific origins or unset it."
        ))

    # DVWA default credentials warning (not refuse-level, but logged)
    if (settings.DVWA_USER, settings.DVWA_PASS) == ("admin", "password"):
        _log.warning("deployment.dvwa_defaults",
                     "DVWA credentials are the known defaults",
                     {"rule": "dvwa_default_creds"})

    return problems


def validate_and_enforce():
    """Validate deployment settings and raise on any refuse-level problem.

    Called from the lifespan after logging is wired. In production, raises
    DeploymentStartupError with all rule names so the refusal is audited.
    In development, this is a no-op (Apple Rule).
    """
    problems = validate_deployment()
    if problems:
        rules = [rule for rule, _ in problems]
        messages = [msg for _, msg in problems]
        _log.error("deployment.startup.refused",
                   "deployment startup validation refused",
                   {"rules": rules, "mode": "production"})
        raise DeploymentStartupError(
            f"production startup refused ({len(problems)} rules): "
            + "; ".join(messages)
        )


def deployment_banner():
    """Return a structured banner dict showing the deployment mode and security posture.

    Logged at startup (D-11) for operator visibility. The banner is identical in
    development and production except for the mode flag and enforcement indicators.
    """
    production = _is_production()
    auth_keys = len(settings.API_KEYS)
    mode = "PRODUCTION" if production else "DEVELOPMENT"

    cors = getattr(settings, "CORS_ORIGINS", "")
    if not cors:
        cors_desc = "not configured"
    elif cors == "*":
        cors_desc = "wildcard (DEVELOPMENT ONLY)"
    else:
        cors_desc = cors

    tls_configured = bool(getattr(settings, "AEGIS_TLS_CERT", ""))

    return {
        "mode": mode,
        "bind": f"{settings.BIND_HOST}:{settings.BIND_PORT}",
        "workers": settings.WORKERS,
        "auth": f"{'enforced' if settings.AUTH_ENFORCEMENT else 'off'} ({auth_keys} keys)",
        "rbac": f"{'enforced' if settings.RBAC_ENFORCEMENT else 'off'}",
        "rate_limit": f"{'enforced' if settings.RATE_LIMIT_ENFORCEMENT else 'off'}",
        "target_enforcement": f"{'enforced' if settings.TARGET_ENFORCEMENT else 'off'}",
        "execution_isolation": f"{'enforced' if settings.EXECUTION_ISOLATION_ENFORCEMENT else 'off'}",
        "cors": cors_desc,
        "tls": "configured" if tls_configured else "not configured (use reverse proxy)",
        "trust_proxy": settings.TRUST_PROXY_HEADERS,
        "trust_proxy_count": settings.TRUST_PROXY_COUNT if settings.TRUST_PROXY_HEADERS else 0,
    }


def log_startup_banner():
    """Log the deployment-mode banner (D-11) as a structured record."""
    banner = deployment_banner()
    _log.info("deployment.banner", "deployment startup banner", banner)
