# Production Schema Migration Rehearsal Approval Package — 2026-12-31

**STATUS: REHEARSAL PASSED — PRODUCTION APPLY EXECUTED 2027-01-01 (run `53135593145`, head `eef9d6c0`)**

- **Local path:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Remote repository:** `gopal735/ScholarZone`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Rehearsal date (UTC):** 2026-12-31
- **Rehearsal scope:** disposable local PostgreSQL 17.8 cluster restored from the historical encrypted free-database backup. **No live, external, Production, Supabase, Neon, or Vercel service was contacted or modified.**
- **Migration file:** `backend/migrations/20261229_schema_reconciliation_production.sql`
- **Migration file SHA-256:** `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d` (applied **unmodified**)
- **Evidence location (outside repo, sanitized):** `C:\Users\GopaL\.scholarzone\validation-reports\` — summary `2026-12-31-migration-rehearsal-summary.json`, plus baseline/post metadata, contract-check, dry-run plan, ORM, post-verify, and cleanup JSON records.
- **Related:** [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md), [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md), [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md), [`V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](V17_FINAL_PRODUCTION_RELEASE_REPORT.md), [`PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md`](PRODUCTION_LIST_DETAIL_500_DIAGNOSIS_2026-12-31.md)

This package was the **approval request** for the Production schema migration. The isolated rehearsal passed, and the Production schema migration was **executed on 2027-01-01** via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed migration SQL. See the execution record in §11. Supabase target parity remains unverified/unexecuted.

## 1. Backup verification background

- The historical free-database backup was encrypted with the `scholarzone-backup-v1` format (`X25519-HKDF-SHA256-AES-256-GCM-CHUNKED`).
- Before rehearsal, the backup was re-verified without exposing contents:
  - Ciphertext: **1,850,943 bytes**, SHA-256 `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98` (matched sidecar).
  - Decrypted plaintext: **1,850,514 bytes**, SHA-256 `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b` (matched manifest).
  - Private key remained outside the repository; no plaintext, key material, or row contents were recorded.
  - Plaintext and temporary cluster were deleted after validation; temporary server was stopped.
- Backup archive source: `pg_dump` **18.7** manifest; restore client: `pg_restore` **17.8**.

### Exact PG17.8 restore result

- Server: **PostgreSQL 17.8** on x86_64-windows, compiled by msvc-19.44.35222, 64-bit. Loopback only (`127.0.0.1`), database `legacy_restore`.
- Restore flags: `--no-owner --no-privileges --exit-on-error`.
- **Restore exit code: 0**, restore log lines: 0.
- **31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences** (all owned by tables), 2 functions, 3 triggers, 0 views, 0 materialized views, extension `plpgsql`.
- Baseline constraint composition: 31 primary key, 27 foreign key, 24 unique, 2 check.
- Baseline invalid/not-ready indexes: **0**.

## 2. Migration application on isolated PG17

Command shape:

```text
psql -X -v ON_ERROR_STOP=1 --single-transaction -h 127.0.0.1 -p <local-port> -U postgres -d legacy_restore -f backend/migrations/20261229_schema_reconciliation_production.sql
```

- **Exit code: 0; no errors.**
- The SQL file was **not modified**; its own `BEGIN/COMMIT` combined with `--single-transaction` produced only transaction-state warnings, plus expected idempotent `IF NOT EXISTS` notices.
- Single-transaction execution means any failure would have aborted the whole apply; the transaction committed successfully.

## 3. Before/after metrics

| Metric | Before | After | Delta |
|---|---:|---:|---:|
| Tables | 31 | 37 | +6 |
| Total rows | 5,127 | 5,127 | 0 |
| Scholarships rows | 339 | 339 | 0 |
| Indexes | 149 | 172 | +23 |
| Constraints | 84 | 103 | +19 |
| Sequences | 29 | 35 | +6 |
| Invalid/not-ready indexes | 0 | 0 | 0 |
| Database size (bytes) | 21,141,171 | 21,583,539 | +442,368 |

- All original 31 table row counts were unchanged; all six new feature tables are present and empty.
- Original 29 sequence last values are unchanged; the 6 new sequences are identity sequences for the new tables.
- Post-migration constraints: 37 primary key, 37 foreign key, 27 unique, 2 check.
- Original constraints/indexes preserved except the intentional removal of the obsolete D-012 uniqueness object.

## 4. Schema diff (from baseline/post metadata)

### Added tables (6)

- `study_plans`
- `study_plan_tasks`
- `mentor_conversations`
- `mentor_messages`
- `official_contacts`
- `scholarship_supervisor_applicability`

### Added columns on existing tables (7)

`scholarships` (6):

- `legacy_id` — integer, nullable
- `departments` — json, nullable
- `eligible_fields` — json, nullable
- `eligible_programmes` — json, nullable
- `academic_provenance` — json, nullable
- `funding_details` — json, nullable

`professor_profiles` (1):

- `entity_type` — `VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'` (verified not nullable, default `'REAL_PERSON_FACULTY'::character varying`)

### D-012 saved-shortlist contract changes

- **Added** partial unique index `uq_saved_scholarships_user_scholarship_active` on `saved_scholarships (user_id, scholarship_id)` with predicate `(scholarship_id IS NOT NULL)`; exists, unique, valid, ready, partial.
- **Removed** obsolete unique constraint/index `uq_saved_scholarships_user_scholarship`; confirmed absent as both constraint and index.
- **Added** `saved_scholarships.scholarship_title_snapshot` — `VARCHAR(500)`, nullable.
- **Relaxed** `scholarship_id` to nullable on `saved_scholarships`, `application_records`, and `professor_outreach_records`.
- Duplicate active shortlist groups: **0**.
- Functional D-012 pre-state (from official dry-run): obsolete unique present, active partial index absent, snapshot column absent.

### Added indexes (24; net +23 after removing obsolete index)

- `ix_mentor_conversations_user_updated`
- `ix_mentor_messages_attempt`
- `ix_mentor_messages_conversation_seq`
- `ix_mentor_messages_source_user`
- `ix_mentor_messages_user_created`
- `ix_official_contacts_institution`
- `ix_official_contacts_scholarship_id`
- `ix_official_contacts_verification`
- `ix_study_plan_tasks_plan_status`
- `ix_study_plans_user_updated`
- `ix_supervisor_applicability_scholarship_id`
- `ix_supervisor_applicability_status`
- `mentor_conversations_pkey`
- `mentor_messages_pkey`
- `official_contacts_pkey`
- `scholarship_supervisor_applicability_pkey`
- `study_plan_tasks_pkey`
- `study_plans_pkey`
- `uq_mentor_messages_conv_role_request`
- `uq_official_contact_scholarship_url`
- `uq_saved_scholarships_user_scholarship_active`
- `uq_scholarships_legacy_id`
- `uq_study_plan_tasks_plan_position`
- `uq_supervisor_applicability_scholarship`

`uq_scholarships_legacy_id` is a non-partial unique index on `scholarships (legacy_id)`, valid and ready.

### Added constraints (20; net +19 after removing obsolete constraint)

- `mentor_conversations_pkey`
- `mentor_conversations_user_id_fkey`
- `mentor_messages_conversation_id_fkey`
- `mentor_messages_pkey`
- `mentor_messages_source_user_message_id_fkey`
- `mentor_messages_user_id_fkey`
- `official_contacts_pkey`
- `official_contacts_scholarship_id_fkey`
- `scholarship_supervisor_applicability_pkey`
- `scholarship_supervisor_applicability_scholarship_id_fkey`
- `study_plan_tasks_pkey`
- `study_plan_tasks_plan_id_fkey`
- `study_plan_tasks_related_scholarship_id_fkey`
- `study_plans_pkey`
- `study_plans_scholarship_id_fkey`
- `study_plans_user_id_fkey`
- `uq_mentor_messages_conv_role_request`
- `uq_official_contact_scholarship_url`
- `uq_study_plan_tasks_plan_position`
- `uq_supervisor_applicability_scholarship`

### Added sequences (6)

- `mentor_conversations_id_seq`
- `mentor_messages_id_seq`
- `official_contacts_id_seq`
- `scholarship_supervisor_applicability_id_seq`
- `study_plan_tasks_id_seq`
- `study_plans_id_seq`

Original 29 sequence values were verified unchanged.

## 5. Verification evidence

### `post_migration_verify.py`

- **Exit code: 0**, `ok: true`; no failures.
- Checks passed: scholarship columns present; six feature tables present; `professor_profiles.entity_type`; `uq_scholarships_legacy_id`; D-012 contract; row-count comparison for its tracked baseline tables (application_records, professor_outreach_records, saved_scholarships, scholarships).
- An explicit all-31-table row-count comparison was also run and passed.

### Migration contract checks

- Scan/contract check: `contract_check_ok: true`; D-012 ok; feature tables ok; legacy-id index ok; professor entity-type ok; scholarship columns ok; row preservation ok; sequences ok.
- 0 duplicate active shortlist groups; obsolete D-012 objects absent.

### Official `migrate_schema.py --dry-run` (pre-migration isolated DB)

- Command: `python backend/migrate_schema.py --dry-run --report --output <temp-outside-repo>`
- **Exit code: 0**; mode `dry-run`; **applied: no**; **26 planned statements**.
- Reported missing scholarship columns: `legacy_id`, `funding_details`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`.
- Reported missing supervisor tables: `official_contacts`, `study_plans`, `study_plan_tasks`, `scholarship_supervisor_applicability`.
- Nullable relaxation statements: **3** (`application_records`, `professor_outreach_records`, `saved_scholarships` `.scholarship_id DROP NOT NULL`).
- D-012 statements: **4**; pre-state obsolete index present, active partial index absent, snapshot column absent.
- `professor_profiles.entity_type` pre-state: missing.

### ORM full-row select check

- Query: `select(Scholarship).limit(1)` through the repository ORM model.
- **Pre-migration: FAIL** — `ProgrammingError`, SQLSTATE `42703` / undefined column.
- **Post-migration: PASS.**
- No row values were printed.

## 6. Rollback and recovery procedure

- **Apply failure:** the migration is executed as a **single transaction** with `ON_ERROR_STOP=1`; any failure aborts the whole transaction automatically. Do not continue or manually patch around a failure; investigate on the isolated restore first.
- **Before any Production write**, require:
  1. A **verified encrypted backup** of the actual Production database, and
  2. an **isolated restore target** validated from that backup (restore exit 0, object/row counts recorded).
- **If post-apply rollback is required:**
  1. **Freeze writes** to the application/database.
  2. **Restore the pre-migration encrypted backup** (the reviewed recovery path), or
  3. execute a **separately reviewed reverse migration only with explicit approval**.
- **Do not rely on ad hoc drops/truncates** or ad hoc manual cleanup.
- **Preserve the backup** (and its encryption key) until independent target verification is complete.
- No rollback rehearsal was performed in the isolated rehearsal; the restore path is the reviewed fallback.

## 7. Approval checklist (historical — Production apply executed 2027-01-01)

- [ ] **Owner sign-off** for Production schema apply (explicit approval, not implied by this package).
- [ ] **Maintenance window** scheduled and communicated; application write freeze plan agreed.
- [ ] **Verified encrypted backup** of actual Production database with checksum + restore verification.
- [ ] **Isolated restore target** prepared and validated before any Production write.
- [ ] **Target and rollback plan** confirmed (owner, runbook, reverse-migration decision if any).
- [ ] **Final dry-run** on the verified Production copy: `migrate_schema.py --dry-run` exit 0; planned statement count and D-012 pre-state reviewed.
- [ ] **Gate status** reviewed — no Production schema apply until Production provider/connection is verified, Production backup/restore gate is passed, and remaining blockers are cleared (see release report).
- [x] **Production apply executed 2027-01-01** via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed migration SQL — see §11.

## 8. Limitations

- The rehearsal used an **isolated local PG17.8 cluster** restored from the **historical** free-database backup; it is not current Production data.
- **Actual Production drift, roles, and extensions were not exercised**; restore used `--no-owner --no-privileges`.
- The **Supabase target remains unverified**; target schema parity, permissions, RLS, and application integration were not validated by this rehearsal.
- No API/runtime smoke test, concurrency test, or rollback rehearsal was performed.
- No Production, Vercel, Supabase, or other external database was contacted or modified.
- No decrypted data, private keys, or credentials are included in this package.

## 9. Safety confirmation

- **Production apply: EXECUTED 2027-01-01** via workflow run `53135593145` (head `eef9d6c0`) using the exact rehearsed migration SQL; no ad hoc/manual SQL was applied.
- No SQL was applied to the Supabase target.
- The rehearsal repository worktree remained clean before and after; the rehearsal evidence was recorded in a documentation commit.
- **PR #133 remains OPEN, DRAFT, and unmerged.**

## 10. Earlier verification pass — 2027-01-01 (head `3b36ef40`; historical)

- At the time of that pass, no Production backup, backup restore, dry-run, migration apply, or live API smoke test had been performed because the verified Production database credential was unavailable.
- Historical encrypted backup intact; local copy and private key outside the repository; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy **NOT MADE**; no external upload.
- Superseded by the Production migration execution recorded in §11.

## 11. Production migration execution record — 2027-01-01

- **Production database:** Neon project `noisy-voice-39538737`, database `neondb`, host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`; owner accepted as current Production.
- **Fresh Production backup:** run `52970259605` attempt 2; ciphertext SHA-256 `5fe52f1d0c305a24a2ce4f492565d667a09080c71d8f9515b8c703d7b0bae109`; plaintext SHA-256 `977fe43414ad4a78101ba1be8a39b35d5676e3abe39ee7eba90cd00880e05b62`; 31 tables, 5,127 rows, 339 scholarships; isolated PG18 restore succeeded.
- **Apply:** workflow run `53135593145` (head `eef9d6c0`) on 2027-01-01 using the exact rehearsed migration SQL (`backend/migrations/20261229_schema_reconciliation_production.sql`, SHA-256 `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d`).
- **Result:** before 31 tables / 5,127 rows / 339 scholarships; after 37 tables / 5,127 rows / 339 scholarships; `post_migration_verify.py` exit 0; all release objects verified.
- **Post-migration live API:** `/api/health` 200; `/api/scholarships/stats` 200 total 333; list 200; detail 200 for id `533`; missing id returns 404; filters, search, and pagination tested; unauthenticated applications endpoint 401. Authenticated user journeys not fully exercised without an account.
- **Role finding:** current runtime connects as `neondb_owner` with broad role attributes (`createrole`, `createdb`, `bypassrls`, `neon_superuser` membership); no role change was made; separate restricted runtime role recommended as a follow-up.
- **Release state:** PR #133 remains **OPEN / DRAFT**; deployment pending.
- The temporary Production admin bridge was re-disabled (`db-state-check.yml` remains fail-closed `if: ${{ false }}`) and the temporary admin script and test were removed after completion.
