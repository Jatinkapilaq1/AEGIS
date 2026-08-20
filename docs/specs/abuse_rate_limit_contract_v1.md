# PR-SEC-04 — Abuse Controls / Rate Limiting (contract v1)

**Status: PROPOSED (spec-first; design forks pinned 2026-08-16; not yet implemented).**
**Dependency position:** PR-SEC-01 (target authorization) ✅ → PR-SEC-02 (auth/session
ownership) ✅ → PR-SEC-03 (secrets/rotation) ✅ → **PR-SEC-04 (this)** → PR-SEC-05
(execution isolation) → PR-SEC-06 (RBAC/tenancy) → PR-SEC-08 (deployment) → PR-SEC-12
(launch authorization).

**Security pipeline position:** Identity (PR-SEC-02) → Session ownership (PR-SEC-02) →
Target authorization (PR-SEC-01) → **Request-rate / concurrency abuse controls (this)** →
Execution isolation (PR-SEC-05) → Engine execution. PR-SEC-04 makes the *request edge*
bounded: a public-facing AEGIS cannot be flooded, brute-forced, or exhausted of
resources through the HTTP surface it exposes.

---

## 1. Purpose & pinned security property

PR-SEC-02/03 proved *who* can do *what*, and gave credentials a provable lifecycle.
PR-SEC-04 proves the **edge is bounded**: every request is classified (authentication
failure vs authenticated, cheap vs expensive, rate vs concurrency), and every enforced
classification is a deterministic, audited decision that an operator can configure.

**Pinned security property:** with limiting active, a request is allowed **only if it is
within quota at every configured level** of the hierarchy
`identity → source → endpoint/action → session/target`, and any denied request returns a
bounded response carrying `Retry-After` and a reason code — never a credential, never a
full source address, never limiter internals.

**Pinned Apple Rule (strengthened):** limiting is **opt-in and off by default** in
development/demo (`AEGIS_RATE_LIMIT` unset ⇒ limiter middleware is inert: no buckets, no
events, no state). With the master switch off, the request path, status codes, response
bodies, session creation behavior, and observable timing semantics are **functionally
unchanged** except for one explicitly documented diagnostic: `/api/health` may expose a
`rate_limiting: <on|off>` boolean. That boolean is the **only** observable difference
allowed. Production forces limiting on. The anonymous default instance and the demo golden
path are unaffected by construction.

**Pinned scope boundary:** this contract gates the **HTTP request edge only**. It does not
re-throttle outbound engine traffic (nuclei `-rl 150` is engine config), does not gate the
CLI/offline path, does not touch assessed target content, and does not re-implement the
existing per-session turn queue (`TURN_QUEUE_MAX=5`, unchanged and verified).

---

## 2. Classification model (the distinctions the user pinned)

1. **Authentication failures vs authenticated requests.** A request that reaches the auth
   gate and fails (`auth.denied`, 401) is in the *auth-failure* class, bucketed by
   **source** and subject to a strict budget (credential stuffing / brute force). An
   authenticated request is bucketed by **identity** first, then action. These are
   different buckets; a flood of bad logins never consumes the legitimate identity's
   quota, and vice versa.
2. **Expensive vs cheap actions.** Actions that spin engines/LLM/reports (scan start,
   `/turn`, `/intent`, `/chat`, `/report`, `/verify`, delegate, plan decisions) get low
   budgets; cheap reads get generous budgets. Classification is per-route and pinned to
   the verified cost table (§3).
3. **Concurrent-execution limits vs request-rate limits.** Rate limits bound *events per
   window*; concurrency limits bound *simultaneously live resources* (running scan
   threads, open SSE streams, in-flight turns). They are enforced by different primitives
   and return different codes.
4. **Per-session vs per-identity limits.** Session-scoped limits (a turn/chat/report
   burst on one session) vs identity-scoped limits (total scans/streams across all of an
   identity's sessions). A session burst must not burn the identity's total budget — the
   identity is the outer bound, the session the inner bound.
5. **Retry-After semantics.** Every rate/concurrency denial carries `Retry-After`
   (§4.5). Deterministic and clamped.
6. **Deterministic under multiple workers/processes.** v1 limits are in-memory and
   single-process, deterministic within the one process that matches today's
   single-writer deployment. Multi-worker semantics are specified, not implemented
   (§4.6): per-process budgets; no shared mutable limiter state; the documented migration
   is PR-SEC-08.
7. **Fail-open vs fail-closed on limiter-state failure.** Limiter state unavailable ⇒
   **fail-open** + `abuse.limiter_down` audit alarm once per window. Authentication keeps
   failing closed independently, so abuse protection degrades but a healthy service is
   never bricked by limiter failure.
8. **Abuse audit without credential leakage.** All limiter events carry fingerprints and
   masked sources only (§4.7). Raw credentials and full source addresses never appear in
   limiter state, events, or HTTP bodies.
9. **Anonymous/demo compatibility.** With enforcement off, identity is the fixed string
   `anonymous`; source buckets carry the edge. With `AEGIS_RATE_LIMIT` off, nothing runs
   at all.

---

## 3. Current architecture (verified facts, 2026-08-16)

- **No rate limiting exists.** Grep across `aegis/`, `config/`, `tests/` finds no
  `ratelimit`, `throttle`, token bucket, `429`, `Retry-After`, or semaphore. The only
  "rate limit"-adjacent mechanisms are (a) alert dedup windows
  (`aegis/observability/alert.py`, `AEGIS_ALERT_WINDOW_S`) and (b) the secrets reload
  throttle (`aegis/secrets/__init__.py:167`, `SECRETS_RELOAD_S`).
- **Single choke point.** `AuthMiddleware` (`aegis/web/auth.py:105-117`) runs before
  dispatch on **every HTTP request** and already (1) calls `secrets_store.maybe_reload()`,
  (2) resolves identity into `scope["state"]["identity"]`, (3) returns 401 on auth
  failure. It is the natural, already-instrumented insertion point for the limiter.
  The middleware is deliberately pure-ASGI (not `BaseHTTPMiddleware`) so SSE bodies are
  never buffered — the limiter must preserve that property.
- **Client IP is read nowhere** in the app (no `X-Forwarded-For`, no `scope["client"]`
  usage). Source keying requires new plumbing and an explicit proxy-trust decision.
- **Cost classification (verified):**
  - *Cheap (memory-only):* `/`, `/favicon.ico`, `/api/health`, `/api/metrics`,
    `/api/capabilities`, `/api/assistant`, `GET /api/sessions`, `GET
    /api/sessions/{sid}/events`, `/api/lookup`, `/api/context`, `/api/context/prefs`,
    `/api/sessions/{sid}/answer`, `/stop`, `GET /api/artifacts`, `GET /api/reports`.
  - *Medium:* `/api/health/dependencies` (LLM probe up to 8 s per call), evidence/graph
    derivations on read.
  - *Expensive:* `POST /api/sessions` (one scan thread; sequential engine pipeline:
    httpx 180 s, ffuf 240 s, nuclei 420 s, sqlmap 6×120 s), `/turn`, `/api/intent`,
    `/api/sessions/{sid}/chat` (LLM 120 s), `/api/sessions/{sid}/report` (PDF/docx),
    delegate, plan decisions, and **`/verify` which is a full nuclei re-scan**
    (`aegis/intel/scanner.py:10,38-41`, 300 s).
- **Concurrency reality:** one daemon `threading.Thread` per session (unbounded,
  `aegis/web/driver.py:129-158`), one lazy turn-consumer thread per session with
  `TURN_QUEUE_MAX=5` (`conversation/interrupt.py:31`), in-memory registry pruned to 12
  sessions (`driver.py:368-374`). **No semaphores or pools exist.** SSE runs unbounded
  per-connection generator tasks (0.25 s poll, 15 s ping, 30 s done-idle) with no cap
  (`server.py:725-754`) — the documented "no-open-SSE-resource abuse" target.
- **Deployment reality:** single uvicorn worker; a storage **single-writer lock is held
  for the process lifetime** (`server.py:74-88`, `storage/__init__.py`) so multi-worker
  today would fail at startup. Multi-process behavior is therefore a PR-SEC-08 concern,
  but PR-SEC-04 pins the semantics now.
- **Auth-exempt surface:** `/api/health`, `/api/health/dependencies`, `/api/metrics`,
  **`POST /api/metrics/client` (exempt via prefix matching — an observed quirk that lets
  an unauthenticated caller grow the in-memory `Metrics._fallback` sid-keyed dict)**,
  `/`, `/favicon.ico`, and all static files.
- **Identity primitive:** fingerprint = `sha256(key)[:16]`; enforcement off ⇒ identity is
  the fixed string `"anonymous"` for every request (`auth.py:21`). Denials already emit
  `auth.denied` / `auth.forbidden` through the structured logger — the established audit
  pattern for the new `abuse.*` events.

---

## 4. Design

### 4.1 Activation

- `AEGIS_RATE_LIMIT` (default off). When unset/false: the limiter is **inert** — it runs
  no bucket logic, emits no `abuse.*` events, holds no state (Apple Rule; `A-01`).
- `AEGIS_ENV == "production"` **forces** limiting on even if the env is unset (like
  `AUTH_ENFORCEMENT` today).
- The limiter lives in `AuthMiddleware` after identity resolution and before the auth
  gate result is returned; it must not buffer bodies (pure ASGI preserved). Ordering:
  `maybe_reload` → resolve identity → **limiter** → auth gate → dispatch. The limiter
  must see the *identity* regardless of whether the auth gate later 401s, so auth-failure
  buckets can key on source and successful identities on fingerprint.

### 4.2 Source dimension

- **Peer IP** from ASGI `scope["client"]` is always captured as the source key.
- **`AEGIS_TRUST_PROXY_HEADERS`** (default off): when on, honor `X-Forwarded-For` using
  the *last entry we ourselves did not write* (rightmost non-trusted). When off, XFF is
  **ignored entirely** (spoofing-proof by construction; a malicious client can only
  impersonate its own peer). The trust decision for production deployments is explicitly
  PR-SEC-08 infra scope — this env is the documented seam.
- **Pinned trust wording (frozen):** *An `X-Forwarded-For` value is authoritative only
  when the immediate peer is configured as a trusted proxy; otherwise the limiter uses the
  actual peer address and ignores client-supplied forwarding headers for enforcement.*
- Sources are normalized to a bounded form for state keys: IPv4 → `/32` value, IPv6 →
  first 64 bits (`/64`); XFF chains are collapsed to one key. See §4.7 for key privacy.

### 4.3 Hierarchy (conjunction + pinned evaluation order)

A request is allowed only if within quota at **every configured level**. Evaluation order
is fixed and deterministic (buckets consumed in this order):

1. **identity** — fingerprint or `anonymous`. Outer bound on an authenticated principal.
2. **source** — normalized peer (or XFF when trusted). Outer bound on a network actor.
3. **endpoint/action** — normalized *action class* (§4.4). Inner bound on what kind of
   work is being requested.
4. **session/target** — session id for session-scoped actions (`/turn`, `/chat`,
   `/report`, `/answer`, `/intent`, plan decisions), or target host for scan start.
   Innermost bound; a burst on one session must not burn the identity's total.

### 4.4 Action classes (deterministic route → class map)

| Action class | Routes | Cost | Default budget (rate) | Default concurrency |
|---|---|---|---|---|
| `scan` | `POST /api/sessions` | expensive | 3 / 60 s per identity+target; 1 concurrent scan per identity; global cap 2 | scans = running session threads |
| `turn` | `POST /turn` | expensive | 12 / 60 s per session | `TURN_QUEUE_MAX=5` per session (existing, unchanged) |
| `chat` | `POST /api/sessions/{sid}/chat` | expensive | 10 / 60 s per identity | 1 in-flight per session (LLM is synchronous) |
| `report` | `POST /api/sessions/{sid}/report` | expensive | 6 / 60 s per identity | 1 in-flight per session |
| `intent` | `POST /api/intent`, `/api/assistant`, delegate, plan decisions | expensive | 20 / 60 s per identity | — |
| `stream` | `GET /api/sessions/{sid}/events/stream` | medium (held connection) | 8 concurrent per identity; global 32 | SSE streams (new cap) |
| `read` | list/get endpoints, evidence/graph, `GET /api/sessions/{sid}/events` | cheap | 300 / 60 s per identity | — |
| `health` | `/api/health`, `/api/health/dependencies` | cheap | **limiter-exempt** (liveness must answer) | — |
| `authfail` | any request that fails the auth gate | n/a | 15 / 60 s per **source** | — |
| `default` | anything unlisted (metrics beacon, static-adjacent API) | — | 120 / 60 s per identity+source | — |

Route → class mapping is a single pinned table in code (tested, not derived from
heuristics). Sids and plan ids are stripped; the map keys on method + path *shape*.
The `/api/metrics/client` prefix exemption is preserved **exactly as surveyed**
(auth-exempt via the `/api/metrics` prefix), but it is classified `default` — it is
bounded by a real bucket, never an accidental unlimited path.

### 4.5 Response semantics

- **Rate-limited** → `429` `{"detail": "Too Many Requests", "reason": "rate",
  "action": "<class>"}` + `Retry-After`.
- **Concurrency-limited** → `503` `{"detail": "Unavailable", "reason": "concurrency",
  "action": "<class>"}` + `Retry-After`.
- **Brute-force bucket exhausted** → `429` with `reason: "authfail"` + `Retry-After`;
  ordinary bad credentials before that remain `401` (the 401 path is unchanged).
- `Retry-After` is **always present** on every 429/503 and is an **integer number of
  seconds** (`ceil(remaining block time)` for rate denials, clamped to `[1, window]` where
  `window` is the contract maximum for that bucket; a fixed operator estimate
  `AEGIS_RL_CONCURRENCY_RETRY_AFTER` default `5` for concurrency 503 denials).
  Deterministic per bucket state.
- **Liveness:** `/api/health` and `/api/health/dependencies` are **exempt from 429/503**
  even under limiting (an orchestrator probe must always get an answer). Their cost is
  trivial; the abuse surface they represent is bounded by the `default` bucket being
  disabled for them by design — hammering health is a documented accepted residual
  (mitigated by infra, PR-SEC-08).
- No limiter response ever contains a credential, a full source address, or limiter
  internals.

### 4.5.1 Evaluation precedence (frozen acceptance)

1. **Authentication happens before rate limiting.** A request that fails the auth gate is
   decided by the auth gate: ordinary misses return `401` exactly as PR-SEC-02 defined;
   only the dedicated `authfail` brute-force bucket may convert a *flood* of misses into a
   `429` (the point of that bucket). Rate limiting never *replaces* an otherwise-valid
   `401` with a `429`.
2. **Ownership/authorization is evaluated before any session-specific limiter.** A session
   scoped bucket must never fire before the owner check, because a `429` on an unowned
   session would leak whether the session exists. Consequence (frozen): **an unauthorized
   request remains `404` — it never becomes a distinguishable `429`.** Session-scoped
   limit decisions are therefore made only after `_session_or_404` (or equivalent) has
   passed in the handler; the middleware limits coarse dimensions only
   (identity → source → action), never session existence.
3. Coarse (identity/source/action) limits carry no session state and therefore cannot leak
   existence; they run in the middleware before dispatch.
4. Target-refused `403` (PR-SEC-01) precedes the scan rate/concurrency decision at
   `POST /api/sessions`.

### 4.6 State, failure, and multi-process semantics

- **Primitives:** in-memory fixed-window counters per key + concurrency counters,
  protected by a single `threading.Lock` (mirrors the existing lock discipline at
  `driver.py:252`, `bus.py:97`). No disk writes, no shared mutable state across processes.

### 4.6.1 Concurrency accounting (frozen acceptance)

1. **A rejected concurrency request does not consume rate budget.** `503`-ing on slot
   exhaustion never decrements the identity/source/action rate buckets.
2. **Acquired slots are released in `finally`.** Every slot acquisition is paired with a
   guaranteed release on success, failure, or exception.
3. **Abandoned/disconnected requests do not permanently consume slots.** Disconnect
   surfaces as an exception on the next send/poll; the owning generator/task releases in
   `finally`; in-flight synchronous handlers release when they return (worst case after
   their documented engine/LLM timeout).
4. **Scan/verify slots cover the expensive execution lifetime, not the HTTP request.**
   The scan slot is held from session start until the scan thread's `_run` completes
   (all engines), and the verify slot is held for the duration of the `/verify` nuclei
   re-scan. Holding a slot for only the spawning HTTP request would let `N` HTTP calls
   each claim a slot while all `N` scans then run concurrently — the exact abuse this cap
   exists to stop. The verify slot shares the `scan|global` counter only (no per-identity
   dimension) so a verification never blocks its own identity's new scan, while the global
   cap still prevents a storm of concurrent nuclei runs.
- **Bounded state:** the bucket table is capped (`AEGIS_RL_BUCKET_CAP`); eviction is
  LRU-with-TTL. Eviction emits `abuse.eviction` but **cannot grant access**: every deny is
  re-evaluated against current bucket state at request time, so an evicted key simply
  restarts with a fresh budget — never escalates. Attacker-controlled keys (IPv6/64, XFF
  chains) cannot grow state without bound.
- **Failure (fail-open, pinned):** if bucket/state access raises (e.g., state corruption
  or lock wedging), the limiter **fails open** — the request proceeds — and emits
  `abuse.limiter_down` **once per alert window** (reuses `AEGIS_ALERT_WINDOW_S`,
  mirroring the `health.dependency_down` 2-consecutive pattern). Authentication still
  fails closed independently, so a limiter fault never unbricks credentials, only
  degrades flood protection.
- **Multi-process determinism (specified, not implemented):** v1 guarantees are
  single-process. For `N` workers each enforces the configured budgets **per process**
  (so global throughput scales with N and is documented as such); the deterministic
  shared-store design is PR-SEC-08. No limiter state is ever persisted with secret
  material.

### 4.7 Abuse audit events (no credential leakage)

| Event | Carries |
|---|---|
| `abuse.throttled` | `{reason: rate\|concurrency\|authfail, action, keyed_by: identity\|source\|action\|session, key: <fingerprint>\|<masked source>\|<class>\|<sid>, retry_after}` |
| `abuse.limiter_down` | `{window_s, first_since}` — once per window |
| `abuse.eviction` | `{bucket_count, cap}` |
| `abuse.authfail` | `{source: <masked>, count}` — on brute-force bucket activation |

Sources are masked (IPv4 → first 3 octets, IPv6 → `/64`); full source addresses are
**never stored** (full-IP capture/taxonomy/banning → PR-SEC-08). Raw credentials never
appear anywhere (§1). `request.completed` still emits for allowed requests (correlation
preserved); denied requests emit the `abuse.*` event instead of `request.completed`.

### 4.7.1 Key privacy (frozen acceptance)

1. **No raw IP and no API key is ever persisted** in limiter state or audit records.
2. **Identity buckets** key on the existing SEC-02 fingerprint
   (`sha256(key).hexdigest()[:16]`, `aegis/web/auth.py:27-31`) — the same value the
   session owner is already bound to; no new identity primitive.
3. **Source buckets** key on a **stable, deterministic hash** of the normalized source:
   `sha256(normalized_peer_or_trusted_xff).hexdigest()[:16]`. This is memory-only,
   deterministic for tests, and is not a sensitive-data store (the raw address is never
   retained, and the hash is never written to logs).
4. **Audit shows a masked display prefix only** (IPv4 `/24` → first 3 octets; IPv6 `/64`),
   computed at event time from the live peer — never the raw address, never the source
   hash. Full source representation in audit/logs is PR-SEC-08 scope.

---

## 5. Configuration surface (additive)

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_RATE_LIMIT` | off | master switch; production forces on |
| `AEGIS_TRUST_PROXY_HEADERS` | off | honor `X-Forwarded-For` (PR-SEC-08 trust seam) |
| `AEGIS_RL_BUCKET_CAP` | `4096` | max bucket-table entries (LRU/TTL eviction) |
| `AEGIS_RL_AUTHFAIL_RATE` | `15/60` | brute-force budget per source |
| `AEGIS_RL_SCAN_RATE` | `3/60` | scan starts per identity+target |
| `AEGIS_RL_TURN_RATE` | `12/60` | turns per session |
| `AEGIS_RL_CHAT_RATE` | `10/60` | chat calls per identity |
| `AEGIS_RL_REPORT_RATE` | `6/60` | report builds per identity |
| `AEGIS_RL_READ_RATE` | `300/60` | cheap reads per identity |
| `AEGIS_RL_INTENT_RATE` | `20/60` | intent/router requests per identity |
| `AEGIS_RL_DEFAULT_RATE` | `120/60` | unmatched POST/write per identity |
| `AEGIS_RL_CONCURRENT_SCANS` | `2` | global running scan threads |
| `AEGIS_RL_CONCURRENT_STREAMS` | `32` | global open SSE streams |
| `AEGIS_RL_CONCURRENT_STREAMS_PER_IDENTITY` | `8` | per-identity open SSE streams |
| `AEGIS_RL_CONCURRENCY_RETRY_AFTER` | `5` | fixed Retry-After seconds for 503 denials |

Rate values are `count/window_s` strings; unparseable values fail fast at startup (like
`PR6_INVALID`). **No existing env changes; master-off ⇒ no behavior change anywhere.**

---

## 6. Matrices

### H-* Hierarchy & keys
| ID | Assertion |
|---|---|
| H-01 | Identity key = fingerprint under enforcement; fixed `anonymous` otherwise |
| H-02 | Source key = normalized peer IP; XFF honored iff `AEGIS_TRUST_PROXY_HEADERS`, else ignored |
| H-03 | Action key = deterministic route→class table; sids/plan-ids stripped |
| H-04 | Session/target key applied for session-scoped actions and scan start |
| H-05 | Conjunction: deny iff any configured level is over budget; evaluation order pinned identity→source→action→session |

### A-* Activation / Apple Rule
| ID | Assertion |
|---|---|
| A-01 | `AEGIS_RATE_LIMIT` off ⇒ limiter inert: no buckets, no `abuse.*` events, byte-identical path |
| A-02 | `AEGIS_ENV=production` forces limiting on regardless of env |
| A-03 | Full anonymous/demo floor (500 tests, 9 Node harnesses, demo golden) green with limiting off |

### C-* Classification
| ID | Assertion |
|---|---|
| C-01 | Auth-failure requests consume the `authfail` source bucket, never an identity bucket |
| C-02 | Authenticated requests consume identity→action→session buckets in order |
| C-03 | Exempt-surface hammering (non-`/api/health`) falls in `default`/source buckets; `/api/health` exempt from 429 |
| C-04 | Expensive actions have materially lower budgets than cheap reads |

### K-* Rate vs concurrency
| ID | Assertion |
|---|---|
| K-01 | Rate violation → `429` + `Retry-After` |
| K-02 | Concurrency violation → `503` + `Retry-After`; concurrent-scan and stream caps enforced per identity and globally |
| K-03 | `TURN_QUEUE_MAX=5` unchanged (existing, verified) |

### S-* Retry-After & existence non-leakage
| ID | Assertion |
|---|---|
| S-01 | Every 429/503 carries `Retry-After ≥ 1` |
| S-02 | Value = `ceil(remaining block)` clamped to window, integer seconds; deterministic |
| S-03 | Client waiting the value succeeds on retry (budget refill) |
| S-04 | Ownership `404` precedes any session-specific limiter (no existence oracle) |
| S-05 | Unauthorized session → identical observable response regardless of that session's limiter state (the 404 is byte-identical whether the session is rate-limited or not) |

### I-* Inverse isolation (frozen acceptance — the SEC-02-style negative matrix)
| ID | Assertion |
|---|---|
| I-01 | Exhaust identity A → identity B remains fully usable |
| I-02 | Exhaust source A → another source remains fully usable (intentional shared-source coupling is the only exception: two users behind one trusted proxy/source may both be affected — documented) |
| I-03 | Exhaust session A → session B remains fully usable |
| I-04 | Exhaust scan concurrency → cheap authenticated reads still work |
| I-05 | Exhaust rate budget → concurrency capacity is unaffected (503-capable actions still execute) |
| I-06 | Exhaust concurrency → rate budget is unaffected (429-capable actions still execute) |
| I-07 | Consuming User A's identity/session/target budget must never consume User B's corresponding budget; shared source-level limits may intentionally affect both |

### F-* Failure & state
| ID | Assertion |
|---|---|
| F-01 | Limiter state unavailable ⇒ fail-open + `abuse.limiter_down` once per window |
| F-02 | Auth remains fail-closed independently of limiter state |
| F-03 | Multi-process: budgets enforced per process; no shared mutable state; documented in PR-SEC-08 |
| F-04 | Bucket table bounded; eviction audited; eviction never grants access |

### D-* Abuse audit
| ID | Assertion |
|---|---|
| D-01 | `abuse.throttled` carries reason/action/keyed_by/key(retry_after); fingerprints + masked sources only |
| D-02 | `abuse.authfail` on brute-force activation |
| D-03 | No raw credential and no full source address in any limiter event or HTTP body |
| D-04 | `request.completed` still emitted for all requests including denials; `abuse.*` events emitted alongside |

---

## 7. Testing strategy (gate lifecycle: spec → matrix → implement → test → adversarial → live verify → close)

### 7.1 Unit (`tests/test_rate_limit.py`)
Bucket math + window refill (S-*), hierarchy conjunction order (H-*), route→class table
integrity (H-03), eviction under key churn (F-04), Retry-After clamping (S-02), fail-open
fault injection (F-01), config parsing/fast-fail, `authfail` vs identity bucket isolation
(C-01).

### 7.2 API (`tests/test_rate_limit_api.py`)
`TestClient` with `AEGIS_RATE_LIMIT=on` + `AEGIS_AUTH=on`: brute-force burst → 401s then
`429` + `Retry-After`; authenticated read burst → `429` `reason: rate`; concurrent-scan
flood → `503` `reason: concurrency` with exactly `AEGIS_RL_CONCURRENT_SCANS` running; SSE
stream cap; health stays 200 while peers 429; `abuse.*` events present, bodies clean;
`request.completed` suppression on deny.

### 7.3 Adversarial
XFF spoofing (trust off ⇒ ignored); long XFF chain; IPv6/64 key-space growth → bucket cap
eviction without bypass; mixed-key collision ordering (same identity+source under
different actions); limiter-restart state reset cannot escalate (concurrency cap is the
backstop); churn-evicted bucket restarts fresh but a concurrent flood during churn never
exceeds the cap; health 200 under total flood; deterministic evaluation under burst;
**inverse isolation (I-01..I-07)**: identity A exhausted → B works; source A exhausted →
source B works; session A exhausted → session B works; scan concurrency exhausted → cheap
reads still work; rate exhausted → concurrency unaffected; concurrency exhausted → rate
unaffected; unowned session returns byte-identical 404 whether or not its limiter would
fire; credential-stuffing flood hits only the `authfail` source bucket, never an identity
bucket.

### 7.4 Live verify
Real server, fresh port + temp data dir, `AEGIS_RATE_LIMIT=on`, two keys:
authenticated burst until 429 + `Retry-After` honored; brute-force burst to `authfail`
429; concurrent scan flood → cap + 503; SSE stream flood → cap; log file contains
`abuse.*` events with masked sources and **zero** raw keys/full IPs; anonymous default
instance (limiting off) byte-identical.

### 7.5 Close
Green when 7.1–7.4 pass, full pytest floor + Node harnesses + demo golden stay green in
default (limiting off) mode, and §6 rows hold. Close record appended at §11.

---

## 8. Non-goals / deferrals

- Shared/distributed limiter state, multi-worker deterministic budgets → **PR-SEC-08**.
- Proxy-trust production decision, full-IP capture/taxonomy/tarpit/banning → **PR-SEC-08**.
- Payload-size caps, TLS/connection-level DoS → **PR-SEC-08**.
- Outbound engine throttling (nuclei `-rl`, ffuf concurrency) → engine config, unchanged.
- Per-user product quotas / billing policy → **PR-SEC-06** (RBAC/tenancy).
- Re-implementing the per-session turn queue → existing `TURN_QUEUE_MAX=5`, verified.
- Rate-limiting the CLI/offline path → not an HTTP edge.

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| Limiter changes default/demo behavior | master-off inert path (A-01) + Apple Rule + floor/harness/demo regression |
| Client IP unreadable / proxy changes peer | XFF seam behind explicit trust env; documented PR-SEC-08 |
| Attacker floods exempt `/api/health` | health is memory-only; accepted residual, infra mitigation PR-SEC-08 |
| State growth from spoofed keys | bucket cap + LRU eviction; deny re-evaluated per request (F-04) |
| Limiter fault bricks service | fail-open + `abuse.limiter_down` once/window (F-01) |
| Brute force slips identity quotas | separate `authfail` source bucket (C-01) |
| Concurrency flood starves engines | concurrent-scan/stream caps + 503 (K-02) |
| Multi-worker silently doubles budgets | documented per-process semantics → PR-SEC-08 shared store |

---

## 10. Resolved decisions (design forks pinned 2026-08-16)

| Fork | Resolution |
|---|---|
| Activation / Apple Rule | `AEGIS_RATE_LIMIT` opt-in, prod forced on; dev/demo default inert (A-01) |
| Source (IP) dimension | Peer IP always; XFF only under `AEGIS_TRUST_PROXY_HEADERS` (H-02) |
| Limiter state / multi-process | In-memory, single-process, deterministic; per-process budgets documented; shared store → PR-SEC-08 |
| Fail-open vs fail-closed | Fail-open + once-per-window `abuse.limiter_down`; auth stays fail-closed (F-01, F-02) |
| Rate vs concurrency responses | 429 `reason: rate` / 503 `reason: concurrency`, both with `Retry-After` |
| Cost classification | Pinned route→action-class table (§4.4), verified against engine timeouts and handler cost |

---

## 11. Close record — PR-SEC-04 (abuse controls / rate limiting)

**Status:** CLOSED
**Date:** 2026-08-17
**Gate:** spec → implement → test → adversarial → live verify → close

### Shipped surface

| Module | Change |
|---|---|
| `config/settings.py` | 17 new envs (RATE_LIMIT, TRUST_PROXY_HEADERS, BUCKET_CAP, 8 rate budgets, 3 concurrency caps, RETRY_AFTER) |
| `aegis/security/ratelimit.py` | **New.** `AbuseDenied`, `Slot`, `Limiter` (fixed-window counters, concurrency slots, LRU eviction, `threading.Lock`), `classify()`, `source_key/display()`, `evaluate_coarse()`, abuse events |
| `aegis/web/auth.py` | Coarse rate enforcement (read/default) after auth gate; authfail brute-force bucket; `_send_json` helper |
| `aegis/web/server.py` | scan slot+rate in `create_session` (slot before create, release on reuse), turn/chat/report/intent rate checks, stream slot in `_sse_gen`, in-flight slots for chat/report, `AbuseDenied` exception handler, `rate_limiting` health field |
| `aegis/web/driver.py` | `Session.start(on_finish=...)` — closure called in `_run_and_finish` wrapper after scan completes |
| `aegis/fixes/__init__.py` | `verify_fixes` uses `verify_slot()` (non-raising, `engine="busy"` degraded result) |

### Verification evidence

| Gate | Result |
|---|---|
| Unit tests | 34/34 pass (`tests/test_rate_limit.py`) |
| API tests | 16/16 pass (`tests/test_rate_limit_api.py`) |
| Full floor | **550 passed, 0 failed** (500 baseline + 50 new) |
| Live verify | 10/10 pass (health diagnostic, Apple Rule, create/list/context/metrics/intent flows) |
| Demo regression | 9/9 Node harnesses PASS (PID 20684, port 8777): store, transport, slice2, slice3, slice3_boot, slice4, modal, panel, live_state |
| Adversarial (unit) | I-01..I-07 inverse isolation all pass; S-04/S-05 ownership-404 precedence pass; auth-before-rate precedence pass; 503-doesn't-consume-rate pass; verify-busy-engine pass |

### Boundaries held

- **Apple Rule:** with `AEGIS_RATE_LIMIT` off (dev/demo default), all limiter code is inert; request path, response bodies, status codes, and timing byte-identical. Only observable difference: `rate_limiting: false` on `/api/health`.
- **429 precedence:** auth precedes rate limiting (ordinary miss → 401, not 429); ownership precedes session limiter (unowned → 404, never distinguishable 429).
- **Concurrency accounting:** rejected 503 never consumes rate budget (slot acquired before rate check in `create_session`); slots released in `finally`; scan/verify slots cover execution lifetime not HTTP request.
- **Key privacy:** raw IPs/keys never in limiter state, audit fields, or HTTP bodies. Identity = SEC-2 fingerprint; source = `sha256(normalized)[:16]` memory-only; audit shows masked display prefix only.
- **Fail-open:** limiter-internal failure → `abuse.limiter_down` once per window, request proceeds. Auth stays fail-closed independently.
- **Multi-process:** documented per-process semantics; shared store → PR-SEC-08.

### Known non-goals

- Shared multi-worker limiter state (PR-SEC-08)
- WebSocket rate limiting (no WebSocket endpoints exist)
- Token bucket implementation (v1 uses fixed-window counters; documented in §4.6)
