# PR-2 - Authentication & Authorization (proposal)

> Gate row PR-2 in `PRODUCT_READINESS.md` §3/§5. Retires part of debt item **D-11**
> (`06_TECHNICAL_DEBT.md`). This is a **research/proposal document only** — no code is
> authorized by this file. PR-2 and PR-3 are the next governance fork after PR-6 FROZEN
> (2026-08-13); their scopes are deliberately separated in §2/§3.

## 1. Capability Name

API authentication for the AEGIS web surface (auth opt-in), with the single-user
localhost auto-trust model preserved as the default. Scoped as the **local-first slice of
Phase 6 security** (`08_PRODUCT_ROADMAP.md` Phase 6) — not the full multi-tenant/RBAC/audit
redesign.

## 2. Purpose

AEGIS today runs FastAPI on `127.0.0.1:8000` (`web.py:4`) with **zero authentication**
(D-11): any process able to reach the port — e.g. another local app, a malicious web page
via DNS-rebinding or localhost CSRF, or any LAN host if the bind is ever widened — can
create scans, read every session, and download reports (`aegis/web/server.py`). PR-2 makes
that opt-in-fixable without disturbing the local-first identity: with auth **on**, the API
surface requires a token; with auth **off** (default), behavior is byte-identical to today.

## 3. User Value

- A user who wants defense-in-depth on a shared or semi-trusted machine gets a real
  authentication boundary: only holders of the configured API key reach the surface.
- The PhishGuard extension and any scripting client get a keyed, explicit identity instead
  of silent localhost trust (`phishguard/background.js` → `http://127.0.0.1:8000`).
- No forced login: a user who never opts in sees no change at all (flag-off byte-identity,
  `PRODUCT_READINESS.md` §5 line 133).

## 4. Current Architecture (verified research, 2026-08-13)

| Fact | Verified evidence |
|---|---|
| Server binds loopback only | `web.py:4` `uvicorn.run(..., host="127.0.0.1", port=8000)` |
| No authentication anywhere on the API | grep of `aegis/` — no auth dependency/middleware; D-11 confirmed |
| Existing **authorization-only** checks (not authentication) | `server.py` `/api/participants/{pid}/delegate` (capability check), plan decision endpoints (`decide_plan`, `decide_plan_step`), `/api/sessions/{sid}/report` (session existence) |
| Extension talks to loopback with no key | `phishguard/manifest.json` host_permissions `http://127.0.0.1:8000/*`; `background.js` `serverUrl` + bare `fetch` |
| Correlation middleware already exists (pure-ASGI) | `aegis/observability/middleware.py` `RequestContextMiddleware` (PR-6) — an auth check composes with it; no `BaseHTTPMiddleware` buffering concern for SSE |
| Request logging exists for audit-adjacent evidence | PR-6 `request.started`/`request.completed` (status + duration) on every HTTP request |
| Mutating vs read endpoints enumerated | see §9 |
| Flag-off byte-identity is the track rule | `PRODUCT_READINESS.md` §5 line 133; PR-6 OBS-9 precedent |

**Deferred by scope (NOT PR-2):** multi-tenancy, roles/RBAC, per-actor audit trail
(Phase 6, D-11 remainder), rate limiting / abuse controls (PR-5), UX polish (PR-1),
deployment/TLS (PR-8). PR-2 is the **authentication slice only**.

## 5. Proposed Architecture

### 5.1 Auth model

- **Default: auth off.** No new behavior. All `/api/*` reachable exactly as today.
- **Auth on** (opt-in flag, e.g. `AEGIS_AUTH=on` + one or more configured API keys):
  - Every request to the protected surface must present a valid key.
  - **Loopback auto-trust preserved by default** (Phase 6 goal: "localhost still
    auto-trusted"): requests whose immediate peer is `127.0.0.1`/`::1` are trusted unless a
    stricter mode is chosen. This keeps the local-first ergonomic and matches the extension.
  - Non-loopback (e.g. `0.0.0.0` bind for LAN) requires the key always.
- **Key verification:** constant-time compare (`secrets.compare_digest`) against the
  configured key(s); a single key is the simplest supported surface; multiple keys allowed
  so the extension and scripting can use separate keys.
- **Key transport:** standard `Authorization: Bearer <key>` header; the extension and
  test clients send it explicitly.

### 5.2 Mechanism (additive, composes with PR-6)

- A pure-ASGI auth middleware (same class style as `RequestContextMiddleware`) or a
  FastAPI dependency registered app-wide — decision to finalize in the contract. It runs
  **before** route handlers, records the decision, and 401s on failure.
- `/api/health` and `/api/health/dependencies` stay **unauthenticated** (liveness probes
  must work without keys). Every other `/api/*` route and the `/turn`, `/stop` handlers are
  protected when auth is on. Static `/` UI is unchanged (it is read-only product surface;
  its session APIs are protected).
- The middleware is **default-off**: no flag → no-op pass-through (byte-identical).
- Auth decisions are logged via the **existing** PR-6 stream: a rejected request surfaces
  as `request.completed` with status `401`. A dedicated `auth.failed` event would be a
  **PR-6 event-taxonomy amendment** — flagged as an open decision (§20), not assumed.

### 5.3 Extension keyed

- When auth is on, the PhishGuard extension holds a key in `chrome.storage` (popup
  settings) and sends `Authorization: Bearer` on `/api/lookup`, `/api/sessions`. No
  extension change when auth is off.

### 5.4 Session/report isolation

- Single-user scope: "isolation" means the protected surface (sessions, reports,
  evidence, graphs, plans, artifacts) is unreachable without a valid key once auth is on.
  No multi-actor separation (that is Phase 6).

## 6. Files Added

- `aegis/web/auth.py` (proposed) — key store + constant-time verifier + the auth
  dependency/middleware.
- `docs/specs/auth_contract_v1.md` (proposed, at contract-authoring gate).
- `tests/test_auth.py` (proposed drills).

## 7. Files Modified (proposed, additive)

- `aegis/web/server.py` — register the auth middleware/dependency when flag is on.
- `config/settings.py` — read `AEGIS_AUTH` (+ key source, see §17 dependency on PR-3).
- `phishguard/*` — optional key header when configured.
- `tests/test_observability.py` — no; auth tests are separate. No existing test file
  modified (331 floor stays byte-identical).

## 8. Files Unchanged

CR4/CR4-B/CR4-C frozen surfaces (`aegis/web/bus.py`, `aegis/web/driver.py`,
`aegis/conversation/plan.py`, participants, remediation, `aegis/storage/**`,
`aegis/artifacts/**`, `aegis/web/static/**`). Every existing test file.

## 9. API Changes

Protected surface (when `AEGIS_AUTH=on`, non-loopback or stricter mode):
- Mutating: `POST /api/sessions`, `/api/sessions/{sid}/answer`, `/api/sessions/{sid}/chat`,
  `/api/sessions/{sid}/report`, `/api/sessions/{sid}/_debug_emit`,
  `/api/sessions/{sid}/graph/rederive`, `/api/context/prefs`, `/api/intent`, `/turn`,
  `/stop`, `/api/participants/{pid}/delegate`, `/api/plans/*/decision|restart`,
  `/api/metrics/client`.
- Read: `/api/sessions`, `/api/sessions/{sid}/events` (+stream), `/evidence`, `/graph`,
  `/api/lookup`, `/api/context`, `/api/capabilities`, `/api/artifacts`,
  `/api/assistant`, `/api/participants`, `/api/plans/*`, `/api/reports/*`.
- **Never authenticated:** `/api/health`, `/api/health/dependencies` (liveness).
- Flag off → no API change at all.

## 10. Database Changes

None. Sessions/artifacts stay JSON-file stores (no tenant column — Phase 6).

## 11. Migration Strategy

Flag-gated; on = new behavior, off = today. No session/data migration.

## 12. Rollback Strategy

Unset the flag; delete the added middleware dependency. Byte-identical default restored.

## 13. Feature Flags

`AEGIS_AUTH` (new). Default **off**. Behavior change is impossible without it.

## 14. Performance Impact

One constant-time compare per protected request when on; a flag read + no-op when off.
O(1); no hot-path change.

## 15. Accessibility Impact

None (server-side auth; no UI change when off).

## 16. Security Impact

- Defense-in-depth against localhost CSRF/DNS-rebinding and accidental LAN exposure.
- Constant-time key compare; no keys in logs (PR-6 R-1 redaction already masks
  `authorization`/`token` keys and `Bearer` values).
- Open decision (§20): strict loopback mode (key even on loopback) as an escalation knob.

## 17. Testing Strategy

Drills (proposed, in `tests/test_auth.py`):
- Default off: full existing behavior; a no-key request succeeds (byte-identity lock).
- On + loopback: no-key loopback request succeeds (auto-trust); bad key → 401.
- On + non-loopback (simulated via test client): no key → 401; valid key → 200.
- Protected surface matrix: every §9 endpoint rejects without a key (when keyed mode).
- `/api/health` always 200 without key.
- **Regression floor: 331/331 unchanged; zero existing test-file edits.**
- Node harness: `node --check` on any touched `.mjs` (none expected).

## 18. Acceptance Criteria

- Auth proposal approved; contract `docs/specs/auth_contract_v1.md` authored and audited
  (seam-verified) before implementation.
- Flag-off byte-identity drill green; auth-on drills green; 331/331 floor preserved.
- `node --check` clean; frozen surfaces untouched.

## 19. Risks

| Risk | Mitigation |
|---|---|
| Auth leaks tokens into logs | PR-6 R-1 redaction covers `authorization`/`token`/`Bearer`; auth drill asserts no key bytes in log file |
| Breaking localhost ergonomics | Loopback auto-trust default; flag-off byte-identity |
| Scope creep into PR-5/PR-1/Phase 6 | Explicit §4 deferral list; contract audit |
| Middleware buffers SSE | Pure-ASGI (same pattern as PR-6 `RequestContextMiddleware`) — never `BaseHTTPMiddleware` |

## 20. Alternatives Considered

- **Always-on auth (no flag):** rejected — violates single-user local-first default
  (Phase 6: "no forced login").
- **Full RBAC/tenants now:** rejected — D-11 explicitly says don't bolt on half of the
  Phase 6 redesign; PR-2 is the partial retirement.
- **Per-endpoint decorators only:** accepted in principle, but a single dependency keeps
  coverage uniform; final form decided in the contract.
- **`auth.failed` log event:** preferred for triage, but it is a PR-6 taxonomy amendment —
  **open decision** for the owner (amend the closed taxonomy vs. rely on `request.completed`
  status 401).

## 21. Apple Rule

Anything that changes behavior ships behind `AEGIS_AUTH` (default off); nothing changes the
frozen CR4/CR4-B/CR4-C surfaces; the 331-test floor is load-bearing and untouched; no new
dependencies (stdlib `secrets`, existing FastAPI).

## Review Gate Record (PR-2)

| Decision | Status |
|---|---|
| Proposal review (structure, §2-§21) | PENDING |
| Scope boundaries (auth slice only; no PR-5 abuse / PR-1 UX / PR-8 deploy / Phase 6 RBAC) | PENDING |
| Loopback auto-trust default vs strict-mode knob (§5.1, §16) | PENDING — owner decision |
| `auth.failed` event vs status-only logging (§20) | PENDING — owner decision |
| API-key source: env (PR-2) vs PR-3 secret store (§17 dependency) | PENDING — owner decision |
| Contract authoring + audit (`auth_contract_v1.md`) | PENDING |
| Explicit implementation authorization | PENDING |
