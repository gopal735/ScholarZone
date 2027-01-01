# Supabase Schema Parity Report — 2026-12-31

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Status:** **LIVE PARITY NOT RUN / UNVERIFIED** — source and target database credentials were not available to the agent. No database connection was attempted, no live catalog was captured, and no parity result is claimed in this document.
- **Tooling:** `backend/scripts/supabase_schema_parity.py`
- **Tooling tests:** `backend/tests/test_supabase_schema_parity.py` (synthetic catalog payloads only; no live database)

## 1. Live parity status

**NOT RUN / UNVERIFIED.**

The proposed Supabase migration requires a comparison between the release-branch source database and the Supabase target database. The agent did not have credentials for either database, so it could not:

- connect to the source or target in a read-only transaction;
- capture live tables, columns, indexes, constraints, sequences, views, functions, triggers, extensions, migration-history records, grants, or default privileges;
- obtain live source/target public-schema row counts;
- produce a live JSON or Markdown parity report;
- confirm whether any schema differences exist.

The schema-parity tool was built and unit-tested against synthetic catalog payloads. Its first live run must be performed by the owner or an authorized operator with read-only credentials, and its raw reports must be retained as evidence.

## 2. Owner-provided target metadata (unverified in this task)

The following target facts were supplied by the project owner. They were **not** re-queried by the agent and must be confirmed by the live parity run.

| Item | Owner-provided target value |
|---|---|
| Public application tables | 31 |
| Rows per public table | 0 |
| Migration-history records | 3 (`supabase_migrations.schema_migrations`) |

Related target context from the security investigation/plan: RLS was reported disabled on all 31 tables, and `anon` / `authenticated` / `service_role` were reported to hold no SELECT/INSERT/UPDATE but to hold REFERENCES/TRIGGER/TRUNCATE. These facts are also unverified by this parity task.

## 3. Release-branch objects that must exist on target

These names and shapes were verified against `backend/scripts/post_migration_verify.py` and the PostgreSQL migration SQL in `backend/migrations/`.

### 3.1 `scholarships` — six required columns

From `backend/migrations/20261229_schema_reconciliation_production.sql`:

| Column | Type |
|---|---|
| `legacy_id` | `INTEGER` |
| `departments` | `JSON` |
| `eligible_fields` | `JSON` |
| `eligible_programmes` | `JSON` |
| `academic_provenance` | `JSON` |
| `funding_details` | `JSON` |

### 3.2 Six required feature tables

- `study_plans`
- `study_plan_tasks`
- `mentor_conversations`
- `mentor_messages`
- `official_contacts`
- `scholarship_supervisor_applicability`

### 3.3 `professor_profiles.entity_type`

- Column: `professor_profiles.entity_type`
- Type: `VARCHAR(32)`
- Nullability: `NOT NULL`
- Default: `'REAL_PERSON_FACULTY'`

### 3.4 D-012 saved-shortlist contract

- Active partial unique index: `uq_saved_scholarships_user_scholarship_active`
  - Table: `saved_scholarships`
  - Columns: `(user_id, scholarship_id)`
  - Predicate: `WHERE scholarship_id IS NOT NULL`
  - Must be unique, partial, valid, and ready.
- Obsolete uniqueness object: `uq_saved_scholarships_user_scholarship` must be absent as either a constraint or an index.
- Snapshot column: `saved_scholarships.scholarship_title_snapshot` (`VARCHAR(500)`, nullable) must exist.
- `scholarship_id` must be nullable on:
  - `saved_scholarships`
  - `application_records`
  - `professor_outreach_records`

### 3.5 `scholarships.legacy_id` unique index

- Index: `uq_scholarships_legacy_id`
- Table: `scholarships`
- Columns: `(legacy_id)`
- Must be unique, valid, ready, and non-partial.

Additional constraints/indexes created by the release migration (for example `uq_study_plan_tasks_plan_position`, `uq_mentor_messages_conv_role_request`, `uq_official_contact_scholarship_url`, and `uq_supervisor_applicability_scholarship`) are also expected to be captured by the live parity diff even though they are not repeated here.

## 4. How to run the tool safely

Use dedicated read-only credentials for both connections and provide them only through environment variables. The tool sets its session to `SET TRANSACTION READ ONLY` before querying and never prints or emits DSNs or passwords.

Example from the repository root:

```bash
export SCHOLARZONE_SOURCE_DATABASE_URL='<source-postgresql-dsn>'
export SCHOLARZONE_TARGET_DATABASE_URL='<target-supabase-postgresql-dsn>'

backend/.venv/Scripts/python.exe backend/scripts/supabase_schema_parity.py \
  --source-env SCHOLARZONE_SOURCE_DATABASE_URL \
  --target-env SCHOLARZONE_TARGET_DATABASE_URL \
  --schema public \
  --json-out artifacts/supabase_schema_parity_2026-12-31.json \
  --markdown-out artifacts/supabase_schema_parity_2026-12-31.md
```

On Linux/macOS replace the interpreter with the equivalent Python 3.11+ executable (for example `backend/.venv/bin/python`). The defaults for `--source-env` and `--target-env` are `SCHOLARZONE_SOURCE_DATABASE_URL` and `SCHOLARZONE_TARGET_DATABASE_URL`, so the options may be omitted if those variables are set. Use `--skip-row-counts` only if table counts cannot be read within the approved window.

Exit codes:

| Exit code | Meaning |
|---|---|
| `0` | Catalog parity; no differences found |
| `1` | Catalog differences found |
| `2` | Configuration, connection, or query error (fail closed; not a pass) |

The JSON report contains normalized source/target catalogs, field-level differences, and a separate `data_snapshot` section with read-only public-schema row counts. Row counts are informational and do not affect the parity exit code.

## 5. What counts as a pass

A live parity run is a **pass** only when all of the following are true:

1. The tool exits `0` and the JSON report shows `"parity": true` and `"difference_count": 0`.
2. Both databases were reached read-only using the intended source and target identities; no connection/query error occurred.
3. Normalized metadata matches for tables/columns (type, nullability, default, identity), indexes (definition, uniqueness, validity), constraints (PK/unique/FK/check), sequences, views, functions/routines, triggers, extensions, migration-history records, grants, and default privileges.
4. All release-branch objects in section 3 are present on target with the expected shape and names, including the D-012 active index and absence of the obsolete uniqueness object.
5. Any intentional differences (for example target-only Supabase extensions or platform grants) are explicitly documented and approved before the migration proceeds; otherwise the run is a fail requiring remediation.
6. The separate row-count snapshot is captured for both public schemas. A row-count difference is reported as data-snapshot information and is **not** a schema-parity failure; however, the owner-provided target expectation of 0 rows should still be confirmed.

Exit code `1` is a fail until every difference is resolved or explicitly accepted by the owner/DBA. Exit code `2` is never a pass.

## 6. Evidence still required

Before the Supabase migration can be considered verified, retain and review:

1. Primarily, the raw live JSON report and its companion Markdown report from the command in section 4.
2. Confirmation of the source and target project/database identities and that both connections were read-only (for example, target project ref and role names recorded without secrets).
3. A complete inventory of any differences from the live report, with an owner/DBA resolution or explicit acceptance for each one.
4. A follow-up live parity run after any remediation, showing exit code `0` and `"difference_count": 0`.
5. Verification that all objects in section 3 exist on target, including D-012 index uniqueness/partial predicate/validity/readiness and absence of the obsolete index.
6. Comparison of migration-history records, including the 3 `supabase_migrations.schema_migrations` records, with any intentional differences approved.
7. Review of grants and default privileges on public objects and schemas.
8. The captured read-only row-count snapshot for both public schemas, including confirmation of the owner-provided 0-row target expectation.

No live parity evidence exists yet from this task; the items above must be produced by the owner or authorized operator against the real source and target databases.

## 7. Local tooling validation (no live database)

- `pytest backend/tests/test_supabase_schema_parity.py` — 12 passed.
- Test coverage uses only synthetic catalog payloads and does not connect to any database.
