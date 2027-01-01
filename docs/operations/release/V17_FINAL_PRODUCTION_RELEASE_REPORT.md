# V17 Final Production Release Report

**STATUS: BLOCKED — NOT RELEASED**

**Production provider/connection: UNVERIFIED**

- **Report date:** 2027-01-01 (latest verification pass; prior release evidence dated 2026-12-31)
- **Repository:** `gopal735/ScholarZone` (local: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`)
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133
- **PR state:** **OPEN / DRAFT**, not merged
- **Current code work:** provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`; production database secret isolation and mapping preflight `3b36ef40`
- **Latest verification head:** `3b36ef40d9873c617e24708029c188eba08f65c7`
- **Latest verification pass scope:** docs-only update. No code, workflow, secret, cloud, or database change was made; PR #133 remains **OPEN / DRAFT**.
- **`origin/master` merge-base / live Production revision:** `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **Documentation commit:** this report update, the new legacy backup validation record, the Supabase backup/PITR evaluation, the RLS investigation, and the refreshed `PR_BODY.md` are documentation-only and do not change code, workflows, cloud configuration, secrets, database state, or PR readiness.
- **Supabase migration preparation:** reviewed migration-preparation tooling, SQL, tests, and documentation are recorded in [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md). Preparation only — no target or Production database connection, SQL execution, secret change, deployment, or migration occurred.
- **Legacy backup validation:** the encrypted legacy backup was validated locally with PG18 and PG17 restore rehearsals, and the 339 vs 333 scholarship reconciliation was explained; this is unrelated to the still-UNVERIFIED current Production provider. Record: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md).
- **Isolated PG17.8 migration rehearsal:** **PASSED** — `backend/migrations/20261229_schema_reconciliation_production.sql` applied unmodified in a single transaction on the isolated PG17.8 restore; **Production apply NOT APPROVED / NOT APPLIED**. Package: [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md).
- **Backup preservation:** second secure copy **NOT MADE** (destination/access not approved); artifact `18331469398` expires `2027-03-31T13:08:20Z`. Plan: [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).

This report records the current state of the V17 release line. The engineering work is committed, but the release remains blocked: the actual Production database provider/connection is unverified, the candidate Supabase project is rejected, the production dry-run and D-012 preflight have not succeeded, Gate 4 backup/restore evidence for the confirmed Production provider does not exist, no Production migration was applied, and no release promotion or post-deploy smoke verification occurred. The Supabase migration preparation described in §7 is reviewed and committed: the legacy encrypted source backup is validated, PG18/PG17 restore rehearsals passed, and an **isolated PG17.8 schema migration rehearsal passed** (31 → 37 tables; rows 5,127 and scholarships 339 unchanged; indexes 149 → 172; constraints 84 → 103; sequences 29 → 35; `post_migration_verify.py` exit 0; official dry-run 26 planned statements; ORM select failed pre-migration with SQLSTATE 42703 and passed post-migration). **Production apply is NOT APPROVED / NOT APPLIED**, Supabase target schema parity is blocked, the reviewed security SQL is not applied, and data migration, Preview preparation, and release promotion remain unexecuted.

## Latest verification pass — 2027-01-01 (head `3b36ef40`)

**Production database identity: UNVERIFIED.** Vercel Production environment values are marked sensitive and authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. New environment-scoped secret names and guardrails are in place per commit `3b36ef40` (see [`PRODUCTION_SECRET_ISOLATION_2026-12-31.md`](../production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md)).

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

Vercel Production environment variable **names** include `DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, and `SCHOLARZONE_ENVIRONMENT` (all sensitive). Authorized API/CLI reads of the Production values return empty because the values are marked sensitive. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. No `SUPABASE_*` environment variable names are present. The database host is not readable or extractable from Vercel because the values are sensitive, so the actual Production provider remains **UNVERIFIED**.

**Historical evidence (not current proof):** PR #136 (2026-12-24) referenced Neon SSL and Vercel libpq; commit `3ebefe06` and `docs/DATABASE_BACKUP.md` (2026-10-11) audited a Neon production host; and GitHub Actions `DB State Check` run `52805591177` (2026-12-30) showed a Neon host/project/branch. That run used the repository-level `SCHOLARZONE_DATABASE_URL`, not the Vercel Production secret. No Supabase host exists in git history; no Vercel Marketplace integrations/stores exist; and no host evidence exists for Render, Railway, RDS, Azure, Aiven, Fly.io, Heroku, or DigitalOcean. The current owner correction states Production is **NOT Neon**, so the final classification is **UNVERIFIED**.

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

- **Latest pass (2027-01-01):** no Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and are not current Production verification.
- **Evidence correction:** the failed dry-run jobs did connect. The `127.0.0.1` came from PostgreSQL `SELECT inet_server_addr()` (the server-reported address on a pooler connection), not from a confirmed URL hostname. `SCHOLARZONE_EXPECTED_DB_HOST` resolved to the historical Neon endpoint IPs; the URL host remains masked/unverified. See [`PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md`](../production/PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md).
- Repository-level `SCHOLARZONE_DATABASE_URL` points to the historical Neon project. GitHub `production` has no environment secrets now and falls back to that repository-level Neon URL; `production-readonly` has only an unverified URL secret and no expected-identity secrets. No GitHub secret path to the live Vercel Production database is currently proven.
- Master `apply=false` runs `52924574473` and `52925050699`, and release-branch run `52930722659`, failed at host validation. Read-only branch access was temporarily added and then removed.
- **No dry-run plan and no D-012 result were produced. No migration was applied.**
- Incorrect expected host/identifier/provider secrets and Neon-specific secrets were removed from GitHub environments. `production` has no secrets left; `production-readonly` retains only its URL secret; `production-backup` retains the backup URL and GPG material. No secret values are recorded in this report.

## 5. RLS security finding summary

The candidate RLS-disabled advisory (31 public tables reported with RLS disabled) is **not exploitable through the tracked ScholarZone application**, which uses a FastAPI `/api` layer with direct PostgreSQL access and app-managed auth rather than browser-to-Supabase access. The unresolved Supabase-specific risk is that PostgREST/Data API exposure and `anon`/`authenticated` grants are **unverified**. No SQL was run against the candidate or Production, and no RLS or grant changes were applied.

Full investigation: [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](../production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md).

**Reviewed target-only hardening SQL is prepared but NOT applied** (no roles created, no RLS enabled, PostgREST/grants live audit pending): [`docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md`](../production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md).

## 6. Backup and PITR evaluation

Supabase backup/PITR for the candidate is unverified because its plan and features are unknown. The candidate is also rejected as the Production runtime database. Gate 4 remains blocked until the confirmed Production provider has an isolated restore target, encrypted `pg_dump` with a pinned GPG fingerprint, durable storage with independent checksum verification, restore validation, and authoritative provider-native PITR/backup evidence.

The Supabase organization reports as **Free** plan: no native automatic backup or PITR is claimed. The legacy encrypted source backup is **VALIDATED** (local encrypted file 1,850,943 bytes; plaintext 1,850,514 bytes; ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`; plaintext SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`; manifest `scholarzone-backup-v1`; local private key 119 bytes with restricted ACL; artifact expiration not specified; encrypted copy and key outside the repo).

- **PG18 restore:** exit 0 — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 29 sequences, 2 functions, 3 triggers, `plpgsql`; 31 PK / 27 FK / 24 unique / 2 check; 21,534,399 bytes (~21 MB). `pg_dump` 18.7; `pg_restore` 18.7 and 17.8; no Docker.
- **PG17.8 restore rehearsal:** exit 0 with zero unsupported SQL/warnings/errors — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences; 21,141,171 bytes (~20 MB) baseline; no collation/type/extension issues; portable PG17.8 server used temporarily; no target upgrade performed.
- **Isolated PG17.8 migration rehearsal — PASSED:** unmodified `20261229_schema_reconciliation_production.sql` applied in a single transaction, exit 0, no errors; before/after tables 31 → 37, rows 5,127 → 5,127, scholarships 339 → 339, indexes 149 → 172, constraints 84 → 103, sequences 29 → 35 (original 29 values unchanged), invalid/not-ready indexes 0, DB size 21,141,171 → 21,583,539 bytes; `post_migration_verify.py` exit 0; contract checks ok; 0 duplicate active shortlist groups; official `migrate_schema.py --dry-run` exit 0 with 26 planned statements and nothing applied; ORM `select(Scholarship)` SQLSTATE 42703 pre-migration → PASS post-migration. **Production apply NOT APPROVED / NOT APPLIED.** See [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md).
- **Second secure backup copy:** **NOT MADE**; destination/access not approved; artifact `18331469398` expires `2027-03-31T13:08:20Z`. See [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md).
- **Latest pass confirmation (2027-01-01):** historical encrypted backup intact; local copy and private key outside the repository; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy **NOT MADE**; no external upload occurred.
- **Reconciliation:** 339 total → 333 public-visible; excluded union 6 (5 archived-only + 1 archived+quarantined); public statuses 268 open / 54 upcoming / 9 closing-soon / 2 active/other; public ID-list MD5 `adc5e54877bb982c3834c402f27298dd`.
- **Live API:** `/api/scholarships/stats` HTTP 200 total 333; list and detail endpoints tested returned HTTP 500 across parameter variants, so live public IDs could not be compared; a stale sitemap (316 intersection) is not authoritative and not a pass — application issue to investigate separately.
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
| 4a. Schema migration rehearsal | **PASSED (isolated PG17.8 only)** — 31 → 37 tables; 5,127 rows / 339 scholarships unchanged; 149 → 172 indexes; 84 → 103 constraints; 29 → 35 sequences; `post_migration_verify.py` exit 0; dry-run 26 planned statements; ORM 42703 → PASS. **Production apply NOT APPROVED / NOT APPLIED** | [Rehearsal approval package](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md) |
| 5. Data migration | **NOT RUN** — no target counts/parity, no target backup taken | Readiness doc |
| 6. Vercel Preview | **NOT PERFORMED / NOT AUTHORIZED** — Vercel Git integration is connected to `master`; the current Production alias is CLI-created; auto-deploy-on-merge is unexercised; no Production variable changed, no deploy | Readiness doc |
| 7. Backup / recovery | **CAPACITY ASSESSED** — Free plan ~21 MB vs 500 MB (~4% used), 5 GB egress, pauses after one week idle, no native backup/PITR; not approved for backup/PITR requirements; RPO/RTO documented | [Backup/PITR evaluation](../production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md) |

Full readiness record, validation evidence, and no-production-change confirmation: [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md). Legacy backup validation record: [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md).

## 8. Remaining blockers and required owner actions

1. **Identify the actual Production provider/host** and **configure all new environment-scoped secrets** (`PRODUCTION_MIGRATION_*` in `production`; `PRODUCTION_READONLY_*` in `production-readonly`) per [`PRODUCTION_SECRET_ISOLATION_2026-12-31.md`](../production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md). Never use the repository-level historical Neon credential.
2. **Authorize/perform Production identity verification** (provider, host, database name) using a verified Production credential.
3. **Provide/approve a current Production backup** taken from the verified Production database.
4. **After the backup, authorize a read-only dry-run and schema diff** against the verified Production database.
5. **Approve the migration separately** per the rehearsal approval package (owner sign-off, maintenance window, verified Production backup, isolated restore target, final dry-run, gate status); **Production apply is NOT APPROVED / NOT APPLIED**.
6. **Only then run the migration and live API smoke**, including list/detail and ID-level parity checks.
7. **Supabase target remains unverified** and requires separate authorization/credentials for schema parity, live catalog review, security/RLS review, target smoke, and backup/PITR evaluation.
8. **Approve the second backup copy destination/custodian** and the **Supabase Free-plan RPO acceptance**; add the second secure copy before artifact `18331469398` expires `2027-03-31T13:08:20Z`. No external copy has been made.

No Preview deployment was performed or authorized; Vercel auto-deploy-on-merge is unexercised. The isolated PG17.8 rehearsal passed, but it does not authorize Production apply. After the items above are satisfied, run the read-only Production dry-run and D-012 preflight, complete the remaining release gates, and only then proceed with release promotion and post-deploy verification.

## 9. Gate status

| Gate / milestone | Status |
|---|---|
| Actual Production provider and connection | **UNVERIFIED** — Vercel Production env values are marked sensitive; authorized API/CLI reads return empty; the deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`); no Production credential was available and no historical Neon credential was used as a fallback. |
| Latest verification pass (2027-01-01, head `3b36ef40`) | **PASS (application CI)** — 84 checks: 79 pass, 5 skipped, 0 pending, 0 failing (runs `53018158594`, `53018165558`); backend full suite (`backend-tests`) passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning; no env vars required); npm audit 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item. Disposable PG16/17 reconciliation jobs passed (27 each; 1 warning). No Production test was simulated. |
| Production backup / restore / dry-run / migration apply / live smoke (latest pass) | **NOT PERFORMED** — verified Production database credential unavailable; historical backup, rehearsal, and isolated PG17 evidence are separate and are not current Production verification. |
| Candidate Supabase project as Production DB | **REJECTED** (31 tables, 0 rows vs. 333 live scholarship rows) |
| Legacy source backup validation (unrelated to current Production provider) | **VALIDATED.** Encrypted backup integrity verified; PG18 and PG17 restores passed; 339 vs 333 reconciled. See [Legacy backup validation](LEGACY_BACKUP_VALIDATION_2026-12-31.md). |
| Gate 4 (production backup, restore, PITR) | **BLOCKED / NOT PASSED.** Provider-neutral `postgres` path returns `UNVERIFIED`; the legacy source backup is validated, but provider-native PITR/backup evidence and isolated restore for the confirmed current Production provider are absent. |
| Supabase target schema parity | **BLOCKED** — not run/unverified; no authorized target credentials; parity not claimed. |
| Supabase security SQL | **REVIEWED / NOT APPLIED** — no roles created, no RLS changes; target pending live catalog review. |
| Supabase Free-plan capacity | **ASSESSED** — sized for current data (~21 MB of 500 MB); not approved for backup/PITR requirements. |
| Live API list/detail endpoints | **HTTP 500** across parameter variants (reconfirmed 2027-01-01); `/api/health` 200 at revision `1217adfd`; `/api/scholarships/stats` 200 total=333; live public IDs could not be compared; migration not applied; ID-level parity unproven. |
| Isolated PG17.8 migration rehearsal | **PASSED.** Unmodified migration applied in one transaction, exit 0; before/after tables 31 → 37, rows 5,127 unchanged, scholarships 339 unchanged, indexes 149 → 172, constraints 84 → 103, sequences 29 → 35, invalid/not-ready indexes 0, DB size 21,141,171 → 21,583,539 bytes; verify/contract checks ok; 0 duplicate active shortlist groups; ORM 42703 → PASS; isolated dry-run exit 0 (26 planned statements). See [rehearsal approval package](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md). |
| Production schema dry-run / D-012 production preflight | **NOT EXECUTED SUCCESSFULLY.** Earlier attempts connected then failed host validation because server-reported `inet_server_addr()` was loopback (`127.0.0.1`) through a pooler; connection URL host remained masked/unverified and no proven GitHub secret path to live Production exists. In the latest pass (2027-01-01) no dry-run was performed because no verified Production credential was available. No Production plan or D-012 result produced. The isolated dry-run passed only against the local rehearsal DB. |
| Production schema migration apply | **NOT APPROVED / NOT APPLIED.** Rehearsal passed on an isolated local PG17.8 cluster; no Production write was authorized or performed. |
| Migration apply | **NOT PERFORMED. No Production migration applied.** |
| Second secure backup copy | **NOT MADE / BLOCKED** — historical encrypted backup intact; local copy and private key outside repo; destination/access approvals pending; artifact expires `2027-03-31T13:08:20Z`; no external upload. |
| Production deployment promotion | **NOT PERFORMED.** No new Production release was promoted. |
| Preview deployment | **NOT PERFORMED / NOT AUTHORIZED.** Vercel Git integration is connected to `master`; the current Production alias is CLI-created; auto-deploy-on-merge is unexercised. |
| Post-deploy smoke for the new release | **NOT RUN.** |
| PR #133 | **OPEN / DRAFT / not merged.** |

## 10. Safety statement

- No SQL was applied to Production, Vercel, or Supabase as part of the documentation, migration-preparation, and backup-validation work.
- Local backup validation used temporary local PostgreSQL 18 and portable PostgreSQL 17.8 instances only; restore and migration rehearsals did not touch Production or the Supabase target.
- No Production migration was applied; no target backup was taken. The isolated PG17.8 rehearsal applied the migration only to a disposable local cluster that was stopped and deleted; Production apply is **NOT APPROVED / NOT APPLIED**.
- No second secure backup copy was made; no plaintext, private keys, or credentials are included in this report.
- No Production, Vercel, or Supabase data or configuration was changed.
- The documentation commits add reviewed tooling, tests, SQL (not applied), and documentation only; no cloud configuration, secret, database, or deployment setting was changed.
- No secret values or decrypted data are included in this report or in `PR_BODY.md`.
- The 2027-01-01 verification pass was documentation-only: no Production backup, restore, dry-run, migration apply, live API smoke, Preview deployment, external backup upload, code change, secret change, cloud change, or database change was performed. No Production credential was available and no historical Neon credential was used as a fallback.
- **PR #133 remains OPEN and DRAFT.**
