"""PR-SEC-03 secrets / rotation store (docs/specs/secrets_rotation_contract_v1.md).

Single runtime source of truth for secret VALUES. Consumers (web auth, reasoning/llm,
agent deepscan) read from here instead of import-time `config.settings` attributes, so a
hot reload is atomic: every request sees one immutable Snapshot.

Source hierarchy (§4.2): when `AEGIS_SECRETS_FILE` is configured, each field present in the
file wins and absent fields fall back to env/.env values; when unset, the store is
env-only and byte-identical to PR-SEC-02 (Apple Rule). AEGIS never writes to the file and
never persists or logs a raw secret value.

Validation (§5) is tiered: development reloads warn + apply + audit `secrets.invalid`;
production refuses to apply and `startup_validate` refuses to boot on any refuse-level
rule. Rotation/revocation (§6) is operator-expressed via the key list diffed by
fingerprint (sha256[:16], identical to aegis.web.auth.fingerprint).
"""
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from config import settings
from aegis.observability import log as log_mod
from aegis.observability.redact import redactor

# Known-placeholder defaults (not real secrets): never registered for masking — an
# operator's real credentials are, and production refuses these defaults (§5).
_KNOWN_PLACEHOLDERS = frozenset({"admin", "password"})
_MIN_MASKABLE_LEN = 6


class SecretsStartupError(Exception):
    """Production startup guard refusal (PR-SEC-03 §5.4). Message names rules, never
    values."""


class _FileLoadError(Exception):
    """Unreadable/invalid secrets file content (JSON, shape, types)."""


@dataclass(frozen=True)
class Snapshot:
    """Immutable resolved secret set. `api_keys` is the deduped ordered tuple."""

    api_keys: tuple = ()
    llm_api_key: str = ""
    dvwa_user: str = ""
    dvwa_pass: str = ""
    roles: dict = None

    def __post_init__(self):
        if self.roles is None:
            object.__setattr__(self, "roles", {})


def _fingerprint(key):
    """Must stay byte-identical to aegis.web.auth.fingerprint (sha256 hex[:16])."""
    return hashlib.sha256((key or "").encode("utf-8")).hexdigest()[:16]


def _secrets_file_path():
    raw = getattr(settings, "SECRETS_FILE", None)
    if not raw:
        return None
    path = Path(str(raw)).expanduser()
    if not path.is_absolute():
        path = settings.ROOT / path
    return path


def _reload_interval():
    raw = getattr(settings, "SECRETS_RELOAD_S", None)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 2.0
    return value if value >= 0 else 2.0


def _is_production():
    return getattr(settings, "AEGIS_ENV", "development") == "production"


def _env_snapshot():
    return Snapshot(api_keys=tuple(settings.API_KEYS),
                    llm_api_key=settings.LLM_API_KEY or "",
                    dvwa_user=settings.DVWA_USER or "",
                    dvwa_pass=settings.DVWA_PASS or "")


def _normalize_str(value, name):
    if value is None:
        return None
    if not isinstance(value, str):
        raise _FileLoadError(f"{name} must be a string")
    return value.strip()


def _snapshot_from_file(path, env):
    """Parse the file into a cleaned Snapshot plus raw-file validation problems.

    The snapshot is always deduplicated (deterministic, dev-applied); the raw problems
    (duplicate entries) let production refuse the operator's explicit mistake before the
    cleaned snapshot is ever applied."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise _FileLoadError(f"unreadable secrets file: {exc.__class__.__name__}") from exc
    if not isinstance(raw, dict):
        raise _FileLoadError("secrets file must be a JSON object")
    problems = []
    raw_keys = raw.get("api_keys")
    api_keys = None
    if raw_keys is not None:
        if not isinstance(raw_keys, list):
            raise _FileLoadError("api_keys must be a list of strings")
        seen, cleaned = set(), []
        for entry in raw_keys:
            if not isinstance(entry, str):
                raise _FileLoadError("api_keys entries must be strings")
            entry = entry.strip()
            if not entry:
                continue
            if entry in seen:
                problems.append(("duplicate_api_key", "duplicate api key entry"))
                continue
            seen.add(entry)
            cleaned.append(entry)
        api_keys = tuple(cleaned)
    llm_key = _normalize_str(raw.get("llm_api_key"), "llm_api_key")
    dvwa_user = _normalize_str(raw.get("dvwa_user"), "dvwa_user")
    dvwa_pass = _normalize_str(raw.get("dvwa_pass"), "dvwa_pass")
    raw_roles = raw.get("roles")
    roles = {}
    if raw_roles is not None:
        if isinstance(raw_roles, dict):
            for k, v in raw_roles.items():
                if isinstance(k, str) and isinstance(v, str):
                    roles[k] = v.strip().lower()
        else:
            problems.append(("roles_not_dict", "roles must be a JSON object"))
    snapshot = Snapshot(
        api_keys=env.api_keys if api_keys is None else api_keys,
        llm_api_key=env.llm_api_key if llm_key is None else llm_key,
        dvwa_user=env.dvwa_user if dvwa_user is None else dvwa_user,
        dvwa_pass=env.dvwa_pass if dvwa_pass is None else dvwa_pass,
        roles=roles,
    )
    return snapshot, problems


def validate(snapshot, *, production):
    """Return a list of `(rule, redacted-message)` problems for the snapshot.

    The rule set is identical across tiers; the tier decides behavior (dev: warn + apply;
    production: refuse). No rule message ever contains a secret value."""
    problems = []
    keys = snapshot.api_keys
    if not keys:
        problems.append(("empty_api_keys", "no api keys configured"))
    for key in keys:
        if len(key) < 16:
            problems.append(("short_api_key", "api key below 16 characters"))
    if settings.LLM_PROVIDER != "ollama" and not snapshot.llm_api_key:
        problems.append(("llm_key_missing", "llm provider requires an api key"))
    if snapshot.dvwa_user and snapshot.dvwa_pass:
        if (snapshot.dvwa_user, snapshot.dvwa_pass) == ("admin", "password"):
            problems.append(("dvwa_default_creds", "dvwa creds are the known defaults"))
    if bool(snapshot.dvwa_user) != bool(snapshot.dvwa_pass):
        problems.append(("dvwa_partial_creds", "dvwa creds partially configured"))
    # PR-SEC-06: validate roles (unknown role names are refuse-level in production)
    from aegis.security.rbac import validate_roles
    problems.extend(validate_roles(snapshot.roles, production=production))
    return problems


# ---- runtime state ---------------------------------------------------------

_configured = False            # a secrets file path is configured
_current = None                # applied Snapshot when configured (else env-only)
_applied_hash = None           # sha256 of the applied file content
_last_check = None             # throttle timestamp for maybe_reload
_startup_problem = None        # production startup guard failure (redacted rule names)


def _audit_event(event, msg, fields, level=logging.INFO):
    log_mod.emit("aegis.secrets", event, msg, level, fields)


def _registerable(value):
    return bool(value) and value not in _KNOWN_PLACEHOLDERS and len(value) >= _MIN_MASKABLE_LEN


def _register_mask_values(snapshot):
    values = list(snapshot.api_keys) + [snapshot.llm_api_key, snapshot.dvwa_pass]
    redactor.register_secrets([v for v in values if _registerable(v)])


def _audit_diff(prev, new):
    old_fps = {_fingerprint(k) for k in prev.api_keys}
    new_fps = {_fingerprint(k) for k in new.api_keys}
    added = new_fps - old_fps
    removed = old_fps - new_fps
    if added and removed:
        _audit_event("secrets.rotated", "secrets rotated",
                     {"added": sorted(added), "revoked": sorted(removed)})
    elif added:
        _audit_event("secrets.rotated", "secrets added",
                     {"added": sorted(added), "revoked": []})
    elif removed:
        _audit_event("secrets.revoked", "secrets revoked",
                     {"added": [], "revoked": sorted(removed)})
    if not added and not removed:
        changed = []
        if prev.llm_api_key != new.llm_api_key:
            changed.append("llm_api_key")
        if (prev.dvwa_user, prev.dvwa_pass) != (new.dvwa_user, new.dvwa_pass):
            changed.append("dvwa_creds")
        if changed:
            _audit_event("secrets.updated", "secrets updated", {"fields": changed})


def _apply(snapshot, *, source, content_hash):
    global _current, _applied_hash
    prev = _current
    _current = snapshot
    _applied_hash = content_hash
    if prev is None:
        _audit_event("secrets.loaded", "secrets snapshot loaded", {"source": source})
    else:
        _audit_diff(prev, snapshot)
    _register_mask_values(snapshot)


def _load(path, *, initial):
    """Parse + validate + apply one file content (startup or reload). Returns None on
    success or a redacted reason string on failure (last-good kept)."""
    try:
        raw = path.read_bytes()
    except OSError:
        if not initial:
            _audit_event("secrets.reload.failed", "secrets reload failed",
                         {"error": "unreadable"}, logging.WARNING)
        return "unreadable"
    content_hash = hashlib.sha256(raw).hexdigest()
    try:
        snapshot, raw_problems = _snapshot_from_file(path, _env_snapshot())
    except _FileLoadError as exc:
        if not initial:
            _audit_event("secrets.reload.failed", "secrets reload failed",
                         {"error": str(exc)}, logging.WARNING)
        return "invalid"
    problems = validate(snapshot, production=_is_production()) + raw_problems
    if _is_production() and problems:
        if not initial:
            _audit_event("secrets.reload.failed", "secrets reload refused",
                         {"rules": [rule for rule, _ in problems]}, logging.WARNING)
        return "unsafe: " + ", ".join(rule for rule, _ in problems)
    if problems:
        _audit_event("secrets.invalid", "secrets load degraded",
                     {"rules": [rule for rule, _ in problems],
                      "tier": "development"}, logging.WARNING)
    _apply(snapshot, source=str(path), content_hash=content_hash)
    return None


def startup_validate():
    """Production startup guard (§5.4) + dev initial file load.

    Loads the configured secrets file once (dev: warn + apply; production: refuse by
    raising SecretsStartupError on any refuse-level problem). With no file, production
    validates the env-derived snapshot and refuses to boot when unsafe. Development with
    no file is a no-op — byte-identical to PR-SEC-02."""
    global _configured, _last_check, _startup_problem
    path = _secrets_file_path()
    if path is not None:
        _configured = True
        _last_check = None
        if path.exists():
            reason = _load(path, initial=True)
            if reason is not None and _is_production():
                _startup_problem = "secrets file " + reason
    if not _is_production():
        return
    if _startup_problem:
        raise SecretsStartupError(_startup_problem)
    snapshot = _current if (_configured and _current is not None) else _env_snapshot()
    problems = validate(snapshot, production=True)
    if problems:
        raise SecretsStartupError("unsafe secrets: " + ", ".join(rule for rule, _ in problems))


def maybe_reload(now=None):
    """Hot reload hook, called from the auth middleware on each HTTP request. No-op when
    no secrets file is configured (Apple Rule). Throttled by SECRETS_RELOAD_S; change
    signal is the file content hash (Windows mtime is unreliable). Last-good snapshot is
    kept on any parse/validation failure."""
    global _last_check
    if not _configured:
        return
    now = now if now is not None else time.time()
    last = _last_check
    if last is not None and now - last < _reload_interval():
        return
    _last_check = now
    path = _secrets_file_path()
    if path is None or not path.exists():
        if path is None:
            return
        _audit_event("secrets.reload.failed", "secrets reload failed",
                     {"error": "missing"}, logging.WARNING)
        return
    try:
        raw = path.read_bytes()
    except OSError:
        _audit_event("secrets.reload.failed", "secrets reload failed",
                     {"error": "unreadable"}, logging.WARNING)
        return
    content_hash = hashlib.sha256(raw).hexdigest()
    if content_hash == _applied_hash:
        return
    _load(path, initial=False)


def api_keys():
    if _configured and _current is not None:
        return _current.api_keys
    return tuple(settings.API_KEYS)


def roles():
    """Return the current roles dict (fingerprint → role name). Empty when unconfigured."""
    if _configured and _current is not None:
        return _current.roles or {}
    return {}


def llm_key():
    if _configured and _current is not None:
        return _current.llm_api_key
    return settings.LLM_API_KEY or ""


def dvwa_creds():
    if _configured and _current is not None:
        return (_current.dvwa_user or "admin", _current.dvwa_pass or "password")
    return (settings.DVWA_USER or "admin", settings.DVWA_PASS or "password")


def secrets_configured():
    return _configured


def reset_for_tests():
    """Test-only: clear store + redactor state (process-local)."""
    global _configured, _current, _applied_hash, _last_check, _startup_problem
    _configured = False
    _current = None
    _applied_hash = None
    _last_check = None
    _startup_problem = None
    redactor.clear_secrets()
