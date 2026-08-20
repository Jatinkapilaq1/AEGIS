# PR-SEC-03 — Secrets / Rotation contract v1

**Status: CLOSED (spec-first → implemented → verified 2026-08-16; close record §16).**
**Dependency position:** PR-SEC-01 (target authorization) ✅ → PR-SEC-02 (auth/session
ownership) ✅ → **PR-SEC-03 (this)** → PR-SEC-05 → PR-SEC-04 → PR-SEC-06 → PR-SEC-08 →
PR-SEC-12.

**Security pipeline position:** Identity (PR-SEC-02) → Session ownership (PR-SEC-02) →
Target authorization (PR-SEC-01) → Execution isolation (PR-SEC-05) → Engine execution.
PR-SEC-03 hardens the *identity* leg: the credentials that PR-SEC-02 trusts must have a
provable lifecycle, and must never leak through any output the product produces.

---

## 1. Purpose & pinned security property

PR-SEC-02 proved *who* can do *what* with a static key set read once at startup. PR-SEC-03
proves the **credential lifecycle**: load → validate → use → rotate → revoke → restart →
audit → failure — with deterministic behavior at every stage and zero accidental exposure
of raw secret material.

**Pinned security property:** AEGIS manages secret *values* as opaque bytes. The product
never writes, logs, echoes, or persists a raw secret; secrets are mutated only by the
operator's source (environment or the operator-managed secrets file), and every applied
change is validated before it takes effect and audited after. **A credential's access
grant is revoked the moment it leaves the active set** (after the next reload boundary);
there is no hidden grace window in AEGIS, only what the operator's key list explicitly
contains.

**Pinned scope boundary:** the no-exposure guarantee applies to **AEGIS-managed secrets**
at AEGIS's own boundaries (logs, audit, errors, health/debug endpoints, reports it
generates, session data it stores). It does **not** apply to *assessed third-party content*
— e.g., a scanned repository that leaks a key is a *finding*, and masking it would corrupt
the assessment. Reports may therefore contain keys that were found *in the target*; they
must never contain keys AEGIS itself was configured with.

**Pinned Apple Rule:** development/demo behavior is byte-identical unless production
enforcement explicitly requires otherwise. With no `AEGIS_SECRETS_FILE`, runtime behavior,
identity, and ownership semantics are exactly as PR-SEC-02 delivered. All hot-reload,
rotation, and startup-refusal machinery is inert in the default development mode.

---

## 2. Secret inventory (today's surface)

All secrets are read at import time from env/`.env` (`config/settings.py`) and consumed by
exactly these sites:

| Secret | Env | Consumed by | Use | Default today |
|---|---|---|---|---|
| API keys (authn) | `AEGIS_API_KEYS` | `aegis/web/auth.py:75` | key → fingerprint identity (PR-SEC-02) | empty |
| LLM provider key | `AEGIS_LLM_API_KEY` | `aegis/reasoning/llm.py:28`, `server.py:285` | Bearer header + reachability | empty |
| DVWA user | `AEGIS_DVWA_USER` | `aegis/agent.py:232` | DeepScan login | `admin` |
| DVWA password | `AEGIS_DVWA_PASS` | `aegis/agent.py:232` | DeepScan login | `password` |

Consumers read `config.settings` module attributes directly, so values are frozen at import
time: rotation requires a full restart today, there is no validation, and redaction is
pattern-based only (see §9 gaps).

---

## 3. Lifecycle model

AEGIS treats the credential lifecycle as an explicit state machine on an immutable
*snapshot*; the snapshot is the only thing consumers ever see, so rotation is atomic with
respect to in-flight requests.

```
[source]  operator edits env or AEGIS_SECRETS_FILE
    │  load (startup or reload boundary)
    ▼
 validate ──invalid──▶ keep last-good snapshot (or refuse start in production)
    │ valid
    ▼
 apply (atomic snapshot swap) ──▶ audit secrets.rotated / secrets.revoked
    │
    ├─▶ use: auth.verify (constant-time), llm Bearer header, deepscan login
    │
    └─▶ redactor.register_secrets(active ∪ recently-revoked values)  (log-boundary masking)
```

**Load** — source hierarchy (§4). **Validate** — every load, dev vs production rules (§5).
**Use** — consumers read the snapshot per use, never a cached import-time value (§4.3).
**Rotate** — additive: new value enters the active set while the old remains (§6.1).
**Revoke** — subtractive: value leaves the active set; next reload boundary removes its
grant (§6.2). **Restart** — the snapshot is re-derived from the same source; semantics are
deterministic (§6.4). **Audit** — every applied diff is a structured event (§8).
**Failure** — invalid/malformed/unsafe states are deterministic and audited (§5, §6.3).

---

## 4. Secrets store & source hierarchy

### 4.1 New module

`aegis/secrets/__init__.py` is the **single runtime source of truth for secret values**.
It exposes:

- `current() -> Snapshot` — immutable dataclass `{api_keys: tuple[str], llm_api_key: str,
  dvwa_user: str, dvwa_pass: str}`.
- Accessors used by consumers: `api_keys()`, `llm_key()`, `dvwa_creds() -> (user, pass)`.
- `maybe_reload(now=None)` — called from the auth middleware on each protected request,
  throttled by `AEGIS_SECRETS_RELOAD_S`; no-op when no secrets file is configured.
- `startup_validate()` — called from the server `_lifespan`; production-only refusal (§5.4).

### 4.2 Source hierarchy (fixed priority)

1. `AEGIS_SECRETS_FILE` snapshot (when configured) — for each field **present** in the
   file, the file wins.
2. Env/.env-derived `settings.*` values (existing behavior) — the fallback for any field
   absent from the file, and the **only** source when the file is not configured.

Apple Rule follows automatically: file unset ⇒ snapshot ≡ settings values ⇒ consumers see
exactly what they see today.

### 4.3 Consumer migration (no import-time caching)

| Consumer | Change |
|---|---|
| `aegis/web/auth.py` | `identity_from_scope` verifies against `secrets.api_keys()` instead of `settings.API_KEYS`. Fallback means monkeypatched `settings.API_KEYS` in existing tests still drives verification (backward compatible). |
| `aegis/reasoning/llm.py` | Bearer header + probe use `secrets.llm_key()`. |
| `aegis/web/server.py` (health reachable) | `bool(secrets.llm_key())`. |
| `aegis/agent.py` (deepscan) | `secrets.dvwa_creds()`. |

### 4.4 Secrets file

- **Path:** `AEGIS_SECRETS_FILE` (absolute or ROOT-relative). Operator-managed; AEGIS
  **never writes to it** (no raw-secret persistence by the product).
- **Shape (JSON, all fields optional):**
  ```json
  {
    "api_keys": ["k-new", "k-old"],
    "llm_api_key": "sk-...",
    "dvwa_user": "admin",
    "dvwa_pass": "..."
  }
  ```
- **Change detection (deterministic, Windows-safe):** on each `maybe_reload`, read + hash
  the file and compare to the applied hash. mtime alone is unreliable on Windows, so the
  content hash is the change signal; reads are throttled to once per `AEGIS_SECRETS_RELOAD_S`.
- **Atomic apply:** on a *changed, valid* content → build new snapshot, diff fingerprint
  sets, swap, register redaction values, audit. On *changed, invalid* content → keep the
  last-good snapshot and audit `secrets.reload.failed` (never half-apply).
- **Malformed JSON / unreadable file:** treated as invalid content; last-good stands; audit
  with the parse error text (redacted). A missing file at startup is not an error (fallback
  to env). A missing file after it was configured is an error state: last-good snapshot
  stands and `secrets.reload.failed` is emitted (fail-safe — credentials are not silently
  dropped because the file vanished).

---

## 5. Validation rules

Every load (startup and each applied reload) runs the same validator. Two enforcement
tiers:

| Tier | When | Invalid result |
|---|---|---|
| dev (default) | `AEGIS_ENV != production` | warn + apply anyway + audit `secrets.invalid` (additive log lines only) |
| production | `AEGIS_ENV == production` | refuse to apply; startup refuses to boot (§5.4) |

| Rule | dev | production |
|---|---|---|
| `api_keys` empty | warn only | **refuse start** (empty key set at boot under production is a bricked, fail-closed server) |
| any key `< 16` chars after trim | warn | **refuse** (short keys are guessable identities; PR-SEC-02 assumed 128-bit entropy for sid *defense-in-depth*, keys need comparable strength) |
| duplicate key values | warn (dedup) | refuse |
| empty/whitespace key entries | warn (drop) | refuse |
| provider ≠ `ollama` and `llm_api_key` empty | warn (offline mock) | **refuse start** (no silent mock in production) |
| `dvwa_user`/`dvwa_pass` set to known defaults (`admin`/`password`) | warn | **refuse start** |
| `dvwa_user` set without `dvwa_pass` (or vice versa) | warn | refuse |

### 5.4 Startup guard (`startup_validate`)

Server `_lifespan` calls `startup_validate()` once. In production, any **refuse** rule →
process refuses to bind (exit with a redacted message naming the *rule*, never the value).
In dev, it only warns (when a secrets file is configured, the initial dev load runs the dev
validator: warn + apply + audit; with no file configured the call is a no-op, so the
default path emits zero new warnings). This is a **production-only behavior change**; the
default development/demo path is unaffected (Apple Rule). PR-SEC-02's runtime fail-closed
401 remains: if a valid runtime reload ever *empties* the key set under enforcement, the
server keeps running and every protected request 401s (operator error, audited),
consistent with §8 of the auth contract.

---

## 6. Rotation & revocation semantics

### 6.1 Rotation (API keys) — operator-expressed overlap

The active key set is a **list**. Rotation = the operator lists both old and new keys
together, then removes the old after the grace window. There is **no time-based grace
state inside AEGIS** — the overlap is exactly and only what the operator's list contains.
Each reload diffs fingerprint sets:

- `added` (new fingerprints) → audit `secrets.rotated` `{added:[...], revoked:[]}`.
- `removed` (old fingerprints) → audit `secrets.revoked` `{added:[], revoked:[...]}`.
- both → single event with both lists.
- no change → no event (reload is silent).

Fingerprints are `sha256(key)[:16]` (PR-SEC-02 §5.2); the raw key never appears in the
event.

### 6.2 Revocation is authoritative at the reload boundary

A key removed from the source stops authenticating on the **next reload boundary after the
source changes** (≤ `AEGIS_SECRETS_RELOAD_S` + one request). Within a request, the identity
was already captured at the middleware; revocation never affects an in-flight request
(after-the-fact revocation of a completed request is out of scope — stateless bearer auth
has no session token to kill; document, do not chase). **Pinned:** a revoked key can never
be re-admitted by a cached value — the verification set is the applied snapshot only.

### 6.3 Failure states

| Event | Behavior |
|---|---|
| file parse error / malformed JSON | last-good snapshot stays active; `secrets.reload.failed` |
| invalid values (production) | last-good stays active; `secrets.reload.failed` + `secrets.invalid` |
| file disappears after being configured | last-good stays active; `secrets.reload.failed` |
| all keys removed at runtime (enforcement on) | apply; every protected request 401; `secrets.revoked` + `auth.denied` per request (fail-closed, PR-SEC-02 §8) |
| file set + LLM key replaced with bad value | apply (value format is not provable); `llm.failed` on use; health `llm.reachable=false`; operator rolls back |

### 6.4 Restart determinism

On restart, the snapshot is rebuilt from the same source; identity is a pure function of the
key value. Consequences (pinned, tested):

- Same key values ⇒ same fingerprints ⇒ persisted sessions reachable exactly as before.
- Rotated/revoked keys ⇒ their fingerprints no longer authenticate ⇒ **their sessions are
  orphaned**: under enforcement, non-owner 404 (identical to unknown sid, PR-SEC-02 §5.3);
  in anonymous mode, still listed (no filter).
- Key-value *reuse* (an old key re-added later) ⇒ the fingerprint is re-derived identically
  ⇒ those sessions become reachable again. This is deterministic, audited (`secrets.rotated`
  with the re-added fingerprint), and by design.

Orphaned sessions are never deleted by rotation. Deleting/archiving them is an operator
action (out of scope).

---

## 7. Identity/ownership consistency across rotation

- Owner of a session = `fingerprint(key-at-creation)` (PR-SEC-02 §5.1). It is immutable and
  rotation does not rewrite owners.
- `effective_owner` semantics unchanged (legacy → `"anonymous"`).
- The **rotation-orphan rule** is a documented, tested consequence: rotating the API key
  revokes access to sessions created under the old key (fail-closed). Operators that need
  long-lived session continuity must keep the old key in the list during the required
  window (this *is* the operator-controlled overlap).
- No code path maps a revoked fingerprint to a new one; there is no "key migration" — that
  would be an un-auditable ownership grant.

---

## 8. Constant-time verification (unchanged + pinned)

- API-key verification continues to use `secrets.compare_digest` against every key in the
  applied snapshot (PR-SEC-02 §5.2). Rotation introduces no plain `==` path.
- Pinned test: instrument the verify wrapper to assert `compare_digest` is the comparison
  primitive after load, after rotation, and after revocation.

---

## 9. Redaction & exposure hardening

### 9.1 Active-value masking (closes the arbitrary-shape gap)

Today's redactor (`aegis/observability/redact.py`) is pattern-based: `sk-` prefix, Bearer
headers, `AEGIS_LLM_API_KEY`/`AEGIS_DVWA_PASS` env dumps, deny-listed keys. It **cannot**
mask an arbitrary API key that does not match a pattern (e.g., `"key-a"`), which is exactly
the class PR-SEC-02 uses.

PR-SEC-03 adds **active-value registration**: `redactor.register_secrets(values)` masks
every currently-active secret value (and every value revoked during this process run — the
mask set is monotonic within a process, bounded by key churn) wherever it appears in log
`msg`, `fields`, error text, or exception text. The secrets store calls this on every
load/reload. Pattern list extended with `AEGIS_API_KEYS` and `AEGIS_DVWA_USER` env dumps.

**Boundary (pinned):** this masking applies at the **logging boundary only**. It is never
applied to report content, session data, artifacts, or assessed target content — those are
product *data* (and, for scanned content, findings). The no-exposure guarantee for data
outputs is enforced by *construction* (report generator never includes config) and by the
E-* tests, not by masking.

### 9.2 Exposure inventory to prove clean (E-* matrix)

- **Logs** — structured + console: no raw secret after load/rotate/revoke/denial bursts.
- **Audit records** — `auth.*`, `secrets.*`: fingerprints and rule names only.
- **HTTP errors** — 400/401/403/404 bodies: no secret, no secret-shaped echo.
- **Health** — `/api/health` and `/api/health/dependencies`: no secret material; a new
  boolean `secrets_configured` may be added (never values).
- **LLM failure path** — `ui.warn("LLM call failed (...exc...))`: the exception text must
  not contain the key (it travels in a header, not the URL — assert it).
- **Reports/artifacts** — generated report bytes never contain any configured secret.
- **Session data** — `data/*` and persisted session JSON never contain any configured secret
  (target-acquired content excepted per §1 boundary).
- **Debug** — `_debug_emit` (E2E_CONTROL) unchanged and already ownership-gated.

---

## 10. Configuration surface (additive)

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_SECRETS_FILE` | unset | operator-managed JSON secrets file; unset ⇒ env-only (Apple Rule) |
| `AEGIS_SECRETS_RELOAD_S` | `2` | reload throttle (seconds); applies only when the file is configured |

No behavior change to any existing env in the default (file unset) configuration.

---

## 11. Matrices

### L-* Load & hierarchy
| ID | Assertion |
|---|---|
| L-01 | No secrets file ⇒ snapshot ≡ env/settings values (byte-identical to PR-SEC-02 behavior) |
| L-02 | File field present ⇒ file wins; field absent ⇒ env fallback |
| L-03 | File configured ⇒ loaded once at startup before the server binds |
| L-04 | Consumers read the snapshot per use, never a stale import-time value |

### V-* Validation
| ID | Assertion |
|---|---|
| V-01 | Malformed JSON ⇒ last-good stays active + `secrets.reload.failed` |
| V-02 | Production: empty key set ⇒ `startup_validate` refuses to boot |
| V-03 | Production: key < 16 chars ⇒ refused (dev: warn + apply) |
| V-04 | Production: provider≠ollama + no LLM key ⇒ refuses to boot |
| V-05 | Production: DVWA defaults ⇒ refuses to boot |
| V-06 | Duplicate / blank key entries ⇒ dev dedup+drop (warn), production refuse |
| V-07 | Dev default (no file, no env) ⇒ clean start, zero new warnings |

### R-* Rotation / revocation
| ID | Assertion |
|---|---|
| R-01 | Add new key ⇒ within one reload boundary new key authenticates; old key still authenticates (operator overlap) |
| R-02 | Remove old key ⇒ next boundary old key 401; new key still 200; `secrets.revoked` emitted with the old fingerprint only |
| R-03 | Revoked key is not re-admissible from any cache (verification uses the applied snapshot only) |
| R-04 | LLM key replaced ⇒ next LLM call uses the new value (captured via fake transport); old value never logged |
| R-05 | DVWA creds replaced ⇒ deepscan uses the new pair |
| R-06 | No change in file ⇒ reload is silent (no audit spam) |
| R-07 | Runtime empty key set (enforcement on) ⇒ every protected request 401; server keeps running |

### RST-* Restart determinism
| ID | Assertion |
|---|---|
| RST-01 | Same keys after restart ⇒ same fingerprints ⇒ sessions reachable |
| RST-02 | Rotated keys after restart ⇒ old sessions orphaned (non-owner 404 under enforcement; listed in anonymous mode) |
| RST-03 | Re-added key ⇒ fingerprint identical ⇒ sessions reachable again (deterministic) |
| RST-04 | No secret bytes in persisted session JSON after any rotation |

### C-* Constant time
| ID | Assertion |
|---|---|
| C-01 | Verification uses `secrets.compare_digest` after load, rotation, and revocation |
| C-02 | No plain `==` on presented vs stored key in any path |

### E-* Exposure
| ID | Assertion |
|---|---|
| E-01 | Rotated/revoked/active values absent from log file after a load/rotate/revoke/denial burst |
| E-02 | Absent from `/api/health` and `/api/health/dependencies` responses |
| E-03 | Absent from HTTP error bodies (400/401/403/404) |
| E-04 | Absent from LLM failure warning text |
| E-05 | Absent from generated report bytes and artifact manifests |
| E-06 | Absent from audit events (fingerprints/rule names only) |
| E-07 | Assessed target content containing a secret is NOT masked (finding preserved) — boundary assertion |
| E-08 | Redactor masks an arbitrary (non-`sk-`) active key value in a log line |

### A-* Audit
| ID | Assertion |
|---|---|
| A-01 | `secrets.rotated` on added fingerprints; `secrets.revoked` on removed |
| A-02 | `secrets.invalid` on dev-validated-but-degraded loads |
| A-03 | `secrets.reload.failed` on parse/read failures, with redacted error text |
| A-04 | No audit event ever contains a raw secret value |

---

## 12. Testing strategy (gate lifecycle: spec → matrix → implement → test → adversarial → live verify → close)

### 12.1 Unit (`tests/test_secrets.py`)
Snapshot build + hierarchy (L-01..L-04), validator dev/production rules (V-02..V-07),
reload apply/diff/atomicity (R-01..R-03, R-06..R-07), parse-failure last-good (V-01),
fingerprint stability across rotation and re-add (RST-02..RST-03), compare_digest pinning
(C-01..C-02), redactor active-value masking incl. arbitrary shapes (E-08) and env-dump
patterns, monotonic mask set.

### 12.2 API (`tests/test_secrets_api.py`)
`TestClient` with `AEGIS_SECRETS_FILE` pointing at a tmp file + `RELOAD_S=0`:
- R-01: key added → new key 200, old key 200 (overlap).
- R-02: key removed → old key 401, new key 200; `secrets.revoked` audited.
- V-01: corrupt the file → previous key still 200; `secrets.reload.failed`.
- E-02/E-03: health/error bodies clean.
- RST: restart client app with same file → same fingerprints, sessions reachable; rotated →
  orphan 404.
- A-04: log sink contains no raw key after the whole run.

### 12.3 Adversarial
Race the file write mid-content (partial JSON) → last-good; key length-1 brute value in
production rules; revoked-key replay after reload; masked-value collision (a *finding* that
coincidentally equals a configured secret is preserved, E-07); double-revocation (remove,
re-add, remove) → fingerprints correct at each boundary.

### 12.4 Live verify
Two-key server + secrets file on a fresh port/data dir: create session under key-old, rotate
(add key-new, remove key-old) via the file, observe within reload boundary that key-old 401s
and key-new authenticates while key-old's session is orphaned (404 for both key-new; key-old
can no longer authenticate), then re-add key-old → its session is reachable again. LLM key
rotation against a local fake-completions server capturing the `Authorization` header (new
value on next call). Grep the log file + reports dir for any raw key bytes. Anonymous
default instance on the same data dir remains byte-identical.

### 12.5 Close
Green when 12.1–12.4 pass, the full pytest floor + Node harnesses + demo golden path stay
green in anonymous/default mode, and §11 rows hold. Close record appended at §16.

---

## 13. Non-goals / deferrals

- Encryption-at-rest for the secrets file, KMS/vault/keyring integration, secret generation
  → **PR-SEC-08** (deployment) / **PR-SEC-03 v2**.
- File permission / ACL enforcement (Windows semantics) → **PR-SEC-08**; a warn-only
  best-effort note here.
- Per-user or per-role secrets (scoped credentials) → **PR-SEC-06** (tenancy/RBAC).
- Session token revocation at a per-session level (stateless bearer auth) → out of scope;
  rotation revokes the *credential*, and its sessions fail closed (documented, §7).
- Post-request revocation of completed requests → out of scope (§6.2).
- Auto-generating or auto-rotating secrets → explicitly NOT AEGIS's job; the operator owns
  secret material. AEGIS proves the lifecycle, it does not run it.

---

## 14. Risks

| Risk | Mitigation |
|---|---|
| Rotation bricks access to old sessions | documented orphan rule (§7) + operator overlap control (§6.1) + tests |
| Hot-reload I/O on the request path | throttled by `RELOAD_S`; small file; only protected requests |
| Windows mtime misses an edit | content-hash change detection (§4.4) |
| Malformed file disables auth | last-good snapshot + `secrets.reload.failed` (§5, V-01) |
| Arbitrary-shaped keys unredacted | active-value registration in the redactor (§9.1) |
| Production silently runs on unsafe defaults | `startup_validate` refusal (§5.4) |
| Scanning a repo that leaks AEGIS's own key | boundary pinned (§1): assessed content is a finding, not masked |
| Demo floor changes | Apple Rule: no secrets file ⇒ env-only byte-identical path (L-01) |

---

## 15. Resolved decisions (from PR-SEC-02 open items)

| PR-SEC-02 open item | PR-SEC-03 resolution |
|---|---|
| API-key source: env vs PR-3 store | Env remains the default; optional operator-managed `AEGIS_SECRETS_FILE` enables hot rotation; no encrypted store in v1 |
| Token TTL / rotation / refresh | Rotation + revocation via file diffing; no TTL/refresh tokens (bearer keys) |
| Deferred secrets store | Proven here as a validated, audited, hot-reloadable snapshot |

**Implementation surface (verified 2026-08-16):** `aegis/secrets/__init__.py` (store:
`Snapshot`, `validate`, `startup_validate`, `maybe_reload`, accessors `api_keys`/`llm_key`/
`dvwa_creds`, `reset_for_tests`); `aegis/observability/redact.py` (`register_secrets`,
`clear_secrets`, `AEGIS_API_KEYS`/`AEGIS_DVWA_USER` patterns); consumers rewired in
`aegis/web/auth.py`, `aegis/web/server.py` (lifespan guard, health `secrets_configured`),
`aegis/reasoning/llm.py`, `aegis/agent.py`; config `config/settings.py` (`SECRETS_FILE`,
`SECRETS_RELOAD_S`). Backward compatibility: with no file configured, accessors fall back
to `settings.*` dynamically, so monkeypatched `settings.API_KEYS` in pre-existing tests
still drives verification.

---

## 16. Close record — PR-SEC-03 (secrets / rotation)

### 16.1 Shipped
- `aegis/secrets/__init__.py`: immutable `Snapshot`; single validator (`empty_api_keys`,
  `short_api_key`, `llm_key_missing`, `dvwa_default_creds`, `dvwa_partial_creds`) with
  dev/prod tiers; `startup_validate()` (prod refuses to boot, dev warn-only/no-op); content-
  hash change detection, `SECRETS_RELOAD_S`-throttled `maybe_reload`; last-good snapshot
  held on any invalid/parse/missing-file state; accessors fall back to `settings.*` when the
  file is unset (Apple Rule).
- Hot rotation/revocation for all three scopes (API keys, LLM key, DVWA creds) with
  operator-expressed overlap; runtime empty key set under enforcement → fail-closed 401.
- Audit events `secrets.loaded`/`rotated`/`revoked`/`updated`/`invalid`/`reload.failed` —
  fingerprints and rule names only, raw values never. `AEGIS_DVWA_USER`/`AEGIS_API_KEYS`
  env-dump redaction patterns added.
- Redactor active-value registration (`register_secrets`, monotonic within the process),
  with the store skipping known placeholders (`admin`/`password`) and values < 6 chars so
  assessed-target content stays findable (E-07 boundary held).
- Config: `AEGIS_SECRETS_FILE`, `AEGIS_SECRETS_RELOAD_S` (default 2 s).

### 16.2 Verification
- Unit `tests/test_secrets.py` **40 passed** (L-01..L-04, V-01..V-07 incl. dev dedup/prod
  refuse duplicates, R-01..R-07, RST-02..RST-03, C-01/C-02 instrumented `compare_digest`,
  A-01..A-04 log-grep clean, E-04 LLM failure path, E-07/E-08, adversarial: double
  revocation, file-missing last-good, prod wrong-type refusal, dev malformed-startup
  no-crash).
- API `tests/test_secrets_api.py` **8 passed** (R-01/R-02/V-01/R-07/E-02/E-03/RST/A-04;
  runtime rotation + orphan semantics + restart, health bodies clean).
- Full floor: **500 passed, 0 failed** (452 pre-existing + 48 new).
- Demo regression: server PID 20684 untouched, `/api/health` 200; all 9 Node harnesses
  (store, transport, slice2, slice3, slice3_boot, slice4, modal, panel, live_state) PASS.
- Live verify (`secrets_live_verify.py`): **36 checks PASS** — real server + secrets file;
  overlap does not grant old sessions to the new key; revoke → old 401 / new 200 / orphan
  404; LLM key swap flips `llm.reachable`; corrupt file keeps last-good; re-add re-derives
  identical fingerprint and restores sessions; restart stable; log file + persisted session
  JSON contain zero raw secret bytes; all six `secrets.*` audit events present.

### 16.3 Found during the gate (fixed in-gate)
- API fixture-ordering bug: `TestClient` fixture entered the app before the secrets file was
  written, so lifespan never saw `SECRETS_FILE` (4/8 failed) → client fixture became a
  factory entered inside each test body.
- `maybe_reload` raised `UnboundLocalError` (missing `global _last_check`).
- Missing `FP_C` test constant (used `KEY_C` directly).
- A-01 expectation wrong for `[A]→[B]`: rotate+revoke is a **single** event carrying both
  fingerprint lists, not two separate events.
- E-04 test existed in the matrix but was missing from the file → added.

### 16.4 Boundaries held
- Apple Rule: no `AEGIS_SECRETS_FILE` ⇒ env-only path byte-identical (V-07, L-01, full demo
  regression); demo env never touched/restarted.
- No-exposure: logs, audit, health, HTTP error bodies, LLM failure text, persisted sessions
  clean of raw values; assessed target content is a finding, never masked (E-07).
- Revocation is authoritative at the reload boundary; no hidden grace window; verification
  remains `compare_digest` on the applied snapshot only.
- Production-only startup refusal; dev tier is warn-only; constant-time behavior unchanged.
- `secrets_configured` health boolean added; no existing env or response field changed.
