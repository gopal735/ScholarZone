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
- **Production list/detail 500 diagnosis:** [`docs/operations/release/PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md`](docs/operations/release/PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md)

### Top blockers
1. **API list/detail HTTP 500 — missing release schema columns.** `scholarships.legacy_id` and other release schema columns/indexes/feature tables are missing in Production; `select(Scholarship)` at `backend/app/repositories/scholarships.py:279` fails with SQLSTATE 42703. Deployment/schema mismatch, not an ORM bug. `stats` count 333 matches, but **ID-level parity is not proven** until list/detail work. No production change was made.
2. **Supabase target validation unverified.** Target schema parity, permissions, RLS, and application integration are unverified; the PG17 restore rehearsal is **not** target validation.
3. **Free plan has no native backup/PITR.** Manual encrypted backup and an acceptable RPO must be confirmed before cutover.
4. **GitHub backup artifact expires 2027-03-31.** Artifact `18331469398` (1,853,484 bytes, created 2026-12-31T13:09:03Z, expires 2027-03-31T13:08:20Z) requires a second authorized secure storage copy before expiry.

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

### Remaining blockers
Prove the actual Production DB host/provider through owner-authorized verification; replace the invalid `127.0.0.1` URL only after verification; confirm the provider's plan/backup/PITR; provide encrypted backup and isolated restore evidence for the confirmed Production provider; authorize Supabase target credentials and complete live parity, live catalog review/application of the reviewed security SQL, target egress/latency measurement and end-to-end smoke, paid-plan/PITR decision, and data migration/Preview preparation; resolve the Production list/detail 500 via owner-approved additive migration (backup/restore verification, parity/dry-run first); confirm manual encrypted backup and acceptable RPO under the Free plan; add a second secure storage copy of the backup artifact before 2027-03-31; then run the read-only Production dry-run and D-012 preflight. **PR #133 remains OPEN and DRAFT.** No release, migration, promotion, or post-deploy smoke was performed.
