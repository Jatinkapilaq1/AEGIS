# Storage Contract v1 — Data-dir ownership, integrity, backup & recovery (PR-4)

> **Binding companion spec** for the Product Readiness gate **PR-4 (Storage, backup &
> recovery)**, per the approved `docs/proposals/PRODUCT_READINESS.md` (Review Gate Record,
> 2026-08-11 — first gate opened). The storage guarantees it pins — single-writer data-dir
> ownership (SR-1), data-dir isolation (SR-2), registry integrity + self-heal (SR-3), atomic
> durable writes (SR-4), backup/restore (SR-5), recovery drills (SR-6), and compatibility +
> floor (SR-7) — **must** conform to this document. The existing contracts are untouched:
> `event_protocol_v1.md` (v1.0), `conversation_contract_v1.md` (v1.0),
> `planning_contract_v1.md` (v1.0, frozen), `participant_contract_v1.md` (v1.0, frozen),
> `remediation_contract_v1.md` (v1.0, **CR4-C frozen 2026-08-11**). Storage infrastructure is
> product-readiness work, not a CR4-surface change; the one recorded additive seam on the
> pre-existing `aegis/web/driver.py` (`Registry.persist(sid)`) is unchanged by this spec.
>
> Version: **1.0** · Status: **IMPLEMENTED & ACCEPTED (2026-08-12)** — authorization granted
> 2026-08-11; drills D1–D9 green; full regression floor green (pytest 308/308, CR4-C 19/19,
> CR4-B 46/46, CR4 10/10, CR3 23/23, CR2 11/11, `node --check` clean); SR-2 exercised in the
> wild by the CR4-B journey (per-server `AEGIS_DATA_DIR` isolation) · Owner: AEGIS engineering
> · Product Bible refs:
> `10` §8 (local-first, secrets never logged), `19` (artifacts), `26` §9 (conformance log),
> `08` Phase 6 (data strategy), `06` D-13 (Windows/J:-drive assumptions) / D-15
> (observability) — the PR-4 slice of D-13/D-15.

---

## 1. Purpose and rules

PR-4 exists because the storage layer is a production-correctness risk today. The verified
hazards this contract resolves:

- **H1 — Artifact-registry clobbering.** Each uvicorn process owns an in-memory
  `ArtifactRegistry` persisted to the shared `data/artifacts/registry.json`; the last writer
  overwrites the other process's index (no merge, no change detection).
- **H2 — Version/payload collisions.** Two processes that boot from the same registry both
  compute the same next version and both write `data/artifacts/{sid}/{type}/v{n}.{ext}` — a
  payload collision with duplicated artifact ids.
- **H3 — Cross-process session invisibility.** Each process loads `data/sessions/*.json` only
  at boot; a session created by one process is invisible to another until a restart.
- **H4 — Non-atomic session writes.** `persist(session)` writes the target file directly; a
  crash mid-write leaves a torn JSON that is silently skipped at boot.
- **H5 — Silent registry loss.** A corrupt `registry.json` resets the registry to **empty**
  with no warning — artifacts appear lost while their payload files remain on disk.
- **H6 — Silent payload loss.** A `ready` record whose payload file is missing returns `None`
  from `load_payload` with no warning.

Absolute rules (approved with this spec):

1. **Single-writer model.** A data dir has **one writer at a time**. Concurrent writers are a
   configuration error and must be refused honestly, not silently interleaved.
2. **Never lose data silently.** Every recovery path (corrupt index, torn session, missing
   payload, rebuild) is visible via a warning; nothing is dropped without being reported.
3. **The payload files are the source of truth for existence; the registry is the index.**
   A lost index is rebuilt from payload files; a lost payload is an integrity error, never a
   silent `None`.
4. **Default behavior is byte-identical.** Without `AEGIS_DATA_DIR`, the layout, paths, and
   behavior are unchanged; the floor (pytest 299/299, CR4-C 19/19, CR4-B 46/46, CR4 10/10,
   CR3 23/23, CR2 11/11) must stay green.
5. **Stdlib only, no new dependencies, no new REST endpoints, no registry.json schema change,
   no session-schema change, no migration.**

---

## 2. Current storage architecture (verified facts)

- `config/settings.py`: `PATHS` (sessions = `ROOT/data/sessions`, artifacts =
  `ROOT/data/artifacts`, reports = `ROOT/reports`, …); dirs auto-created at import; **no env
  override for the data root**.
- `aegis/artifacts/__init__.py`: per-process `ArtifactRegistry`; `_load` reads
  `registry.json` and silently resets to `{version:1, artifacts:{}}` on
  `OSError`/`JSONDecodeError` (H5); `_save` is atomic (tmp + replace); payloads at
  `data/artifacts/{sid}/{type}/v{version}.{ext}`; `_next_version` computed from the in-memory
  index (H2); `load_payload` returns `None` silently on missing/corrupt payload (H6); module
  singleton `REGISTRY`.
- `aegis/web/driver.py`: `persist(session)` writes the session JSON directly, **non-atomically**
  (H4); `Registry._load` loads all `*.json` at boot and prints (not warns) on bad files;
  per-process in-memory `Registry` (H3); `Registry.persist(sid)` (the recorded additive seam)
  calls the module `persist`.
- `aegis/web/server.py`: module singletons `REGISTRY` + `artifact_registry` per process;
  `/api/context` resolves from the in-memory session list (dedup by target, newest first).

---

## 3. SR-1 — Single-writer data-dir ownership

- **Guarantee:** no two writer processes hold the same data dir concurrently.
- **Mechanism:** an advisory ownership lock file `data/.writer`, created **at writer startup**
  with `O_CREAT | O_EXCL` and removed on clean shutdown. Contents: JSON `{pid, host, started_at}`.
  If `.writer` exists: read it; if the recorded pid is alive → **refuse to start** with an
  honest error naming the holding process; if the pid is dead (stale) → reclaim (replace the
  lock) and proceed, logging a warning. Stdlib-only (`os`, `json`, `time`; pid liveness via
  `os.kill(pid, 0)`).
- **Reentrancy (floor-critical):** the lock is **per-process reentrant** — a single process
  may enter the same data dir repeatedly (e.g. sequential `with TestClient(app)` blocks, which
  run the lifespan) without self-conflict. Cross-process ownership is exclusive. Enforcement
  lives in a process-wide guard (a module-level set of held data dirs) plus the file lock.
- **Scope of enforcement:** the AEGIS server (uvicorn lifespan) acquires on startup and
  releases on shutdown. The CLI `agent.py` path and the E2E seeders are documented as
  single-writer consumers; the contract does not add an acquisition path to them — they are
  serialized by operating practice (one writer per data dir, per the model).
- **Readers** (E2E probes, read-only tooling) do not need the lock.

## 4. SR-2 — Data-dir isolation

- `AEGIS_DATA_DIR` env (additive; **default unset** = current `ROOT/data` layout, byte-identical).
- When set, it overrides the three mutable product stores to subdirs of the given dir:
  `{DATA_DIR}/sessions`, `{DATA_DIR}/artifacts`, `{DATA_DIR}/reports`. `PATHS["root"]`,
  `tools`, templates, caches, and scan workdir are unchanged. The `.writer` lock lives at
  `{DATA_DIR}/.writer`.
- Purpose: dev/staging/prod separation, per-instance isolation, and **resolving the E2E
  two-server hazard** (each server gets its own data dir instead of sharing + clobbering
  `registry.json`).
- **Validation:** on startup the data dir must be a directory or be creatable; a file at the
  path is an honest config error.

## 5. SR-3 — Registry integrity and self-heal

- **Load, valid:** keep the registry as today. Additionally run a boot integrity check: every
  `ready` record with an `ext` must have its payload file present. A missing payload logs an
  integrity warning (manifest still lists the record; `load_payload` returns `None` — now
  **warned**, never silent). Orphan payload files (on disk, no record) log a warning; the
  registry stays authoritative (orphans are **not** auto-added on the valid path).
- **Load, missing `registry.json`:** empty registry (as today) with an informational log.
- **Load, corrupt `registry.json`:** **rebuild, never silent-empty.** Reconstruct records by
  scanning `data/artifacts/{sid}/{type}/v{version}.{ext}` payload files: `{id, sid, type,
  version, status: "ready", ext, created_at: mtime, updated_at: mtime, author: "aegis", pinned:
  false}` + `ARTIFACT_META` defaults (title/summary/origin/render — the same defaults
  `manifest()` already applies to legacy records). Skip stray files (`.tmp`, `registry.json`,
  non-matching names). Log the rebuild with the artifact count recovered.
- **Integrity of the registry format:** `registry.json` stays schema v1; rebuild output uses
  the same record shape so a rebuilt registry is loadable by any version.

## 6. SR-4 — Atomic durable writes

- `persist(session)` must write **atomically** (tmp file + `os.replace`), matching the
  artifact registry's existing `_save()`. A crash mid-write leaves the previous complete file;
  a torn file never lands in the store.
- On boot, a torn/corrupt session JSON is **skipped and reported** via `ui.warn` (today it is
  a bare `print`) — never silently dropped; other sessions load normally.
- The artifact registry `_save()` is already atomic (tmp + replace); it is unchanged and
  regression-locked.

## 7. SR-5 — Backup and restore

- **Backup:** a stdlib snapshot of the data root (sessions + artifacts + reports + `.writer`)
  to `data/backups/backup-<UTC-timestamp>` via `shutil.copytree`. Retention: keep the last 5
  by default. **Precondition:** the writer is stopped or serialized via SR-1 (the backup is a
  reader/archiver; it does not need the lock but must not race a live writer).
- **Restore:** stop the writer → swap the data root from a chosen snapshot → start. Boot
  self-heal (SR-3) repairs residual index issues; sessions + artifacts must be fully usable
  after restore.
- **Tooling:** `tools/backup.py` with `backup` and `restore <snapshot>` subcommands; restore
  validates the snapshot (contains `sessions` and `artifacts` dirs) before any swap. The
  procedure is documented in the deployment runbook (PR-8) and **tested by a drill** (SR-6).

## 8. SR-6 — Recovery drills (required tests, `tests/test_storage.py`)

| # | Drill | Locks |
|---|---|---|
| D1 | Corrupt `registry.json` → rebuild from payload files; artifacts still served; rebuild warning recorded; payload files never deleted | SR-3 |
| D2 | Valid registry, missing payload for a `ready` record → integrity warning; `load_payload` returns `None`; manifest still lists the record | SR-3 |
| D3 | Orphan payload file on a valid registry → warning, not auto-added | SR-3 |
| D4 | Torn session JSON at boot → skipped + reported via warning; sibling sessions load | SR-4 |
| D5 | Atomic session write: `os.replace` raises mid-write → the previous complete file survives, no partial file | SR-4 |
| D6 | Backup/restore round-trip: seed → backup → corrupt → restore → sessions + artifacts load and serve | SR-5 |
| D7 | Ownership lock: acquire → second acquire refuses (active pid); dead-pid lock is reclaimed with a warning | SR-1 |
| D8 | Reentrancy: repeated acquires in the same process are no-ops (TestClient lifespan x2) | SR-1 |
| D9 | `AEGIS_DATA_DIR` set → sessions/artifacts/reports land under the given dir; unset → default paths unchanged | SR-2 |

## 9. SR-7 — Compatibility, flag-off, floor

- Default (`AEGIS_DATA_DIR` unset): layout and behavior byte-identical; `registry.json` v1
  schema unchanged; no migration.
- No new REST endpoints, no new event kinds, no session/artifact schema changes, no new
  dependencies, no changes to feature flags, retention, or prune policy.
- CR4 / CR4-B / CR4-C surfaces untouched (frozen). The only recorded additive seam on
  `aegis/web/driver.py` (`Registry.persist(sid)`) is unchanged.
- **Floor:** `pytest tests -q` 299/299 + CR4-C 19/19 + CR4-B 46/46 + CR4 10/10 + CR3 23/23 +
  CR2 11/11 + `node --check` clean must stay green with PR-4 landed. `with TestClient(app)`
  lifespan reentrancy (D8) exists precisely so the existing API tests keep passing unchanged.

## 10. Non-goals and bounds

- **No database.** Sessions + artifacts remain file stores; no migration to SQL.
- **No multi-writer merge protocol.** The model is single-writer per data dir (SR-1); H1–H3
  are resolved by ownership + isolation, not by a merge algorithm.
- **No encryption at rest** (PR-3 secrets/config owns that).
- **No change to retention/prune policy** (existing `RETENTION=5`, session prune kept).
- **No change to reports generation** beyond the reports path following `AEGIS_DATA_DIR`.
- **State cost:** lock = one small JSON file; rebuild = O(payload files) once at boot;
  backup = O(store) on demand. No per-turn overhead beyond the existing atomic writes.

## 11. Conformance (required tests) — locked by the drills in SR-6

| Requirement | Locked by |
|---|---|
| SR-1 single-writer ownership (refuse + reclaim + reentrancy) | D7, D8 |
| SR-2 data-dir isolation | D9 |
| SR-3 registry integrity + self-heal (rebuild / warn / no silent loss) | D1, D2, D3 |
| SR-4 atomic durable writes + torn-file reporting | D4, D5 |
| SR-5 backup/restore | D6 |
| SR-6 drill suite + SR-7 floor | D1–D9 + full regression floor |

## 12. Implementation record (2026-08-12)

- `config/settings.py`: `DATA_DIR` (default `ROOT/data`) + `AEGIS_DATA_DIR` env override
  relocating sessions/artifacts/reports (SR-2). Unset default = byte-identical layout.
- `aegis/storage/__init__.py` (new): SR-1 lock — `WriterLockError`, `live_owner`, `acquire`
  (`O_CREAT|O_EXCL`, per-process reentrant via a module-level held set, pid liveness: POSIX
  `os.kill(pid,0)`, Windows ctypes OpenProcess/GetExitCodeProcess `code == 259`), `release`,
  `writer` context manager; stale-lock reclaim with warning, foreign-host refusal.
- `aegis/storage/backup.py` + `tools/backup.py` (new): SR-5 `backup()`/`restore()` CLI —
  `data/backups/backup-<UTC>` via `shutil.copytree`, retention 5, restore validates
  sessions+artifacts, refuses a live writer, moves current stores to `pre-restore-<UTC>`
  rollback, drops `.writer`.
- `aegis/artifacts/__init__.py`: SR-3 — `_load` distinguishes corrupt → `_rebuild()` (scan
  payload files, records carry `ARTIFACT_META` defaults), missing → informational empty,
  valid → `_integrity_check()` warnings (missing payload / orphan payload file).
- `aegis/web/driver.py`: SR-4 — `persist` now tmp + `os.replace`; torn-session boot message
  changed from bare `print` to `ui.warn`.
- `aegis/web/server.py`: async `_lifespan` acquires/releases `storage.acquire(settings.DATA_DIR)`.
- `tests/test_storage.py` (new, drills D1–D9).
- E2E harness adaptation (SR-2): `.tmp/e2e/cr4b_agents_journey.mjs` gives the concurrent
  flag-off/flag-on servers separate `AEGIS_DATA_DIR`s (`e2e_data_off` / `e2e_data_on`), each
  seeded with its own copy of the `cr4bagents` session. 46 checks unchanged; product surface
  untouched. Recorded as the approved exception in `PRODUCT_READINESS.md` Appendix B.

---

## Appendix A — Audit index

| Proposal PR-4 requirement | Answered in | Conformance |
|---|---|---|
| Fix per-process artifact-registry clobbering (H1/H2) | §3 (SR-1) | D7, D8 |
| Cross-process session visibility (H3) | §3 (SR-1 ownership) + §4 (SR-2 isolation) | D7, D9 |
| Atomic session writes (H4) | §6 (SR-4) | D4, D5 |
| Silent registry loss (H5) | §5 (SR-3) | D1 |
| Silent payload loss (H6) | §5 (SR-3) | D2 |
| Data-dir isolation for dev/staging/prod + E2E | §4 (SR-2) | D9 |
| Backup/restore procedure | §7 (SR-5) | D6 |
| Recovery drills as regression tests | §8 (SR-6) | D1–D9 |
| No schema/API/flag changes; default byte-identical; floor green | §9 (SR-7) | D1–D9 + floor |
| Stdlib only, no new deps/endpoints | §1 rule 5, §10 | audit |
| CR4 freezes intact | §9 | audit + floor |

**Sign-off:**

| Item | Result |
|---|---|
| Contract audit (§11 + Appendix A) — every item answered | **PASS — 0 gaps / 0 blockers (2026-08-11).** H1–H6 each verified against the current source (`aegis/artifacts/__init__.py` `_load`/`_save`/`_next_version`/`load_payload`, `aegis/web/driver.py` `persist`/`Registry._load`, `config/settings.py` `PATHS`, `aegis/web/server.py` singletons + `/api/context` resolve). Reentrancy (D8) is required and sufficient because every API test opens `with TestClient(app)` (lifespan). Rebuild (SR-3) produces records whose `manifest()` resolves fully via existing `ARTIFACT_META` defaults, so recovered artifacts ship complete manifests. |
| Explicit implementation authorization (scoped to `docs/proposals/PRODUCT_READINESS.md` §0 rule 4) | **PASS (2026-08-11) — granted by owner.** |
| Acceptance audit after implementation (drills + floor) | **PASS (2026-08-12).** Implementation landed per SR-1…SR-5 (see §12 implementation record). Drills D1–D9 green (`tests/test_storage.py`, 9/9, 0.91s). Full regression floor green **after** the PR-4 changes: pytest **308/308** (299 + 9 drills, 11.19s), CR4-C 19/19, CR4-B **46/46** (re-verified after the SR-2 isolation adaptation — both servers concurrently up, one per `AEGIS_DATA_DIR`), CR4 plan smoke 10/10, CR3 23/23, CR2 11/11, `node --check` clean across the harness. SR-1 observed in the wild: on the pre-fix CR4-B run the second server was honestly refused — `aegis.storage.WriterLockError: data dir J:\AEGIS\data is owned by live process 20772 (host JatinKapila, ...); stop that writer first (SR-1).` (`.tmp/e2e/cr4b_on_err.log`); stale-lock reclaim fired on the CR4-C on-phase — `[!] storage: reclaiming stale lock J:\AEGIS\data\.writer (owner={'pid': 17664, 'host': 'JatinKapila', ...})` (`.tmp/e2e/cr4c_on_out.log`). SR-2 default-unset byte-identity is covered by D9 plus the untouched default-dir layout. |
| PR-4 gate freeze (`PRODUCT_READINESS.md` Appendix A) | **PASS — PR-4 FROZEN 2026-08-12; PR-6 (observability) opened.** |
