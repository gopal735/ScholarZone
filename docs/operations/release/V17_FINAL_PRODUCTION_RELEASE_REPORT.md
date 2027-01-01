# V17 Final Production Release Report

**STATUS: PRODUCTION SCHEMA MIGRATION APPLIED — RELEASE PROMOTION PENDING**

**Production provider/connection: VERIFIED — Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech` (owner accepted as current Production)**

- **Report date:** 2027-01-01 (Production migration execution recorded; earlier verification evidence dated 2026-12-31 and 2027-01-01)
- **Repository:** `gopal735/ScholarZone` (local: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`)
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133
- **PR state:** **OPEN / DRAFT**, not merged; deployment pending
- **Current code work:** provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`; production database secret isolation and mapping preflight `3b36ef40`; guarded Production schema apply mode `eef9d6c0`; temporary Production admin bridge re-disabled after apply `4e66596d`; temporary Production admin script and its test removed after migration completion (this docs commit)
- **Latest verification head:** `4e66596dd1afe908f77d862d2f8bff99f57518bc` (prior verification head `3b36ef40`, prior migration execution head `eef9d6c0`)
- **`origin/master` merge-base / live Production revision:** `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **Supabase migration preparation:** reviewed migration-preparation tooling, SQL, tests, and documentation are recorded in [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md). Preparation only — no target database connection, SQL execution, secret change, deployment, or Supabase migration occurred.
- **Legacy backup validation:** the encrypted legacy backup was validated locally with PG18 and PG17 restore rehearsals, and the 339 vs 333 scholarship reconciliation was explained. Record: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md).
- **Isolated PG17.8 migration rehearsal:** **PASSED** — `backend/migrations/20261229_schema_reconciliation_production.sql` applied unmodified in a single transaction on the isolated PG17.8 restore. **Production apply executed 2027-01-01** (see latest pass below). Package: [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md).
- **Backup preservation:** second secure copy of the historical artifact **NOT MADE** (destination/access not approved); artifact `18331469398` expires `2027-03-31T13:08:20Z`. Plan: [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).

This report records the current state of the V17 release line. The Production database identity is verified and accepted as the Neon project `noisy-voice-39538737` / `neondb`; a fresh Production backup was taken with an isolated PG18 restore validation; the reviewed schema reconciliation migration was applied to Production on 2027-01-01 via workflow run `53135593145` (head `eef9d6c0`); and post-migration live API checks returned healthy 200 responses for health, stats, list, and detail. Release promotion and deployment remain pending, PR #133 is still **OPEN / DRAFT**, a restricted runtime database role is recommended as a follow-up, and the Supabase target preparation described in §7 remains unexecuted (target schema parity is blocked/unverified and the reviewed security SQL is not applied).

## Latest verification pass — 2027-01-01 (Production schema migration applied)

**Production database identity — VERIFIED.** The Vercel Production runtime database is the Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`. The owner accepted this as the current Production database.

**Fresh Production backup — COMPLETED.** Backup run `52970259605` attempt 2: ciphertext SHA-256 `5fe52f1d0c305a24a2ce4f492565d667a09080c71d8f9515b8c703d7b0bae109`; plaintext SHA-256 `977fe43414ad4a78101ba1be8a39b35d5676e3abe39ee7eba90cd00880e05b62`; **31 tables, 5,127 rows, 339 scholarships**. An isolated PG18 restore of the Production backup succeeded.

**Production schema migration — APPLIED.** Applied on 2027-01-01 via workflow run `53135593145` (execution SHA `eef9d6c0`) using the exact rehearsed migration SQL (`backend/migrations/20261229_schema_reconciliation_production.sql`, SHA-256 `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d`). Before: **31 tables, 5,127 rows, 339 scholarships**. After: **37 tables, 5,127 rows, 339 scholarships**. `post_migration_verify.py` exited 0; all release objects were verified.

**Live API after migration:** `/api/health` HTTP 200; `/api/scholarships/stats` HTTP 200 total 333; `/api/scholarships` list HTTP 200; detail HTTP 200 for id `533`; a missing id returns HTTP 404; filters, search, and pagination were tested. The unauthenticated `/api/applications` endpoint returns HTTP 401. Authenticated user journeys were not fully exercised because no account was available.

**Role finding:** the current runtime connects as `neondb_owner` with broad role attributes (`createrole`, `createdb`, `bypassrls`, `neon_superuser` membership). No role change was made. A separate restricted runtime role is recommended as a follow-up.

**Release state:** PR #133 remains **OPEN / DRAFT**; deployment promotion is pending.

## Earlier verification pass — 2027-01-01 (head `3b36ef40`; historical, superseded by the Production migration execution above)

**Production database identity at the time of the earlier pass: UNVERIFIED (subsequently verified — see the latest pass above).** Vercel Production environment values are marked sensitive and authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. New environment-scoped secret names and guardrails are in place per commit `3b36ef40` (see [`PRODUCTION_SECRET_ISOLATION_2026-12-31.md`](../production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md)).

**No Production verification was performed in this pass.** No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. The historical backup, rehearsal pass, and isolated PG17 evidence are separate and must not be presented as current Production verification.

**Current application test evidence (head `3b36ef40`):**

- CI: **84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing**. Workflow run IDs include `53018158594` and `53018165558`.
- Backend full suite: run by CI job `backend-tests` and **passed**.
- Frontend: **43 test files / 714 tests passed**, 0 skipped/failed; `npm run build` **succeeded** (vite 8.3.3, 172 modules). Warning: `INEFFECTIVE_DYNAMIC_IMPORT` in `UnifiedAIPage.jsx`/`unifiedAI.js`; no environment variables required. `npm audit` reported **14 advisories (4 moderate, 8 high, 2 critical)** from dependencies — a dependency maintenance item, not a build failure.
- Disposable PostgreSQL 16 and 17 schema reconciliation test jobs **passed** (27 each; 1 warning).
- Existing targeted suites and static workflow tests passed; **no Production test was simulated**.

**Current Live Production API state:** `/api/health` HTTP 200 at revision `1217adfd`; `/api/scholarships/stats` HTTP 200 total=333; list/detail remain **HTTP 500** due to missing `scholarships.legacy_id` and release columns. The migration has not been applied; ID-level parity remains unproven.

**Preview deployment:** **NOT performed / NOT authorized.** Vercel Git integration is connected to `master`, but the current Production alias is CLI-created; auto-deploy-on-merge is unexercised.

**Backup preservation:** historical encrypted backup intact; local copy and private key outside the repository; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; a second approved secure copy has **not** been made. No external upload occurred.

## 1. Production verification evidence

- **Vercel project:** `scholarzone-fwzj`
- **Production deployment:** `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp`
- **Live site:** `scholarzone-fwzj.vercel.app`
- **`/api/health`:** HTTP 200, revision `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **`/api/scholarships/stats`:** total=333, countries=45, open=268, closing_soon=9, upcoming=54, verified_active=306, fully_funded=100, with_image=313, with_official_source=328. This endpoint queries the database.

Vercel Production environment variable **names** include `DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, and `SCHOLARZONE_ENVIRONMENT` (all sensitive). Authorized API/CLI reads of the Production values return empty because the values are marked sensitive. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. No `SUPABASE_*` environment variable names are present. The database host is not readable or extractable from Vercel because the values are sensitive. The owner subsequently confirmed and accepted the Vercel Production runtime database as the Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech` (see the latest pass above).

**Historical evidence (not current proof):** PR #136 (2026-12-24) referenced Neon SSL and Vercel libpq; commit `3ebefe06` and `docs/DATABASE_BACKUP.md` (2026-10-11) audited a Neon production host; and GitHub Actions `DB State Check` run `52805591177` (2026-12-30) showed a Neon host/project/branch. That run used the repository-level `SCHOLARZONE_DATABASE_URL`, not the Vercel Production secret. No Supabase host exists in git history; no Vercel Marketplace integrations/stores exist; and no host evidence exists for Render, Railway, RDS, Azure, Aiven, Fly.io, Heroku, or DigitalOcean. An earlier owner correction stated Production was NOT Neon; the owner later confirmed and accepted the Neon project `noisy-voice-39538737` (`neondb`, `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`) as the current Production database (see the latest pass above).

**Channels exhausted:** all local/remote refs and tags, Git history, docs/runbooks, workflow history and sanitized metadata (including run `52805591177`), Vercel project/deployment/integration metadata, local env files/process/user env (absent or unset), and current live API reads. **Limitations:** sensitive Vercel values are unreadable, the owner provider console was inaccessible, and no database connection was made. Existing public routes (`/api/health`, `/api/scholarships`, `/api/scholarships/stats`, `/api/scholarships/{scholarship_id}`) expose no provider identity; no diagnostic endpoint or temporary deployment was added. Owner-controlled source recovery (Vercel dashboard/provider console, protected secret store or GitHub environment secret, dedicated read-only role, complete encrypted export via `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1` and the migration runbook; no partial API export; no Production modification) is documented in [`LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md`](../production/LEGACY_DATABASE_DISCOVERY_AND_SOURCE_RECOVERY_2026-12-31.md).

Candidate Supabase project `laibgazweqtbwfvgster` has 31 tables and **zero rows**. The live Production API returns 333 scholarship rows, so the candidate is **REJECTED** as the database behind the live application. No Neon project or branch identifier is asserted as Production in this report.

## 2. Code and workflow work completed

- **Provider-aware Gate 2/3/4 refactor (`04da21f6`):** `DATABASE_PROVIDER` is required for runtime gates; Neon-specific expectations are scoped to `provider=neon`; generic PostgreSQL identity support and Gate 3 identity verification were added; Gate 4 PITR is provider-dispatched.
- **Schema reconciliation verification workflow (`a969c47c`):** adds the disposable PostgreSQL verification workflow and dry-run guardrails.
- **Implicit-Neon cleanup and GitHub environment cleanup (`530072d`):** provider defaults are now empty/fail-closed; the production workflow no longer binds `EXPECTED_NEON_*` or `NEON_API_KEY`; Gate 4 PITR has no required Neon path for non-Neon providers.

Provider-neutral Gate 4 already remains fail-closed for `postgres`: `get_pitr_status` returns `UNVERIFIED`. No Neon API key is required for the generic PostgreSQL path.

## 3. Test evidence

### Latest verification pass — 2027-01-01 (head `3b36ef40`)

- **CI:** 84 checks total = **79 pass, 5 skipped, 0 pending, 0 failing**. Workflow run IDs include `53018158594` and `53018165558`.
- **Backend:** the full suite is run by CI job `backend-tests` and passed.
- **Frontend:** 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules). Warning: `INEFFECTIVE_DYNAMIC_IMPORT` in `UnifiedAIPage.jsx`/`unifiedAI.js`; no environment variables required. `npm audit` showed 14 advisories (4 moderate, 8 high, 2 critical) from dependencies — a dependency maintenance item, not a build failure.
- **Disposable PostgreSQL 16 and 17 schema reconciliation test jobs:** passed (27 each; 1 warning).
- **Existing targeted suites and static workflow tests:** passed; no Production test was simulated.

### Earlier verification evidence (2026-12-31; historical)

- **Targeted preflight tests:** 109 passed, 5 skipped. The 5 skipped tests are live-database tests.
- **Disposable PostgreSQL 16 reconciliation tests:** 27 passed, 1 warning. Run IDs: `52923717357`, `52923722703`.
- **Disposable PostgreSQL 16/17 matrix:** added to `v17-schema-reconciliation-verification.yml` (image `postgres:${{ matrix.pg-version }}`, port 5434, versioned job/artifact names) to validate release schema migration and tests on PostgreSQL 17 without touching Supabase. Results are recorded in PR #133 and the workflow run.
- **Release-branch verification run:** `52930722659` reached the Production read-only dry-run, connected, and failed at database host validation because the server-reported `inet_server_addr()` was loopback through a pooler connection; no successful Production dry-run or D-012 result was produced.

The earlier 303-test code baseline is superseded by the current code and this evidence; it is not presented as current verification.

## 4. Production dry-run and environment cleanup

- **Latest pass (2027-01-01):** the Production schema migration was applied via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed SQL; the temporary Production admin bridge is disabled again (`db-state-check.yml` remains fail-closed `if: ${{ false }}`) and the temporary Production admin script and test were removed. Earlier dry-run attempts and the earlier credential-unavailable pass are historical.
- **Evidence correction:** the failed dry-run jobs did connect. The `127.0.0.1` came from PostgreSQL `SELECT inet_server_addr()` (the server-reported address on a pooler connection), not from a confirmed URL hostname. `SCHOLARZONE_EXPECTED_DB_HOST` resolved to the historical Neon endpoint IPs; the URL host remains masked/unverified. See [`PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md`](../production/PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md).
- Repository-level `SCHOLARZONE_DATABASE_URL` points to the historical Neon project. GitHub `production` has no environment secrets now and falls back to that repository-level Neon URL; `production-readonly` has only an unverified URL secret and no expected-identity secrets. No GitHub secret path to the live Vercel Production database is currently proven.
- Master `apply=false` runs `52924574473` and `52925050699`, and release-branch run `52930722659`, failed at host validation. Read-only branch access was temporarily added and then removed.
- **No Production dry-run plan or D-012 result was produced before the apply; the Production migration was applied via run `53135593145` on 2027-01-01.**
- Incorrect expected host/identifier/provider secrets and Neon-specific secrets were removed from GitHub environments. `production` has no secrets left; `production-readonly` retains only its URL secret; `production-backup` retains the backup URL and GPG material. No secret values are recorded in this report.

## 5. RLS security finding summary

The candidate RLS-disabled advisory (31 public tables reported with RLS disabled) is **not exploitable through the tracked ScholarZone application**, which uses a FastAPI `/api` layer with direct PostgreSQL access and app-managed auth rather than browser-to-Supabase access. The unresolved Supabase-specific risk is that PostgREST/Data API exposure and `anon`/`authenticated` grants are **unverified**. No SQL was run against the candidate or Production, and no RLS or grant changes were applied.

Full investigation: [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](../production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md).

**Reviewed target-only hardening SQL is prepared but NOT applied** (no roles created, no RLS enabled, PostgREST/grants live audit pending): [`docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md).

## 6. Backup and PITR evaluation

Supabase backup/PITR for the candidate is unverified because its plan and features are unknown. The candidate is also rejected as the Production runtime database. The confirmed Production provider (Neon project `noisy-voice-39538737`) now has a fresh encrypted backup with checksum and an isolated PG18 restore validation; authoritative provider-native PITR/backup evidence was not recorded in this update and Gate 4 is not claimed as fully passed.

- **Fresh Production backup (2027-01-01):** run `52970259605` attempt 2; ciphertext SHA-256 `5fe52f1d0c305a24a2ce4f492565d667a09080c71d8f9515b8c703d7b0bae109`; plaintext SHA-256 `977fe43414ad4a78101ba1be8a39b35d5676e3abe39ee7eba90cd00880e05b62`; **31 tables, 5,127 rows, 339 scholarships**; isolated PG18 restore succeeded.

The Supabase organization reports as **Free** plan: no native automatic backup or PITR is claimed. The legacy encrypted source backup is **VALIDATED** (local encrypted file 1,850,943 bytes; plaintext 1,850,514 bytes; ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`; plaintext SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`; manifest `scholarzone-backup-v1`; local private key 119 bytes with restricted ACL; artifact expiration not specified; encrypted copy and key outside the repo).

- **PG18 restore:** exit 0 — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 29 sequences, 2 functions, 3 triggers, `plpgsql`; 31 PK / 27 FK / 24 unique / 2 check; 21,534,399 bytes (~21 MB). `pg_dump` 18.7; `pg_restore` 18.7 and 17.8; no Docker.
- **PG17.8 restore rehearsal:** exit 0 with zero unsupported SQL/warnings/errors — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences; 21,141,171 bytes (~20 MB) baseline; no collation/type/extension issues; portable PG17.8 server used temporarily; no target upgrade performed.
- **Isolated PG17.8 migration rehearsal — PASSED:** unmodified `20261229_schema_reconciliation_production.sql` applied in a single transaction, exit 0, no errors; before/after tables 31 → 37, rows 5,127 → 5,127, scholarships 339 → 339, indexes 149 → 172, constraints 84 → 103, sequences 29 → 35 (original 29 values unchanged), invalid/not-ready indexes 0, DB size 21,141,171 → 21,583,539 bytes; `post_migration_verify.py` exit 0; contract checks ok; 0 duplicate active shortlist groups; official `migrate_schema.py --dry-run` exit 0 with 26 planned statements and nothing applied; ORM `select(Scholarship)` SQLSTATE 42703 pre-migration → PASS post-migration. **Production apply executed 2027-01-01 via run `53135593145` (head `eef9d6c0`) using the exact rehearsed SQL; before 31 tables / 5,127 rows / 339 scholarships, after 37 tables / 5,127 rows / 339 scholarships; `post_migration_verify.py` exit 0; all release objects verified.** See [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md).
- **Second secure backup copy:** **NOT MADE**; destination/access not approved; artifact `18331469398` expires `2027-03-31T13:08:20Z`. See [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).
- **Latest pass confirmation (2027-01-01):** fresh Production backup run `52970259605` attempt 2 taken with isolated PG18 restore success; historical encrypted backup intact; local copy and private key outside the repository; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy **NOT MADE**; no external upload occurred.
- **Reconciliation:** 339 total → 333 public-visible; excluded union 6 (5 archived-only + 1 archived+quarantined); public statuses 268 open / 54 upcoming / 9 closing-soon / 2 active/other; public ID-list MD5 `adc5e54877bb982c3834c402f27298dd`.
- **Live API after migration:** `/api/health` HTTP 200; `/api/scholarships/stats` HTTP 200 total 333; list HTTP 200; detail HTTP 200 for id `533`; missing id returns HTTP 404; filters/search/pagination tested; unauthenticated applications endpoint 401. Authenticated user journeys not fully exercised without an account.
- **Free-plan capacity:** restored source DB ~21 MB vs Supabase Free 500 MB limit (~4% used, large size headroom); Free includes 5 GB egress and pauses after one week of inactivity; no native automatic backups/PITR; egress/traffic behavior not measured; no paid plan/PITR added. Free is technically sized for current data but **not approved** for the backup/PITR requirements.
- **Target parity and security:** Supabase target schema parity is **BLOCKED** (not run/unverified; no authorized target credentials; prepared tool exists, parity not claimed). Prepared target-only hardening SQL was reviewed statically but is **NOT APPLIED** (no roles created, no RLS changes; 31-table preflight, role separation, default-deny/privilege revokes, per-table runtime-only policies, no `auth.uid()`, Data API defaults); target security pending live catalog review.
- **Application readiness:** generic PostgreSQL + SQLAlchemy/psycopg, SSL `verify-full`, port 6543 `NullPool` + `prepare_threshold=None`, small pool limits; tests previously passed; target connectivity/latency and end-to-end auth/saved/applications/Mentor/Supervisor smoke unverified due to no target credentials; no frontend DB secrets added.

Full validation record: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md). Full evaluation: [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md). Tooling and RPO/RTO: [`docs/operations/production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](../production/SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md).

## 7. Supabase migration preparation

Reviewed preparation work is committed on the release branch. It is not a migration execution and does not change Production.

| Phase | Status | Evidence |
|---|---|---|
| 1. Schema parity | **BLOCKED / NOT RUN / UNVERIFIED** — no authorized target credentials; prepared tool exists; parity not claimed; no SQL applied | [Schema parity report](../production/SUPABASE_SCHEMA_PARITY_2026-12-31.md) |
| 2. Security / RLS | **REVIEWED / NOT APPLIED** — static review of 31-table preflight, role separation, default-deny/revokes, per-table runtime-only policies, no `auth.uid()`, Data API defaults; roles not created, RLS not enabled; target pending live catalog review | [Security migration plan](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md) |
| 3. App compatibility | **PARTIAL** — generic PostgreSQL + SQLAlchemy/psycopg, SSL `verify-full`, port-6543 `NullPool` + `prepare_threshold=None`, small pool limits; tests previously passed; target connectivity/latency and end-to-end auth/saved/applications/Mentor/Supervisor smoke unverified; no frontend DB secrets | `backend/app/database.py`, `backend/app/core/config.py`, `backend/start.sh` |
| 4. Source export | **BACKUP VALIDATED** — encrypted legacy backup integrity verified; PG18 and PG17.8 restores passed; 339 vs 333 reconciliation explained | [Legacy backup validation](LEGACY_BACKUP_VALIDATION_2026-12-31.md) |
| 4a. Schema migration rehearsal and Production apply | **REHEARSED (isolated PG17.8) AND APPLIED TO PRODUCTION 2027-01-01** via run `53135593145` (head `eef9d6c0`) using the exact rehearsed SQL; before 31 tables / 5,127 rows / 339 scholarships, after 37 tables / 5,127 rows / 339 scholarships; `post_migration_verify.py` exit 0; all release objects verified. Isolated rehearsal metrics: 149 → 172 indexes; 84 → 103 constraints; 29 → 35 sequences; dry-run 26 planned statements; ORM 42703 → PASS | [Rehearsal approval package](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md) |
| 5. Data migration | **NOT RUN** — no target counts/parity, no target backup taken | Readiness doc |
| 6. Vercel Preview | **NOT PERFORMED / NOT AUTHORIZED** — Vercel Git integration is connected to `master`; the current Production alias is CLI-created; auto-deploy-on-merge is unexercised; no Production variable changed, no deploy | Readiness doc |
| 7. Backup / recovery | **CAPACITY ASSESSED** — Free plan ~21 MB vs 500 MB (~4% used), 5 GB egress, pauses after one week idle, no native backup/PITR; not approved for backup/PITR requirements; RPO/RTO documented | [Backup/PITR evaluation](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md) |

Full readiness record, validation evidence, and no-production-change confirmation: [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md). Legacy backup validation record: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md).

## 8. Remaining blockers and required owner actions

1. **Release promotion and deployment:** PR #133 is still **OPEN / DRAFT**; merge only after CI passes and deploy/promote the release, then run post-deploy smoke verification.
2. **Restricted runtime database role (follow-up):** the runtime currently connects as `neondb_owner` with broad role attributes (`createrole`, `createdb`, `bypassrls`, `neon_superuser` membership). No role change was made; create and switch to a separate restricted runtime role as a follow-up.
3. **Authenticated user journey smoke:** unauthenticated API endpoints were verified after migration; authenticated journeys (saved items, applications, Mentor, Supervisor) were not fully exercised because no account was available.
4. **Second secure backup copy:** approve destination/custodian and add the second secure copy before artifact `18331469398` expires `2027-03-31T13:08:20Z`. No external copy has been made.
5. **Supabase target remains unverified** and requires separate authorization/credentials for schema parity, live catalog review, security/RLS review, target smoke, and backup/PITR evaluation (if that target is still pursued; it is not the Production runtime database).
6. **Provider-native PITR evidence:** Gate 4 is not claimed as fully passed; provider-native PITR/backup evidence was not recorded in this update.

No Preview deployment was performed or authorized; Vercel auto-deploy-on-merge is unexercised. Production schema migration is applied and post-migration live API checks passed; deployment promotion and post-deploy verification remain pending.

## 9. Gate status

| Gate / milestone | Status |
|---|---|
| Actual Production provider and connection | **VERIFIED** — Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`; owner accepted as current Production. |
| Latest verification pass (2027-01-01, Production migration applied) | **PASS** — Production backup run `52970259605` attempt 2 + isolated PG18 restore succeeded; migration applied via run `53135593145` (head `eef9d6c0`) with exact rehearsed SQL; before 31 tables / 5,127 rows / 339 scholarships, after 37 tables / 5,127 rows / 339 scholarships; `post_migration_verify.py` exit 0; all release objects verified; post-migration live API checks passed (health 200, stats 200 total 333, list 200, detail 200 for id 533, missing id 404, filters/search/pagination tested, unauthenticated applications 401). |
| Earlier application CI pass (2027-01-01, head `3b36ef40`) | **PASS (application CI)** — 84 checks: 79 pass, 5 skipped, 0 pending, 0 failing (runs `53018158594`, `53018165558`); backend full suite (`backend-tests`) passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning; no env vars required); npm audit 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item. Disposable PG16/17 reconciliation jobs passed (27 each; 1 warning). No Production test was simulated. |
| Production backup / restore / migration apply / live smoke | **COMPLETED** — fresh backup run `52970259605` attempt 2 (ciphertext SHA-256 `5fe52f1d0c305a24a2ce4f492565d667a09080c71d8f9515b8c703d7b0bae109`, plaintext SHA-256 `977fe43414ad4a78101ba1be8a39b35d5676e3abe39ee7eba90cd00880e05b62`; 31 tables / 5,127 rows / 339 scholarships; isolated PG18 restore succeeded); migration applied via run `53135593145`; live API smoke passed as above. |
| Candidate Supabase project as Production DB | **REJECTED** (31 tables, 0 rows vs. 333 live scholarship rows) |
| Legacy source backup validation (historical) | **VALIDATED.** Encrypted backup integrity verified; PG18 and PG17 restores passed; 339 vs 333 reconciled. See [Legacy backup validation](LEGACY_BACKUP_VALIDATION_2026-12-31.md). |
| Gate 4 (production backup, restore, PITR) | **PARTIAL** — fresh Production backup with checksum and isolated PG18 restore validation completed for the confirmed provider; provider-native PITR/backup evidence was not recorded in this update and Gate 4 is not claimed as fully passed. |
| Supabase target schema parity | **BLOCKED** — not run/unverified; no authorized target credentials; parity not claimed. |
| Supabase security SQL | **REVIEWED / NOT APPLIED** — no roles created, no RLS changes; target pending live catalog review. |
| Supabase Free-plan capacity | **ASSESSED** — sized for current data (~21 MB of 500 MB); not approved for backup/PITR requirements. |
| Live API after migration | **PASS** — `/api/health` 200; `/api/scholarships/stats` 200 total 333; list 200; detail 200 for id `533`; missing id 404; filters/search/pagination tested; unauthenticated applications 401. Authenticated journeys not fully exercised without an account. |
| Runtime database role finding | **FINDING / FOLLOW-UP** — runtime connects as `neondb_owner` with broad role attributes (`createrole`, `createdb`, `bypassrls`, `neon_superuser` membership); no role change made; separate restricted runtime role recommended. |
| Isolated PG17.8 migration rehearsal | **PASSED.** Unmodified migration applied in one transaction, exit 0; before/after tables 31 → 37, rows 5,127 unchanged, scholarships 339 unchanged, indexes 149 → 172, constraints 84 → 103, sequences 29 → 35, invalid/not-ready indexes 0, DB size 21,141,171 → 21,583,539 bytes; verify/contract checks ok; 0 duplicate active shortlist groups; ORM 42703 → PASS; isolated dry-run exit 0 (26 planned statements). See [rehearsal approval package](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md). |
| Production schema dry-run / D-012 production preflight | **NO PRODUCTION PLAN OR D-012 RESULT PRODUCED** — earlier dry-run attempts failed at host validation; the Production migration was then applied via run `53135593145` (head `eef9d6c0`) using the exact rehearsed SQL. |
| Production schema migration apply | **APPLIED 2027-01-01** via run `53135593145` (head `eef9d6c0`), exact rehearsed SQL; before 31 tables / 5,127 rows / 339 scholarships, after 37 tables / 5,127 rows / 339 scholarships; `post_migration_verify.py` exit 0; all release objects verified. |
| Migration apply | **APPLIED (Production, 2027-01-01).** |
| Second secure backup copy | **NOT MADE / BLOCKED** — historical encrypted backup intact; local copy and private key outside repo; destination/access approvals pending; artifact expires `2027-03-31T13:08:20Z`; no external upload. |
| Production deployment promotion | **NOT PERFORMED / PENDING.** No new Production release was promoted. |
| Preview deployment | **NOT PERFORMED / NOT AUTHORIZED.** Vercel Git integration is connected to `master`; the current Production alias is CLI-created; auto-deploy-on-merge is unexercised. |
| Post-deploy smoke for the new release | **NOT RUN.** (Post-migration live API smoke was performed against the existing deployment.) |
| PR #133 | **OPEN / DRAFT / not merged.** |

## 10. Safety statement

- The reviewed Production schema migration was applied via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed SQL; no ad hoc or manual SQL was applied to Production or Supabase.
- No SQL was applied to the Supabase target; target schema parity and the reviewed security SQL remain unexecuted/not applied.
- Local backup validation used temporary local PostgreSQL 18 and portable PostgreSQL 17.8 instances only; restore and migration rehearsals did not touch Production or the Supabase target.
- The Production apply was performed after a fresh Production backup and isolated PG18 restore validation; the temporary Production admin bridge is disabled again (`db-state-check.yml` remains fail-closed `if: ${{ false }}`) and the temporary admin script and test were removed after completion.
- No second secure backup copy was made; no plaintext, private keys, or credentials are included in this report.
- No Production, Vercel, or Supabase deployment or configuration was changed; no deployment promotion occurred.
- No secret values or decrypted data are included in this report or in `PR_BODY.md`.
- The documentation/cleanup commit is documentation and removal of the temporary script/test only; no cloud configuration, secret, database, or deployment setting was changed.
- **PR #133 remains OPEN and DRAFT.**
