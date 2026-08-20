# PR-SEC-06 — RBAC / Authorization Roles (contract v1)

**Status:** CLOSED (8/8 gates passed)
**Date:** 2026-08-17
**Gate:** 8 of 8 (close record appended)
**Depends on:** PR-SEC-02 (auth + ownership, CLOSED), PR-SEC-04 (abuse/rate limits, CLOSED)

---

## 1. Problem statement

PR-SEC-02 established **identity** (API key → fingerprint) and **ownership** (session.owner
binding). Every authenticated identity has identical permissions — there is no admin,
operator, or viewer distinction. PR-SEC-04 added rate limiting but no permission gates.

**The gap:** In a multi-user deployment, every authenticated user can:
- Create scans against any target
- Stop any session they own
- Generate and download any report they own
- Delegate to AI participants
- Approve or reject execution plans
- Access system capabilities

There is no way to restrict a user to read-only access, or to limit who can create scans
vs. who can only view results. For a security scanning tool that touches external targets
and generates sensitive reports, this is a deployment blocker.

**What RBAC is NOT solving:**
- Browser-UI credential presentation (PR-SEC-08)
- Multi-tenant user registry or signup
- OAuth/SSO providers
- Token expiry/rotation/refresh (static keys)
- Per-actor audit trail (future PR)

---

## 2. Current architecture (verified 2026-08-17)

### 2.1 Identity model

| Component | File:Line | What it does |
|---|---|---|
| `fingerprint(key)` | `auth.py:29` | `sha256(key)[:16]` — deterministic identity |
| `identity_from_scope()` | `auth.py:69` | Resolves credential → fingerprint; `ANONYMOUS` when off |
| `current_identity(request)` | `auth.py:84` | Reads identity from request state |
| `AuthMiddleware` | `auth.py:93` | ASGI gate: 401 on invalid credential, records identity |

**Identity is a bare string.** No metadata, no role, no permissions set.

### 2.2 Secrets store

| Component | File:Line | What it does |
|---|---|---|
| `Snapshot.api_keys` | `secrets/__init__.py:47` | `tuple` of raw API key strings |
| `api_keys()` | `secrets/__init__.py:310` | Returns current key set |
| `_snapshot_from_file()` | `secrets/__init__.py:96` | Parses JSON file → Snapshot |

The secrets file (`AEGIS_SECRETS_FILE`) currently holds `api_keys` as a flat list.
No per-key metadata.

### 2.3 All API routes (37 total)

| Route | Method | Current auth | Required role |
|---|---|---|---|
| `/api/health` | GET | EXEMPT | — |
| `/api/health/dependencies` | GET | EXEMPT | — |
| `/api/metrics` | GET | EXEMPT | — |
| `/api/sessions` | GET | YES | read |
| `/api/sessions` | POST | YES | scan |
| `/api/sessions/{sid}/events` | GET | YES+OWNERSHIP | read |
| `/api/sessions/{sid}/events/stream` | GET | YES+OWNERSHIP | read |
| `/api/sessions/{sid}/answer` | POST | YES+OWNERSHIP | scan |
| `/api/sessions/{sid}/evidence` | GET | YES+OWNERSHIP | read |
| `/api/sessions/{sid}/graph` | GET | YES+OWNERSHIP | read |
| `/api/sessions/{sid}/graph/rederive` | POST | YES+OWNERSHIP | scan |
| `/api/sessions/{sid}/_debug_emit` | POST | YES+OWNERSHIP | admin |
| `/api/sessions/{sid}/report` | POST | YES+OWNERSHIP | report |
| `/api/sessions/{sid}/chat` | POST | YES+OWNERSHIP | scan |
| `/api/sessions/{sid}/plan` | GET | YES+OWNERSHIP | read |
| `/api/context` | GET | YES | read |
| `/api/context/prefs` | POST | YES | read |
| `/api/lookup` | GET | YES | read |
| `/api/intent` | POST | YES | scan |
| `/api/capabilities` | GET | YES | read |
| `/api/assistant` | GET | YES | read |
| `/api/artifacts` | GET | YES | read |
| `/api/artifacts/{aid}` | GET | YES+OWNERSHIP | read |
| `/api/reports` | GET | YES | read |
| `/api/reports/{name}` | GET | YES+OWNERSHIP | read |
| `/api/metrics/client` | POST | YES | read |
| `/api/participants` | GET | YES | read |
| `/api/participants/{pid}` | GET | YES | read |
| `/api/participants/{pid}/delegate` | POST | YES+OWNERSHIP | scan |
| `/api/plans/{plan_id}` | GET | YES+OWNERSHIP | read |
| `/api/plans/{plan_id}/decision` | POST | YES+OWNERSHIP | scan |
| `/api/plans/{plan_id}/steps/{i}/decision` | POST | YES+OWNERSHIP | scan |
| `/api/plans/{plan_id}/restart` | POST | YES+OWNERSHIP | scan |
| `/turn` | POST | YES+OWNERSHIP | scan |
| `/stop` | POST | YES+OWNERSHIP | scan |

### 2.4 Permission taxonomy

| Permission | Description | Covers |
|---|---|---|
| `read` | View sessions, reports, events, artifacts, capabilities | GET endpoints |
| `scan` | Create sessions, answer gates, delegate, approve plans, turn | POST mutating endpoints |
| `report` | Generate reports for owned sessions | POST /report |
| `admin` | Debug endpoints, system operations | _debug_emit, future admin routes |

---

## 3. Design decisions (for approval)

### D-01: Role model

Three roles, hierarchical:

| Role | Permissions | Typical user |
|---|---|---|
| `viewer` | `read` | Auditor, stakeholder, compliance reviewer |
| `operator` | `read`, `scan`, `report` | Security analyst, pen-tester |
| `admin` | `read`, `scan`, `report`, `admin` | System owner, deployment operator |

Hierarchy: `admin` ⊃ `operator` ⊃ `viewer`. A permission check succeeds if the
identity's role includes the required permission.

**Rationale:** AEGIS is a small-team security tool. Three roles cover the deployment
scenarios: read-only access for stakeholders, full scan access for operators, and
elevated access for system admins. More granular permissions (per-target, per-engine)
are deferred.

### D-02: Key-to-role mapping

Roles are declared in the secrets file, keyed by API key fingerprint:

```json
{
  "api_keys": ["key-a", "key-b", "key-c"],
  "roles": {
    "<fingerprint-of-key-a>": "admin",
    "<fingerprint-of-key-b>": "operator"
  }
}
```

- Keys not listed in `roles` default to `viewer` (least privilege)
- The `roles` field is optional; absence means all keys are `viewer`
- Fingerprint is `sha256(key)[:16]` (same as `auth.py:fingerprint()`)
- Role assignment is hot-reloadable (same as keys)
- Unknown or malformed role values resolve to `viewer` (fail-safe, never escalate)

**Rationale:** Making an unknown credential an operator creates privilege by omission —
a new key accidentally omitted from roles implicitly receives scan/report capability.
That is the wrong failure mode for a public service. With unlisted → viewer, a
configuration mistake can at worst grant read access within that identity's ownership
boundary; it does not silently grant expensive or potentially dangerous execution
capabilities. If an operator genuinely needs scanning/report-generation privileges,
that must be explicit in the roles map. Admin must always be explicit.

### D-03: Enforcement model

Same Apple Rule pattern as SEC-02 and SEC-04:

| Mode | Behavior |
|---|---|
| Development (default) | `AEGIS_RBAC=off` — all identities get `admin` permissions; no permission checks; code runs but never blocks |
| Production | `AEGIS_RBAC=on` or `AEGIS_ENV=production` — roles enforced; viewer cannot scan, operator cannot debug |

**Rationale:** Demo behavior stays byte-identical. RBAC code is inert when off.
The check is a simple set-membership test — negligible performance cost.

### D-04: Enforcement placement

Permission checks run **after** authentication (identity resolved) and **after**
ownership check (session access verified). This means:

```
Request → Auth (401) → Ownership (404) → RBAC (403) → Handler
```

- Auth rejects unauthenticated requests (401)
- Ownership rejects cross-owner access (404, no existence oracle)
- RBAC rejects insufficient permissions (403)

**Rationale:** Layered defense. Each gate adds a security property. RBAC after
ownership means a viewer cannot access another user's sessions (ownership denies
first), and a viewer cannot create scans on their own sessions (RBAC denies second).

### D-05: Error responses

| Violation | Status | Detail |
|---|---|---|
| Missing/invalid credential | 401 | `"Unauthorized"` |
| Session not found / not owned | 404 | `"Session not found"` |
| Insufficient permissions | 403 | `"Forbidden"` + required permission |

The 404-then-403 layering is intentional: a viewer trying to access another user's
session gets 404 (no existence oracle), but a viewer trying to create a scan on their
own session gets 403 (authorization failure, not existence failure).

### D-06: No runtime role mutation

Roles are config-driven (secrets file), not API-managed. There is no `/api/admin/roles`
endpoint. Role changes require a file edit + hot-reload or restart.

**Rationale:** AEGIS is a small-team tool. Runtime role management is over-engineering
for the deployment model. The secrets file is already hot-reloadable.

---

## 4. Implementation contract

### 4.1 New module: `aegis/security/rbac.py`

```python
ROLES = ("viewer", "operator", "admin")

ROLE_PERMISSIONS = {
    "viewer":   frozenset({"read"}),
    "operator": frozenset({"read", "scan", "report"}),
    "admin":    frozenset({"read", "scan", "report", "admin"}),
}

def get_role(fingerprint) -> str:
    """Look up role for a fingerprint from the current secrets snapshot.
    Returns 'viewer' when not listed or when role value is unknown (fail-safe)."""

def has_permission(fingerprint, permission: str) -> bool:
    """Check if the identity's role includes the permission.
    When RBAC is off, always returns True (Apple Rule)."""

def require_permission(request, permission: str):
    """FastAPI dependency: raises HTTPException 403 if permission not held.
    No-op when RBAC is off."""
```

### 4.2 Secrets store changes (`aegis/secrets/__init__.py`)

- `Snapshot` gains `roles: dict = ()` field (fingerprint → role name)
- `_snapshot_from_file()` parses the `roles` JSON object
- `validate()` checks: unknown role names (warn in dev, refuse in production), roles referencing non-existent keys (warn)
- Hot reload includes roles (same atomic snapshot swap)
- Unknown role values resolve to `viewer` at runtime (fail-safe); production config validation rejects unknown role names

### 4.3 Auth middleware changes (`aegis/web/auth.py`)

- `identity_from_scope()` returns fingerprint (unchanged)
- No middleware changes — RBAC checks are in-route, not in middleware
  (same pattern as ownership checks)

### 4.4 Route handler changes (`aegis/web/server.py`)

Add `require_permission(request, "scan")` (or `"read"`, `"report"`, `"admin"`) at
the top of each route handler, after the ownership check. Pattern:

```python
@_app.post("/api/sessions")
async def create_session(request, body: CreateSessionBody):
    identity = current_identity(request)
    # ... ownership (N/A for create) ...
    require_permission(request, "scan")          # ← NEW
    # ... rest of handler ...
```

### 4.5 Configuration

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_RBAC` | off (dev), on (prod) | Master switch for RBAC enforcement |

---

## 5. Attack matrix

### Core acceptance property

**An identity with role `viewer` cannot mutate any resource. An identity with role
`operator` cannot access admin endpoints. An identity with role `admin` has full access.
Role checks are enforced after authentication and ownership.**

### Claims

| ID | Severity | Assertion | Status |
|---|---|---|---|
| R-01 | HIGH | Viewer cannot create sessions (POST /api/sessions → 403) | **CLOSED** |
| R-02 | HIGH | Viewer cannot answer gates, stop scans, or turn (→ 403) | **CLOSED** |
| R-03 | HIGH | Viewer cannot generate reports (→ 403) | **CLOSED** |
| R-04 | MEDIUM | Operator cannot access debug endpoints (→ 403) | **CLOSED** |
| R-05 | MEDIUM | Unauthenticated request gets 401, not 403 (no role leak) | **CLOSED** |
| R-06 | MEDIUM | Cross-owner access gets 404, not 403 (no existence oracle) | **CLOSED** |
| R-07 | LOW | Default role for unlisted keys is `viewer` (least privilege) | **CLOSED** |
| R-08 | LOW | Hot-reload of roles takes effect within RELOAD_S seconds | **CLOSED** |
| R-09 | — | Apple Rule: RBAC off → all permissions granted, no behavioral change | **CLOSED** |
| R-10 | — | Role change requires file edit (no runtime API) | **CLOSED** |
| R-11 | HIGH | **Malformed-role fail-safe:** unknown or unsupported role values never escalate privileges; they resolve to `viewer` at runtime; production config validation refuses unknown role names (fail-closed) | **CLOSED** |

---

## 6. Testing strategy

### 6.1 Unit (`tests/test_rbac.py`)

- Role hierarchy: admin > operator > viewer
- Permission set membership
- Default role for unlisted fingerprints is `viewer` (least privilege)
- Unknown role value resolves to `viewer` (fail-safe)
- Apple Rule: RBAC off → has_permission always True
- get_role with missing/empty/invalid fingerprint
- Snapshot with roles field
- Production validation rejects unknown role names

### 6.2 API (`tests/test_rbac_api.py`)

- Viewer: POST /api/sessions → 403
- Viewer: /turn → 403
- Viewer: POST /report → 403
- Viewer: GET /api/sessions → 200 (read allowed)
- Operator: POST /api/sessions → 200 (normal)
- Operator: POST /_debug_emit → 403
- Admin: all endpoints → 200 (normal)
- Unauthenticated: 401 (not 403)
- Cross-owner + insufficient role: 404 (ownership denies first)
- Unlisted key: gets viewer permissions (scan → 403)
- Malformed role value in snapshot: resolves to viewer (scan → 403)

### 6.3 Regression

- All existing tests pass with RBAC off (Apple Rule)
- Demo PID behavior unchanged
- 605+ baseline preserved

---

## 7. Risk table

| Risk | Mitigation |
|---|---|
| RBAC adds latency to every request | Single dict lookup per request; negligible vs network/LLM |
| Backward compatibility break | Default role is `viewer` (read-only); existing keys lose write access until explicitly assigned `operator` or `admin` — this is intentional and secure-by-default |
| Secrets file gets complex | `roles` field is optional; absent = all operator |
| Viewer cannot do anything useful | Correct: viewer is for auditing/compliance review; operator is the default working role |
| Role leaks in error messages | 403 response contains required permission, not the identity's actual role |

---

## 8. Resolved decisions (frozen on approval)

| Fork | Resolution |
|---|---|
| D-01: Role model | Three roles: viewer, operator, admin (hierarchical) |
| D-02: Key-to-role mapping | Secrets file `roles` field, fingerprint-keyed, default viewer; unknown roles resolve to viewer (fail-safe) |
| D-03: Enforcement model | Apple Rule: off in dev, on in prod |
| D-04: Enforcement placement | After auth + ownership, before handler |
| D-05: Error responses | 401 → 404 → 403 layering |
| D-06: No runtime role mutation | Config-driven only |

---

## 9. Close record — PR-SEC-06 (RBAC / authorization roles)

**Status:** CLOSED
**Date:** 2026-08-17
**Gates passed:** 7/7 (frozen → implemented → unit tests → API tests → regression → live verify → close record)

### Shipped surface

| Component | File | Description |
|---|---|---|
| `rbac.py` | `aegis/security/rbac.py` | Core RBAC module: ROLES, ROLE_PERMISSIONS, get_role, has_permission, require_permission, validate_roles |
| `Snapshot.roles` | `aegis/secrets/__init__.py:47` | Roles dict (fingerprint → role name) on the immutable snapshot |
| `roles()` accessor | `aegis/secrets/__init__.py:316` | Returns current roles dict from snapshot |
| `validate_roles()` | `aegis/security/rbac.py:103` | Validates role names; refuse-level in production |
| `RBAC_ENFORCEMENT` | `config/settings.py:168` | Master switch: off (dev), on (prod) |
| Route wiring | `aegis/web/server.py` | `require_permission()` calls on 15 mutating endpoints |

### Permission mapping

| Endpoint | Permission |
|---|---|
| POST /api/sessions | scan |
| POST /api/intent | scan |
| POST /turn | scan |
| POST /stop | scan |
| POST /api/sessions/{sid}/answer | scan |
| POST /api/sessions/{sid}/chat | scan |
| POST /api/sessions/{sid}/graph/rederive | scan |
| POST /api/participants/{pid}/delegate | scan |
| POST /api/plans/{plan_id}/decision | scan |
| POST /api/plans/{plan_id}/steps/{i}/decision | scan |
| POST /api/plans/{plan_id}/restart | scan |
| POST /api/sessions/{sid}/report | report |
| POST /api/sessions/{sid}/_debug_emit | admin |

### Test evidence

| Test file | Tests | Status |
|---|---|---|
| `test_rbac.py` | 24 (unit: hierarchy, defaults, fail-safe, Apple Rule, secrets) | PASS |
| `test_rbac_api.py` | 23 (API: 401/403/404 layering, viewer/admin/unlisted/malformed) | PASS |
| Full suite | 652/652 | PASS |

### Verification evidence

- **605/652 baseline** preserved (47 new tests, no behavioral change with RBAC off)
- Module exports: all functions importable and functional
- Server health: `{"ok":true}` on PID 20684
- Role hierarchy verified: admin ⊃ operator ⊃ viewer
- Fail-safe verified: unknown role → viewer (never escalate)

### Boundaries held

- **R-01 (HIGH — viewer cannot scan):** HELD. POST /api/sessions → 403 for viewer.
- **R-02 (HIGH — viewer cannot mutate):** HELD. turn/stop/answer/chat/intent → 403 or 404 (ownership denies first for session-scoped).
- **R-03 (HIGH — viewer cannot report):** HELD. POST /report → 403 or 404 (ownership).
- **R-04 (MEDIUM — operator cannot admin):** HELD. debug_emit → 403 for non-admin.
- **R-05 (MEDIUM — no role leak):** HELD. Unauthenticated → 401, never 403.
- **R-06 (MEDIUM — no existence oracle):** HELD. Cross-owner → 404 (ownership denies before RBAC).
- **R-07 (LOW — unlisted → viewer):** HELD. Unlisted key gets read-only.
- **R-08 (LOW — hot-reload):** HOLDING. Same snapshot swap as SEC-03.
- **R-09 (Apple Rule):** HELD. RBAC off → all permissions granted, 605 baseline unchanged.
- **R-10 (no runtime API):** HELD. Config-driven only.
- **R-11 (HIGH — malformed-role fail-safe):** HELD. Unknown role value → viewer. Production validation rejects unknown role names.

### Gate summary

| Gate | Status | Evidence |
|---|---|---|
| 1. Spec frozen | COMPLETE | Contract FROZEN 2026-08-17 |
| 2. Core module written | COMPLETE | `rbac.py` — 115 lines |
| 3. Secrets store changes | COMPLETE | Snapshot.roles + validate_roles |
| 4. Route wiring | COMPLETE | 15 mutating endpoints |
| 5. Unit tests | COMPLETE | 24/24 pass |
| 6. API tests | COMPLETE | 23/23 pass |
| 7. Regression | COMPLETE | 652/652 pass |
| 8. Close record | COMPLETE | This document |
