# Supabase V17 Migration Readiness - 2026-12-31

**STATUS: PREPARATION ONLY — NO MIGRATION PERFORMED**

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Scope:** review, documentation, tests, and commit of the Supabase migration-preparation work only. No database connection, SQL execution, backup/restore, secret change, environment change, deployment, or merge was performed.

## Phase status summary

| Phase | Area | Status |
|---|---|---|
| 1 | Target schema parity | **NOT RUN / UNVERIFIED** |
| 2 | Security / RLS | **SQL PREPARED, NOT APPLIED** |
| 3 | Application compatibility | **CODE PREPARED AND UNIT-TESTED** |
| 4 | Source export | **TOOLING READY, NOT EXECUTED** |
| 5 | Data migration | **NOT RUN** |
| 6 | Vercel Preview | **NOT PREPARED** |
| 7 | Backup / recovery | **DOCUMENTED, NOT EXECUTED** |

## Phase 1 — Target schema parity

**Status: NOT RUN / UNVERIFIED.**

- No source or target database credentials were available; no database connection was attempted and no live catalog was captured.
- Owner-provided target facts (not re-queried): **31 public application tables**, **0 rows per table**, **3 migration-history records** in `supabase_migrations.schema_migrations`.
- Release objects that must exist on the target are listed in the schema parity report (required `scholarships` columns, six feature tables, `professor_profiles.entity_type`, D-012 saved-shortlist contract, and `uq_scholarships_legacy_id`).
- **No SQL was applied.**
- Tooling: `backend/scripts/supabase_schema_parity.py`; tests: `backend/tests/test_supabase_schema_parity.py` (synthetic payloads only).
- Report: [`docs/operations/production/SUPABASE_SCHEMA_PARITY_2026-12-31.md`](../production/SUPABASE_SCHEMA_PARITY_2026-12-31.md).

## Phase 2 — Security / RLS

**Status: reviewed target-only hardening SQL prepared but NOT applied.**

- Prepared `backend/scripts/supabase/20261231_supabase_security_hardening.sql` and read-only `backend/scripts/supabase/verify_supabase_security.sql`.
- **Roles were not created** (`scholarzone_v17_runtime`, `scholarzone_v17_ro` are design-only).
- **RLS was not enabled** on any table; no grants, revokes, or default privileges were changed.
- **PostgREST/Data API exposure and live grants remain pending** a live read-only audit.
- Plan: [`docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md).

## Phase 3 — Application compatibility

**Status: code prepared and unit-tested; no frontend database changes.**

- Production configuration, startup messaging, and schema-upgrade documentation now use generic PostgreSQL wording (no implicit Neon assumption).
- SSL `verify-full` policy and root-certificate handling are preserved.
- A port-6543 Supabase shared transaction pooler URL uses `NullPool` and `prepare_threshold=None` (no prepared statements).
- Ordinary PostgreSQL keeps small pool defaults: `pool_size=2`, `max_overflow=1`, `pool_recycle=300`; optional positive-integer env overrides are validated fail-closed.
- No frontend database code was changed.
- **Latency is unverified**; no load or latency testing against Supabase was performed.

## Phase 4 — Source export

**Status: PowerShell tooling and runbook ready; NOT EXECUTED.**

- Tool: `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1`.
- Runbook: [`docs/operations/production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](../production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md).
- Source access is absent; **no backup or export exists**, and no target backup was taken.
- Tooling validates encrypted custom-format `pg_dump`, pinned GPG fingerprint, checksums, and manifests, and refuses output inside the repository.

## Phase 5 — Data migration

**Status: NOT RUN.**

- No data migration was executed.
- No source/target row counts or data parity were produced.
- No target backup was taken before any write (there was no write).

## Phase 6 — Vercel Preview

**Status: NOT PREPARED.**

- No Preview environment was prepared or tested.
- **No Production variable was changed.**
- No deployment was performed.

## Phase 7 — Backup / recovery

**Status: documented and tooling prepared; NOT EXECUTED.**

- The Supabase organization is on the **Free** plan; **no native automatic backup or PITR is claimed or available**.
- Encrypted manual backup/restore/checksum tooling is prepared in the migration script but was not executed against any database.
- RPO/RTO are documented in the runbook: RPO is the age of the last owner-retained encrypted backup (effectively unbounded until one exists); RTO is the manual restore time and is not guaranteed by any provider feature.
- Backup/PITR evaluation: [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md).

## Validation evidence

- Focused compatibility/parity/preflight/driver tests:
  `test_database_engine_policy.py`, `test_supabase_schema_parity.py`, `test_purge_preflight.py`, `test_provider_matrix.py`, `test_production_seeding.py`, `test_efficiency_safety.py`, `test_database_driver.py` — **204 passed, 3 skipped** (live-database tests skipped because `TEST_DATABASE_URL` was not set).
- Mentor and Supervisor suites — **535 passed, 2 skipped, 46 warnings** (browser driver and `psql` not available).
- Full backend pytest suite — **NOT COMPLETED** in this session; stopped after ~76% due to runtime limits. The partial run included environment-dependent errors/failures and produced no final summary, so it is not presented as verification; the focused suites above are the validation evidence.
- Static SQL validation (from the security plan): both SQL files parsed with `pglast`; no live PostgreSQL execution.
- PowerShell tool validation: parser check and local `Plan`/error-path runs only; no database connection.

## Explicit no-production-change confirmation

- No database connection was opened (source, target, or Production).
- No SQL was executed; no schema, role, grant, RLS, or data change was applied.
- No backup script was run against any database; no backup, export, or restore artifact exists.
- No environment secrets or deployment settings were changed.
- No Vercel deployment was promoted or created; no Production variable was modified.
- No migration, merge, or release promotion was performed.
- **PR #133 remains OPEN, DRAFT, and unmerged.**
