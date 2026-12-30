# Production Runbook: 20261229 Schema Reconciliation

Scope: read-only review, dry-run, owner-gated apply, and post-migration
verification for:

- `backend/migrations/20261229_schema_reconciliation_production.sql`
- `backend/migrate_schema.py`
- `backend/scripts/d012_saved_shortlist_preflight.py`
- `backend/scripts/post_migration_verify.py`

This runbook does not authorize a production change by itself. Every apply
step requires the owner gates below. The reconciliation is additive and
fail-closed: it never deletes, merges, or rewrites data rows.

## Owner gates

| Gate | Requirement | Evidence |
| --- | --- | --- |
| G0 | Read-only inventory and D-012 preflight are clear | `evidence/pre_migration_d012_preflight.json` |
| G1 | Backup/PITR verified and a restore test is dated within 30 days | `SCHOLARZONE_BACKUP_VERIFIED=true`, `SCHOLARZONE_RESTORE_TEST_DATE=YYYY-MM-DD`, `SCHOLARZONE_BACKUP_EVIDENCE_REF=<owner reference>` |
| G2 | Dry-run reviewed; duplicate legacy IDs and duplicate active saved rows are both empty | `evidence/pre_migration_dry_run.json` |
| G3 | Explicit owner approval to apply the reviewed migration artifact | Recorded approval reference |
| G4 | Post-migration verification passes with unchanged baseline row counts | `evidence/post_migration_verify.json` |

Stop immediately if any gate fails. Do not auto-delete duplicate rows and do
not invent or guess Neon database identifiers. All `<...>` values below are
supplied by the owner for the exact target environment.

## Environment setup (local shell; never echo the DSN)

Run these commands from the repository root in PowerShell. Replace only the
owner-supplied placeholders.

```powershell
$env:SCHOLARZONE_DATABASE_URL = "<owner-supplied-postgresql-url>"
$env:SCHOLARZONE_ENVIRONMENT = "production"
$env:SCHOLARZONE_EXPECTED_DB_IDENTIFIER = "<owner-supplied-exact-database-name>"
$env:SCHOLARZONE_EXPECTED_DB_HOST = "<owner-supplied-exact-database-host>"
$env:SCHOLARZONE_BACKUP_VERIFIED = "true"
$env:SCHOLARZONE_RESTORE_TEST_DATE = "<YYYY-MM-DD>"
$env:SCHOLARZONE_BACKUP_EVIDENCE_REF = "<owner-supplied-backup-evidence-reference>"
New-Item -ItemType Directory -Force -Path evidence | Out-Null
```

## 1. Pre-dry-run checks (read-only)

1. Confirm the local tests for the migration, D-012 contract, preflight report,
   and verification tool pass:

```powershell
Push-Location backend
python -m pytest tests/test_schema_reconciliation_migration.py tests/test_d012_saved_idempotency.py tests/test_post_migration_verify.py tests/test_d012_preflight_report.py -q
if ($LASTEXITCODE -ne 0) { throw "Local contract tests failed" }
Pop-Location
```

2. Capture the pre-migration row-count baseline (read-only database access; the
   script only writes the local JSON file):

```powershell
python backend/scripts/post_migration_verify.py --write-baseline evidence/pre_migration_row_counts.json
if ($LASTEXITCODE -ne 0) { throw "Baseline capture failed" }
```

3. Run the D-012 saved-shortlist preflight:

```powershell
python backend/scripts/d012_saved_shortlist_preflight.py --json > evidence/pre_migration_d012_preflight.json
if ($LASTEXITCODE -ne 0) { throw "D-012 preflight blocked or errored" }
$preflight = Get-Content evidence/pre_migration_d012_preflight.json -Raw | ConvertFrom-Json
if ($preflight.blocking_non_null_duplicates.group_count -ne 0) { throw "Blocking D-012 duplicates exist" }
if (-not $preflight.evaluation.migration_ready) { throw "D-012 preflight not migration-ready" }
if ($preflight.evaluation.status -ne "CLEAR") { throw "D-012 preflight status is not CLEAR" }
```

Gate G0 requires exit code `0`, `migration_blocked == false`, and
`evaluation.status == "CLEAR"`. The report also surfaces
`detached_null_history_info_only` rows; these NULL-history rows are preserved
and are never a blocking condition. If the preflight exits `1`, resolve
non-NULL duplicates manually through an owner-reviewed process; do not let any
script delete or merge rows.

## 2. Dry-run

The dry-run verifies database identity, reports duplicate legacy IDs and
duplicate active saved-shortlist rows, and plans all reconciliation statements
without mutating schema or data.

```powershell
python backend/migrate_schema.py --dry-run --report --output evidence/pre_migration_dry_run.json
if ($LASTEXITCODE -ne 0) { throw "Dry-run failed" }
$plan = Get-Content evidence/pre_migration_dry_run.json -Raw | ConvertFrom-Json
if (-not $plan.database.identity.verified) { throw "Database identity not verified" }
if ($plan.duplicate_legacy_ids.Count -gt 0) { throw "Duplicate scholarships.legacy_id values exist" }
if ($plan.d012_saved_scholarships.duplicate_active_rows.Count -gt 0) { throw "Duplicate active saved_scholarships rows exist" }
```

Gate G2 requires:

- exit code `0` and `database.identity.verified == true`;
- `duplicate_legacy_ids` is an empty list;
- `d012_saved_scholarships.duplicate_active_rows` is an empty list;
- `missing_scholarship_columns` includes only expected additions and
  `d012_statements` includes the snapshot column, obsolete-index cleanup, and
  `uq_saved_scholarships_user_scholarship_active` as applicable;
- `database` never contains a DSN or credentials.

## 3. Apply (owner-gated)

Gate G3: obtain explicit owner approval for the reviewed artifact and evidence
from G0-G2 before running this step.

```powershell
psql "$env:SCHOLARZONE_DATABASE_URL" -v ON_ERROR_STOP=1 -f backend/migrations/20261229_schema_reconciliation_production.sql
if ($LASTEXITCODE -ne 0) { throw "Schema reconciliation migration failed" }
```

The PostgreSQL migration is transactional and fails closed before DDL if
duplicate non-null `legacy_id` values or duplicate active saved-shortlist rows
exist. `migrate_schema.py --apply` is an alternative guarded executor that
re-verifies database identity, requires the backup/PITR attestation variables,
re-plans after locking, reconciles missing `professor_profiles.entity_type`
additively, and validates in-transaction:

```powershell
python backend/migrate_schema.py --apply --report --output evidence/post_migration_apply.json
if ($LASTEXITCODE -ne 0) { throw "Guarded apply failed" }
```

Do not run both executors in parallel. If the SQL artifact fails, stop; the
transaction rolls back and no rows are deleted.

## 4. Post-migration verification

```powershell
python backend/scripts/post_migration_verify.py --baseline-json evidence/pre_migration_row_counts.json > evidence/post_migration_verify.json
if ($LASTEXITCODE -ne 0) { throw "Post-migration verification failed" }
$verification = Get-Content evidence/post_migration_verify.json -Raw | ConvertFrom-Json
if (-not $verification.ok) { throw "Post-migration verification not ok" }
if ($verification.failures.Count -ne 0) { throw "Post-migration verification reported failures" }
if ($verification.checks.d012.duplicate_active_groups.group_count -ne 0) { throw "Duplicate active saved rows remain" }
```

Also re-run the D-012 preflight for recorded evidence:

```powershell
python backend/scripts/d012_saved_shortlist_preflight.py --json > evidence/post_migration_d012_preflight.json
if ($LASTEXITCODE -ne 0) { throw "Post-migration D-012 preflight failed" }
```

Optional canonical schema validation through the guarded script:

```powershell
python backend/migrate_schema.py --validate-only --report --output evidence/post_migration_validate.json
if ($LASTEXITCODE -ne 0) { throw "Canonical schema validation failed" }
```

`post_migration_verify.py` also reports `checks.professor_entity_type` when the
column is absent or has a mismatched type/nullability/default; such failures
make `ok == false` and the process exits non-zero.

Gate G4 requires all of the following in `post_migration_verify.json`:

- exit code `0`, `ok == true`, `failures == []`, `read_only == true`;
- `checks.scholarship_columns.missing == []` (all six columns);
- `checks.legacy_id_unique_index.ok == true` (unique, exact column, non-partial);
- `checks.feature_tables.missing == []` (all six feature tables);
- `checks.professor_entity_type.ok == true` (`professor_profiles.entity_type`
  exists with `VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'`);
- `checks.d012.active_index.ok == true` (unique, partial predicate
  `scholarship_id IS NOT NULL`, exact columns);
- `checks.d012.obsolete_index_absent.present == false`;
- `checks.d012.nullable_scholarship_id.ok == true` for `saved_scholarships`,
  `application_records`, and `professor_outreach_records`;
- `checks.d012.scholarship_title_snapshot.ok == true`;
- `checks.d012.duplicate_active_groups.group_count == 0`;
- `checks.row_counts.ok == true` with every baseline table count unchanged.

Exit codes for `post_migration_verify.py`: `0` = all checks passed, `1` = one
or more schema/row-count checks failed, `2` = configuration or execution error.
The tool runs in a read-only transaction (`SET TRANSACTION READ ONLY` on
PostgreSQL, `PRAGMA query_only = ON` on SQLite), emits JSON only, and never
prints database URLs.

## 5. Stop and recovery rules

- Any failed gate or non-zero exit: stop rollout and preserve all evidence
  files. Do not retry blindly.
- No rollback SQL is provided. Recovery requires owner approval and either a
  forward fix or restore from the verified backup/PITR point. Never delete or
  merge detached NULL-history rows to clear a duplicate check.
- This reconciliation migration does not modify backup, deploy, or CI
  workflows.
