# V17 Final Production Release Report

**STATUS: BLOCKED — NOT RELEASED**

**Production provider/connection: UNVERIFIED**

- **Report date:** 2026-12-31
- **Repository:** `gopal735/ScholarZone` (local: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`)
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133
- **PR state:** **OPEN / DRAFT**, not merged
- **Current code work:** provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`
- **`origin/master` merge-base / live Production revision:** `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **Documentation commit:** this report update, the new Supabase backup/PITR evaluation, the RLS investigation, and the refreshed `PR_BODY.md` are documentation-only and do not change code, workflows, cloud configuration, secrets, database state, or PR readiness.
- **Supabase migration preparation:** reviewed migration-preparation tooling, SQL, tests, and documentation are recorded in [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md). Preparation only — no database connection, SQL execution, backup, secret change, deployment, or migration occurred.

This report records the current state of the V17 release line. The engineering work is committed, but the release remains blocked: the actual Production database provider/connection is unverified, the candidate Supabase project is rejected, the production dry-run and D-012 preflight have not succeeded, Gate 4 backup/restore evidence does not exist, no migration was applied, and no release promotion or post-deploy smoke verification occurred. The Supabase migration preparation described in §7 is reviewed and committed, but every migration phase remains unexecuted or unverified.

## 1. Production verification evidence

- **Vercel project:** `scholarzone-fwzj`
- **Production deployment:** `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp`
- **Live site:** `scholarzone-fwzj.vercel.app`
- **`/api/health`:** HTTP 200, revision `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **`/api/scholarships/stats`:** total=333, countries=45, open=268, closing_soon=9, upcoming=54, verified_active=306, fully_funded=100, with_image=313, with_official_source=328. This endpoint queries the database.

Vercel Production environment variable **names** include `DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, and `SCHOLARZONE_ENVIRONMENT` (all sensitive). No `SUPABASE_*` environment variable names are present. The database host is not readable or extractable from Vercel because the values are sensitive, so the actual Production provider remains **UNVERIFIED**.

**Historical evidence (not current proof):** PR #136 (2026-12-24) referenced Neon SSL and Vercel libpq; commit `3ebefe06` and `docs/DATABASE_BACKUP.md` (2026-10-11) audited a Neon production host; and GitHub Actions `DB State Check` run `52805591177` (2026-12-30) showed a Neon host/project/branch. That run used the repository-level `SCHOLARZONE_DATABASE_URL`, not the Vercel Production secret. No Supabase host exists in git history; no Vercel Marketplace integrations/stores exist; and no host evidence exists for Render, Railway, RDS, Azure, Aiven, Fly.io, Heroku, or DigitalOcean. The current owner correction states Production is **NOT Neon**, so the final classification is **UNVERIFIED**.

**Channels exhausted:** all local/remote refs and tags, Git history, docs/runbooks, workflow history and sanitized metadata (including run `52805591177`), Vercel project/deployment/integration metadata, local env files/process/user env (absent or unset), and current live API reads. **Limitations:** sensitive Vercel values are unreadable, the owner provider console was inaccessible, and no database connection was made. Existing public routes (`/api/health`, `/api/scholarships`, `/api/scholarships/stats`, `/api/scholarships/{scholarship_id}`) expose no provider identity; no diagnostic endpoint or temporary deployment was added. Owner-controlled source recovery (Vercel dashboard/provider console, protected secret store or GitHub environment secret, dedicated read-only role, complete encrypted export via `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1` and the migration runbook; no partial API export; no Production modification) is documented in [`LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md`](../production/LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md).

Candidate Supabase project `laibgazweqtbwfvgster` has 31 tables and **zero rows**. The live Production API returns 333 scholarship rows, so the candidate is **REJECTED** as the database behind the live application. No Neon project or branch identifier is asserted as Production in this report.

## 2. Code and workflow work completed

- **Provider-aware Gate 2/3/4 refactor (`04da21f6`):** `DATABASE_PROVIDER` is required for runtime gates; Neon-specific expectations are scoped to `provider=neon`; generic PostgreSQL identity support and Gate 3 identity verification were added; Gate 4 PITR is provider-dispatched.
- **Schema reconciliation verification workflow (`a969c47c`):** adds the disposable PostgreSQL verification workflow and dry-run guardrails.
- **Implicit-Neon cleanup and GitHub environment cleanup (`530072d`):** provider defaults are now empty/fail-closed; the production workflow no longer binds `EXPECTED_NEON_*` or `NEON_API_KEY`; Gate 4 PITR has no required Neon path for non-Neon providers.

Provider-neutral Gate 4 already remains fail-closed for `postgres`: `get_pitr_status` returns `UNVERIFIED`. No Neon API key is required for the generic PostgreSQL path.

## 3. Test evidence

- **Targeted preflight tests:** 109 passed, 5 skipped. The 5 skipped tests are live-database tests.
- **Disposable PostgreSQL 16 reconciliation tests:** 27 passed, 1 warning. Run IDs: `52923717357`, `52923722703`.
- **Disposable PostgreSQL 16/17 matrix:** added to `v17-schema-reconciliation-verification.yml` (image `postgres:${{ matrix.pg-version }}`, port 5434, versioned job/artifact names) to validate release schema migration and tests on PostgreSQL 17 without touching Supabase. Results are recorded in PR #133 and the workflow run.
- **Release-branch verification run:** `52930722659` reached the Production read-only dry-run and failed at database host validation; no successful Production dry-run or D-012 result was produced.

The earlier 303-test code baseline is superseded by the current code and this evidence; it is not presented as current verification.

## 4. Production dry-run and environment cleanup

- The `production` environment had been configured with an invalid/placeholder database URL whose host was `127.0.0.1`.
- The `production-readonly` environment URL also resolved to `127.0.0.1`.
- Master `apply=false` runs `52924574473` and `52925050699`, and release-branch run `52930722659`, failed at host validation.
- Read-only branch access was temporarily added and then removed.
- **No dry-run plan and no D-012 result were produced. No migration was applied.**
- Incorrect expected host/identifier/provider secrets and Neon-specific secrets were removed from GitHub environments. `production` has no secrets left; `production-readonly` retains only its URL secret (invalid `127.0.0.1`); `production-backup` retains the backup URL and GPG material. No secret values are recorded in this report.

## 5. RLS security finding summary

The candidate RLS-disabled advisory (31 public tables reported with RLS disabled) is **not exploitable through the tracked ScholarZone application**, which uses a FastAPI `/api` layer with direct PostgreSQL access and app-managed auth rather than browser-to-Supabase access. The unresolved Supabase-specific risk is that PostgREST/Data API exposure and `anon`/`authenticated` grants are **unverified**. No SQL was run against the candidate or Production, and no RLS or grant changes were applied.

Full investigation: [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](../production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md).

**Reviewed target-only hardening SQL is prepared but NOT applied** (no roles created, no RLS enabled, PostgREST/grants live audit pending): [`docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md).

## 6. Backup and PITR evaluation

Supabase backup/PITR for the candidate is unverified because its plan and features are unknown. The candidate is also rejected as the Production runtime database. Gate 4 remains blocked until the confirmed Production provider has an isolated restore target, encrypted `pg_dump` with a pinned GPG fingerprint, durable storage with independent checksum verification, restore validation, and authoritative provider-native PITR/backup evidence.

The Supabase organization reports as **Free** plan: no native automatic backup or PITR is claimed. Encrypted manual backup/restore/checksum tooling is prepared but has not been executed against any database.

Full evaluation: [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md). Tooling and RPO/RTO: [`docs/operations/production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](../production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md).

## 7. Supabase migration preparation

Reviewed preparation work is committed on the release branch. It is not a migration execution and does not change Production.

| Phase | Status | Evidence |
|---|---|---|
| 1. Schema parity | **NOT RUN / UNVERIFIED** — no source/target credentials; owner-provided target: 31 tables, 0 rows, 3 migration records; no SQL applied | [Schema parity report](../production/SUPABASE_SCHEMA_PARITY_2026-12-31.md) |
| 2. Security / RLS | SQL prepared, **NOT APPLIED** — roles not created, RLS not enabled, PostgREST/grants audit pending | [Security migration plan](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md) |
| 3. App compatibility | Generic PostgreSQL wording; SSL `verify-full` preserved; port-6543 pooler uses `NullPool` + `prepare_threshold=None`; ordinary PG pool defaults 2/1/recycle 300; no frontend DB changes; latency unverified | `backend/app/database.py`, `backend/app/core/config.py`, `backend/start.sh` |
| 4. Source export | PowerShell tooling and runbook ready; **NOT EXECUTED** — source access absent, no backup/export exists | [Migration runbook](../production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md) |
| 5. Data migration | **NOT RUN** — no counts/parity, no target backup taken | Readiness doc |
| 6. Vercel Preview | **NOT PREPARED** — no Production variable changed, no deploy | Readiness doc |
| 7. Backup / recovery | Free plan, no native backup/PITR; manual encrypted tooling prepared but not executed; RPO/RTO documented | [Backup/PITR evaluation](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md) |

Full readiness record, validation evidence, and no-production-change confirmation: [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md).

## 8. Remaining blockers

1. Prove the actual Production database host/provider through owner-authorized verification.
2. Replace the invalid `127.0.0.1` database URL only after that verification.
3. Confirm the actual provider's plan, backup, and PITR capabilities.
4. Provide encrypted backup and isolated restore evidence.

After those items are satisfied, run the read-only Production dry-run and D-012 preflight, complete the remaining release gates, and only then proceed with release promotion and post-deploy verification.

## 9. Gate status

| Gate / milestone | Status |
|---|---|
| Actual Production provider and connection | **UNVERIFIED** |
| Candidate Supabase project as Production DB | **REJECTED** (31 tables, 0 rows vs. 333 live scholarship rows) |
| Gate 4 (production backup, restore, PITR) | **BLOCKED / NOT PASSED.** Provider-neutral `postgres` path returns `UNVERIFIED`; no encrypted backup, checksum verification, or isolated restore evidence exists. |
| Production schema dry-run / D-012 production preflight | **NOT EXECUTED SUCCESSFULLY.** Failed at host validation with `127.0.0.1`; no plan or D-012 result produced. |
| Migration apply | **NOT PERFORMED. No migration applied.** |
| Production deployment promotion | **NOT PERFORMED.** No new Production release was promoted. |
| Post-deploy smoke for the new release | **NOT RUN.** |
| PR #133 | **OPEN / DRAFT / not merged.** |

## 10. Safety statement

- No SQL was executed and no production actions were taken as part of the documentation and migration-preparation work.
- No migration was applied; no backup script was run against any database.
- The migration-preparation commit adds reviewed tooling, tests, SQL (not applied), and documentation only; no cloud configuration, secret, database, or deployment setting was changed.
- No secret values are included in this report or in `PR_BODY.md`.
- **PR #133 remains OPEN and DRAFT.**
