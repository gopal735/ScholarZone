# Production List/Detail HTTP 500 Diagnosis — 2026-12-31

**STATUS: ROOT CAUSE IDENTIFIED — DEPLOYMENT/SCHEMA MISMATCH — NOT FIXED — NO PRODUCTION CHANGE**

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Scope:** diagnosis only, based on production runtime logs and repository inspection. No code, database, secret, Vercel, or Supabase change was made.
- **Related:** [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md), [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md)

## 1. Symptom

- `GET /api/scholarships?limit=1` returns **HTTP 500**.
- The scholarship **detail route** returns **HTTP 500** across parameter variants.
- `/api/scholarships/stats` returns **HTTP 200** with `total = 333`.
- Observed on production deployment `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp`, revision `1217adfd66cf57b74a94edee8990cf155cf526b1`.

## 2. Root cause evidence (production runtime logs)

- SQLAlchemy `ProgrammingError` wrapping psycopg `UndefinedColumn`, **SQLSTATE 42703**: `column scholarships.legacy_id does not exist`.
- The failing ORM select is `select(Scholarship)` in `backend/app/repositories/scholarships.py:279`, which is used by both the list and detail paths.
- `/api/scholarships/stats` succeeds because its aggregate query does not select the full ORM entity, so it never references the missing `legacy_id` column.

## 3. Schema mismatch details

The production database is missing release-schema objects that the ORM/application expects:

- Missing `scholarships` columns: `legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details`.
- Missing unique index `uq_scholarships_legacy_id`.
- Six feature tables are absent.

This is a **deployment/schema mismatch** between the deployed application revision and the production schema — **not an ORM bug**. Production startup intentionally does not auto-migrate, so the schema was not advanced on deploy.

## 4. Safest fix path (NOT APPLIED)

1. Complete encrypted backup and restore verification first.
2. Run schema **parity check and dry-run** against the target.
3. Obtain **explicit owner approval**.
4. Only then apply the additive, idempotent release migration `backend/migrations/20261229_schema_reconciliation_production.sql`.

**No production change was made.** No SQL was applied, no migration was run, and no deployment was promoted.

## 5. Consequence for parity evidence

- The `333` count from `/api/scholarships/stats` matches the reconciled public count.
- **ID-level parity remains UNPROVEN** until the list/detail endpoints return successfully and live public IDs can be compared against the restored backup ID list.

## 6. Latest verification pass — 2027-01-01 (head `3b36ef40`)

- Current live API state reconfirmed: `/api/health` HTTP 200 at revision `1217adfd`; `/api/scholarships/stats` HTTP 200 total=333; list and detail remain **HTTP 500** due to missing `scholarships.legacy_id` and release columns.
- The migration has **not** been applied; ID-level parity remains **UNPROVEN**.
- No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and are not current Production verification.
- No code, database, secret, or cloud change was made in this pass. **PR #133 remains OPEN, DRAFT, and unmerged.**
