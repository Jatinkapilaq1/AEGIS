# AEGIS Security PR Tracker

**Purpose:** Track security PR lifecycle, carry-forward residuals, and dependency chain.

---

## Dependency chain

```
SEC-01 Target Authorization ✅ CLOSED
→ SEC-02 Auth + Ownership ✅ CLOSED
→ SEC-03 Secrets ✅ CLOSED
→ SEC-04 Abuse/Rate Limits ✅ CLOSED
→ SEC-05 Execution Isolation ✅ CLOSED
→ SEC-06 RBAC ✅ CLOSED
→ SEC-08 Deployment ✅ CLOSED
→ SEC-12 Launch Authorization ✅ CLOSED
```

---

## Closed PRs

| PR | Spec | Status | Close date | Tests | Key deliverable |
|---|---|---|---|---|---|
| SEC-01 | `target_authorization_contract_v1.md` | CLOSED | 2026-08-17 | 550/550 | Single-chokepoint `validate_target()` gate, 21-range blocklist |
| SEC-02 | `auth_session_ownership_contract_v1.md` | CLOSED | 2026-08-17 | 550/550 | Identity + session ownership binding |
| SEC-03 | `secrets_rotation_contract_v1.md` | CLOSED | 2026-08-17 | 550/550 | Secrets rotation pipeline |
| SEC-04 | `abuse_rate_limit_contract_v1.md` | CLOSED | 2026-08-17 | 550/550 | Abuse/rate limits, fail-open |
| SEC-05 | `execution_isolation_contract_v1.md` | CLOSED | 2026-08-17 | 605/605 | `resolve_and_pin()`, DNS pinning, verify path fix |
| SEC-06 | `rbac_contract_v1.md` | CLOSED | 2026-08-17 | 652/652 | RBAC: viewer/operator/admin roles, 15 endpoint wiring, fail-safe |
| SEC-08 | `deployment_hardening_contract_v1.md` | CLOSED | 2026-08-18 | 694/694 | Deployment hardening: D-01..D-12, production fail-closed, scan temp isolation |
| SEC-12 | `launch_authorization_contract_v1.md` | CLOSED | 2026-08-18 | 783/783 | Launch authorization: 29 claims verified, GO decision, 0 BLOCKER residuals |

---

## Carry-forward residuals (from SEC-05 → SEC-08 → SEC-12)

| ID | Residual | Risk | Disposition | Notes |
|---|---|---|---|---|
| CF-01 | **`AEGIS_TARGET_PROXY` proxy implementation.** The config seam exists but no proxy server is implemented. | HIGH | DEFERRED | Feature addition, not a security gap |
| CF-02 | **Go subprocess redirect suppression/manual revalidation.** Redirect destinations not re-validated at Go binary level. | MEDIUM | ACCEPTED | Allowlist bounds initial target; rate limit bounds blast radius; honest boundary in L-29 |
| CF-03 | **End-to-end proof that Go binaries cannot escape authorized destination boundary.** | LOW-MEDIUM | SEPARATE GATE | Assurance limitation; not a verified security boundary |
| CF-04 | **Multi-worker horizontal scaling.** AEGIS v1 is explicitly single-worker (D-01). Session registry, rate limiter, and event bus are process-local. | ARCH | DEFERRED | Requires Redis/message broker for shared state |
| CF-05 | **TLS termination.** Not configured at uvicorn level (D-02). Requires reverse proxy or direct TLS cert config. | MEDIUM | ACCEPTED | Deployment prerequisite; operator must configure TLS |

---

## Active PRs

(None — all security PRs through SEC-12 are closed)

---

## Open PRs (queued)

(None — security chain complete)

---

## Next phase

See **`LAUNCH_TRACKER.md`** for productization milestones.

The security program is frozen. No new SEC- gates unless productization discovers a real security blocker.
