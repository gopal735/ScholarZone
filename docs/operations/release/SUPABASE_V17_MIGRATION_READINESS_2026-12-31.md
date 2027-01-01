# Supabase V17 Migration Readiness - 2026-12-31

**STATUS: PREPARATION ONLY — ISOLATED PG17.8 MIGRATION REHEARSAL PASSED; PRODUCTION APPLY NOT APPROVED / NOT APPLIED**

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Scope:** review, documentation, tests, and commit of the Supabase migration-preparation work, plus local validation of the encrypted legacy backup, restore rehearsals, and an isolated PG17.8 migration rehearsal on a temporary local PostgreSQL instance. No Production/Vercel/Supabase data or configuration, SQL execution against any target, secret change, environment change, deployment, or merge was performed.
- **Migration rehearsal record:** [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md) — **REHEARSAL PASSED — PRODUCTION APPLY NOT APPROVED / NOT APPLIED**.
- **Backup preservation plan:** [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md) — second secure copy **NOT MADE** (destination/access not approved).

## Latest verification pass — 2027-01-01 (head `3b36ef40`)

- **Production database identity remains UNVERIFIED.** Vercel Production environment values are marked sensitive; authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. New environment-scoped secret names and guardrails are in place per commit `3b36ef40`.
- **No Production verification was performed.** No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and must not be presented as current Production verification.
- **Current application CI on head `3b36ef40`:** 84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing (workflow run IDs `53018158594`, `53018165558`); backend full suite (`backend-tests`) passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning; no env vars required); `npm audit` 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item, not a build failure; disposable PostgreSQL 16/17 schema reconciliation jobs passed (27 each; 1 warning); existing targeted suites and static workflow tests passed; no Production test was simulated.
- **Current live Production API:** `/api/health` HTTP 200 at revision `1217adfd`; `/api/scholarships/stats` HTTP 200 total=333; list/detail remain HTTP 500 due to missing `scholarships.legacy_id` and release columns. Migration not applied; ID-level parity unproven.
- **Preview deployment:** NOT performed/authorized. Vercel Git integration is connected to `master`, but the current Production alias is CLI-created; auto-deploy-on-merge is unexercised.
- **Backup preservation:** historical encrypted backup intact; local copy and private key outside repo; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy not made; no external upload.

## Top readiness blockers

1. **API list/detail HTTP 500 — missing release schema columns.** Production list/detail endpoints return HTTP 500 because `scholarships.legacy_id` (and other release schema columns/indexes/feature tables) do not exist; the ORM `select(Scholarship)` at `backend/app/repositories/scholarships.py:279` fails with SQLSTATE 42703. This is a deployment/schema mismatch, not an ORM bug. The `333` stats count matches, but **ID-level parity is not proven** until list/detail work. See [`PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md`](PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md).
2. **Supabase target validation unverified.** Target schema parity, permissions, RLS, and application integration remain **unverified**; the PG17 restore rehearsal is a local compatibility rehearsal, **not** target validation. No authorized target credentials; no SQL applied; security SQL reviewed but not applied.
3. **Free plan has no native backup/PITR.** Manual encrypted backup and an **acceptable RPO** must be confirmed by the owner before cutover; the Free plan provides no native automatic backup or PITR.
4. **GitHub backup artifact expires 2027-03-31.** GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; a **second authorized secure storage copy is required before expiry**. **No external copy has been made** because destination, custodian, access list, retention, and restore-test arrangements are not approved; see [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).
5. **Production schema migration not approved.** The isolated PG17.8 rehearsal **PASSED** but Production apply is **NOT APPROVED / NOT APPLIED**; Production drift, roles, and extensions are unverified.
6. **No proven GitHub secret path to live Production.** Repository-level `SCHOLARZONE_DATABASE_URL` targets the historical Neon project; `production` has no environment secrets and falls back to it; `production-readonly` has only an unverified URL and no expected-identity secrets. The previous dry-run failures connected and `127.0.0.1` came from server-reported `inet_server_addr()` on a pooler connection, not from a confirmed URL hostname. See [`PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md`](../production/PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md).

## Validation outcome snapshot

| Area | Status |
|---|---|
| Backup integrity | **VALIDATED** |
| 339 vs 333 reconciliation | **EXPLAINED** (339 − 6 excluded = 333) |
| PG17 restore compatibility | **PASSED** |
| Isolated PG17.8 schema migration rehearsal | **PASSED** — 31 → 37 tables; 5,127 rows / 339 scholarships unchanged; 149 → 172 indexes; 84 → 103 constraints; 29 → 35 sequences; Production apply **NOT APPROVED / NOT APPLIED** |
| Supabase target schema parity | **BLOCKED** — no authorized target credentials |
| Second secure backup copy | **BLOCKED** — not made; destination/access not approved; artifact expires 2027-03-31T13:08:20Z |
| Security SQL review | **REVIEWED / NOT APPLIED** |
| Supabase Free-plan capacity | **ASSESSED** — sized for data, not approved for backup/PITR |
| Application readiness | **PARTIAL** — target smoke/latency unverified |
| Current Production provider | **UNVERIFIED** (unrelated to the legacy source backup validation); no proven GitHub secret path to live Production |

## Phase status summary

| Phase | Area | Status |
|---|---|---|
| 1 | Target schema parity | **BLOCKED / NOT RUN / UNVERIFIED** |
| 2 | Security / RLS | **REVIEWED / NOT APPLIED** |
| 3 | Application compatibility | **PARTIAL** |
| 4 | Source export | **BACKUP VALIDATED** |
| 5 | Data migration | **NOT RUN** |
| 6 | Vercel Preview | **NOT PERFORMED / NOT AUTHORIZED** |
| 7 | Backup / recovery | **CAPACITY ASSESSED** |

## Phase 1 — Target schema parity

**Status: BLOCKED / NOT RUN / UNVERIFIED.**

- No authorized source or target database credentials were available; no database connection was attempted and no live catalog was captured. **Parity is not claimed.**
- Owner-provided target facts (not re-queried): **31 public application tables**, **0 rows per table**, **3 migration-history records** in `supabase_migrations.schema_migrations`.
- Release objects that must exist on the target are listed in the schema parity report (required `scholarships` columns, six feature tables, `professor_profiles.entity_type`, D-012 saved-shortlist contract, and `uq_scholarships_legacy_id`).
- **No SQL was applied to the Supabase target.** The release migration was rehearsed only on a disposable local PG17.8 cluster restored from the historical backup (see the rehearsal approval package); that is **not** target validation and does not establish target schema parity.
- Tooling: `backend/scripts/supabase_schema_parity.py`; tests: `backend/tests/test_supabase_schema_parity.py` (synthetic payloads only).
- Report: [`docs/operations/production/SUPABASE_SCHEMA_PARITY_2026-12-31.md`](../production/SUPABASE_SCHEMA_PARITY_2026-12-31.md).

## Phase 2 — Security / RLS

**Status: REVIEWED / NOT APPLIED.**

- Prepared `backend/scripts/supabase/20261231_supabase_security_hardening.sql` and read-only `backend/scripts/supabase/verify_supabase_security.sql`; the hardening SQL was reviewed **statically**.
- Static review covered the **31-table preflight**, role separation, default-deny/privilege revokes, per-table runtime-only policies, **no `auth.uid()`** dependency, and Data API defaults.
- **Roles were not created** (`scholarzone_v17_runtime`, `scholarzone_v17_ro` are design-only).
- **RLS was not enabled** on any table; no grants, revokes, or default privileges were changed.
- **Target security remains pending a live catalog review**; PostgREST/Data API exposure and live grants remain unverified.
- Plan: [`docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md).

## Phase 3 — Application compatibility

**Status: PARTIAL — code prepared and unit-tested; target smoke and latency unverified.**

- Production configuration, startup messaging, and schema-upgrade documentation now use generic PostgreSQL wording (no implicit Neon assumption).
- SSL `verify-full` policy and root-certificate handling are preserved.
- A port-6543 Supabase shared transaction pooler URL uses `NullPool` and `prepare_threshold=None` (no prepared statements).
- Ordinary PostgreSQL keeps small pool defaults: `pool_size=2`, `max_overflow=1`, `pool_recycle=300`; optional positive-integer env overrides are validated fail-closed.
- Tests previously passed.
- No frontend database code or database secrets were added.
- Supabase target connectivity/latency and end-to-end smoke for auth, saved items, applications, Mentor, and Supervisor are **not verified** due to the absence of target credentials. No load or latency testing against Supabase was performed.

## Phase 4 — Source export

**Status: BACKUP VALIDATED.**

- An encrypted local legacy backup exists outside the repository; integrity and restores were validated. Details: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md).
- Encrypted file: **1,850,943 bytes**, ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`; plaintext **1,850,514 bytes**, SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`; manifest format `scholarzone-backup-v1`; private key local, **119 bytes**, ACL restricted; artifact expiration not specified in the manifest. The local encrypted copy and key are outside the repo.
- Tooling: `pg_dump` 18.7; `pg_restore` 18.7 and 17.8; portable PG17.8 server installed temporarily; no Docker.
- **PG18 restore:** exit 0 — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 29 sequences, 2 functions, 3 triggers, `plpgsql`; 31 PK / 27 FK / 24 unique / 2 check; DB size 21,534,399 bytes (~21 MB).
- **PG17 restore rehearsal:** exit 0, zero unsupported SQL/warnings/errors — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints (31 PK / 27 FK / 24 unique / 2 check), 29 sequences, 2 functions, 3 triggers; PG17.8 DB size 21,141,171 bytes (~20 MB) baseline; no collation/type/extension issues; no target upgrade performed.
- **Isolated PG17.8 migration rehearsal — PASSED.** Applied `backend/migrations/20261229_schema_reconciliation_production.sql` unmodified in a single transaction on the isolated PG17.8 restore: exit 0, no errors. Before/after: tables 31 → 37; rows 5,127 unchanged; scholarships 339 unchanged; indexes 149 → 172; constraints 84 → 103; sequences 29 → 35 (original 29 values unchanged); invalid/not-ready indexes 0; DB size 21,141,171 → 21,583,539 bytes. `post_migration_verify.py` exit 0 and contract checks passed; 0 duplicate active shortlist groups; ORM `select(Scholarship)` failed pre-migration (SQLSTATE 42703) and succeeded post-migration. Official `migrate_schema.py --dry-run` on the pre-migration isolated DB exited 0 with 26 planned statements and nothing applied. See [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md). **Production apply is NOT APPROVED / NOT APPLIED.**
- **339 vs 333 reconciliation:** total 339; public-visible 333; archived 6; quarantined 1; closed 0; country-policy-excluded 0; excluded union 6 (5 archived-only + 1 archived+quarantined); **339 − 6 = 333**. Public statuses: 268 open, 54 upcoming, 9 closing-soon, 2 active/other. Public ID-list MD5 `adc5e54877bb982c3834c402f27298dd`.
- **Live API:** `/api/scholarships/stats` HTTP 200, total 333. The list and detail endpoints tested returned HTTP 500 across parameter variants; root cause is the missing production `scholarships.legacy_id` release column (deployment/schema mismatch), so live public IDs could not be compared and ID-level parity is not proven. A stale sitemap (316 intersection) is not authoritative and is not a pass. See [`PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md`](PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md).
- The PowerShell tool `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1` and runbook remain available for target-side work: [`docs/operations/production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](../production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md).
- No target backup was taken.
- **Backup preservation:** a **second secure copy is NOT MADE**; the current artifact `18331469398` expires `2027-03-31T13:08:20Z` and destination/access approvals are pending. Plan: [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).

## Phase 5 — Data migration

**Status: NOT RUN.** (The schema migration was rehearsed on an isolated local PG17.8 restore only; no Production or target data migration was performed.)

- No data migration was executed.
- No source/target row counts or data parity were produced for the Supabase target.
- No target backup was taken before any write (there was no write).

## Phase 6 — Vercel Preview

**Status: NOT PERFORMED / NOT AUTHORIZED.**

- No Preview environment was prepared, authorized, or tested.
- Vercel Git integration is connected to `master`, but the current Production alias is CLI-created; auto-deploy-on-merge is unexercised.
- **No Production variable was changed.**
- No deployment was performed.

## Phase 7 — Backup / recovery

**Status: CAPACITY ASSESSED — legacy backup validated; Free plan not approved for backup/PITR.**

- Legacy encrypted backup integrity and PG18/PG17 restores are **VALIDATED** (see Phase 4 and [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md)).
- The Supabase organization is on the **Free** plan; **no native automatic backup or PITR is claimed or available**.
- **Free-plan capacity:** restored source DB ~21 MB vs Supabase Free 500 MB database limit (~4% used, large size headroom); Free includes 5 GB egress and pauses after one week of inactivity; no native automatic backups/PITR. Egress/traffic behavior was not measured and no paid plan/PITR was added. Free is technically sized for current data but **not approved** for the backup/PITR requirements.
- RPO/RTO are documented in the runbook: RPO is the age of the last owner-retained encrypted backup; RTO is the manual restore time and is not guaranteed by any provider feature.
- Backup/PITR evaluation: [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md).

## Validation evidence

- **Backup validation:** encrypted local backup exists (1,850,943 bytes; ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`); plaintext 1,850,514 bytes (SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`); manifest `scholarzone-backup-v1`; local private key 119 bytes, ACL restricted; artifact expiration not specified; encrypted copy and key outside the repo.
- **Restores:** PG18 exit 0 (31 tables, 5,127 rows, 339 scholarships, 149 indexes, 29 sequences, 2 functions, 3 triggers, `plpgsql`; 31 PK / 27 FK / 24 unique / 2 check; 21,534,399 bytes); PG17.8 baseline restore exit 0 (31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences, 2 functions, 3 triggers; 21,141,171 bytes; no collation/type/extension issues; no target upgrade).
- **Isolated PG17.8 migration rehearsal:** PASS — unmodified `20261229_schema_reconciliation_production.sql` applied in a single transaction, exit 0, no errors; before/after tables 31 → 37, rows 5,127 → 5,127, scholarships 339 → 339, indexes 149 → 172, constraints 84 → 103, sequences 29 → 35, invalid/not-ready indexes 0, DB size 21,141,171 → 21,583,539 bytes; `post_migration_verify.py` exit 0; contract checks ok; 0 duplicate active shortlist groups; ORM `select(Scholarship)` SQLSTATE 42703 pre-migration → PASS post-migration; official `migrate_schema.py --dry-run` exit 0, 26 planned statements, nothing applied. Production apply remains **NOT APPROVED / NOT APPLIED**.
- **Reconciliation:** 339 total → 333 public-visible; excluded union 6 (5 archived-only + 1 archived+quarantined); public statuses 268 open / 54 upcoming / 9 closing-soon / 2 active/other; public ID-list MD5 `adc5e54877bb982c3834c402f27298dd`.
- **Live API:** `/api/scholarships/stats` HTTP 200, total 333; list and detail endpoints returned HTTP 500 across parameter variants, so live public IDs could not be compared; stale sitemap (316 intersection) is not authoritative and not a pass — application issue to investigate separately.
- Focused compatibility/parity/preflight/driver tests:
  `test_database_engine_policy.py`, `test_supabase_schema_parity.py`, `test_purge_preflight.py`, `test_provider_matrix.py`, `test_production_seeding.py`, `test_efficiency_safety.py`, `test_database_driver.py` — **204 passed, 3 skipped** (live-database tests skipped because `TEST_DATABASE_URL` was not set).
- Mentor and Supervisor suites — **535 passed, 2 skipped, 46 warnings** (browser driver and `psql` not available).
- Full backend pytest suite — **NOT COMPLETED** in this session; stopped after ~76% due to runtime limits. The partial run included environment-dependent errors/failures and produced no final summary, so it is not presented as verification; the focused suites above are the validation evidence.
- Static SQL validation (from the security plan): both SQL files parsed with `pglast`; no live PostgreSQL target execution.

## Explicit no-production-change confirmation

- No database connection was opened to the Supabase target or Production. Local restore rehearsals used temporary local PostgreSQL 18 and portable PostgreSQL 17.8 instances only.
- **No SQL was applied** to the Supabase target or Production; no schema, role, grant, RLS, or target data change was applied.
- No Production, Vercel, or Supabase data or configuration was changed.
- No environment secrets or deployment settings were changed.
- No Vercel deployment was promoted or created; no Production variable was modified.
- The isolated PG17.8 migration rehearsal modified only a disposable local cluster, which was stopped and deleted; **Production apply is NOT APPROVED / NOT APPLIED**.
- No migration, merge, or release promotion was performed.
- No external second backup copy was made.
- **PR #133 remains OPEN, DRAFT, and unmerged.**
