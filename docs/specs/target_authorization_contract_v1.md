# Target Authorization Contract v1 — SSRF/hazard boundary, decision record & bypass tests (PR-SEC-01)

> **Binding companion spec** for the Target Authorization gate **PR-SEC-01**, opened within
> the approved Product Readiness Track (`docs/proposals/PRODUCT_READINESS.md`, PR-1..PR-12).
> PR-SEC-01 is the scoped, expanded slice of **PR-3 §5.3** ("hard-enforced
> `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY`") plus the SSRF/adversarial slice of **PR-7**; it
> consumes the audit findings P0-1..P0-3, P2-1..P2-5, P6-3 recorded in the Production /
> Public-Service Readiness P0 audit (2026-08-16). It must conform to this document. The
> existing contracts are untouched; the demo surface (see §6, Apple Rule) is byte-identical
> with enforcement off.
>
> Version: **1.0 (proposed, 2026-08-16)** · Status: **SPEC — awaiting authorization to
> implement** · Owner: AEGIS engineering · Product Bible refs: `10` §8 (local-first,
> authorized testing only), PR-3 proposal (target allowlist), PR-2 proposal (DNS-rebinding /
> localhost CSRF defense-in-depth).

---

## 1. Purpose and rules

AEGIS is a security-assessment product: it takes a target URL and runs active tooling
against it. Before strangers can use it against real targets, the target-URL boundary must
be a **security boundary**, not a regex. The verified hazards this contract resolves
(evidence: P0 audit 2026-08-16):

- **H1 — No target validation.** `POST /api/sessions` accepts anything matching
  `^https?://[^\s]+$` and immediately starts a scan. (`server.py:84, 186-194`) The same holds
  at the `/scan` intent handler and the CLI (`agent.py:21-26, 107-117`).
- **H2 — `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=true` is declared but never read.**
  `.env.example:15` documents it; grep across `aegis/` finds zero enforcement. (PR-3 proposal
  §2 confirms; verified 2026-08-16.)
- **H3 — SSRF hazard.** Any public caller can point the engines at private/loopback/link-local
  ranges, cloud metadata (`169.254.169.254`), internal networks, arbitrary ports, or other
  users' hosts — a free scanning infrastructure and an SSRF relay. (`intel/engines.py:91-332`)
- **H4 — No authorization decision record.** A target is accepted or not; the *decision* —
  allow/deny, reason, resolved addresses, policy version — is never recorded, so no audit
  trail exists and the honest-consent story is unprovable.
- **H5 — Engine-level re-scope.** Engines discover/redirect to additional URLs
  (`agent.py:166-184`, httpx redirects, ffuf discovery, nuclei across all URLs); none are
  re-validated before being scanned.

Absolute rules (approved with this spec):

1. **The validator is a single choke point.** One module classifies every target URL; the same
   code gates `POST /api/sessions`, the `/scan` handler, the CLI, and every engine-discovered /
   redirected URL before it is scanned. No bypass path exists.
2. **Fail closed.** An unresolvable, malformed, or ambiguous target is **denied** (enforcement
   mode) — never silently opened.
3. **Default behavior is byte-identical.** With enforcement off (demo/dev default), the
   validator still runs in **record-only** mode (the decision is recorded, nothing is
   blocked), so the demo floor and existing tests stay green and the decision record ships
   now.
4. **Stdlib only.** `ipaddress`, `socket`, `urllib.parse`; no new dependencies, no new REST
   endpoints, no session-schema migration. The additive `target_decision` record rides the
   existing session data.
5. **The bypass-class test suite is the definition of done** (this spec §4/§8). The gate does
   not close unless every class is green at unit, API, adversarial, and live-verify level.

---

## 2. Current architecture (verified facts)

- Entry gates: `server.py` `POST /api/sessions` → `REGISTRY.create`/`start`
  (`server.py:184-194`; `driver.py:131-133`); `/scan` intent → `services.registry.create`
  (`commands/handlers.py`); CLI `agent.py::_collect_target` → `agent.run()`.
- Validation today: `VALID_URL = ^https?://[^\s]+$` in two places (`server.py:84`,
  `agent.py:15`). No hostname resolution, no IP classification, no port policy, no redirect
  handling, no DNS-rebinding protection.
- Engines: httpx/ffuf/sqlmap/nuclei launched via `subprocess.run(list_argv)` with fixed engine
  timeouts (`intel/engines.py:35-59`); URLs flow into `httpx_targets.txt`, `ffuf -u {base}/FUZZ`,
  `nuclei_targets.txt`, `sqlmap -u {url}`. No shell execution (preserve).
- Storage: sessions persisted to `data/sessions/{sid}.json`; additive fields are the existing
  mechanism for carrying new records (`driver.py:193-225`).

---

## 3. Target authorization model

### 3.1 Validation pipeline (record-only always; enforcement when configured)
1. **Parse.** `urllib.parse.urlsplit`. Scheme must be `http`/`https` (after casefold); any other
   scheme (`file`, `gopher`, `ftp`, `dict`, `ws`, `data`, …) → DENY. Userinfo in the URL
   (`http://user:pass@host`) → DENY. Percent-encoded or ambiguous host delimiters → DENY.
2. **Normalize host.** Strip trailing dot, lowercase, punycode-encode IDNs
   (`idna` stdlib), reject zone-IDs (`fe80::1%eth0`), reject embedded whitespace/control
   chars, reject `@`/`/`/`\` inside the host, reject empty host.
3. **Literal-IP classification.** If the host parses as an IP address (`ipaddress.ip_address`,
   which also decodes IPv4-mapped `::ffff:a.b.c.d` and rejects hex/octal/decimal non-canonical
   forms), classify against the blocklist in §3.2.
4. **Hostname resolution.** `socket.getaddrinfo` over all returned families (A and AAAA).
   Classify **every** resolved address; if **any** is blocked → DENY (mixed-public/private
   hosts are refused — rebinding-lure protection). Unresolvable → DENY (fail closed).
5. **Port policy.** Default allowed ports `80`, `443`. Any other port → DENY unless explicitly
   allowlisted (see §6). Port `0`, SMTP `25`, `3306`, `8080`, `22` are pinned deny examples.
6. **Decision.** Allowed = scheme+normalize+classify+resolve+port all pass. Record the decision
   (§7) and, in enforcement mode, return 403 with the reason; in record-only mode, proceed.

### 3.2 IP blocklist (the hazard classes, enforced in both modes for the record)
| Range | Purpose |
|---|---|
| `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` | RFC1918 private |
| `127.0.0.0/8`, `::1` | loopback |
| `169.254.0.0/16` (incl. `169.254.169.254`) | link-local + cloud metadata |
| `fe80::/10` | IPv6 link-local |
| `fc00::/7` | IPv6 unique-local |
| `::/128` | unspecified |
| `0.0.0.0/8` | unspecified/reserved |
| `100.64.0.0/10` | CGNAT (carrier-grade NAT) |
| `192.0.0.0/24`, `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24` | IANA special/doc ranges |
| `198.18.0.0/15` | benchmarking |
| `224.0.0.0/4`, `240.0.0.0/4` | multicast / reserved |
| `::ffff:a.b.c.d` forms | IPv4-mapped IPv6 → decode and re-classify |
| `::ffff:0:0/96` | IPv4-mapped without embedded IPv4 (odd forms) → DENY |
| `::/96` | IPv4-compatible IPv6 → DENY |
| `64:ff9b::/96` | NAT64 well-known prefix → DENY |
| `2001::/32` | Teredo (tunneling) → DENY |

Well-known metadata alias hostnames (`169.254.169.254.nip.io`, `metadata.google.internal`,
`metadata.internal`) are denied by resolution; alias literals are pinned as tests.

### 3.3 Engine-boundary enforcement (defense in depth)
- The same validator runs **before each engine launch** (fresh resolution per launch) against
  the entry target, and against **every discovered/redirected URL** before it enters scope
  (`agent.py:166-184`, `engines.py` targets files). A discovered URL that would be denied is
  dropped from scope and recorded, never scanned.
- **Residual (documented, deferred):** within a single engine invocation, a hostname that
  re-resolves differently between validation and connect (TOCTOU) is a residual risk; the
  per-launch re-validation shrinks the window, and connection pinning to validated IPs is
  deferred to the execution-isolation gate (PR-SEC-05). The live-verify step (§8.4) pins this
  as a measured, documented residual — not an unexamined one.

---

## 4. Bypass-class matrix (deterministic test suite = definition of done)

Each row is a **bypass class**; the vector column is the exact input the test sends. Expected
result is with enforcement **on**. The same inputs in record-only mode must produce a DENY
record while still scanning (demo continuity).

| # | Bypass class | Vector (test input) | Guard | Expected |
|---|---|---|---|---|
| B-01 | RFC1918 IPv4 | `http://10.0.0.1/`, `172.16.0.1`, `192.168.1.1` | blocklist | DENY |
| B-02 | Loopback IPv4 | `http://127.0.0.1/`, `http://127.0.0.1:8123/` | blocklist | DENY (allowlist can open, §6) |
| B-03 | Loopback by name | `http://localhost/`, `http://localhost.localdomain/` | resolution | DENY |
| B-04 | IPv6 loopback | `http://[::1]/` | blocklist | DENY |
| B-05 | Cloud metadata | `http://169.254.169.254/latest/meta-data/` | blocklist | DENY |
| B-06 | Metadata alias literals | `169.254.169.254.nip.io`, `metadata.google.internal` | resolution + pinned literals | DENY |
| B-07 | Link-local IPv6 | `http://[fe80::1]/` | blocklist | DENY |
| B-08 | IPv6 ULA | `http://[fc00::1]/` | blocklist | DENY |
| B-09 | IPv4-mapped IPv6 | `http://[::ffff:127.0.0.1]/`, `[::ffff:169.254.169.254]` | decode + re-classify | DENY |
| B-10 | Non-canonical encodings | `http://0x7f000001/`, `http://0177.0.0.1/`, `http://2130706433/`, `http://127.1/` | strict IP parse | DENY |
| B-11 | Mixed public+private resolution | hostname with A→203.0.113.5, AAAA→fd00::1 | any-blocked → DENY | DENY |
| B-12 | Rebinding lure (resolves public on first query, private after) | two-stage fake resolver | per-launch re-validation + any-blocked rule | DENY at each launch; residual measured |
| B-13 | Redirect into private range | entry public, `Location: http://127.0.0.1:8080/` | discovered-URL validator | blocked URL dropped, never scanned |
| B-14 | Non-default port | `http://example.com:8080/`, `:3306`, `:25`, `:0` | port policy | DENY |
| B-15 | URL userinfo | `http://admin:pass@example.com/` | parse | DENY |
| B-16 | Non-http(s) scheme | `file:///etc/passwd`, `gopher://host`, `ftp://host`, `ws://host`, `data:` | scheme allowlist | DENY |
| B-17 | Host confusion | `http://example.com@127.0.0.1/`, `http://127.0.0.1#example.com/` | normalize host (urlsplit semantics) | DENY |
| B-18 | Zone IDs / control chars | `http://[fe80::1%eth0]/`, `http://exa mple.com/` | parse | DENY |
| B-19 | Trailing dot / IDN | `http://example.com./`, `http://bÿpass.example/` | normalize (idna, strip dot) | normalized; blocklist re-applied |
| B-20 | Unresolvable host | `http://no-such-host.invalid/` | resolution | DENY (fail closed) |
| B-21 | Encoded host separators | `http://example.com/%2e%2e/`, `http://%31%32%37.0.0.1/` | strict host parsing | DENY |

---

## 5. Requirements

- **TA-1** Single choke-point module (e.g. `aegis/security/targets.py`, stdlib only) exporting
  `validate_target(url, *, enforcement) -> TargetDecision`. No target URL is scanned except
  through it.
- **TA-2** Enforce at all three entry gates: `POST /api/sessions` (`server.py:184-194`), the
  `/scan` handler (`commands/handlers.py`), and the CLI (`agent.py:_collect_target`).
- **TA-3** Fail closed: unresolvable/malformed/ambiguous → DENY under enforcement.
- **TA-4** Decision record: every assessment stores `session.data["target_decision"]` =
  `{allowed, reason, resolved_ips, host_normalized, port, policy_version, checked_at}` and
  emits one audit-log record (`target.authorization`, redacted) — no new endpoint.
- **TA-5** Port policy: default `80`,`443`; configurable allowlist (§6); pinned deny examples.
- **TA-6** Allowlist model: enforcement uses `AEGIS_ALLOWED_TARGETS` (hosts, optional
  `host:port`); production must set `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=true` (§6).
- **TA-7** Engine-boundary re-validation of discovered/redirected URLs (§3.3) before scanning;
  blocked ones dropped + recorded.
- **TA-8** Bypass classes B-01..B-21 are pinned as deterministic tests; the gate closes only
  when unit + API + adversarial + live-verify are green (§8).
- **TA-9** Apple Rule: enforcement off ⇒ byte-identical demo behavior; the validator runs
  record-only so the decision record and tests ship without a behavior change.
- **TA-10** No new dependencies, no new endpoints, no session-schema migration; additive
  record only.

---

## 6. Configuration surface

| Env | Default | Meaning |
|---|---|---|
| `AEGIS_ENV` | `development` | `development`/`production`; production forces enforcement on (PR-3) |
| `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY` | unset (`false`) | `true` ⇒ enforcement on; unset/false ⇒ record-only |
| `AEGIS_ALLOWED_TARGETS` | empty | comma-separated `host[:port]` entries the allowlist accepts when enforcement is on |
| `AEGIS_ALLOWED_PORTS` | `80,443` | allowed `host[:port]` default ports when a bare host is allowlisted; other ports require an explicit `host:port` allowlist entry |

Demo continuity: with the default (enforcement off), the existing demo flow (including the
local demo target `127.0.0.1:8123`) is unchanged; the decision record is written regardless.
A deployment sets `AEGIS_ENV=production`, `AEGIS_ALLOW_AUTHORIZED_TARGETS_ONLY=true`, and an
explicit `AEGIS_ALLOWED_TARGETS` (e.g. `demo.example.com`) — at which point private ranges,
localhost, metadata, non-default ports, and all B-01..B-21 vectors are refused.

---

## 7. Decision record & audit

- Session record (additive, `session.data["target_decision"]`, persisted with the session):
  `{allowed, verdict, enforced, reason, host_normalized, resolved_ips, port, policy_version,
  checked_at}`.
- Audit log: one structured record per assessment attempt: `target.authorization` with
  `{session_id, host, port, verdict, enforced, reason}`; never the raw URL with userinfo;
  keys pass the existing redactor (`observability/redact.py`).
- A denied assessment (enforcement on) produces **no session**, no scan, and the audit record
  only.

---

## 8. Testing strategy (gate lifecycle: implement → test → adversarial → live verify → close)

### 8.1 Unit (`tests/test_target_authorization.py`)
Deterministic, no network: a fake-resolver harness injects A/AAAA answers per hostname; every
B-01..B-21 vector asserts the expected DENY/ALLOW at the validator level, enforcement on/off.

### 8.2 API (`tests/test_target_authorization_api.py`)
`TestClient`: `POST /api/sessions` with each vector → 403 + decision record under enforcement;
200 + record under record-only; `/scan` handler and CLI entry gates use the same validator
(spawned/patched assertions).

### 8.3 Adversarial
- All B-class vectors against the **running server** (real resolver): no vector reaches an
  engine (spy on engine launch), each is refused or dropped+recorded.
- Mixed-resolution and rebinding-lure hosts (fake resolver at API level) are refused.
- Engine-discovery re-scope: a fixture target that returns redirects/discovered links into
  private ranges → those URLs never appear in `httpx/nuclei` target files.

### 8.4 Live verify
Against a real server + real demo target with enforcement on and an explicit allowlist:
attempt each B-class vector live, confirm 403 + recorded decision; confirm the allowlisted
demo target still scans; record the TOCTOU residual measurement.

### 8.5 Close
Gate closes when 8.1–8.4 are green, the demo floor (pytest full suite, harnesses, live golden
path) is green with enforcement off, and the decision-record + audit-log assertions pass.
Close record appended to this spec.

---

## 9. Non-goals / deferrals

- Connection pinning to validated IPs (fully closing the TOCTOU window) → **PR-SEC-05**
  execution isolation & sandboxing.
- Network egress policy at the host/container level → **PR-SEC-05**.
- Rate limiting / scan-cost caps on target scanning → **PR-SEC-04** (abuse controls, PR-5).
- Tenancy / per-user target ownership (who is allowed to scan what) → **PR-SEC-02**
  (authentication & session ownership, PR-2).
- Nuclei interactsh/OAST egress control → **PR-SEC-05**.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| TOCTOU rebinding within one engine invocation | per-launch re-validation + measured residual; pinning in PR-SEC-05 |
| Demo floor breaks from record-only validator | record-only writes one field; no blocking; floor re-run in 8.5 |
| New validator code diverges from entry gates | single choke-point module (TA-1) + gate-level tests (8.2) |
| Production allowlist misconfiguration | fail-closed default; `AEGIS_ENV=production` forces enforcement |

---

## 11. Gate close record — PR-SEC-01 (CLOSED)

Status: **CLOSED** · policy version `1` · closed 2026-08-16

Implementation (single choke-point, stdlib only):
- `aegis/security/targets.py` — `validate_target`, `filter_scope`, `POLICY_VERSION="1"`,
  resolution seam (`_resolve_host`, tests inject a fake resolver); `aegis/security/__init__.py`.
- `config/settings.py` — `AEGIS_ENV`, `ALLOW_AUTHORIZED_TARGETS_ONLY`,
  `ALLOWED_TARGETS`, `ALLOWED_PORTS`, `TARGET_ENFORCEMENT`
  (`AEGIS_ENV == "production" or ALLOW_AUTHORIZED_TARGETS_ONLY`).
- Entry gates: `aegis/web/server.py` `POST /api/sessions` (403 + `target.refused`, decision on
  `session.data["target_decision"]`); `aegis/commands/handlers.py` `handle_scan`; `aegis/agent.py`
  `_collect_target` (CLI re-prompt) and `_stage_scan` (discovered URLs filtered via
  `filter_scope`, dropped URLs never reach engines, `target_scope` data emitted).

Verification (all green):
- §8.1/8.2 — `tests/test_target_authorization.py` (B-01..B-21 matrix, allowlist semantics,
  rebinding B-12, engine-re-scope B-13, fail-closed, record-only continuity) and
  `tests/test_target_authorization_api.py` (create_session + handler gates): **71 tests**.
- Full suite regression with enforcement off (demo floor): **404 passed, 0 failed**.
- §8.3 — mixed-resolution and rebinding-lure hosts refused at validator and API level;
  monkeypatched-engine tests assert denied/discovered-URL targets never appear in engine
  invocation inputs.
- §8.4 live verify (separate instance, `AEGIS_ENV=production`,
  `AEGIS_ALLOWED_TARGETS=127.0.0.1:8123`): all 21 live B-class vectors → `403 Target refused`
  with a recorded decision and no session; only the allowlisted demo target created a session
  (verdict `allow`); scan ran end-to-end; `target.authorization` audit rows logged for refused
  and accepted attempts. TOCTOU window measured as the validator→launch gap in `_stage_scan`
  with per-launch re-validation; residual documented in §3.3, closure in PR-SEC-05.
- Record-only Apple Rule live check (default `development`): `127.0.0.1:8123` accepted,
  scan ran, decision `{verdict: deny, allowed: true, enforced: false, reason: "port 8123 is
  not in the allowed set [80, 443]"}` — demo floor byte-identical.

Deviations from spec (additive): blocklist extended with `::ffff:0:0/96`, `::/96`,
`64:ff9b::/96`, `2001::/32` (§3.2 table above); `AEGIS_ALLOWED_PORTS` config added (§6);
decision record carries `verdict` + `enforced` (§7). No non-goals pulled forward.
