## V17 Final Production Release — BLOCKED, NOT RELEASED

- **PR #133:** `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Status:** blocked; actual Production database provider/connection is **UNVERIFIED**
- **Full report:** [`docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)
- **RLS investigation:** [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md)
- **Backup/PITR evaluation:** [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md)
- **Legacy DB discovery/source recovery:** [`docs/operations/production/LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md`](docs/operations/production/LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md)
- **Supabase migration readiness:** [`docs/operations/release/SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](docs/operations/release/SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md)
  - Schema parity: [`SUPABASE_SCHEMA_PARITY_2026-12-31.md`](docs/operations/production/SUPABASE_SCHEMA_PARITY_2026-12-31.md)
  - Security plan: [`SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md)
  - Migration runbook: [`SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](docs/operations/production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md)

### Current Production verification
- Vercel project `scholarzone-fwzj`, production deployment `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp`, live site `scholarzone-fwzj.vercel.app`.
- `/api/health` returns 200 at revision `1217adfd66cf57b74a94edee8990cf155cf526b1`.
- `/api/scholarships/stats` returns total=333, countries=45, open=268, closing_soon=9, upcoming=54, verified_active=306, fully_funded=100, with_image=313, with_official_source=328. This endpoint queries the database.
- Vercel Production env names include `DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, and `SCHOLARZONE_ENVIRONMENT` (all sensitive); no `SUPABASE_*` env names. The database host is not readable/extractable because values are sensitive.
- Candidate Supabase project `laibgazweqtbwfvgster` has 31 tables and 0 rows versus 333 live scholarship rows, so it is **REJECTED** as the Production runtime database. **Actual Production provider remains UNVERIFIED.**
- Historical evidence: PR #136 (2026-12-24, Neon SSL/Vercel libpq); commit `3ebefe06`/`docs/DATABASE_BACKUP.md` (2026-10-11, Neon host audit); Actions `DB State Check` run `52805591177` (2026-12-30, Neon host/project/branch, using repository-level `SCHOLARZONE_DATABASE_URL`, not the Vercel Production secret). Current owner correction: Production is **NOT Neon**. No Supabase host in git history; no Vercel Marketplace integrations/stores; no Render/Railway/RDS/Azure/Aiven/Fly/Heroku/DO host evidence.
- Channels exhausted: all refs/tags, Git history, docs/runbooks, workflow sanitized metadata, Vercel project/deployment/integration metadata, local/process/user env (absent/unset), live API reads. Limitations: sensitive Vercel values unreadable, owner provider console inaccessible, no DB connection. Existing public routes expose no provider identity; no diagnostic endpoint or temporary deploy.
- Owner source recovery: retrieve Production DB setting from Vercel dashboard/provider console, move via protected local secret store or GitHub environment secret (never chat), identify provider from hostname/console, authorize a dedicated read-only role, and run the complete encrypted schema+data export using `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1` and the migration runbook; no partial API export; no Production modification. See the legacy discovery/source recovery doc linked above.

### Code and tests
- Provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`.
- Provider defaults are empty/fail-closed; the production workflow no longer binds `EXPECTED_NEON_*` or `NEON_API_KEY`; Gate 4 PITR has no required Neon path for non-Neon providers and remains fail-closed for generic `postgres` (`get_pitr_status` returns `UNVERIFIED`).
- Targeted preflight: 109 passed, 5 skipped (live-DB tests skipped).
- Disposable PostgreSQL 16 reconciliation tests: 27 passed, 1 warning (run IDs `52923717357`, `52923722703`). Disposable reconciliation matrix now validates PostgreSQL 16 and 17 (port 5434, versioned jobs/artifacts); see the latest `V17 Schema Reconciliation Verification` run.

### Dry-run blocker
- Production and production-readonly URLs resolved to invalid/placeholder host `127.0.0.1`.
- Master `apply=false` runs `52924574473` and `52925050699`, plus release-branch run `52930722659`, failed at host validation. Temporary read-only branch access was removed.
- No dry-run plan or D-012 result was produced; **no migration was applied**.
- Environment cleanup removed incorrect expected host/identifier/provider and Neon-specific secrets. `production` has no secrets left; `production-readonly` retains only its invalid URL secret; `production-backup` retains backup URL and GPG material. No secret values are included.

### RLS and backup status
- Candidate RLS-disabled advisory is not exploitable through the tracked app, but Supabase PostgREST exposure and grants are unverified; no SQL was applied. See the RLS investigation linked above.
- Supabase backup/PITR for the candidate is unverified; the candidate is rejected. Gate 4 remains blocked pending a confirmed provider, isolated restore target, encrypted `pg_dump` with pinned GPG fingerprint, durable storage with independent checksum verification, restore validation, and authoritative provider-native PITR/backup evidence. See the backup/PITR evaluation linked above.

### Supabase migration preparation (reviewed, not executed)
- App compatibility prepared: generic PostgreSQL wording, SSL `verify-full` preserved, port-6543 pooler uses `NullPool` + `prepare_threshold=None`, ordinary PG pool defaults 2/1/recycle 300; no frontend DB changes; latency unverified.
- Schema parity tool/tests/report, target-only security SQL + verify SQL + plan, and PowerShell migration tooling + runbook are committed, but **no SQL was applied, no roles/RLS were changed, and no backup/export exists**.
- All phases remain unrun/unverified: parity not run; security not applied; source export not executed; data migration not run; Vercel Preview not prepared; Free-plan org has no native backup/PITR claimed, manual encrypted backup/restore not executed. RPO/RTO documented.
- Validation: focused tests 204 passed / 3 skipped (live-DB skipped); Mentor/Supervisor 535 passed / 2 skipped. Full suite was attempted but stopped before completion (runtime limit); no final summary. No database connection, secret/environment change, deployment, or production change.

### Remaining blockers
Prove the actual Production DB host/provider through owner-authorized verification; replace the invalid `127.0.0.1` URL only after verification; confirm the provider's plan/backup/PITR; provide encrypted backup and isolated restore evidence; complete Supabase migration preparation phases (live parity, reviewed security application, source export, data migration, Preview preparation) with owner credentials; then run the read-only Production dry-run and D-012 preflight. **PR #133 remains OPEN and DRAFT.** No release, migration, promotion, or post-deploy smoke was performed.
