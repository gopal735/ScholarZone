## V17 Final Production Release — Production migration applied; release promotion pending

- **PR #133:** `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Status:** Production schema migration applied on 2027-01-01; deployment promotion pending
- **Full report:** [`docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)
- **Migration rehearsal / execution package:** [`docs/operations/release/PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](docs/operations/release/PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md)
- **Supabase migration readiness (target not executed):** [`docs/operations/release/SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](docs/operations/release/SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md)
- **RLS investigation:** [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md)
- **Backup/PITR evaluation:** [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md)
- **Legacy encrypted backup validation:** [`docs/operations/release/LEGACY_BACKUP_VALIDATION_2026-12-31.md`](docs/operations/release/LEGACY_BACKUP_VALIDATION_2026-12-31.md)
- **Legacy backup preservation plan:** [`docs/operations/release/LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](docs/operations/release/LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md) — second secure copy **NOT MADE**
- **Production secret isolation:** [`docs/operations/production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md`](docs/operations/production/PRODUCTION_SECRET_ISOLATION_2026-12-31.md)

### Latest update — 2027-01-01 (Production schema migration executed)

- **Production database verified:** the Vercel Production runtime database is the Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`; owner accepted it as current Production.
- **Fresh Production backup:** run `52970259605` attempt 2 — ciphertext SHA-256 `5fe52f1d0c305a24a2ce4f492565d667a09080c71d8f9515b8c703d7b0bae109`; plaintext SHA-256 `977fe43414ad4a78101ba1be8a39b35d5676e3abe39ee7eba90cd00880e05b62`; **31 tables, 5,127 rows, 339 scholarships**; isolated PG18 restore succeeded.
- **Production schema migration applied:** 2027-01-01 via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed migration SQL (`backend/migrations/20261229_schema_reconciliation_production.sql`, SHA-256 `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d`). Before: **31 tables, 5,127 rows, 339 scholarships**. After: **37 tables, 5,127 rows, 339 scholarships**. `post_migration_verify.py` exit 0; all release objects verified.
- **Live API after migration:** `/api/health` 200; `/api/scholarships/stats` 200 total 333; list 200; detail 200 for id `533`; missing id returns 404; filters/search/pagination tested; unauthenticated applications endpoint 401. Authenticated user journeys were not fully exercised without an account.
- **Role finding:** the current runtime connects as `neondb_owner` with broad role attributes (`createrole`, `createdb`, `bypassrls`, `neon_superuser` membership). No role change was made; a separate restricted runtime role is recommended as a follow-up.
- **Temporary tooling cleanup:** the temporary Production admin script and its test were removed after migration completion. `.github/workflows/db-state-check.yml` remains fail-closed (`if: ${{ false }}`); `backend/scripts/probe_production_db.py` is retained.
- **Release state:** PR #133 remains **OPEN / DRAFT**; deployment promotion is pending.

### Targeted verification after cleanup

- `tests/test_production_secret_isolation.py`, workflow contract suites (`test_database_backup_workflow.py`, `test_migration_workflow_contract.py`, `test_workflow_contract_remediation.py`, `test_deploy_smoke_workflow_contract.py`, `test_purge_workflow_structure.py`, `test_restore_drill_workflow_safety.py`): **140 passed**.
- `tests/test_production_seeding.py`, `tests/test_retention_production_readiness.py`, `tests/test_provider_matrix.py`: **60 passed**.
- No references to the removed Production admin script remain in the repository; no Production test was simulated.

### Remaining follow-ups

1. **Release promotion/deployment** after CI: PR #133 is still open/draft; deploy and run post-deploy smoke.
2. **Restricted runtime database role:** follow up to replace `neondb_owner` with a restricted runtime role.
3. **Authenticated user journey smoke:** saved items, applications, Mentor, and Supervisor were not fully exercised without an account.
4. **Second secure backup copy:** artifact `18331469398` expires `2027-03-31T13:08:20Z`; destination/custodian approval pending; no external copy made.
5. **Supabase target remains unverified/unexecuted** (not the Production runtime database); target schema parity is blocked and the reviewed security SQL is not applied.
6. **Provider-native PITR evidence:** Gate 4 is not claimed as fully passed; provider-native PITR/backup evidence was not recorded in this update.

### Earlier evidence (historical)

- Isolated PG17.8 migration rehearsal **PASSED**: unmodified migration applied in one transaction; 31 → 37 tables; 5,127 rows / 339 scholarships unchanged; 149 → 172 indexes; 84 → 103 constraints; 29 → 35 sequences; `post_migration_verify.py` exit 0; contract checks ok; 0 duplicate active shortlist groups; ORM `select(Scholarship)` SQLSTATE 42703 pre-migration → PASS post-migration; isolated dry-run exit 0 (26 planned statements).
- Application CI on head `3b36ef40`: 84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing (runs `53018158594`, `53018165558`); backend full suite (`backend-tests`) passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning; no env vars required); `npm audit` 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item; disposable PostgreSQL 16/17 reconciliation jobs passed (27 each; 1 warning).
- Legacy encrypted source backup validated: ciphertext SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`; plaintext SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b`; 339 total → 333 public-visible (6 excluded).
- Candidate Supabase project `laibgazweqtbwfvgster` is **REJECTED** as Production (31 tables, 0 rows vs. 333 live scholarship rows).
- No Preview deployment was performed or authorized; Vercel auto-deploy-on-merge is unexercised. **PR #133 remains OPEN and DRAFT.**
