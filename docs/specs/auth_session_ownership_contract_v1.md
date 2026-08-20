# PR-SEC-02 — Authentication + Session Ownership (contract v1)

> Gate row **PR-SEC-02** in `docs/proposals/PRODUCT_READINESS.md` (Identity +
> Authentication + Session Ownership). Retires the auth slice of debt item **D-11**
> and the pending PR-2 proposal decisions that this contract resolves. Scope: the
> smallest trustworthy identity/ownership boundary. This is a **binding contract** —
> implementation is authorized only by its close record (§11).

---

## 1. Objective

Determine **who is making a request** and guarantee they can only see, control,
download, and operate on assessments they are authorized to **own**:

- Unauthenticated users cannot reach protected assessment operations.
- Identity is established **server-side** from the presented credential — never from a
  client-supplied `sid`, header, or UI state.
- User A cannot read, answer gates for, stop, generate/download reports for, or
  manipulate the state of User B's sessions — nor see them listed, looked up, or
  resolved as "the current session".
- Guessing a session ID is insufficient (ownership binding + high-entropy ids).
- Session ownership survives restart and SSE reconnect.
- Authentication/authorization failure is deterministic and auditable.
- Development/demo behavior stays byte-identical under an explicitly defined
  development policy (the Apple Rule).

> **Pinned security property:** access is granted by `authenticated identity` **∧**
> `ownership match` — never by possession of a session id. Session-id entropy (§6.3
> G-02) is **defense-in-depth, not an authorization mechanism**. Even a perfect,
> unguessable sid is worthless without ownership; a broken ownership check is a
> critical vulnerability regardless of sid strength.

Target-decisions (PR-SEC-01) and identity-decisions (PR-SEC-02) stay **separate
security decisions**, composed per request:

```
Identity  →  Session ownership  →  Target authorization  →  Execution isolation  →  Engine execution
```

---

## 2. Scope boundaries

**In scope:** API-key identity, server-side identity resolution, session ownership
binding + persistence, per-route ownership enforcement, sid entropy hardening,
cross-owner reuse denial, report/artifact ownership mapping, deterministic 401/404 +
audit, horizontal-bypass test matrix.

**Deferred (NOT PR-SEC-02):** RBAC/roles, multi-tenant user registry or signup,
OAuth/SSO providers, token expiry/rotation/refresh (static keys), per-actor audit
trail, rate limiting / abuse controls (PR-SEC-04), deployment/TLS/reverse-proxy and
**browser-UI credential presentation** (PR-SEC-08), PhishGuard extension keying
(rides PR-SEC-08). Ownership is proven at the API boundary; the UI sending the key is
a deployment-layer integration and does not weaken the boundary.

---

## 3. Current architecture (verified 2026-08-16)

| Fact | Verified evidence |
|---|---|
| Zero authentication on the API surface | `aegis/web/server.py` — no auth dependency/middleware; every `/api/*`, `/turn`, `/stop` reachable with no credential (grep + live) |
| Session id = `uuid.uuid4().hex[:12]` (48-bit, guessable) | `aegis/web/driver.py:274` |
| No owner concept; `Registry.create` reuses ANY active session for the same target | `aegis/web/driver.py:266-277` |
| Session-scoped routes look up by sid only, no requester identity | `server.py` events/stream/answer/evidence/graph/rederive/_debug_emit/report/chat/plan (lines 545-810) |
| `/turn`, `/stop`, `/api/intent`, `/api/participants/{pid}/delegate` take `session_id` in the body | `server.py:398,411,393,486` |
| Plan endpoints resolve the session via `plan_mod.session_for_plan(REGISTRY, plan_id)` | `server.py:535-592` |
| Reports are global files `AEGIS_audit_*`; `/api/reports/{name}` downloads any | `server.py:813-827`; session record carries `report`/`data.report.path` (`driver.py` snapshot/to_dict) |
| Artifacts are session-linked (`artifact_registry.create(session.sid, ...)`, manifests support `sids=[...]`) | `server.py:420-436`; `aegis/artifacts` |
| Session persistence is a JSON round-trip `to_dict`/`from_dict` | `driver.py:193-225` — an `owner` field persists across restarts for free |
| Browser UI sends no credentials | `aegis/web/static/js/api.js:5-18` — `fetch` with only `Content-Type` |
| Correlation middleware + structured logging already exist | `aegis/observability/middleware.py` `RequestContextMiddleware`; `get_logger` (PR-6) |
| Existing authz-only checks (participant capability, plan consent) have no identity layer | `server.py:486-518, 555-578` |
| PR-2 proposal (2026-08-13) exists; defers ownership, proposed loopback auto-trust | `docs/proposals/PR2_Authentication_Authorization.md` §5.1/§5.4/§16/§20 |

---

## 4. Identity & authentication model

### 4.1 Enforcement modes

| Mode | Trigger | Behavior |
|---|---|---|
| **Anonymous (development default)** | no keys configured AND not production | Every request is identity `"anonymous"`; all sessions resolve to owner `"anonymous"`; **byte-identical to today** (Apple Rule). Decision records still written. |
| **Enforcement** | `AEGIS_AUTH=on` (any env) OR `AEGIS_ENV=production` | Every protected route requires a valid key from **any** peer address (strict — no loopback auto-trust). Missing/bad key → `401` + audit. |

Enforcement is opt-in exactly like PR-SEC-01's target enforcement; the demo floor runs
anonymous and is unchanged.

### 4.2 Identity

- One or more static API keys from `AEGIS_API_KEYS` (comma-separated).
- **Identity id** = first 16 hex chars of `sha256(key)` — a deterministic fingerprint
  used in records, audits, and ownership; the raw key never appears in logs or session
  data.
- Multiple keys ⇒ multiple identities (User A vs User B), enabling the horizontal
  bypass matrix without any user registry.

### 4.3 Key verification & transport

- `Authorization: Bearer <key>`; also accepted from `X-AEGIS-Key` for non-browser
  clients that cannot set the header (documented, both verified constant-time).
- Constant-time compare via `secrets.compare_digest` against every configured key.
- Malformed/missing/wrong key → deterministic `401 {"detail": "Unauthorized"}` —
  indistinguishable for missing vs wrong (no oracle), audited as `auth.denied` with no
  key bytes.
- Identity is derived **only** from the verified key. Any client-supplied `owner`,
  `identity`, or `sid`-derived identity field is ignored (requirement S-04).

### 4.4 Protected surface (enforcement)

- **Never authenticated:** `GET /api/health`, `GET /api/health/dependencies` (liveness
  probes must work without keys), static frontend (`/`, `/favicon.ico`, the static
  mount), `GET /api/metrics` (operational counters, no session data).
- **Authenticated (401 without a valid key):** every other `/api/*` route plus
  `/turn` and `/stop`:
  `POST /api/sessions`, `GET /api/sessions`,
  `GET/POST /api/sessions/{sid}/events(stream|answer|evidence|graph|plan|report|chat|rederive|_debug_emit)`,
  `/api/context`, `/api/context/prefs`, `/api/intent`, `/api/lookup`,
  `/api/capabilities`, `/api/assistant`, `/api/metrics/client`,
  `/api/artifacts`, `/api/artifacts/{aid}`, `/api/reports`, `/api/reports/{name}`,
  `/api/participants`, `/api/participants/{pid}`, `/api/participants/{pid}/delegate`,
  `/api/plans/{plan_id}` (+ decision/steps/restart), `/turn`, `/stop`.

---

## 5. Session ownership model

### 5.1 Binding

- `Registry.create(target, owner=identity)` stores `Session.owner`; serialized in
  `to_dict` and restored in `from_dict` (survives restart; round-trip tested).
- Anonymous mode: `owner = "anonymous"` for all sessions.
- **Immutability (pinned):** `owner` is assigned **exactly once, at session
  creation**, and is immutable for the session's lifetime. No API, browser-controlled
  field, reconnect, supplied sid, or session-mutation request can change it. A
  restored session keeps the persisted owner. Client-supplied owner values are
  ignored (S-04, C-03).

### 5.2 Effective-owner rule (deterministic, fail-closed)

- `session.owner or "anonymous"` is the **effective owner** (legacy/restored sessions
  without an `owner` field are unowned → `"anonymous"`).
- Anonymous mode: effective identity is `"anonymous"` ⇒ matches every session.
- Enforcement: effective identity is the key fingerprint ⇒ a session whose effective
  owner is `"anonymous"` (legacy, never-claimed) is unreachable by any keyed identity
  (fail-closed; such sessions remain visible only in anonymous mode).

### 5.3 Per-route ownership check

Every session-scoped operation resolves the session, then requires
`effective_owner(session) == identity`:

| Route | Action User B cannot take on User A's session |
|---|---|
| `GET /api/sessions/{sid}/events`, `/events/stream` | read A's events/findings; connect to A's SSE stream |
| `POST /api/sessions/{sid}/answer` | answer A's gates |
| `POST /stop`, `handle_stop` (body `session_id`) | stop A's scan |
| `POST /api/sessions/{sid}/report` | generate A's report |
| `GET /api/reports/{name}` | download a report owned by A (report→session mapping, §5.4) |
| `GET /api/sessions/{sid}/evidence`, `/graph`, `/plan` | read A's evidence/attack-graph/plan |
| `POST /api/sessions/{sid}/graph/rederive`, `/_debug_emit` | manipulate A's derived state |
| `POST /api/sessions/{sid}/chat` | chat over A's context |
| `POST /turn`, `/api/intent` (body `session_id`) | drive A's remediation/verification/explore state |
| `POST /api/participants/{pid}/delegate` | delegate goals into A's session |
| `GET /api/plans/{plan_id}`, `/decision`, `/steps/{i}/decision`, `/restart` | read/decide/restart A's plan (via `session_for_plan`) |
| `GET /api/artifacts?sid=` (scoped), `GET /api/artifacts/{aid}` | list/download A's artifacts (artifact→session, §5.4) |

**Denied response:** `404 {"detail": "Session not found"}` — indistinguishable from a
nonexistent sid (no existence disclosure), audited as `auth.forbidden` with the
requesting identity fingerprint and the target's effective owner. A request with an
invalid key never reaches the ownership check (401 first).

### 5.4 Report and artifact ownership mapping

- **Report download** (`GET /api/reports/{name}`): resolve the owning session by
  scanning `REGISTRY` for the session whose `report` or `data.report.path` basename
  equals `name` (deterministic; unowned → 404). Ownership check on that session, then
  serve the file. No session owns the file ⇒ 404 (traversal guard preserved).
- **Artifacts** (`GET /api/artifacts/{aid}`): resolve the session id from the artifact
  manifest, ownership-check it, then serve. `GET /api/artifacts?sid=` filters to owned
  sessions; a foreign `sid` filter yields only that user's artifacts (foreign sid ⇒
  empty list, not 404, per the existing list semantics).

### 5.5 Reuse rules (pinned)

- **Same target + same owner + active reusable session → MAY reuse** (returns the
  existing sid).
- **Same target + different owner → MUST NOT reuse** — a new session is created and
  owned by the requester. Reuse must never return another identity's sid or session
  object.
- This removes the sid-leak/control path in the current reuse logic
  (`driver.py:270-273`), which reuses by target alone.

### 5.6 Global but identity-scoped reads

- `GET /api/sessions` lists only the caller's sessions (anonymous mode: all — today's
  behavior).
- `GET /api/lookup` and `GET /api/context` resolve the default session **within the
  caller's own set** in enforcement mode (anonymous: unchanged).

---

## 6. Bypass-class matrix (deterministic test suite = definition of done)

Each row is a bypass class; vectors are exact test inputs. Expected results are with
**enforcement on**. The same inputs in anonymous mode must succeed byte-identically.

### 6.1 Authentication (A-*)

| # | Bypass class | Vector | Expected |
|---|---|---|---|
| A-01 | No credential | every protected route, no header | 401 + `auth.denied` |
| A-02 | Malformed header | `Authorization: Basic xxx`, empty Bearer, garbage | 401 (indistinguishable from A-01) |
| A-03 | Wrong key | `Bearer <valid-key-of-B>` vs identity A route | 401/… |
| A-04 | Health exempt | `/api/health`, `/api/health/dependencies`, `/api/metrics` without key | 200 |
| A-05 | Static exempt | `/`, `/favicon.ico`, a static asset without key | 200 |
| A-06 | Loopback no-trust | enforcement + request from simulated `127.0.0.1` peer without key | 401 (strict — resolved decision) |
| A-07 | Key bytes in logs/records | trigger 401/403/create with a key; inspect log file + session record | no key bytes; fingerprint only |

### 6.2 Ownership (O-*) — User B vs User A's session

| # | Bypass class | Vector | Expected |
|---|---|---|---|
| O-01 | Read events | B: `GET /api/sessions/{A.sid}/events` | 404 + `auth.forbidden` |
| O-02 | Answer gates | B: `POST .../answer` | 404 |
| O-03 | Stop | B: `POST /stop {session_id: A.sid}` | 404 |
| O-04 | Generate report | B: `POST .../report` | 404 |
| O-05 | Download report | B: `GET /api/reports/{A.report_name}` | 404 |
| O-06 | Evidence/graph/plan | B: `GET .../evidence`, `/graph`, `/plan` | 404 |
| O-07 | Rederive / debug | B: `POST .../graph/rederive`, `/_debug_emit` | 404 |
| O-08 | Chat | B: `POST .../chat` | 404 |
| O-09 | Turn / intent / delegate | B: `POST /turn`, `/api/intent`, `/api/participants/user/delegate` w/ A.sid | 404 |
| O-10 | Artifacts | B: `GET /api/artifacts?sid={A.sid}` → empty; `GET /api/artifacts/{A.aid}` | empty / 404 |
| O-11 | Plans | B: `GET /api/plans/{A.plan_id}`, decision, steps, restart | 404 |
| O-12 | List/lookup/context | B: `GET /api/sessions`, `/api/lookup?url=`, `/api/context` | A's sessions absent; default session = B's (or none) |
| O-13 | Same target reuse | A creates `http://x/`; B `POST /api/sessions {target: http://x/}` | new sid owned by B (not A's) |
| O-14 | Anonymous vs keyed | enforcement: keyed identity requests an unowned legacy session (owner=None) | 404 (fail-closed) |
| O-15 | Inverse isolation | A creates S1; B creates S2 | A never receives S2, B never receives S1 — on events, list, lookup, context, plans, artifacts, reports |
| O-16 | Side-channel integrity | B runs its full 404 probe suite against S, then A re-accesses S | A fully intact (read/answer/stop/report all normal); B's probes cause **no state mutation** on S; only audit rows |

> **Pinned (exhaustive boundary):** the ownership check covers **every** indirect path
> to session data — events, findings, risk, evidence, graph, plan, remediation and
> verification state, context, lookup, SSE, commands (`/turn`, `/intent`, `/stop`,
> `/delegate`), artifacts, and report generation/download. Non-owner and unknown-sid
> both return 404 (no sid-existence oracle, G-03).

### 6.3 Sid strength (G-*)

| # | Bypass class | Vector | Expected |
|---|---|---|---|
| G-01 | Sid guessing | enumerate/forge sids; ownership + high-entropy ids | 404/401; no valid guess in bounded attempts |
| G-02 | Entropy floor | new session ids from `secrets` (128-bit, e.g. `token_hex(16)`) | asserted format/entropy; legacy 12-hex sids still load |
| G-03 | Existence oracle | B requests A's sid vs nonexistent sid | identical 404 (no oracle) |

> **Pinned: entropy is defense-in-depth, never an authorization mechanism.** Access is
> granted by `authenticated identity` **∧** `ownership match`, never by possessing a
> session id. G-01/G-02 exist so ids are impractical to guess; the O-* matrix exists
> because a leaked or guessed sid must still be worthless without ownership. A
> regression that breaks any O-* check is **critical** even when all G-* checks pass.

### 6.4 Continuity (R-*)

| # | Bypass class | Vector | Expected |
|---|---|---|---|
| R-01 | Ownership survives restart | create w/ owner A; persist; reload `from_dict`; A accesses, B 404 | round-trip green |
| R-02 | SSE reconnect | B connects to A's stream → 404; A reconnects with `Last-Event-ID` → streams own events | ownership enforced at connect |
| R-03 | Legacy sessions anonymous-mode | ownerless persisted session in anonymous mode | reachable (today's behavior) |

### 6.5 Client influence (C-*)

| # | Bypass class | Vector | Expected |
|---|---|---|---|
| C-01 | Client-supplied identity | `POST /api/sessions` + body/header `owner: "A"` / `identity` / spoofed `Authorization` while keyed as B | identity always from verified key; session owned by B |
| C-02 | Sid-only authority | B submits A's sid in any session-scoped route with B's own valid key | 404 (sid alone is insufficient) |
| C-03 | Owner mutation attempts | `X-AEGIS-Owner: userB`, `?owner=userB`, `{"owner":"userB"}`, client-supplied `sid` field | ignored — identity/owner derive **only** from the verified credential; owner stays the creator |

---

## 7. Requirements (S-01…S-10)

- **S-01** Protected-surface matrix (A-01..A-07) enforced by a single authn choke point
  (FastAPI dependency) applied before route handlers; health/metrics/static exempt.
- **S-02** Constant-time key verification; identity = key fingerprint; raw keys never in
  logs, session records, or audit.
- **S-03** Ownership check on every session-scoped route (§5.3) returning 404 +
  `auth.forbidden` audit; invalid-key requests never reach ownership.
- **S-04** Identity is derived server-side from the verified key only; client-supplied
  identity/owner inputs are ignored.
- **S-05** `Session.owner` bound at create, persisted (`to_dict`/`from_dict`), restored
  across restart (R-01).
- **S-06** High-entropy session ids for new sessions; legacy sid load preserved (G-02).
  **Pinned: sid entropy is defense-in-depth only, never an authorization control** —
  access is granted by authenticated identity + ownership match, not sid possession.
- **S-07** Cross-owner reuse denied; same-owner reuse preserved (O-13).
- **S-08** Report/artifact download ownership mapping (§5.4) with traversal guard
  preserved.
- **S-09** Anonymous mode (default) is byte-identical: no key paths, all sessions
  `"anonymous"`, zero behavior change (Apple Rule; full-floor regression).
- **S-10** Failure is deterministic: `401` authn, `404` authz, `200` health; every
  denial emits `auth.*` audit with fingerprint.
- **S-11** `Session.owner` is immutable: assigned once at creation, never changeable
  by any API, client field, reconnect, supplied sid, or mutation request (C-03, R-01).
- **S-12** Exhaustive ownership on every indirect session resource (events, findings,
  risk, evidence, graph, plan, remediation/verification state, context, lookup, SSE,
  artifacts, reports, commands) — non-owner → 404 identical to unknown sid
  (O-01..O-16).

---

## 8. Configuration surface

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_API_KEYS` | empty | comma-separated keys; empty ⇒ anonymous mode |
| `AEGIS_AUTH` | off | `on`/`1`/`true` ⇒ enforcement (strict, even on loopback) |
| `AEGIS_ENV` | `development` | `production` forces enforcement on (like PR-SEC-01) |

Enforcement = `AEGIS_AUTH on` OR `AEGIS_ENV == "production"`. Anonymous = not
enforcement. No loopback trust knob in v1 (strict is the only enforced behavior —
resolved decision). **Enforcement with an empty key set is fail-closed**: no identity
can be established, so every protected request is 401 (configuring `AEGIS_API_KEYS`
under enforcement is a deployment responsibility, PR-SEC-08).

---

## 9. Decision record & audit

- Session record (additive): `owner` (fingerprint or `"anonymous"`), serialized with the
  session; no key bytes.
- Audit events (structured, via existing `get_logger`):
  - `auth.denied` — 401: `{identity: <fingerprint-or-none>, reason}`; never key bytes.
  - `auth.forbidden` — 404 ownership: `{identity, target_owner, reason}`.
  - `auth.identity` — on session create: `{sid, identity, owner}` (attests the binding).
- Keys pass the existing redactor (`observability/redact.py`, R-1) — asserted by an
  A-07 log-inspection test.

---

## 10. Testing strategy (gate lifecycle: spec → matrix → implement → test → adversarial → live verify → close)

### 10.1 Unit (`tests/test_auth_ownership.py`)
Identity resolution/fingerprint, constant-time verify (valid/invalid/malformed),
effective-owner rule (owned/unowned/legacy), `to_dict`/`from_dict` owner round-trip,
**owner immutability (no persistence or API path can alter a stored owner)**, reuse
per-owner (O-13) with same-owner reuse / cross-owner MUST-NOT-reuse, sid entropy
(G-02), report→session + artifact→session mapping, fail-closed unknown owner (O-14).

### 10.2 API (`tests/test_auth_api.py`)
`TestClient` with two keyed identities (A, B) + anonymous: the A-01..A-07 authn matrix,
the O-01..O-16 ownership matrix **including inverse isolation (A/S1 vs B/S2, neither
side ever receives the other's session) and side-channel integrity (B's full 404 probe
suite causes no state mutation on A's session)**, G-01..G-03, R-01 (persist/reload),
C-01..C-03 (client-supplied identity/owner/sid never changes the server's decision).
Health/static exempt. Anonymous mode: full existing surface without keys succeeds.

### 10.3 Adversarial
Cross-identity same-target reuse; owner-spoof body/header attempts; plan-id and report
download traversal against another owner; `_debug_emit` (E2E control) gated by
ownership; SSE stream ownership at connect; key bytes never in log file after a
denial/creation burst; identity oracle (missing vs wrong key → identical 401 body).

### 10.4 Live verify
Two-key live server (enforcement on, isolated data dir, fresh port): A creates + scans
the allowlisted demo target; B's full matrix → 401/404 with `auth.*` audit rows; report
generated by A and B-download → 404; restart the server, A still owns; anonymous
instance (default) remains byte-identical. All against the real resolver + demo target.

### 10.5 Close
Green when 10.1-10.4 pass, the full pytest floor + Node harnesses + live demo golden
path are green in anonymous mode, and §6 rows hold. Close record appended at §14.

---

## 11. Non-goals / deferrals

- RBAC/roles, multi-tenant user registry, signup/login flows → **PR-SEC-06** (tenancy).
- OAuth/SSO providers, token TTL/rotation/refresh → **PR-SEC-03** (secrets/config).
- Per-actor audit trail → **PR-SEC-06**.
- Rate limiting / scan-cost abuse controls → **PR-SEC-04** (abuse, PR-5).
- Deployment, TLS, reverse-proxy, **browser-UI credential presentation**, PhishGuard
  keying → **PR-SEC-08** (production deployment).
- Execution isolation / TOCTOU closure → **PR-SEC-05**.

---

## 12. Risks

| Risk | Mitigation |
|---|---|
| Authn gate leaks key bytes | fingerprint-only records; A-07 log inspection; redactor R-1 |
| Missing/wrong-key oracle | identical 401 body for missing/malformed/wrong |
| Ownership 404 leaks existence | non-owner and nonexistent sid return identical 404 (G-03) |
| Reuse path leaks sid / grants control | same-owner-only reuse (O-13) |
| Legacy sessions locked out under enforcement | documented fail-closed rule (O-14); anonymous mode unchanged |
| UI breaks under enforcement | explicitly deferred to PR-SEC-08; boundary still holds at API (documented, not a gap) |
| Demo floor regression from default mode | anonymous = zero behavior change; full-floor + harness + live regression in 10.5 |

---

## 13. Resolved decisions (from PR-2 open items)

| PR-2 open decision | PR-SEC-02 resolution |
|---|---|
| Loopback auto-trust vs strict | **Strict** — key required even from `127.0.0.1`/`::1` when enforcing |
| `auth.failed` event vs status-only | **`auth.denied`/`auth.forbidden`/`auth.identity`** structured events |
| API-key source: env vs PR-3 store | Env (`AEGIS_API_KEYS`) for v1; rotation/secrets store in PR-SEC-03 |
| Ownership (deferred by PR-2 §5.4) | **In scope** — §5, the core of this gate |
| Non-owner response | **404 Session not found** (no existence disclosure) |
| Cross-owner target reuse | **Deny** — new session owned by requester |

---

## 14. Close record — PR-SEC-02 (authentication + session ownership)

**Status: CLOSED.** Contract implemented, tested, adversarial-verified, live-verified,
and regressed. Demo environment and anonymous-mode floor untouched.

### 14.1 Shipped

- `aegis/web/auth.py`: `fingerprint` (sha256 → 16 hex), `effective_owner` (legacy →
  `"anonymous"`), `is_protected` (§4.4 surface), constant-time `identity_from_scope`,
  `current_identity`, pure-ASGI `AuthMiddleware` (401 gate + identity recording; inner
  to `RequestContextMiddleware` so denials carry `request_id` and `request.completed`
  observes the 401).
- `config/settings.py`: `AEGIS_API_KEYS`, `AEGIS_AUTH`, `AUTH_ENFORCEMENT` (fail-closed
  when enforcing with an empty key set).
- `aegis/web/driver.py`: `Session.owner` (bound at create, persisted, restored),
  `secrets.token_hex(16)` 128-bit sids, same-owner-only reuse, and **`list()` dedup keyed
  by `(target, owner)`** so one identity's scan of a target can never mask another's.
- `aegis/web/server.py`: `AuthMiddleware` registration + `_session_or_404`/`_owns`/
  `_session_for_report`/`_owned_sids` threaded through every session/artifact/report/plan
  route; identity-scoped list/lookup/context/artifacts/reports under enforcement only.
- `aegis/context/__init__.py`: `resolve(..., owner=None)` filters every candidate
  (bound/asset/pinned/latest) by owner; `None` in anonymous mode = byte-identical.
- `aegis/commands/*`: `route(..., owner=...)` → `ctx.owner`; `handle_scan` creates with
  the requester's owner. `aegis/conversation/plan.py`: step execution sets `ctx.owner`
  from `effective_owner(session)`.

### 14.2 Verification

- **Tests (48 new; full floor 452 passed, 0 failed):** `tests/test_auth_ownership.py`
  (20) — fingerprint, effective-owner/legacy, protected surface, credential parsing,
  identity-under-enforcement, owner round-trip + legacy, sid entropy, reuse rules,
  `(target, owner)` dedup incl. the masking regression; `tests/test_auth_api.py` (28) —
  A-01..A-07 authn gate, O-01..O-16 ownership matrix incl. O-15 inverse isolation and
  O-16 client-supplied-identity integrity, G-01 sid-knowledge grants nothing, R-01..R-03
  reuse, C-01..C-02 owner immutability, anonymous byte-identity.
- **Live two-key verify** (enforcement on, keys `key-a`/`key-b`, fresh data dir, port
  8790; 33/33 checks): 401 without/with-wrong key; B 404s every A surface; list/lookup/
  context identity-scoped; A and B scanning the same target produce separate sessions
  (R-02), A's list/context stay intact (the masking bug this gate found + fixed);
  spoofed `owner` in body ignored (C-01); **restart preserves ownership** (B still 404,
  A still 200); anonymous default instance on the same data dir shows everything with no
  keys (byte-identical). Audit rows present: `auth.denied` (2), `auth.forbidden` (9),
  `auth.identity` (3), `target.authorization` (3), `request.completed` (32). No key
  bytes in any log line.
- **Regression:** demo server (`127.0.0.1:8777`, PID 20684) and target `127.0.0.1:8123`
  untouched; golden session `a94873618763` + interrupted `a9d654bd37ec` intact; all 9
  Node harnesses (store/transport/slice2/3/3-boot/4/modal/panel/live-state) green in
  anonymous mode.

### 14.3 Found during the gate (fixed in-gate)

- **List-masking (regression found in live verify):** `Registry.list()` deduped by target
  before the owner filter, so the newest session for a shared target (possibly another
  identity's) masked an owner's own session from `GET /api/sessions` and `/api/context`.
  Fixed by keying the dedup on `(target, owner)`; anonymous mode collapses to target and
  stays byte-identical. Locked in with dedicated unit tests.

### 14.4 Boundaries held

Identity → session ownership → target authorization (PR-SEC-01) → execution isolation
(PR-SEC-05) remain separate decisions. Deferred per §11: RBAC/tenancy (PR-SEC-06), token
rotation/secrets store (PR-SEC-03), rate limiting (PR-SEC-04), UI credential
presentation/deployment/TLS (PR-SEC-08). Browser UI under enforcement is a documented
PR-SEC-08 responsibility, not a gap at the API boundary.
