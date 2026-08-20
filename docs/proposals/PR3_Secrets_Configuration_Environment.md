# PR-3 - Secrets/Configuration & Environment Isolation (proposal)

> Gate row PR-3 in `PRODUCT_READINESS.md` §3/§5. Retires debt item **D-06**
> (`06_TECHNICAL_DEBT.md`). This is a **research/proposal document only** — no code is
> authorized by this file. PR-2 and PR-3 are the next governance fork after PR-6 FROZEN
> (2026-08-13); their scopes are deliberately separated in §2/§3.

## 1. Capability Name

Hard-validated configuration, secure secret handling, enforced target allowlisting, and
dev/staging/prod environment separation. The configuration/secrets slice of Phase 6
(`08_PRODUCT_ROADMAP.md` Phase 6) that PR-6 explicitly deferred ("No hard config validation
— that is PR-3", `observability_contract_v1.md` §15).

## 2. Purpose

`config/settings.py` reads env with **no validation** (D-06): a bad float crashes, an
unknown `AEGIS_LLM_PROVIDER` silently falls through to the OpenAI default, and
`AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` is declared in `.env.example:15` but **never read
anywhere in code** (verified 2026-08-13). For a security product the failure mode is
unacceptable: a user can believe they are local-only while a bad `AEGIS_LLM_BASE_URL` or a
missing allowlist sends scan traffic elsewhere. PR-3 turns those promises into mechanisms.

## 3. User Value

- Misconfiguration fails loudly with a clear message instead of silently misbehaving.
- The authorized-targets allowlist — the product's core "only scan what you own" guardrail —
  becomes a real, enforced gate instead of a comment.
- Secrets (LLM keys, DVWA creds) live in a proper store, never in logs (PR-6 R-1/R-2
  already guarantees the never-logged half; PR-3 owns the storage half).
- Dev/staging/prod environments stop leaking into each other through one shared `.env`.

## 4. Current Architecture (verified research, 2026-08-13)

| Fact | Verified evidence |
|---|---|
| Env read via `os.getenv` + `load_dotenv` | `config/settings.py:7`, `:46-160` |
| **No validation** — bad values fall through silently | `settings.py` `LLM_TEMPERATURE = float(os.getenv(...))` (crash on bad), `LLM_PROVIDER` unknown → OpenAI default (`:52-55`) |
| `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` never read in code | grep across repo: only `.env.example:15` + docs; no `os.getenv`/usage in `aegis/` |
| Secrets in process config | `LLM_API_KEY` (`:48`), `DVWA_USER`/`DVWA_PASS` (`:96-97`) |
| Never-logged half already enforced | PR-6 `aegis/observability/redact.py` masks `authorization`, `token`, `Bearer`, `sk-…`, `AEGIS_LLM_API_KEY=…`, `AEGIS_DVWA_PASS=…` |
| Lenient config precedent exists | PR-6 `config.invalid` + safe-default + process-starts (OBS-8); `PR6_INVALID` collection (`settings.py:150-160`) |
| Entry gates for scanning a target | `server.py` `POST /api/sessions` → `REGISTRY.create` (`:190-193`); `commands/handlers.py` `/scan` → `services.registry.create` (`:54-63`); CLI `agent.py` `agent.run` → `_collect_target` (`:21-26`) |
| Frozen driver not an enforcement point | `aegis/web/driver.py` `REGISTRY.create` is a frozen surface (PR-6 contract §1) — enforcement must live at the three **entry gates**, not inside it |

**Deferred by scope (NOT PR-3):** deployment/HTTPS/packaging/CI-CD (PR-8), rate
limiting/abuse (PR-5), UX (PR-1), the API-key **auth mechanism** (PR-2 — PR-3 only provides
secure storage of the key, PR-2 verifies it), multi-tenant secret ownership (Phase 6).

## 5. Proposed Architecture

### 5.1 Validated settings (D-06)

- A validation layer over `config/settings.py` (Pydantic `Settings` model per D-06 fix, or
  a hand-rolled validator if Pydantic is deemed too heavy — **open decision**):
  - Explicit `LLM_PROVIDER` enum (`ollama` | `openai`-compatible set) — unknown values
    **fail**, never fall through.
  - Numeric validation (temperature 0–2, `FEED_CACHE_TTL` > 0, window ≥ 0, SSE idle ≥ 0).
  - Boolean flag parsing stays lenient-but-documented; strict mode (below) hard-fails.
- **Two validation tiers:** lenient (today's behavior: `config.invalid` + safe default +
  process starts — unchanged, keeps the 331 floor) and **strict/production**
  (`AEGIS_ENV=production`) where invalid config **fails startup** with a clear message.
  The D-06 intent (never silently misconfigure) is satisfied by strict mode being the
  documented production posture.

### 5.2 Secret store / encrypted config

- PR-3 moves `LLM_API_KEY`, `DVWA_USER`, `DVWA_PASS` (and, if PR-2 lands, the API key) out
  of the flat `.env` into a **local secret store**, per Phase 6 "secret store/encrypted
  config; never logged". **Options — owner decision (§20):**
  1. Windows DPAPI via `ctypes` (stdlib-only, per-machine/user protection, no new
     dependency).
  2. OS keyring library (new dependency, cross-platform).
  3. Encrypted local file (`aegis_secrets.json` AES-GCM, key from env) — portable but
     key-in-env is circular-ish.
  4. Documented env-only (no store) — smallest, but does not meet the Phase 6 "store" goal.
- **Recommended:** option 1 (DPAPI) for Windows-first with option 4 as fallback when a
  store is unavailable. Owner decision required before the contract.
- Every secret read is gated by the existing redactor when it crosses the logging
  boundary (no new code path); PR-3 drills assert the store never writes to logs and never
  appears in `DATA_DIR` (OBS-7 pattern).

### 5.3 Hard-enforced target allowlist (D-06)

- `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` becomes a real gate:
  - When **off/true-default**: if set, only targets whose host matches the configured
    allowlist (env or secret store) may be scanned; a non-matching target is rejected at
    the gate with a clear error and a `config.invalid`-style record.
  - Enforcement at the **three entry gates** (§4): `server.create_session`,
    `commands` scan authorization, `agent.run`. The frozen `driver.py` is untouched.
  - When **unset**: behavior unchanged (today's no-gate), documented as the local-first
    default; strict/production mode **requires** an allowlist or refuses to start.

### 5.4 Environment separation

- `AEGIS_ENV` (`development` default | `staging` | `production`) selects the env file
  (`.env`, `.env.staging`, `.env.production`); production refuses to load a dev-only value
  or run with `E2E_CONTROL`-class toggles.
- Documented + CI-enforced: the test/regression floor always runs with the development
  default and no production env loaded (protects the 331 floor from env bleed).

## 6. Files Added

- `aegis/config/secrets.py` (proposed) — store abstraction + DPAPI backend.
- `aegis/config/validation.py` (proposed) — validator + allowlist gate helper.
- `tests/test_config.py` (proposed drills).
- `docs/specs/config_secrets_contract_v1.md` (proposed, at contract-authoring gate).

## 7. Files Modified (proposed, additive)

- `config/settings.py` — `AEGIS_ENV` + env-file selection + wiring the validator.
- `aegis/web/server.py` — call the allowlist gate in `create_session`.
- `aegis/commands/__init__.py` — call the allowlist gate in the scan authorization path.
- `aegis/agent.py` — call the allowlist gate in `agent.run`.
- `tests/test_observability.py` — **not modified** (redaction already locks R-1; no change).

## 8. Files Unchanged

CR4/CR4-B/CR4-C frozen surfaces (`bus.py`, `driver.py`, `plan.py`, participants,
remediation, `storage/**`, `artifacts/**`, `web/static/**`). Every existing test file.

## 9. API Changes

None. The allowlist gate changes **behavior** (rejects non-allowed targets) only when
`AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` is set — a config-driven behavior change, not a new
endpoint. `/api/health`/`/api/health/dependencies` unchanged.

## 10. Database Changes

None. Secrets store is a config artifact outside `DATA_DIR` (OBS-7 pattern), not a store.

## 11. Migration Strategy

- Env-only → store: on first run with a store configured, values migrate from `.env`
  (secrets copied in, never logged); `.env` still wins for unset store values during the
  transition; documented in the runbook.

## 12. Rollback Strategy

- Unset `AEGIS_ENV`/store config; `.env` values take over. All defaults remain
  byte-identical.

## 13. Feature Flags

`AEGIS_ENV` (new, default `development`); `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`
(now honored — behavior change only when set). No behavior change without them.

## 14. Performance Impact

Validation/allowlist is startup + per-scan-entry O(1); secret reads are cached at
`settings` load. No hot-path impact.

## 15. Accessibility Impact

None.

## 16. Security Impact

- Hard-enforced allowlist: a security product can no longer be silently pointed at
  arbitrary hosts.
- Secrets out of flat env / never logged (R-1 extends to the store).
- Strict mode fails closed on bad config instead of falling through.
- **Open decision:** secret-store backend (§20) drives the residual risk.

## 17. Testing Strategy

Drills (proposed, in `tests/test_config.py`):
- Unknown provider → strict mode refuses startup / lenient mode `config.invalid` + default
  (byte-identical defaults).
- Bad numeric → same tiered behavior; no crash.
- Allowlist set → non-allowed target rejected at **all three** gates; allowed target scans.
- Allowlist unset → today's behavior (no gate).
- Secrets: store read works; store material never in any log file; nothing under
  `DATA_DIR` (snapshot check, OBS-D7 pattern); redaction idempotent over store values.
- Env separation: `AEGIS_ENV=production` refuses dev-only toggles; the regression floor
  runs under `development` with no production env loaded.
- **Regression floor: 331/331 unchanged; zero existing test-file edits.**
- `node --check` on any touched harness (none expected).

## 18. Acceptance Criteria

- Proposal approved; contract `docs/specs/config_secrets_contract_v1.md` authored and
  audited (seam-verified) before implementation.
- D-06 retired: validated settings, enforced allowlist, secrets in a store, never logged.
- Env separation documented + CI-enforced; 331/331 floor preserved; frozen surfaces
  untouched.

## 19. Risks

| Risk | Mitigation |
|---|---|
| Secret-store backend choice is wrong for the platform | Windows-first DPAPI via ctypes (stdlib); env fallback; owner decision recorded before contract |
| Allowlist gate breaks existing scan flows | Gate default-off (unset = no gate); drills at all three entry gates |
| Validation breaks the 331 floor | Lenient tier keeps today's defaults byte-identical; strict tier only under `AEGIS_ENV=production` |
| Scope creep into PR-8/PR-2/Phase 6 | Explicit §4 deferral list; contract audit |
| Secrets reach logs via new store code | Every secret crosses the R-1 redactor; drills assert absence |

## 20. Alternatives Considered

- **Pydantic `Settings` vs hand-rolled validator:** Pydantic is already a dependency
  (FastAPI); a `Settings` model matches D-06's fix text. **Open decision** — hand-rolled
  validator is the fallback if Pydantic v2 model behavior is deemed too intrusive.
- **Secret store backends (§5.2):** DPAPI (recommended, stdlib-only Windows) vs keyring
  (new dep) vs encrypted-file (portable) vs env-only (minimal). **Owner decision.**
- **Allowlist default:** D-06 and `.env.example` both imply default-on for the guardrail;
  PR-3 proposes **honor the flag when set**, and require it in strict mode. Whether
  `development` should also default-on is **open** (would change today's behavior —
  needs an explicit authorization per rule 6c).
- **Hard-fail always (no lenient tier):** rejected — would break the byte-identical
  default and the 331 floor; strict tier is the production posture instead.

## 21. Apple Rule

No behavior change without a flag (`AEGIS_ENV`, `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`);
defaults byte-identical; frozen CR4/CR4-B/CR4-C surfaces untouched; the 331-test floor is
load-bearing and untouched; new dependencies only if the owner chooses the keyring backend
(otherwise stdlib only).

## Review Gate Record (PR-3)

| Decision | Status |
|---|---|
| Proposal review (structure, §2-§21) | PENDING |
| Scope boundaries (config/secrets slice only; no PR-2 mechanism, no PR-5/PR-1/PR-8, no Phase 6 tenant secrets) | PENDING |
| Validator: Pydantic `Settings` vs hand-rolled (§20) | PENDING — owner decision |
| Secret-store backend: DPAPI / keyring / encrypted-file / env-only (§5.2, §20) | PENDING — owner decision |
| Allowlist default: honor-when-set vs development-default-on (§20) | PENDING — owner decision |
| Contract authoring + audit (`config_secrets_contract_v1.md`) | PENDING |
| Explicit implementation authorization | PENDING |
