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
- **Legacy encrypted backup validation:** [`docs/operations/release/LEGACY_BACKUP_VALIDATION_2026-12-31.md`](docs/operations/release/LEGACY_BACKUP_VALIDATION_2026-12-31.md)
- **Migration rehearsal approval package:** [`docs/operations/release/PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](docs/operations/release/PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md) — **REHEARSAL PASSED — PRODUCTION APPLY NOT APPROVED / NOT APPLIED**
- **Legacy backup preservation plan:** [`docs/operations/release/LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](docs/operations/release/LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md) — second secure copy **NOT MADE**
- **Production list/detail 500 diagnosis:** [`docs/operations/release/PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md`](docs/operations/release/PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md)
- **Production secret isolation:** [`docs/operations/production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md`](docs/operations/production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md) — repository-level `SCHOLARZONE_DATABASE_URL` is rejected; new environment-scoped `PRODUCTION_MIGRATION_*` / `PRODUCTION_READONLY_*` secrets are required and guarded before DB work.

### Latest verification pass (2027-01-01, head `3b36ef40`)
- **Production database identity remains UNVERIFIED.** Vercel Production env values are marked sensitive and authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. New environment-scoped secret names and guardrails are in place per commit `3b36ef40`.
- **No Production verification was performed.** No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and must not be presented as current Production verification.
- **CI on head `3b36ef40`:** 84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing. Workflow run IDs include `53018158594` and `53018165558`.
- **Backend:** full suite run by CI job `backend-tests` and passed.
- **Frontend:** 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules). Warning: `INEFFECTIVE_DYNAMIC_IMPORT` in `UnifiedAIPage.jsx`/`unifiedAI.js`; no environment variables required. `npm audit`: 14 advisories (4 moderate, 8 high, 2 critical) from dependencies — dependency maintenance item, not a build failure.
- **Disposable PostgreSQL 16 and 17 schema reconciliation jobs:** passed (27 each; 1 warning). Existing targeted suites and static workflow tests passed; no Production test was simulated.
- **Live Production API:** `/api/health` 200 revision `1217adfd`; `/api/scholarships/stats` 200 total=333; list/detail remain 500 due to missing `scholarships.legacy_id` and release columns. Migration has not been applied; ID-level parity remains unproven.
- **Preview deployment:** NOT performed/authorized. Vercel Git integration is connected to `master`, but the current Production alias is CLI-created; auto-deploy-on-merge is unexercised.
- **Backup preservation:** historical encrypted backup intact; local copy and private key outside repo; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy not made; no external upload.

### Top blockers
1. **API list/detail HTTP 500 — missing release schema columns.** `scholarships.legacy_id` and other release schema columns/indexes/feature tables are missing in Production; `select(Scholarship)` at `backend/app/repositories/scholarships.py:279` fails with SQLSTATE 42703. Deployment/schema mismatch, not an ORM bug. `stats` count 333 matches, but **ID-level parity is not proven** until list/detail work. No production change was made.
2. **Supabase target validation unverified.** Target schema parity, permissions, RLS, and application integration are unverified; the PG17 restore rehearsal is **not** target validation.
3. **Free plan has no native backup/PITR.** Manual encrypted backup and an acceptable RPO must be confirmed before cutover.
4. **GitHub backup artifact expires 2027-03-31.** Artifact `18331469398` (1,853,484 bytes, created 2026-12-31T13:09:03Z, expires 2027-03-31T13:08:20Z) requires a second authorized secure storage copy before expiry. **No external copy has been made** because destination, custodian, access list, retention, and restore-test approvals are pending; see the preservation plan.
5. **Production schema apply NOT APPROVED / NOT APPLIED.** The isolated PG17.8 rehearsal passed; Production drift/roles/extensions remain unverified and owner approval is required.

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
- Provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`; production database secret isolation and mapping preflight `3b36ef40`.
- Provider defaults are empty/fail-closed; the production workflow no longer binds `EXPECTED_NEON_*` or `NEON_API_KEY`; Gate 4 PITR has no required Neon path for non-Neon providers and remains fail-closed for generic `postgres` (`get_pitr_status` returns `UNVERIFIED`).
- Current CI on head `3b36ef40`: 84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing (workflow run IDs `53018158594`, `53018165558`); `backend-tests` full suite passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning, no env vars required); `npm audit` 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item, not a build failure; disposable PostgreSQL 16/17 reconciliation jobs 27 passed each (1 warning).
- Earlier verification (2026-12-31): targeted preflight 109 passed, 5 skipped (live-DB tests skipped); disposable PostgreSQL 16 reconciliation 27 passed, 1 warning (run IDs `52923717357`, `52923722703`). No Production test was simulated.

### Dry-run blocker
- **Evidence correction:** the failed dry-run jobs (`52924574473`, `52925050699`, `52930722659`) did connect. The `127.0.0.1` came from PostgreSQL `SELECT inet_server_addr()` (server-reported address through a pooler), **not** from a confirmed URL hostname. `SCHOLARZONE_EXPECTED_DB_HOST` resolved to the historical Neon endpoint IPs; the URL host remains masked/unverified.
- Repo-level `SCHOLARZONE_DATABASE_URL` targets the historical Neon project; `production` has no environment secrets and falls back to it; `production-readonly` has only an unverified URL and no expected-identity secrets. **No GitHub secret path to the live Vercel Production DB is currently proven.** See [`PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md`](docs/operations/production/PRODUCTION_CONNECTION_SECRET_MAPPING_2026-12-31.md).
- Runs failed at host validation; temporary read-only branch access was removed. No Production dry-run plan or D-012 result was produced; **no Production migration was applied**.
- Environment cleanup removed incorrect expected host/identifier/provider and Neon-specific secrets. `production` has no secrets left; `production-readonly` retains only its unverified URL secret; `production-backup` retains backup URL and GPG material. No secret values are included.
- The identity verifier now accepts a loopback `inet_server_addr()` only when the connection URL host exactly matches `SCHOLARZONE_EXPECTED_DB_HOST` (case-insensitive, trailing-dot normalized) and records `host_match_method=pooler_proxy_connection_host`; all other mismatches still fail closed.

### Isolated PG17.8 migration rehearsal — PASSED (Production apply NOT APPROVED / NOT APPLIED)
- `backend/migrations/20261229_schema_reconciliation_production.sql` (SHA-256 `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d`) applied **unmodified** in a **single transaction** on an isolated local PG17.8 cluster restored from the encrypted historical backup: **exit 0, no errors**.
- PG17.8 restore: exit 0 — **31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences** (baseline invalid/not-ready indexes 0; DB size 21,141,171 bytes).
- Before/after: tables **31 → 37**; rows **5,127 unchanged**; scholarships **339 unchanged**; indexes **149 → 172**; constraints **84 → 103**; sequences **29 → 35** (original 29 values unchanged); invalid/not-ready indexes **0**; DB size **21,141,171 → 21,583,539 bytes**.
- Added tables: `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_supervisor_applicability`. Added columns: `scholarships.legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details`; `professor_profiles.entity_type`; `saved_scholarships.scholarship_title_snapshot`.
- D-012: `uq_saved_scholarships_user_scholarship_active` present/valid; obsolete `uq_saved_scholarships_user_scholarship` removed; `scholarship_id` nullable on the three detached-history tables; **0 duplicate active shortlist groups**. `uq_scholarships_legacy_id` present/unique/valid.
- `post_migration_verify.py` **exit 0**; contract checks passed; official `migrate_schema.py --dry-run` on the pre-migration isolated DB **exit 0, 26 planned statements, nothing applied**; ORM `select(Scholarship)` failed pre-migration (SQLSTATE `42703`) and **succeeded post-migration**.
- **Production apply is NOT APPROVED / NOT APPLIED**; Supabase target parity remains unverified; no Production/cloud data or configuration was changed. Full package linked above.

### RLS and backup status
- Candidate RLS-disabled advisory is not exploitable through the tracked app, but Supabase PostgREST exposure and grants are unverified; no SQL was applied. See the RLS investigation linked above.
- Supabase backup/PITR for the candidate is unverified; the candidate is rejected. Gate 4 remains blocked pending a confirmed provider, isolated restore target, encrypted `pg_dump` with pinned GPG fingerprint, durable storage with independent checksum verification, restore validation, and authoritative provider-native PITR/backup evidence. See the backup/PITR evaluation linked above.

### Legacy encrypted backup validation (2026-12-31)
- Encrypted local backup exists outside repo: **1,850,943 bytes**; ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`; plaintext **1,850,514 bytes**, SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`; manifest `scholarzone-backup-v1`; local private key **119 bytes**, ACL restricted; manifest expiration not specified; encrypted copy and key outside repo; GitHub artifact `18331469398` **1,853,484 bytes**, created **2026-12-31T13:09:03Z**, expires **2027-03-31T13:08:20Z** — second authorized secure storage copy required before expiry.
- Tooling: `pg_dump` 18.7; `pg_restore` 18.7 and 17.8; portable PG17.8 server installed temporarily; no Docker.
- **PG18 restore:** exit 0 — 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 17 sequences, 2 functions, 3 triggers, `plpgsql`; 31 PK / 27 FK / 24 unique / 2 check; 21,534,399 bytes (~21 MB).
- **PG17 restore rehearsal:** exit 0, zero unsupported SQL/warnings/errors — same object/row counts; 21,132,979 bytes (~20 MB); no collation/type/extension issues; no target upgrade performed.
- **339 vs 333 reconciliation:** total 339; public-visible 333; archived 6; quarantined 1; closed 0; country-policy-excluded 0; excluded union 6 (5 archived-only + 1 archived+quarantined); 339 − 6 = 333. Public statuses: 268 open, 54 upcoming, 9 closing-soon, 2 active/other; public ID-list MD5 `adc5e54877bb982c3834c402f27298dd`.
- **Live API:** `/api/scholarships/stats` HTTP 200 total 333; list and detail endpoints returned HTTP 500 across parameter variants — root cause identified as missing `scholarships.legacy_id` release column (SQLSTATE 42703, deployment/schema mismatch, not ORM bug), so live public IDs could not be compared and ID-level parity is not proven; stale sitemap (316 intersection) is not authoritative and not a pass.
- **Supabase target schema parity:** **BLOCKED / NOT RUN / UNVERIFIED** — no authorized target credentials; prepared tool exists; parity not claimed.
- **Security SQL:** static review only of the prepared target-only hardening SQL (31-table preflight, role separation, default-deny/privilege revokes, per-table runtime-only policies, no `auth.uid()`, Data API defaults); **NOT APPLIED** — no roles created, no RLS changes; target security pending live catalog review.
- **Free-plan capacity:** restored source DB ~21 MB vs Supabase Free 500 MB limit (~4% used, large size headroom); Free includes 5 GB egress and pauses after one week of inactivity; no native automatic backups/PITR; egress/traffic behavior not measured; no paid plan/PITR added. Free is technically sized for current data but **not approved** for backup/PITR requirements.
- **Application readiness:** **PARTIAL** — generic PostgreSQL + SQLAlchemy/psycopg, SSL `verify-full`, port 6543 `NullPool` + `prepare_threshold=None`, small pool limits; tests previously passed; target connectivity/latency and end-to-end auth/saved/applications/Mentor/Supervisor smoke unverified due to no target credentials; no frontend DB secrets added.
- **No Production/Vercel/Supabase data or configuration was changed; no SQL was applied to any target; PR #133 remains open/draft.**

### Supabase migration preparation (reviewed, not executed)
- App compatibility prepared: generic PostgreSQL wording, SSL `verify-full` preserved, port-6543 pooler uses `NullPool` + `prepare_threshold=None`, ordinary PG pool defaults 2/1/recycle 300; no frontend DB changes; target smoke/latency unverified.
- Schema parity tool/tests/report, target-only security SQL + verify SQL + plan, and PowerShell migration tooling + runbook are committed; parity is BLOCKED/unverified, security SQL is reviewed but **not applied**, and no data migration or target backup was performed. Legacy source backup is validated.
- Data migration not run; Vercel Preview not prepared; Free-plan org has no native backup/PITR claimed; RPO/RTO documented and capacity assessed.
- Validation: focused tests 204 passed / 3 skipped (live-DB skipped); Mentor/Supervisor 535 passed / 2 skipped. Full suite was attempted but stopped before completion (runtime limit); no final summary. No target/Production database connection, secret/environment change, deployment, or production change.

### Remaining blockers and required owner actions
1. **Identify the actual Production provider/host** and **configure all new environment-scoped secrets** (`PRODUCTION_MIGRATION_*` in `production`; `PRODUCTION_READONLY_*` in `production-readonly`) per the secret isolation doc. Never use the repository-level historical Neon credential.
2. **Authorize/perform Production identity verification** (provider, host, database name) using a verified Production credential.
3. **Provide/approve a current Production backup** taken from the verified Production database.
4. **After the backup, authorize a read-only dry-run and schema diff** against the verified Production database.
5. **Approve the migration separately** per the rehearsal approval package (owner sign-off, maintenance window, verified Production backup, isolated restore target, final dry-run, gate status); **Production apply is NOT APPROVED / NOT APPLIED**.
6. **Only then run the migration and live API smoke**, including list/detail and ID-level parity checks.
7. **Supabase target remains unverified** and requires separate authorization/credentials for schema parity, live catalog review, security/RLS review, target smoke, and backup/PITR evaluation.
8. **Approve the second backup copy destination/custodian** and the **Supabase Free-plan RPO acceptance**; add the second secure copy before artifact `18331469398` expires `2027-03-31T13:08:20Z`. No external upload/copy has been made.

No Preview deployment was performed or authorized; Vercel auto-deploy-on-merge is unexercised. **PR #133 remains OPEN and DRAFT.** No code, secret, cloud, or Production change was made; no Production backup, restore, dry-run, migration apply, or live API smoke was performed in the latest pass.
