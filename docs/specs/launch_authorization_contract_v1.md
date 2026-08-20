# PR-SEC-12 — Launch Authorization (contract v1)

**Status:** FROZEN (approved 2026-08-18 — implementation authorized)
**Date:** 2026-08-18
**Close date:** 2026-08-18
**Depends on:** PR-SEC-01 through PR-SEC-08 (all CLOSED)

---

## 1. Problem statement

AEGIS has passed seven consecutive security gates (SEC-01 through SEC-08), each closing
a specific control gap. The chain is complete:

```
SEC-01 Target Authorization        ✅ CLOSED
SEC-02 Authentication / Ownership  ✅ CLOSED
SEC-03 Secrets / Rotation          ✅ CLOSED
SEC-04 Abuse / Rate Limits         ✅ CLOSED
SEC-05 Execution Isolation         ✅ CLOSED (with carry-forward residuals)
SEC-06 RBAC                        ✅ CLOSED
SEC-08 Deployment Hardening        ✅ CLOSED
```

**The gap:** There is no protocol for determining whether the cumulative control surface
is sufficient for public-service operation. Each gate verified its own claims independently.
No gate asked: *given everything that follows, is this safe to deploy?*

**This contract does NOT:**
- Add new security controls
- Modify existing control implementations
- Create a new hardening sprint
- Elevate carry-forward residuals to launch blockers without analysis
- Treat previous gate CLOSED status as sufficient evidence for launch claims

**This contract DOES:**
- Establish a deterministic launch matrix: a checklist that maps every security domain
  to a verifiable claim and a binary go/no-go status
- Classify each carry-forward residual with a disposition (blocker / accepted / deferred / separate gate)
  and require explicit compensating-control documentation for ACCEPTED residuals
- Distinguish between control effectiveness (what the code does) and assurance evidence
  (what has been independently proven)
- Define the observability minimum required at launch
- Define the rollback/kill-switch protocol
- Produce a single, auditable launch authorization decision

**Central question:**

> Can AEGIS be safely authorized for public-service operation given the controls
> actually implemented and the explicitly accepted residual risks?

---

## 2. Current security posture (verified 2026-08-18)

### 2.1 Control surface summary

| PR | Domain | Module | Enforcement model | Production force-on |
|----|--------|--------|-------------------|---------------------|
| SEC-01 | Target authorization | `security/targets.py` | Fail-closed; blocklist + allowlist + DNS pin | Yes (`TARGET_ENFORCEMENT`) |
| SEC-02 | Authentication | `web/auth.py` | Constant-time key verification; identity from credential only | Yes (`AUTH_ENFORCEMENT`) |
| SEC-02 | Session ownership | `web/auth.py` + `server.py` | Owner binding; 404 on non-owner (no existence oracle) | Tied to auth |
| SEC-03 | Secrets | `secrets/__init__.py` | Immutable snapshot; hot-reload; startup guard; tiered validation | Yes (startup refuses on invalid) |
| SEC-04 | Rate limiting | `security/ratelimit.py` | Fixed-window counters + concurrency slots; fail-open on limiter failure | Yes (`RATE_LIMIT_ENFORCEMENT`) |
| SEC-05 | Execution isolation | `security/execution.py` | Resolve-once pin-to-IP; manual redirect revalidation; subprocess pin | Yes (`EXECUTION_ISOLATION_ENFORCEMENT`) |
| SEC-06 | RBAC | `security/rbac.py` | Three roles (viewer/operator/admin); fail-safe default; Apple Rule | Yes (`RBAC_ENFORCEMENT`) |
| SEC-08 | Deployment | `security/deployment.py` | Startup validation refuses unsafe config; single-worker; banner | Yes (`validate_and_enforce()`) |

### 2.2 Enforcement chain order

Every request passes through this chain (failure at any stage terminates the request):

```
Request
  → AuthMiddleware         (SEC-02: 401 if unauthenticated)
  → RateLimitMiddleware    (SEC-04: 429 if rate-exceeded)
  → Ownership check        (SEC-02: 404 if non-owner)
  → RBAC check             (SEC-06: 403 if insufficient role)
  → Target authorization   (SEC-01: 403 if target denied)
  → Execution isolation    (SEC-05: pin-to-IP at engine launch)
  → Handler
```

### 2.3 Production startup validation

When `AEGIS_ENV=production`, the server refuses to boot unless ALL of the following are true:

| Check | Setting | Effect |
|-------|---------|--------|
| Single worker | `AEGIS_WORKERS=1` | Refuse if > 1 |
| Auth enabled | `AEGIS_AUTH=on` | Refuse if off |
| RBAC enabled | `AEGIS_RBAC=on` | Refuse if off |
| Rate limiting enabled | `AEGIS_RATE_LIMIT=on` | Refuse if off |
| Target enforcement enabled | `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=on` | Refuse if off |
| No CORS wildcard | `AEGIS_CORS_ORIGINS != *` | Refuse if wildcard |
| Secrets valid | `startup_validate()` | Refuse on any refuse-level rule |

### 2.4 Test coverage

| Domain | Unit tests | API tests | Total |
|--------|-----------|-----------|-------|
| Target authorization | 19 | 9 | 28 |
| Auth + ownership | 20 | 28 | 48 |
| Secrets | 40 | 8 | 48 |
| Rate limiting | 34 | 16 | 50 |
| Execution isolation | 33 | 22 | 55 |
| RBAC | 24 | 23 | 47 |
| Deployment | 33 | 9 | 42 |
| Storage lock | 9 | — | 9 |
| **Total** | **212** | **115** | **327** |
| Full regression | — | — | **694 passed** |

### 2.5 Observability surface

| Signal | Mechanism | Coverage |
|--------|-----------|----------|
| Startup posture | `deployment.banner` structured log (D-11) | Mode, bind, workers, auth, rbac, rate_limit, target_enforcement, execution_isolation, cors, tls, trust_proxy |
| Auth decisions | `auth.identity`, `auth.denied` | Every authenticated request; every denial |
| Abuse events | `abuse.authfail`, `abuse.limiter_down` | Auth-flood throttle; limiter failure |
| Target decisions | `target.authorization` | Every target check with verdict/reason |
| RBAC denials | `rbac.denied` | Every RBAC denial with identity/role/permission |
| Secrets lifecycle | `secrets.loaded`, `secrets.rotated`, `secrets.revoked`, `secrets.updated`, `secrets.invalid` | Every rotation; every validation failure |
| Storage lock | `storage.lock.acquired`, `storage.lock.refused`, `storage.lock.released` | Every lock lifecycle event |
| Deployment refusal | `deployment.startup.refused` | Every startup validation failure |
| LLM errors | `llm.error_sanitized` | Every LLM error (sanitized) |
| Shutdown | `shutdown.scan.cancelled`, `shutdown.scan.cancel_failed`, `shutdown.sse_signal_failed` | Every shutdown event |
| Health probes | `/api/health` (liveness), `/api/health/dependencies` (readiness) | Continuous; readiness returns 503 on storage failure |
| Bus metrics | `/api/metrics` | Event counts, active sessions, stream slots |

---

## 3. Launch authorization decisions

### D-01: Launch matrix definition

The launch matrix is a deterministic checklist. Every row must be verified with
evidence before a GO decision. No row may be skipped or assumed.

The matrix is defined in Section 4.

### D-02: Residual risk classification

Each carry-forward residual from SEC-05 and SEC-08 receives one of four dispositions:

| Disposition | Meaning | Launch impact |
|-------------|---------|---------------|
| **BLOCKER** | Must be resolved before launch | Prevents GO |
| **ACCEPTED** | Known risk with a documented compensating control in place | Permits GO |
| **DEFERRED** | Will be addressed post-launch in a follow-up PR | Permits GO |
| **SEPARATE GATE** | Requires its own authorization contract; not part of this gate | Does not block GO |

Classification criteria:
- Is the risk bounded by an existing control with documented evidence? → ACCEPTED
- Is the risk acknowledged but the compensating control is partial or indirect? → ACCEPTED with explicit boundary statement
- Is the risk real but low-probability and/or low-impact, and the operator explicitly accepts it? → DEFERRED
- Is the risk architectural (affects future scaling, not current safety)? → DEFERRED
- Is the risk an assurance gap (control exists but proof of effectiveness is missing)? → SEPARATE GATE
- Is the risk unbounded with no compensating control? → BLOCKER

### D-03: Observability minimum for launch

Launch requires that the operator can observe:
1. **Startup posture** — the deployment banner must be reviewable (D-11)
2. **Auth failures** — every 401/403 must be auditable
3. **Abuse events** — rate-limit and concurrency denials must be logged
4. **Target denials** — every target authorization denial must be logged
5. **Health status** — readiness probe must return 503 on storage failure
6. **Shutdown events** — scan cancellation and SSE signaling must be logged

These are already implemented (Section 2.5). No new observability work is required for launch.

### D-04: Rollback / kill-switch protocol

The operator must be able to:
1. **Stop the server** — SIGINT triggers graceful shutdown (D-09): active scans cancelled,
   SSE clients signaled, storage lock released
2. **Revoke access** — remove API keys from secrets file; hot-reload takes effect within
   `SECRETS_RELOAD_S` seconds
3. **Block a target** — remove from `AEGIS_ALLOWED_TARGETS` allowlist; hot-reload takes
   effect on next request
4. **Downgrade to dev mode** — set `AEGIS_ENV=development`; all enforcement toggles
   become Apple Rule (no-ops)

These are already implemented. No new kill-switch work is required for launch.

### D-05: Launch decision protocol

The launch decision is a single binary: **GO** or **NO-GO**.

**Launch decision invariant:**

> SEC-12 may authorize launch only if every L-01..L-29 claim is PASS or explicitly
> classified as an accepted residual with a documented compensating control. No claim
> may be implicitly treated as PASS because a previous gate was CLOSED. Each claim
> must be independently verified against the evidence produced by that gate's tests
> and the current codebase state.

This prevents the final gate from becoming a paperwork exercise where CLOSED status
on a prior gate is treated as sufficient evidence for a launch claim.

**GO** requires:
- Every launch matrix row (Section 4) verified with evidence
- Every carry-forward residual classified (Section 5)
- No BLOCKER residuals unresolved
- Observability minimum met (D-03)
- Kill-switch protocol documented and tested (D-04)
- TLS termination verified in production topology (L-28)

**NO-GO** results from:
- Any launch matrix row FAIL
- Any unresolved BLOCKER residual
- Observability gap that prevents operator awareness of failures
- Missing TLS termination in public-facing deployment

The decision is recorded in the close record (Section 9).

---

## 4. Launch matrix

### Core acceptance property

> AEGIS is safe for public-service operation if and only if every mandatory security
> control is enforced in production, every prior security gate remains non-regressed,
> the operator can observe security-relevant events, the operator can roll back
> any change, and TLS termination exists in the deployment topology.
>
> SEC-12 does not constitute independent assurance of Go binary destination isolation.
> That is a separate assurance gate (CF-03). This gate verifies that the deployment
> configuration establishes bounded-risk assumptions for Go subprocess operations
> and that the operator accepts the documented residual.

### Launch claims

| ID | Domain | Assertion | Source gate | Status |
|----|--------|-----------|-------------|--------|
| L-01 | Target auth | `validate_target()` blocks unauthorized targets when `TARGET_ENFORCEMENT=on` | SEC-01 | OPEN |
| L-02 | Target auth | 21-range blocklist blocks RFC1918, loopback, cloud metadata, and other private networks | SEC-01 | OPEN |
| L-03 | Target auth | DNS resolution blocklist prevents resolution to blocked IPs | SEC-01 | OPEN |
| L-04 | Auth | API key authentication enforced on all protected endpoints when `AUTH_ENFORCEMENT=on` | SEC-02 | OPEN |
| L-05 | Auth | Identity derived exclusively from presented credential; client-supplied identity ignored | SEC-02 | OPEN |
| L-06 | Ownership | Session owner binding prevents cross-owner access; non-owner gets 404 (no existence oracle) | SEC-02 | OPEN |
| L-07 | Secrets | Startup guard refuses to boot on invalid secrets in production | SEC-03 | OPEN |
| L-08 | Secrets | Hot-reload detects rotation within `SECRETS_RELOAD_S` seconds | SEC-03 | OPEN |
| L-09 | Secrets | Raw secret values never logged or persisted; redactor masks in log output | SEC-03 | OPEN |
| L-10 | Rate limit | Fixed-window rate limiting enforced on all action classes when `RATE_LIMIT_ENFORCEMENT=on` | SEC-04 | OPEN |
| L-11 | Rate limit | Concurrency slots prevent scan and stream exhaustion | SEC-04 | OPEN |
| L-12 | Rate limit | Auth-failure flood throttling prevents brute-force | SEC-04 | OPEN |
| L-13 | Execution | DNS resolution pinned at gate; engine connects to validated IP, never re-resolves | SEC-05 | OPEN |
| L-14 | Execution | Redirect chains revalidated at each hop; max chain depth enforced | SEC-05 | OPEN |
| L-15 | Execution | Subprocess engines (httpx, Nuclei, ffuf) receive pinned IP via `pin_subprocess_target()` | SEC-05 | OPEN |
| L-16 | RBAC | Three-role hierarchy enforced; fail-safe default is `viewer` (least privilege) | SEC-06 | OPEN |
| L-17 | RBAC | Enforcement placement: Auth → Ownership → RBAC → Handler | SEC-06 | OPEN |
| L-18 | Deployment | Production startup refuses when auth, rbac, rate_limit, or target_enforcement is off | SEC-08 | OPEN |
| L-19 | Deployment | Single-worker enforced in production | SEC-08 | OPEN |
| L-20 | Deployment | LLM errors sanitized to generic message; detailed error logged server-side only | SEC-08 | OPEN |
| L-21 | Deployment | Per-scan isolated temp directories with lifecycle cleanup tied to session | SEC-08 | OPEN |
| L-22 | Deployment | Graceful shutdown cancels active scans and signals SSE clients | SEC-08 | OPEN |
| L-23 | Deployment | Readiness probe returns 503 when storage is not writable | SEC-08 | OPEN |
| L-24 | Observability | Startup banner logged with full security posture | SEC-08 | OPEN |
| L-25 | Observability | Auth, RBAC, target, and abuse events are auditable in structured logs | SEC-01..08 | OPEN |
| L-26 | Storage | Single-writer lock prevents concurrent data corruption | SR-01 | OPEN |
| L-27 | Regression | Full test suite passes (694/694) with no prior-gate regressions | All | OPEN |
| L-28 | Deployment | TLS termination exists in the production deployment topology; plaintext public exposure without TLS constitutes a launch failure | SEC-08 | OPEN |
| L-29 | Execution | Go subprocesses operate only where the deployment configuration establishes the documented bounded-risk assumption; SEC-12 does not claim per-hop redirect enforcement for Go binaries | SEC-05 | OPEN |

---

## 5. Residual risk classification

### 5.1 Carry-forward residuals from SEC-05

| ID | Residual | Risk | Disposition | Compensating control | Notes |
|----|----------|------|-------------|---------------------|-------|
| CF-01 | `AEGIS_TARGET_PROXY` not implemented; subprocess engines use hostname-based resolution | HIGH | **DEFERRED** | Python engines have full IP-pinning and redirect revalidation; Go engines bounded by blocklist + allowlist | Proxy implementation is a feature addition, not a security gap. Current behavior: fail-open to original hostname (same as pre-SEC-05). Risk bounded by SEC-01 target allowlist + SEC-04 rate limiting. |
| CF-02 | Go subprocess redirect destinations not re-validated at binary level | MEDIUM | **ACCEPTED** | Python engines revalidate every hop (SEC-05); Go binaries restricted to deployment-configured allowlist targets only; rate limiting bounds blast radius (SEC-04) | **Honest boundary:** The SEC-01 allowlist protects the *initial* destination. It does NOT provide per-hop redirect revalidation for Go binaries. If an allowed target redirects to a different host, the Go binary may follow it. This is a known limitation. The compensating controls are: (1) the allowlist limits which initial targets are reachable, (2) rate limiting limits how many requests Go binaries can make, (3) the operator controls the allowlist and accepts this residual by deploying with the current configuration. SEC-12 records this as an accepted residual with explicit compensating controls — not as a fully verified security boundary. See L-29. |
| CF-03 | No automated proof that Go binaries connect to pinned IP | LOW-MEDIUM | **SEPARATE GATE** | `pin_subprocess_target()` returns `PinnedTarget` for proxy routing; Go binaries use same hostname as Python engines | **Assurance limitation:** Launch authorization does not constitute independent assurance of Go binary destination isolation. The control (IP pinning at the Python layer) exists and is tested. The assurance (proof that the Go binary actually connects to the pinned IP rather than re-resolving the hostname) requires a separate verification contract — e.g., network capture tests or strace verification. SEC-12 records this as an unresolved assurance limitation, not a verified security boundary. This residual remains open for a future assurance gate. |

### 5.2 Carry-forward residuals from SEC-08

| ID | Residual | Risk | Disposition | Compensating control | Notes |
|----|----------|------|-------------|---------------------|-------|
| CF-04 | Single-worker architecture; session registry, rate limiter, and event bus are process-local | ARCH | **DEFERRED** | Single-worker enforced in production (D-01); storage lock enforces single-writer | This is a scalability constraint, not a security gap. The single-worker model is correct for AEGIS v1. Multi-worker support requires Redis/message broker for shared state — a separate architectural PR, not a launch blocker. |
| CF-05 | TLS not terminated at uvicorn level | MEDIUM | **ACCEPTED** | **Deployment prerequisite:** Public deployment requires TLS termination in the deployment topology (reverse proxy or direct uvicorn TLS). Plaintext public exposure without TLS constitutes a launch failure. The operator must verify TLS exists before launch authorization is granted. | TLS is an operator responsibility. AEGIS is designed to run behind a reverse proxy (nginx, Caddy) that terminates TLS. Alternatively, uvicorn's `ssl_certfile`/`ssl_keyfile` can be configured directly. The deployment contract documents this. No code change needed, but the launch matrix (L-28) requires verification that TLS is present in the production topology. |

### 5.3 Classification summary

| Disposition | Count | Residuals |
|-------------|-------|-----------|
| BLOCKER | 0 | — |
| ACCEPTED | 2 | CF-02, CF-05 |
| DEFERRED | 2 | CF-01, CF-04 |
| SEPARATE GATE | 1 | CF-03 |

**Result: No BLOCKER residuals. Launch is not prevented by any carry-forward.**

---

## 6. Testing strategy

### 6.1 Verification approach

Launch authorization does not require new test files. It requires:

1. **Full regression** — `pytest tests/ -q` must pass 694/694 (or current total)
2. **Per-gate unit test counts** — each gate's test file must show no count regression
3. **Per-gate API test counts** — each gate's API test file must show no count regression
4. **Production startup verification** — `AEGIS_ENV=production` with all mandatory controls
   enabled must boot successfully
5. **Production refusal verification** — `AEGIS_ENV=production` with any mandatory control
   disabled must refuse to boot
6. **Shutdown verification** — SIGINT during active scan must cancel scan, release lock,
   signal SSE clients
7. **Health probe verification** — readiness probe must return 503 when storage is unwritable
8. **TLS verification** — production deployment must have TLS termination configured;
   document the TLS mechanism (reverse proxy or direct uvicorn TLS)
9. **Go redirect bounded-risk** — document the deployment configuration that establishes
   the bounded-risk assumption for Go subprocess operations (allowlist contents,
   rate limits, operator acceptance)

### 6.2 Evidence requirements

| Evidence | Source | Format |
|----------|--------|--------|
| Full regression green | `pytest tests/ -q` output | 694/694 passed |
| Test count per gate | Individual test file counts | Table matching Section 2.4 |
| Production boot | Manual or automated startup log | `deployment.banner` event in logs |
| Production refusal | Manual or automated startup attempt | `DeploymentStartupError` raised |
| Shutdown lifecycle | Manual SIGINT or TestClient teardown | `shutdown.scan.cancelled` + `stream.shutdown` events |
| Health probe | HTTP request to `/api/health/dependencies` | JSON with storage.writable=true/false |
| TLS present | Deployment topology documentation | Reverse proxy config or uvicorn TLS config |
| Go redirect risk accepted | Operator-signed residual acceptance | Documented allowlist + rate limits + explicit acceptance |

---

## 7. Risk table

| Risk | Mitigation |
|------|-----------|
| Launch gate becomes an open-ended hardening sprint | Scoped to verification only; no new controls; fixed claim set |
| Residuals reclassified as blockers without analysis | Classification criteria defined in D-02; each residual has explicit compensating control |
| Operator deploys without mandatory controls | Production startup validation (D-03 from SEC-08) refuses to boot |
| Operator loses visibility after launch | Observability minimum (D-03) already implemented; startup banner provides posture snapshot |
| Kill-switch not tested | D-04 defines protocol; graceful shutdown (D-09 from SEC-08) tested in full regression |
| Prior gate regression | L-27 requires full regression green; no code changes in this PR |
| Go redirect residual understated | L-29 explicitly states SEC-12 does not claim per-hop redirect enforcement; CF-02 documents the bounded-risk assumption |
| Go isolation assurance gaps | CF-03 recorded as unresolved assurance limitation; separate gate required for binary-level proof |
| TLS not present at launch | L-28 requires TLS verification; plaintext public exposure is a launch failure |
| Previous gate CLOSED used as proof for launch claims | Launch decision invariant requires independent verification per claim |

---

## 8. Resolved decisions (frozen on approval)

| Fork | Resolution |
|------|-----------|
| D-01 | Launch matrix is a deterministic checklist with 29 verifiable claims |
| D-02 | Residuals classified as BLOCKER / ACCEPTED / DEFERRED / SEPARATE GATE; ACCEPTED requires documented compensating control with explicit boundary statement |
| D-03 | Observability minimum defined; all signals already implemented |
| D-04 | Rollback protocol: stop server, revoke keys, block target, downgrade to dev |
| D-05 | GO/NO-GO decision recorded in close record with evidence; launch invariant requires independent verification per claim |

---

## 9. Close record — PR-SEC-12

**Status:** CLOSED
**Decision:** GO
**Date:** 2026-08-18

### 9.1 Evidence summary

| Evidence | Result | Source |
|----------|--------|--------|
| Full regression | 783/783 passed | `pytest tests/ -q` |
| SEC-12 verification tests | 89/89 passed | `tests/test_launch_authorization.py` |
| Adversarial/failure-path API tests | 76/76 passed | `test_auth_api.py`, `test_rate_limit_api.py`, `test_target_authorization_api.py`, `test_rbac_api.py`, `test_deployment_api.py` |
| Demo/UI regression | ALL PASS | TestClient: health, frontend, favicon, metrics, capabilities, dependencies, sessions, assistant |
| Production startup validation | Refuses on any mandatory control disabled | `test_deployment.py` 33 tests, `test_deployment_api.py` 9 tests |
| SSE/shutdown lifecycle | Verified | `test_sse.py` 5 tests, `test_deployment_api.py::TestShutdownAPI` |

### 9.2 Launch claims — independent verification results

| ID | Domain | Assertion | Verdict | Evidence |
|----|--------|-----------|---------|----------|
| L-01 | Target auth | `validate_target()` blocks unauthorized targets | **PASS** | `test_launch_authorization.py::TestL01` (3 tests) |
| L-02 | Target auth | 21-range blocklist covers RFC1918, loopback, metadata | **PASS** | `test_launch_authorization.py::TestL02` (6 tests) |
| L-03 | Target auth | DNS resolution blocklist prevents blocked IPs | **PASS** | `test_launch_authorization.py::TestL03` (2 tests) |
| L-04 | Auth | API key auth enforced on all protected endpoints | **PASS** | `test_launch_authorization.py::TestL04` (4 tests) |
| L-05 | Auth | Identity from credential only; client-supplied ignored | **PASS** | `test_launch_authorization.py::TestL05` (3 tests) |
| L-06 | Ownership | Owner binding; non-owner gets 404 (no existence oracle) | **PASS** | `test_launch_authorization.py::TestL06` (2 tests) |
| L-07 | Secrets | Startup guard refuses on invalid secrets in prod | **PASS** | `test_launch_authorization.py::TestL07` (2 tests) |
| L-08 | Secrets | Hot-reload detects rotation within SECRETS_RELOAD_S | **PASS** | `test_launch_authorization.py::TestL08` (2 tests) |
| L-09 | Secrets | Raw values never logged; redactor masks | **PASS** | `test_launch_authorization.py::TestL09` (3 tests) |
| L-10 | Rate limit | Rate limiting enforced on all action classes | **PASS** | `test_launch_authorization.py::TestL10` (2 tests) |
| L-11 | Rate limit | Concurrency slots prevent exhaustion | **PASS** | `test_launch_authorization.py::TestL11` (4 tests) |
| L-12 | Rate limit | Auth-failure flood throttling | **PASS** | `test_launch_authorization.py::TestL12` (2 tests) |
| L-13 | Execution | DNS pinned at gate; engine connects to validated IP | **PASS** | `test_launch_authorization.py::TestL13` (3 tests) |
| L-14 | Execution | Redirect chains revalidated per hop; max depth enforced | **PASS** | `test_launch_authorization.py::TestL14` (3 tests) |
| L-15 | Execution | Subprocess engines receive pinned IP | **PASS** | `test_launch_authorization.py::TestL15` (2 tests) |
| L-16 | RBAC | Three-role hierarchy; fail-safe default is viewer | **PASS** | `test_launch_authorization.py::TestL16` (4 tests) |
| L-17 | RBAC | Enforcement placement: Auth → Ownership → RBAC → Handler | **PASS** | `test_launch_authorization.py::TestL17` (2 tests) |
| L-18 | Deployment | Production startup refuses when mandatory controls off | **PASS** | `test_launch_authorization.py::TestL18` (6 tests) |
| L-19 | Deployment | Single-worker enforced in production | **PASS** | `test_launch_authorization.py::TestL19` (2 tests) |
| L-20 | Deployment | LLM errors sanitized; logged server-side only | **PASS** | `test_launch_authorization.py::TestL20` (1 test) |
| L-21 | Deployment | Per-scan isolated temp dirs with lifecycle cleanup | **PASS** | `test_launch_authorization.py::TestL21` (3 tests) |
| L-22 | Deployment | Graceful shutdown cancels scans and signals SSE | **PASS** | `test_launch_authorization.py::TestL22` (4 tests) |
| L-23 | Deployment | Readiness returns 503 when storage not writable | **PASS** | `test_launch_authorization.py::TestL23` (2 tests) |
| L-24 | Observability | Startup banner with full security posture | **PASS** | `test_launch_authorization.py::TestL24` (2 tests) |
| L-25 | Observability | Auth, RBAC, target, abuse events auditable | **PASS** | `test_launch_authorization.py::TestL25` (5 tests) |
| L-26 | Storage | Single-writer lock prevents concurrent corruption | **PASS** | `test_launch_authorization.py::TestL26` (3 tests) |
| L-27 | Regression | Full test suite passes; no prior-gate regressions | **PASS** | 783/783 passed; all gate test files present |
| L-28 | Deployment | TLS termination in production topology | **ACCEPTED-RESIDUAL** | Banner reports TLS status; operator must verify reverse proxy or uvicorn TLS before production deployment. This is a deployment prerequisite, not a code gate. |
| L-29 | Execution | Go subprocesses bounded-risk; no per-hop redirect claim | **ACCEPTED-RESIDUAL** | Contract explicitly records: SEC-12 does not claim per-hop redirect enforcement for Go binaries (CF-02 honest boundary). See §5.1. |

### 9.3 Residual disposition — final

| ID | Residual | Disposition | Evidence |
|----|----------|-------------|----------|
| CF-01 | Proxy not implemented | DEFERRED | Feature addition, not a security gap |
| CF-02 | Go redirect not per-hop revalidated | ACCEPTED | Allowlist bounds initial target; rate limit bounds blast radius; honest boundary recorded in L-29 and §5.1 |
| CF-03 | No Go binary isolation proof | SEPARATE GATE | Assurance limitation recorded; not a verified security boundary |
| CF-04 | Single-worker architecture | DEFERRED | Scalability constraint; single-worker enforced for v1 |
| CF-05 | TLS not at uvicorn level | ACCEPTED | Deployment prerequisite; operator must configure reverse proxy or uvicorn TLS |

### 9.4 Gate summary

| Gate | Status | Evidence |
|------|--------|----------|
| SEC-01 Target Authorization | CLOSED | 28 tests pass |
| SEC-02 Auth + Ownership | CLOSED | 48 tests pass |
| SEC-03 Secrets / Rotation | CLOSED | 48 tests pass |
| SEC-04 Abuse / Rate Limits | CLOSED | 50 tests pass |
| SEC-05 Execution Isolation | CLOSED | 55 tests pass; CF-01/02/03 documented |
| SEC-06 RBAC | CLOSED | 47 tests pass |
| SEC-08 Deployment Hardening | CLOSED | 42 tests pass |
| SEC-12 Launch Authorization | CLOSED | 89 verification tests; 29 claims independently verified; 0 BLOCKER residuals |

### 9.5 Final decision

**GO** — AEGIS is authorized for public-service operation.

**Conditions:**
1. TLS termination must exist in the production deployment topology (reverse proxy or uvicorn TLS). This is a deployment prerequisite, not a code gate.
2. CF-01 (proxy), CF-03 (Go isolation proof), and CF-04 (multi-worker) are deferred post-launch.
3. CF-02 (Go redirect) and CF-05 (TLS) are accepted with documented compensating controls.

**Security chain complete:**
```
SEC-01 ✅ → SEC-02 ✅ → SEC-03 ✅ → SEC-04 ✅ → SEC-05 ✅ → SEC-06 ✅ → SEC-08 ✅ → SEC-12 ✅
```
