import os
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

_TOOLS_DIR = ROOT / "tools"
_VENV_SCRIPTS = Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin")
_WIN = os.name == "nt"


def _resolve_tool(env_var, command_name, bundled_name=None):
    """Resolve an external tool binary using a layered resolution order.

    1. Explicit AEGIS_* env override (path or command name)
    2. Binary found on PATH via shutil.which()
    3. Project-bundled binary for the current OS (tools/ directory)
    4. Binary in the current Python environment (venv Scripts/ or bin/)
    5. Not available — returns None

    Returns a string path or None.
    """
    # 1. Explicit operator override
    configured = os.getenv(env_var, "").strip()
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.exists():
            return str(configured_path)
        found = shutil.which(configured)
        if found:
            return found
        return configured

    # 2. Installed globally / on PATH
    found = shutil.which(command_name)
    if found:
        return found

    # 3. Repo-bundled binary
    if bundled_name:
        candidate = _TOOLS_DIR / bundled_name
        if candidate.exists():
            return str(candidate)

    # 4. Current Python environment
    exe_name = f"{command_name}.exe" if _WIN else command_name
    for candidate in (_VENV_SCRIPTS / exe_name, _VENV_SCRIPTS / command_name):
        if candidate.exists():
            return str(candidate)

    return None


def _resolve_nuclei():
    return _resolve_tool("AEGIS_NUCLEI_BIN", "nuclei",
                         "nuclei" + ("/nuclei.exe" if _WIN else "/nuclei"))


def _resolve_httpx():
    return _resolve_tool("AEGIS_HTTPX_BIN", "httpx",
                         "httpx" + ("/httpx.exe" if _WIN else "/httpx"))


def _resolve_ffuf():
    return _resolve_tool("AEGIS_FFUF_BIN", "ffuf",
                         "ffuf" + ("/ffuf.exe" if _WIN else "/ffuf"))


def _resolve_sqlmap():
    return _resolve_tool("AEGIS_SQLMAP_BIN", "sqlmap", None)


PATHS = {
    "root": ROOT,
    "tools": _TOOLS_DIR,
    "nuclei": _resolve_nuclei(),
    "httpx": _resolve_httpx(),
    "ffuf": _resolve_ffuf(),
    "sqlmap": _resolve_sqlmap(),
    "wordlists": _TOOLS_DIR / "wordlists",
    "templates": ROOT / "data" / "templates",
    "nuclei_cache": ROOT / "data" / "nuclei_cache",
    "feeds_cache": ROOT / "data" / "feeds_cache",
    "reports": ROOT / "reports",
    "sessions": ROOT / "data" / "sessions",
    "source_scans": ROOT / "data" / "source_scans",
    "artifacts": ROOT / "data" / "artifacts",
}

# PR-4 storage contract v1 (SR-2, docs/specs/storage_contract_v1.md): optional data-dir
# isolation. When AEGIS_DATA_DIR is set, the three mutable product stores
# (sessions/artifacts/reports) relocate under the given dir for dev/staging/prod
# separation and per-instance isolation (including the E2E two-server hazard). When unset,
# the layout is byte-identical to the historical ROOT-relative paths. The single-writer
# lock (SR-1) lives at DATA_DIR/.writer (aegis.storage).
DATA_DIR = ROOT / "data"
_env_data_dir = os.getenv("AEGIS_DATA_DIR")
if _env_data_dir:
    DATA_DIR = Path(_env_data_dir).expanduser()
    PATHS["sessions"] = DATA_DIR / "sessions"
    PATHS["artifacts"] = DATA_DIR / "artifacts"
    PATHS["reports"] = DATA_DIR / "reports"

SCAN_WORKDIR = ROOT / "data" / "scan_tmp"

for p in (PATHS["feeds_cache"], PATHS["reports"], PATHS["sessions"],
          PATHS["source_scans"], PATHS["artifacts"], SCAN_WORKDIR):
    p.mkdir(parents=True, exist_ok=True)

LLM_PROVIDER = os.getenv("AEGIS_LLM_PROVIDER", "ollama").strip().lower()
LLM_BASE_URL = os.getenv("AEGIS_LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.getenv("AEGIS_LLM_API_KEY", "").strip()
LLM_MODEL = os.getenv("AEGIS_LLM_MODEL", "llama3.2")
LLM_TEMPERATURE = float(os.getenv("AEGIS_LLM_TEMPERATURE", "0.3"))

if LLM_PROVIDER == "ollama":
    LLM_BASE_URL = LLM_BASE_URL or "http://localhost:11434/v1"
elif not LLM_BASE_URL:
    LLM_BASE_URL = "https://api.openai.com/v1"
FEED_CACHE_TTL = int(os.getenv("AEGIS_FEED_CACHE_TTL", "3600"))

FEATURE_SSE = os.getenv("AEGIS_FEATURE_SSE", "true").strip().lower() in ("1", "true", "yes", "on")
FEATURE_WORKSPACE = os.getenv("AEGIS_FEATURE_WORKSPACE", "true").strip().lower() in ("1", "true", "yes", "on")
FEATURE_INVESTIGATE = os.getenv("AEGIS_FEATURE_INVESTIGATE", "false").strip().lower() in ("1", "true", "yes", "on")
# CR4 AI planning (docs/specs/planning_contract_v1.md): the `plan` intent + `planning`
# capability, plan.* events, data["plan"], plan.js and the consent decision endpoint.
# Default off (proposal §13): the CR3 workspace stays byte-identical with it off.
FEATURE_PLAN = os.getenv("AEGIS_FEATURE_PLAN", "false").strip().lower() in ("1", "true", "yes", "on")

# CR4-B multi-agent collaboration (docs/specs/participant_contract_v1.md): participant
# registry, additive `author` on the conversation surface, the `delegate` intent +
# endpoint, and the author chip. Default off (contract §13): participant endpoints 404,
# `author` defaults to aegis everywhere, and the CR4 workspace stays byte-identical.
# Decoupled from FEATURE_PLAN and prefs.autopilot (proposal D8).
FEATURE_AGENTS = os.getenv("AEGIS_FEATURE_AGENTS", "false").strip().lower() in ("1", "true", "yes", "on")

# CR4-C remediation workflow (docs/specs/remediation_contract_v1.md): tracked per-finding
# work-items in the additive `session.data["remediation"]` slice, exact-match Fix-KB
# provenance, proof-only `verified`, the `remediation` specialist participant, and the
# remediation board artifact. Default off (contract §13): `fix`/`verify` are byte-identical
# to pre-CR4-C, the board is not offered, and the `remediation` participant record is inert.
# Independent of FEATURE_AGENTS/FEATURE_PLAN (proposal D6).
FEATURE_REMEDIATE = os.getenv("AEGIS_FEATURE_REMEDIATE", "false").strip().lower() in ("1", "true", "yes", "on")

# Test-only control channel for the E2E journeys (cr3_investigation_journey.mjs).
# Off by default; never active in production. When on, exposes a guarded endpoint that
# drives the REAL Session.emit_data pipeline (deterministic fresh findings/attack) so the
# journey can observe live freshness transitions without a real engine.
E2E_CONTROL = os.getenv("AEGIS_E2E_CONTROL", "false").strip().lower() in ("1", "true", "yes", "on")

# PR-SEC-01 target authorization (docs/specs/target_authorization_contract_v1.md):
# single choke-point target validation. Enforcement blocks denied targets at every entry
# gate; record-only (the development default) never blocks - demo behavior stays
# byte-identical - but still records the authorization decision on every assessment.
# Production forces enforcement on; AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=true opts in from
# any environment (previously declared at .env.example:15 but never read - now binding).
AEGIS_ENV = os.getenv("AEGIS_ENV", "development").strip().lower()
ALLOW_AUTHORIZED_TARGETS_ONLY = os.getenv(
    "AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY", "").strip().lower() in ("1", "true", "yes", "on")
ALLOWED_TARGETS = [t.strip() for t in os.getenv("AEGIS_ALLOWED_TARGETS", "").split(",")
                   if t.strip()]
ALLOWED_PORTS = tuple(int(p) for p in
                      os.getenv("AEGIS_ALLOWED_PORTS", "80,443").split(",")
                      if p.strip().isdigit()) or (80, 443)
TARGET_ENFORCEMENT = AEGIS_ENV == "production" or ALLOW_AUTHORIZED_TARGETS_ONLY

# PR-SEC-02 authentication + session ownership (docs/specs/auth_session_ownership_contract_v1.md):
# static API keys (comma-separated) + the opt-in authn flag. Enforcement requires a valid
# key from ANY peer address (strict - no loopback auto-trust) and is forced on by
# production. Empty key set under enforcement is fail-closed: every protected request 401.
API_KEYS = [k.strip() for k in os.getenv("AEGIS_API_KEYS", "").split(",") if k.strip()]
AUTH = os.getenv("AEGIS_AUTH", "").strip().lower() in ("1", "true", "yes", "on")
AUTH_ENFORCEMENT = AUTH or AEGIS_ENV == "production"

# PR-SEC-04 abuse controls (docs/specs/abuse_rate_limit_contract_v1.md): optional
# request-rate + concurrency limiting at the HTTP edge. Opt-in via AEGIS_RATE_LIMIT;
# production forces it on. When off, the limiter is inert and the request path is
# byte-identical (Apple Rule). Rate values are "count/window_s" strings; the limiter
# fails fast on an unparseable value. The proxy-trust seam (AEGIS_TRUST_PROXY_HEADERS)
# is explicitly a PR-SEC-08 deployment decision, off by default.
RATE_LIMIT = os.getenv("AEGIS_RATE_LIMIT", "").strip().lower() in ("1", "true", "yes", "on")
RATE_LIMIT_ENFORCEMENT = RATE_LIMIT or AEGIS_ENV == "production"
TRUST_PROXY_HEADERS = os.getenv(
    "AEGIS_TRUST_PROXY_HEADERS", "").strip().lower() in ("1", "true", "yes", "on")
try:
    RL_BUCKET_CAP = int(os.getenv("AEGIS_RL_BUCKET_CAP", "4096"))
except ValueError:
    RL_BUCKET_CAP = 4096
RL_AUTHFAIL_RATE = os.getenv("AEGIS_RL_AUTHFAIL_RATE", "15/60").strip()
RL_SCAN_RATE = os.getenv("AEGIS_RL_SCAN_RATE", "3/60").strip()
RL_TURN_RATE = os.getenv("AEGIS_RL_TURN_RATE", "12/60").strip()
RL_CHAT_RATE = os.getenv("AEGIS_RL_CHAT_RATE", "10/60").strip()
RL_REPORT_RATE = os.getenv("AEGIS_RL_REPORT_RATE", "6/60").strip()
RL_INTENT_RATE = os.getenv("AEGIS_RL_INTENT_RATE", "20/60").strip()
RL_READ_RATE = os.getenv("AEGIS_RL_READ_RATE", "300/60").strip()
RL_DEFAULT_RATE = os.getenv("AEGIS_RL_DEFAULT_RATE", "120/60").strip()
try:
    RL_CONCURRENT_SCANS = int(os.getenv("AEGIS_RL_CONCURRENT_SCANS", "2"))
except ValueError:
    RL_CONCURRENT_SCANS = 2
try:
    RL_CONCURRENT_STREAMS = int(os.getenv("AEGIS_RL_CONCURRENT_STREAMS", "32"))
except ValueError:
    RL_CONCURRENT_STREAMS = 32
try:
    RL_CONCURRENT_STREAMS_PER_IDENTITY = int(
        os.getenv("AEGIS_RL_CONCURRENT_STREAMS_PER_IDENTITY", "8"))
except ValueError:
    RL_CONCURRENT_STREAMS_PER_IDENTITY = 8
try:
    RL_CONCURRENCY_RETRY_AFTER = int(
        os.getenv("AEGIS_RL_CONCURRENCY_RETRY_AFTER", "5"))
except ValueError:
    RL_CONCURRENCY_RETRY_AFTER = 5

# PR-SEC-05 execution isolation / TOCTOU closure
# (docs/specs/execution_isolation_contract_v1.md): resolve DNS once at gate, pin the
# connection to the validated IP. Production forces enforcement on; development defaults
# to record-only (Apple Rule: code runs but never blocks, demo is byte-identical).
TARGET_ENFORCEMENT = AEGIS_ENV == "production" or ALLOW_AUTHORIZED_TARGETS_ONLY
EXECUTION_ISOLATION = os.getenv(
    "AEGIS_EXECUTION_ISOLATION", "").strip().lower() in ("1", "true", "yes", "on")
EXECUTION_ISOLATION_ENFORCEMENT = EXECUTION_ISOLATION or AEGIS_ENV == "production"
try:
    REDIRECT_MAX_HOPS = int(os.getenv("AEGIS_REDIRECT_MAX_HOPS", "10"))
except ValueError:
    REDIRECT_MAX_HOPS = 10
TARGET_PROXY = os.getenv("AEGIS_TARGET_PROXY", "").strip() or None

# PR-SEC-06 RBAC / authorization roles (docs/specs/rbac_contract_v1.md):
# role-based access control layered on top of SEC-02 identity + ownership.
# Opt-in via AEGIS_RBAC; production forces it on. When off, all permissions granted
# and the request path is byte-identical (Apple Rule). Roles are declared in the
# secrets file; unlisted keys default to viewer (least privilege).
RBAC = os.getenv("AEGIS_RBAC", "").strip().lower() in ("1", "true", "yes", "on")
RBAC_ENFORCEMENT = RBAC or AEGIS_ENV == "production"

# PR-SEC-03 secrets/rotation (docs/specs/secrets_rotation_contract_v1.md): optional
# operator-managed JSON secrets file enabling hot rotation. When unset, the runtime is
# env/.env-only and byte-identical to PR-SEC-02 (Apple Rule). Values are the operator's
# own; AEGIS never writes to the file and never persists raw secrets.
SECRETS_FILE = os.getenv("AEGIS_SECRETS_FILE", "").strip() or None
try:
    SECRETS_RELOAD_S = float(os.getenv("AEGIS_SECRETS_RELOAD_S", "2").strip())
except ValueError:
    SECRETS_RELOAD_S = 2.0

# Live-session tolerance for the SSE transport: a stream for a done/error session stays
# open this many seconds after the last event before the terminal frame is sent. A later
# turn (composer/explain) or a control emit within the window streams live without the
# client racing a reconnect. The client resumes from the last sequence after terminal.
SSE_DONE_IDLE_S = float(os.getenv("AEGIS_SSE_DONE_IDLE_S", "30"))

NVD_API = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

# PR-SEC-08 deployment hardening (docs/specs/deployment_hardening_contract_v1.md):
# env-driven host/port binding (D-02), single-worker enforcement (D-01), CORS
# policy (D-06), and trusted-proxy hop count (D-07). All defaults preserve the
# existing demo behavior (Apple Rule).
BIND_HOST = os.getenv("AEGIS_BIND_HOST", "127.0.0.1").strip()
try:
    BIND_PORT = int(os.getenv("AEGIS_BIND_PORT", "8000").strip())
except ValueError:
    BIND_PORT = 8000
try:
    WORKERS = int(os.getenv("AEGIS_WORKERS", "1").strip())
except ValueError:
    WORKERS = 1

CORS_ORIGINS = os.getenv("AEGIS_CORS_ORIGINS", "").strip()
try:
    TRUST_PROXY_COUNT = int(os.getenv("AEGIS_TRUST_PROXY_COUNT", "1").strip())
except ValueError:
    TRUST_PROXY_COUNT = 1

DVWA_USER = os.getenv("AEGIS_DVWA_USER", "admin").strip()
DVWA_PASS = os.getenv("AEGIS_DVWA_PASS", "password").strip()

# PR-6 observability (docs/specs/observability_contract_v1.md, OBS-8): env-scoped,
# additive, all defaults = today's behavior. Parsed leniently — an invalid value is
# recorded as `config.invalid` (once logging is configured) and replaced by a safe
# default; the process still starts. No hard config validation (that is PR-3).
PR6_RAW = {
    "AEGIS_LOG_LEVEL": os.getenv("AEGIS_LOG_LEVEL", "").strip(),
    "AEGIS_LOG_FORMAT": os.getenv("AEGIS_LOG_FORMAT", "").strip(),
    "AEGIS_LOG_FILE": os.getenv("AEGIS_LOG_FILE", "").strip(),
    "AEGIS_ALERT_ROUTES": os.getenv("AEGIS_ALERT_ROUTES", "").strip(),
    "AEGIS_ALERT_WINDOW_S": os.getenv("AEGIS_ALERT_WINDOW_S", "").strip(),
    "AEGIS_HEALTH_DEPS": os.getenv("AEGIS_HEALTH_DEPS", "").strip(),
}

_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LOG_LEVEL = PR6_RAW["AEGIS_LOG_LEVEL"].upper() or "INFO"
if LOG_LEVEL not in _LOG_LEVELS:
    LOG_LEVEL = "INFO"

LOG_FORMAT = PR6_RAW["AEGIS_LOG_FORMAT"].lower() or "text"
if LOG_FORMAT not in ("text", "json"):
    LOG_FORMAT = "text"

# AEGIS_LOG_FILE must live outside DATA_DIR (OBS-7: logging creates no durable
# artifacts inside the product store). A path under DATA_DIR is refused + defaulted.
_LOG_FILE_RAW = PR6_RAW["AEGIS_LOG_FILE"]
if _LOG_FILE_RAW:
    _log_file_path = Path(_LOG_FILE_RAW).expanduser()
    if _log_file_path.resolve().is_relative_to(DATA_DIR.resolve()):
        LOG_FILE = None
    else:
        LOG_FILE = str(_log_file_path)
else:
    LOG_FILE = None

ALERT_ROUTES = PR6_RAW["AEGIS_ALERT_ROUTES"] or None


def _parse_window(raw):
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


_window = _parse_window(PR6_RAW["AEGIS_ALERT_WINDOW_S"])
ALERT_WINDOW_S = _window if _window is not None and _window >= 0 else 60.0

_HEALTH_ACTIVE = ("active", "on", "true", "1", "yes")
_health_raw = PR6_RAW["AEGIS_HEALTH_DEPS"].lower() or "passive"
HEALTH_DEPS_ACTIVE = _health_raw in _HEALTH_ACTIVE

PR6_INVALID = []
if PR6_RAW["AEGIS_LOG_LEVEL"] and PR6_RAW["AEGIS_LOG_LEVEL"].upper() not in _LOG_LEVELS:
    PR6_INVALID.append(("AEGIS_LOG_LEVEL", PR6_RAW["AEGIS_LOG_LEVEL"]))
if PR6_RAW["AEGIS_LOG_FORMAT"] and PR6_RAW["AEGIS_LOG_FORMAT"].lower() not in ("text", "json"):
    PR6_INVALID.append(("AEGIS_LOG_FORMAT", PR6_RAW["AEGIS_LOG_FORMAT"]))
if _LOG_FILE_RAW and LOG_FILE is None:
    PR6_INVALID.append(("AEGIS_LOG_FILE", _LOG_FILE_RAW))
if PR6_RAW["AEGIS_ALERT_WINDOW_S"] and (_window is None or _window < 0):
    PR6_INVALID.append(("AEGIS_ALERT_WINDOW_S", PR6_RAW["AEGIS_ALERT_WINDOW_S"]))
if _health_raw not in ("passive",) and _health_raw not in _HEALTH_ACTIVE:
    PR6_INVALID.append(("AEGIS_HEALTH_DEPS", PR6_RAW["AEGIS_HEALTH_DEPS"]))

SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def resolve(path_key):
    return str(PATHS[path_key])
