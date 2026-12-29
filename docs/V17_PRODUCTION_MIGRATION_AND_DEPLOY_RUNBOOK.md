# V17 Production Migration & Deployment Runbook (PR #133)

**Scope (owner request):** items 5-9 only — production DB read-only inventory, real backup/restore evidence, production schema migration plan, scholarship API runtime-error verification, final production deployment verification.  
**Repo / PR:** `gopal735/ScholarZone`, PR #133 `release/v17-final-production-readiness` -> `master` (draft/conflicting before merge-resolution work in progress).  
**Runbook path:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release\docs\V17_PRODUCTION_MIGRATION_AND_DEPLOY_RUNBOOK.md`  
**Status:** documentation only. No code changes. No production mutation performed by this runbook author.

> **Update 2026-12-29:** read-only production verification (Vercel + prior approved DB inventory) is recorded in `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`, and the local reconciliation migration `backend/migrations/20261229_schema_reconciliation_production.sql` (+ `_sqlite.sql`) with expanded/validated `backend/schema_manifest.json` is referenced in section 7. No production migration, backup/restore, role change, deploy, or purge was performed.

## 0. Hard constraints (must hold)

- **Owner-only / production-gated:** any command that connects to production, applies schema, deploys, or changes config/secrets is owner-only. Do not run against production without explicit owner authorization.
- **No secrets in evidence:** never print `SCHOLARZONE_DATABASE_URL`, Neon URLs, tokens, admin secrets, or backup passphrases. Redact host/db/user/password; record only non-secret identity/evidence refs.
- **No auto-deletion for D-012 duplicates:** do not delete/merge `saved_scholarships` rows automatically. Duplicate resolution is a reviewed/manual data decision.
- **Forbidden migration:** do **not** apply `20261204_evidence_fk_set_null.sql`.
- **Deletion policy (if any deletion is ever reviewed):** CLOSED scholarship evidence deleted before parent record in same transaction (permanent delete). This runbook does not authorize deletion.
- **Evidence rule:** cancelled/failed/unrelated runs are not evidence. "Health 200" is not enough unless deployed SHA matches expected SHA.
- **Already done in code/CI (not production evidence):** D-012 code/tests/migration artifacts exist; migrate_schema has dry-run/validate/backup/identity gates and nullable-relaxation remediation; CI has PG16/PG18 checks on tested commits. Production DB state, production migration, production backup/restore, and production deploy remain owner-blocked until executed and evidenced.

## 1. Required env/secrets (names only)

| Purpose | Required names (values owner-only) | Notes |
|---|---|---|
| Read-only DB inventory / migrate_schema / db_state / preflight | `SCHOLARZONE_DATABASE_URL` | Use read-only credential for inventory where possible. For `migrate_schema.py` production mode, identity/backup gate vars are also required (see below). |
| migrate_schema production identity gate (all production modes) | `SCHOLARZONE_ENVIRONMENT=production`, `SCHOLARZONE_EXPECTED_DB_IDENTIFIER`, `SCHOLARZONE_EXPECTED_DB_HOST` | Script fails closed when production identity vars are missing/mismatched. Never print URL. |
| migrate_schema backup/restore evidence gate (all modes that call verify, including dry-run/apply path checks) | `SCHOLARZONE_BACKUP_VERIFIED=true`, `SCHOLARZONE_RESTORE_TEST_DATE` (`YYYY-MM-DD`, <=30 days, not future), `SCHOLARZONE_BACKUP_EVIDENCE_REF` | Operator attestation gate in script; not automatic Neon API verification. |
| migrate_schema apply safety | same as above; apply also requires `SCHOLARZONE_EXPECTED_DB_IDENTIFIER`; production apply requires PostgreSQL URL + `SCHOLARZONE_EXPECTED_DB_HOST` | `--apply` refuses without expected identity; prod apply refuses non-PostgreSQL. |
| D-012 preflight (read-only) | `SCHOLARZONE_DATABASE_URL` (or `--database-url`) | Script redacts DB label in output. |
| API smoke / health checks | `SCHOLARZONE_API_URL` (or deployed base URL) | Public endpoints only; no secrets. |
| DB backup workflow (existing) | secrets: `SZ_BACKUP_PASSPHRASE`, `SZ_BACKUP_SOURCE_URL`; vars: `SZ_BACKUP_ALLOWED_HOSTS`, optional `SZ_BACKUP_RESTORE_URI`, `SZ_BACKUP_PRODUCTION_AUTHORIZATION`, `SZ_BACKUP_MAX_MONTHLY_MIB` | See section 6 for policy constraints; known production endpoints are refused by source policy. |
| Restore drill / manual restore proof | `SZ_RESTORE_DEST_URL`, `SZ_BACKUP_PASSPHRASE`, `SZ_BACKUP_ALLOWED_HOSTS` | Destination must be isolated non-production allow-listed target; never production. |

## 2. Preflight stop conditions (stop before mutation)

Stop and escalate (no apply/deploy) if any is true:
- DB identity not verified against expected production target.
- Backup/restore evidence gate is missing/invalid/stale (>30 days) or not traceable.
- `migrate_schema.py --dry-run --report` or `--validate-only --report` shows `MISSING`/`MISMATCH`/`UNEXPECTED`/`TABLE_MISSING` that is not understood/approved, or duplicate legacy IDs / D-012 duplicate groups exist.
- D-012 preflight reports blocking non-NULL duplicates (`migration_blocked` / exit 1) — **no auto-delete**.
- Any command would target wrong DB/host/environment.
- Deploy SHA cannot be proven, or health endpoint reports wrong/untrusted revision.
- A workflow run is cancelled/failed/incomplete (e.g. cancelled run 46044333203) — not evidence.

## 5. Production DB read-only inventory (owner-only)

**Goal:** capture a redacted, read-only inventory of the exact production objects implicated in the reported 500s and V17 migrations. No DDL/DML.

### 5.1 Required artifacts to capture (redacted)

- UTC timestamp, operator, intended target label (non-secret), expected commit/build context.
- Output of `migrate_schema.py --validate-only --report` (JSON) and/or `--dry-run --report` (JSON) run against the verified production target.
- Output of D-012 preflight (`--json` preferred).
- SQL query results (CSV/JSON) for checks below.
- `GET /api/health` body (redacted) showing revision/status at inventory time.
- Explicit statement: "No production rows/DDL changed during inventory."

### 5.2 Existing scripts (preferred first)

Run from `backend/` (or repo root with correct path) using owner-provided env:

```powershell
# Owner-only, production-gated. Requires identity + backup-evidence env vars in production mode.
$env:SCHOLARZONE_ENVIRONMENT="production"
# $env:SCHOLARZONE_DATABASE_URL, SCHOLARZONE_EXPECTED_DB_IDENTIFIER, SCHOLARZONE_EXPECTED_DB_HOST,
# SCHOLARZONE_BACKUP_VERIFIED, SCHOLARZONE_RESTORE_TEST_DATE, SCHOLARZONE_BACKUP_EVIDENCE_REF must be set by owner.

python backend/migrate_schema.py --validate-only --report > .\evidence\prod_validate_only.json
python backend/migrate_schema.py --dry-run --report > .\evidence\prod_dry_run.json

# D-012 read-only preflight (no delete/update/DDL; always rolls back)
python backend/scripts/d012_saved_shortlist_preflight.py --json > .\evidence\d012_preflight.json

# Read-only DB state/public-universe audit (rolls back; does not print DSN)
python backend/scripts/db_state.py > .\evidence\db_state.txt

# Config-name presence check (no values printed except redacted URL driver in script output)
python backend/scripts/env_config_check.py > .\evidence\env_config_check.txt
```

Notes:
- `migrate_schema.py --validate-only` validates manifest-covered schema (supervisor/new tables from `backend/app/supervisor_ddl.py` + manifest contract, scholarship additional columns/indexes including `scholarships.legacy_id` and `uq_scholarships_legacy_id`, `image_reviews`, additional indexes, and allowlisted nullable relaxations for `application_records.scholarship_id`, `professor_outreach_records.scholarship_id`, `saved_scholarships.scholarship_id`). It reports `OK/MISSING/MISMATCH/UNEXPECTED/TABLE_MISSING`.
- `migrate_schema.py` does **not** apply D-012 SQL and does **not** create/validate mentor/study-planner tables. Use D-012 preflight + SQL checks below (or the reviewed reconciliation migration in section 7).
- `db_state.py` is useful for public-universe/list-shape integrity but is not a schema migration inventory.
- **Dry-run safety guard:** in production mode, `migrate_schema.py --dry-run` requires `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` and `SCHOLARZONE_EXPECTED_DB_HOST` to be set; `--apply` additionally requires backup/PITR attestation (`SCHOLARZONE_BACKUP_VERIFIED`, `SCHOLARZONE_RESTORE_TEST_DATE`, `SCHOLARZONE_BACKUP_EVIDENCE_REF`). Missing/mismatched identity or attestation fails closed. Schema manifest (`backend/schema_manifest.json`) has been expanded and validated locally; production validation still requires the owner gates above.

### 5.3 Read-only SQL checks (owner DBA / psql)

Run read-only (`BEGIN ... ROLLBACK;` or session read-only). Replace no secrets in artifacts.

```sql
-- A. scholarships.legacy_id column + canonical unique index
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name = 'scholarships' AND column_name = 'legacy_id';

SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = current_schema() AND tablename = 'scholarships'
  AND indexname = 'uq_scholarships_legacy_id';

-- Duplicate legacy_id values (must be empty before unique index apply)
SELECT legacy_id, COUNT(*) AS duplicate_count
FROM scholarships
WHERE legacy_id IS NOT NULL
GROUP BY legacy_id
HAVING COUNT(*) > 1
ORDER BY legacy_id;

-- B. D-012 active unique index + duplicate active saved-shortlist rows
SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = current_schema() AND tablename = 'saved_scholarships'
  AND indexname = 'uq_saved_scholarships_user_scholarship_active';

SELECT user_id, scholarship_id, COUNT(*) AS row_count
FROM saved_scholarships
WHERE scholarship_id IS NOT NULL
GROUP BY user_id, scholarship_id
HAVING COUNT(*) > 1
ORDER BY COUNT(*) DESC, user_id ASC, scholarship_id ASC;

-- Detached-history rows are informational only (D-012 preserves NULL scholarship_id rows)
SELECT COUNT(*) AS detached_null_history_rows
FROM saved_scholarships
WHERE scholarship_id IS NULL;

-- C. Supervisor nullable-relaxation targets (expected nullable = YES)
SELECT table_name, column_name, is_nullable, data_type
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND (table_name, column_name) IN (
    ('application_records','scholarship_id'),
    ('professor_outreach_records','scholarship_id'),
    ('saved_scholarships','scholarship_id')
  )
ORDER BY table_name, column_name;

-- D. Mentor tables/columns/indexes
SELECT table_name
FROM information_schema.tables
WHERE table_schema = current_schema() AND table_name IN ('mentor_conversations','mentor_messages')
ORDER BY table_name;

SELECT table_name, column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name IN ('mentor_conversations','mentor_messages')
ORDER BY table_name, ordinal_position;

SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = current_schema() AND tablename IN ('mentor_conversations','mentor_messages')
ORDER BY tablename, indexname;

-- D-012/mentor-specific contract checks
SELECT conname, pg_get_constraintdef(c.oid) AS definition
FROM pg_constraint c
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = current_schema()
  AND t.relname = 'mentor_messages'
ORDER BY conname;

-- E. Study planner tables/indexes
SELECT table_name
FROM information_schema.tables
WHERE table_schema = current_schema() AND table_name IN ('study_plans','study_plan_tasks')
ORDER BY table_name;

SELECT table_name, column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name IN ('study_plans','study_plan_tasks')
ORDER BY table_name, ordinal_position;

SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = current_schema() AND tablename IN ('study_plans','study_plan_tasks')
ORDER BY tablename, indexname;

-- F. FK / unique / PK / identity-sequence consistency (inventory)
SELECT tc.table_name, tc.constraint_name, tc.constraint_type, kcu.column_name,
       ccu.table_name AS foreign_table_name, ccu.column_name AS foreign_column_name
FROM information_schema.table_constraints tc
LEFT JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
LEFT JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name = tc.constraint_name AND ccu.constraint_schema = tc.table_schema
WHERE tc.table_schema = current_schema()
  AND tc.table_name IN (
    'scholarships','saved_scholarships','application_records','professor_outreach_records',
    'mentor_conversations','mentor_messages','study_plans','study_plan_tasks','image_reviews'
  )
ORDER BY tc.table_name, tc.constraint_type, tc.constraint_name, kcu.ordinal_position;

-- Identity/sequence ownership for integer PKs (spot check)
SELECT table_schema, table_name, column_name, is_identity, identity_generation, column_default
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name IN ('mentor_conversations','mentor_messages','study_plans','study_plan_tasks','saved_scholarships','application_records','professor_outreach_records')
  AND column_name = 'id'
ORDER BY table_name;
```

### 5.4 Pass/fail interpretation (inventory)

- **legacy_id missing:** explains production 500 on scholarship list/detail if code selects `scholarships.legacy_id`; migration required (section 7).
- **`uq_saved_scholarships_user_scholarship_active` missing but no duplicates:** D-012 migration can be planned after backup gate.
- **D-012 duplicates present:** BLOCKED. No auto-delete. Owner-reviewed data-resolution plan required before migration.
- **Nullable-relaxation columns still NOT NULL:** supervisor/outreach/study flows may fail on NULL scholarship_id writes; apply allowlisted relaxations via migrate_schema after gates.
- **Mentor/study tables missing:** runtime 500s on mentor/study planner paths; create via reviewed migration/startup-compatible DDL path (owner-approved) before declaring feature healthy.
- **Any unexpected object drift:** stop and reconcile with manifest/migrations before apply.
## 6. Real production backup/restore evidence requirements (owner-only)

### 6.1 What counts as acceptable evidence

Acceptable production backup/restore evidence must include:
- **What was backed up:** exact production DB identity (redacted: engine/host class/project/branch identifier, not secret URL), backup timestamp (UTC), backup method/tool version.
- **Backup artifact evidence:** immutable artifact name/id/location reference (redacted), size/checksum (e.g. SHA-256), manifest, and encryption status. For `backend/scripts/pg_backup.py` artifacts: `.szbak` + `.manifest.json` and recorded `ciphertext_sha256`, source identity, allow-list, source kind, production authorization (if used), round-trip result.
- **Restore proof (required):** a restore was executed into an isolated non-production target and verified. Evidence must show restore command/workflow, destination identity (redacted, non-production), `pg_restore`/restore result, verification output (row counts/table presence/public count as applicable), and timestamp. Script/workflow output showing `restore_verified: true` in manifest is valid only when tied to that artifact and target.
- **Operator attestation fields for migrate_schema gate:** `SCHOLARZONE_BACKUP_VERIFIED=true`, `SCHOLARZONE_RESTORE_TEST_DATE` (within 30 days), `SCHOLARZONE_BACKUP_EVIDENCE_REF` pointing to the evidence package/run.
- **Reproducible reference:** workflow run URL/ID or command transcript stored in the release evidence folder (redacted).

### 6.2 What does NOT count

- "Backup exists" without restore verification.
- `restore_verified: false`, round-trip-only, decrypt-only, or artifact-created-only evidence.
- CI/PG16/PG18/local disposable DB drills as **production** evidence. They prove procedure/code paths only.
- Cancelled/failed/timed-out workflow runs (e.g. deployment verifier run 46044333203 is not evidence).
- Screenshots without artifact IDs/hashes/manifests.
- Manual claims with no traceable evidence ref.
- A backup source/restore target that is production, unknown, or not allow-listed.

### 6.3 Existing backup/restore scripts/workflows (use as-is)

| Component | Path / workflow | Role / constraint |
|---|---|---|
| Encrypted backup script | `backend/scripts/pg_backup.py` | Creates encrypted backup; refuses missing URL/passphrase/allow-list/unknown host; production source requires explicit manual authorization mode and production authorization; can verify restore into non-production target. |
| Encrypted restore script | `backend/scripts/pg_restore.py` | Restores encrypted artifact into isolated non-production allow-listed target; verifies restored DB; refuses production/unsafe target. |
| Restore drill script | `scripts/restore_drill.py` | Disposable end-to-end drill (seed + backup + restore + negative cases). Procedure evidence, not production evidence. |
| Recovery-path evidence script | `backend/scripts/verify_recovery_path.py` | Writes recovery evidence artefact for release-gate/recovery claims; requires PostgreSQL source/dest and safe destination. |
| DB backup workflow | `.github/workflows/database-backup.yml` | Manual/scheduled encrypted backup. Scheduled runs cannot authorize production source; production requires manual dispatch + `SZ_BACKUP_PRODUCTION_AUTHORIZATION`; workflow reports missing secrets/vars as skipped. |
| Restore drill workflow | `.github/workflows/restore-drill.yml` | Monthly/manual disposable restore drill on runner Postgres. Not production evidence. |
| DB state check workflow | `.github/workflows/db-state-check.yml` | Read-only DB script runner (`db_state.py` by default); requires `SCHOLARZONE_DATABASE_URL` secret; no mutation intended. |
| Runbook reference | `docs/DATABASE_BACKUP.md` | Policy details for encrypted backup/restore, allow-list, production authorization, retention/projection caveats. |

### 6.4 Minimum production evidence package (before migration apply)

Store a redacted package containing:
1. Backup artifact manifest + SHA-256 + artifact ref.
2. Restore verification output (`restore_verified: true`) for that artifact to isolated non-production target.
3. `SCHOLARZONE_BACKUP_EVIDENCE_REF` value used for migration gate.
4. `SCHOLARZONE_RESTORE_TEST_DATE` (UTC date) and operator name/approval record.
5. Statement that production DB was not restored over.

## 7. Production schema migration plan (owner-only)

**Order is mandatory:** inventory -> backup/restore evidence -> dry-run -> explicit owner authorization -> apply -> post-migration validation -> runtime verification.

### 7.1 Migration inventory (V17 relevant)

| Item | Current code/CI state | Production action | Method / artifact |
|---|---|---|---|
| `scholarships.legacy_id` column + `uq_scholarships_legacy_id` unique index | In `migrate_schema.py` / schema expectations; duplicate guard exists. | Apply if missing/mismatched; block if duplicate legacy IDs exist. | `python backend/migrate_schema.py --dry-run/--apply/--validate-only` (owner-gated). |
| Schema reconciliation migration (6 missing `scholarships` columns: `legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details`; canonical unique index; 6 feature tables `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_supervisor_applicability`; D-012 snapshot/nullable/obsolete-index/partial-index repair with duplicate-active preflight) | `backend/migrations/20261229_schema_reconciliation_production.sql` (+ `_sqlite.sql`) added locally (uncommitted); idempotent, fail-closed; **no row deletion/merge**. | Review, then apply only after backup/restore evidence + explicit owner approval. | `psql ... -v ON_ERROR_STOP=1 -f backend/migrations/20261229_schema_reconciliation_production.sql` (owner-gated; transactional/guarded). |
| D-012 saved-shortlist active unique index (`uq_saved_scholarships_user_scholarship_active`, partial WHERE scholarship_id IS NOT NULL) | Migration SQL + preflight script + model/startup guard exist; local/PG16/PG18 disposable evidence previously recorded in traceability matrix. | Preflight required; apply reviewed SQL only when no non-NULL duplicates. No auto-delete/merge. | `backend/scripts/d012_saved_shortlist_preflight.py`; `backend/migrations/20261221_saved_shortlist_unique_active_d012.sql` (Postgres). |
| Supervisor nullable relaxations (`application_records.scholarship_id`, `professor_outreach_records.scholarship_id`, `saved_scholarships.scholarship_id` nullable) | In `migrate_schema.py` allowlisted `NULLABLE_RELAXATIONS` (Postgres DROP NOT NULL). | Apply if columns are NOT NULL. | `migrate_schema.py` dry-run/apply. |
| Supervisor/mentor/study planner schema objects | Supervisor tables/indexes covered by migrate_schema/DDL manifest path. Mentor tables/`discovery_payload` have SQL migration artifacts (`20261222_mentor_conversations_discovery_payload*.sql`) and startup DDL path; study planner tables exist in models/startup DDL. | Verify presence; if missing, apply reviewed migration/startup-compatible path per owner-approved deployment plan. Do not improvise manual DDL. | SQL artifacts + validated app migration path; confirm with read-only SQL inventory. |
| Forbidden evidence FK migration | `backend/migrations/20261204_evidence_fk_set_null.sql` exists in tree. | **DO NOT APPLY.** | N/A (explicitly forbidden). |

### 7.2 Pre-migration gates (must pass before apply)

1. **Target identity gate:** confirm expected Neon production branch/host/db identifier; set `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` and `SCHOLARZONE_EXPECTED_DB_HOST`; run validate-only and confirm `database.verified: true`.
2. **Backup/restore gate:** complete section 6 evidence package; set backup evidence env vars; confirm restore proof is real and recent (<=30 days).
3. **Dry-run:** run `python backend/migrate_schema.py --dry-run --report` and archive JSON.
4. **Review dry-run:** confirm only intended statements/objects appear. Stop on unexpected `MISSING/MISMATCH/UNEXPECTED/TABLE_MISSING`.
5. **D-012 preflight:** run `python backend/scripts/d012_saved_shortlist_preflight.py --json`; require `blocking_non_null_duplicates.group_count == 0` and exit 0.
6. **Owner authorization:** explicit owner go/no-go recorded with evidence refs.

### 7.3 Apply sequence (owner-approved only)

```powershell
# Owner-only. Stop on any error.
$env:SCHOLARZONE_ENVIRONMENT="production"
# Set identity + backup evidence env vars (names listed above) and SCHOLARZONE_DATABASE_URL.

# 1) Read-only gates
python backend/migrate_schema.py --validate-only --report > .\evidence\pre_validate.json
python backend/migrate_schema.py --dry-run --report > .\evidence\pre_dry_run.json
python backend/scripts/d012_saved_shortlist_preflight.py --json > .\evidence\pre_d012_preflight.json

# 2) Apply migrate_schema-managed objects (legacy_id/indexes/nullable relaxations/supervisor manifest objects/image_reviews as applicable)
python backend/migrate_schema.py --apply --report > .\evidence\migrate_apply.json

# 3) D-012 only if preflight CLEAR (exit 0) and owner approved
# Run reviewed SQL artifact against verified production PostgreSQL target (transactional; script blocks on duplicates).
# psql $SCHOLARZONE_DATABASE_URL -v ON_ERROR_STOP=1 -f backend/migrations/20261221_saved_shortlist_unique_active_d012.sql

# 3b) Or apply the reviewed reconciliation migration (idempotent, fail-closed; covers the 6 scholarship columns/index,
# 6 feature tables, and D-012 snapshot/nullable/obsolete-index/partial-index repair; no row deletion/merge) ONLY after
# backup/restore evidence and explicit owner approval:
# psql $SCHOLARZONE_DATABASE_URL -v ON_ERROR_STOP=1 -f backend/migrations/20261229_schema_reconciliation_production.sql

# 4) Mentor structured payload migration only if inventory shows missing objects/columns and owner approved
# psql $SCHOLARZONE_DATABASE_URL -v ON_ERROR_STOP=1 -f backend/migrations/20261222_mentor_conversations_discovery_payload.sql

# 5) DO NOT RUN
# backend/migrations/20261204_evidence_fk_set_null.sql  (FORBIDDEN)
```

### 7.4 Post-migration validation (required)

```powershell
python backend/migrate_schema.py --validate-only --report > .\evidence\post_validate.json
python backend/scripts/d012_saved_shortlist_preflight.py --json > .\evidence\post_d012_preflight.json
python backend/scripts/db_state.py > .\evidence\post_db_state.txt
```

SQL post-checks (read-only):
- `uq_scholarships_legacy_id` exists, unique, non-partial, columns `(legacy_id)`.
- no duplicate `scholarships.legacy_id` values.
- `uq_saved_scholarships_user_scholarship_active` exists, unique, partial (`scholarship_id IS NOT NULL`).
- no non-NULL duplicate `(user_id, scholarship_id)` in `saved_scholarships`.
- nullable-relaxation columns are nullable.
- mentor/study tables and required columns/indexes exist.

### 7.5 Stop conditions during/after apply

Stop and do not continue rollout if:
- identity/backup gate fails.
- dry-run/apply report contains unexpected errors, duplicate legacy IDs, or validation failures.
- D-012 preflight returns BLOCKED (exit 1) or shows duplicate groups.
- migrate_schema exits non-zero, reports `VALIDATION FAILED`, or `APPLICATION ERRORS OCCURRED`.
- any SQL migration raises (D-012 and mentor migrations are transactional/guarded).
- post-validate does not return valid.

Rollback handling:
- migrate_schema apply is transactional for its managed statements; a failed apply rolls back.
- D-012/mentor SQL artifacts use transactions/guards; on failure, do not retry blindlyâ€”capture error, re-run inventory, escalate.
- Do not manually create competing objects/index names.
## 8. Scholarship API runtime error resolution verification (post-migration, owner-only)

Goal: prove the production 500s caused by missing `scholarships.legacy_id` (and related schema drift) are resolved on the deployed build.

### 8.1 Preconditions

- Section 7 completed with passing post-validation evidence.
- Deployment under test is the intended build (section 9 SHA check passes or is being performed in same window).
- Use public/read-only endpoints only; no admin secrets in shell history/logs.

### 8.2 Endpoint checks (record HTTP status, timestamp, body summary)

```powershell
# Owner/operator env: $base = $env:SCHOLARZONE_API_URL or https://<production-api>
$base = $env:SCHOLARZONE_API_URL

# Build identity / liveness (must be 200 and trustworthy revision)
Invoke-WebRequest -Uri "$base/api/health" -Headers @{"Cache-Control"="no-cache"} | Select-Object StatusCode, Content

# Public scholarship endpoints previously impacted
Invoke-WebRequest -Uri "$base/api/scholarships?limit=5&offset=0" -Headers @{"Cache-Control"="no-cache"} | Select-Object StatusCode
Invoke-WebRequest -Uri "$base/api/scholarships/stats" -Headers @{"Cache-Control"="no-cache"} | Select-Object StatusCode, Content

# Detail endpoint: use an ID returned by list
$list = Invoke-RestMethod -Uri "$base/api/scholarships?limit=1&offset=0" -Headers @{"Cache-Control"="no-cache"}
$id = $list[0].id
Invoke-WebRequest -Uri "$base/api/scholarships/$id" -Headers @{"Cache-Control"="no-cache"} | Select-Object StatusCode
```

Expected:
- `/api/health` -> HTTP 200, JSON `status:"ok"`, `revision` is a full 40-char git SHA (not "unknown"/"dev"/label) and equals expected deployed SHA.
- `/api/scholarships` -> HTTP 200, JSON list (no 500).
- `/api/scholarships/{id}` -> HTTP 200 for an existing listed ID.
- `/api/scholarships/stats` -> HTTP 200, JSON with expected fields (at minimum `total`).

### 8.3 Catalogue count consistency

- Compare `/api/scholarships/stats` `total` with UI catalogue count on the deployed frontend for same environment/build.
- Compare with read-only DB public-universe count from `backend/scripts/db_state.py` (section 5/7 post-check) when run against same verified production DB.
- Minor transient differences are only acceptable with explanation (cache window); unexplained mismatch is a stop condition.

### 8.4 Log / runtime error checks (owner-only)

- Vercel project logs (production deployment): confirm no 500s/tracebacks for `GET /api/scholarships`, `GET /api/scholarships/{id}`, `GET /api/scholarships/stats` after migration+deploy.
- Specifically confirm absence of `UndefinedColumn` / missing `scholarships.legacy_id` errors.
- Capture redacted log excerpts (timestamps, route, status) as evidence; do not capture secrets.

### 8.5 Pass/fail

Pass only when all are true:
- endpoints return 200 with valid payloads;
- no legacy_id/column-missing 500s in logs for sampled window;
- stats/list/detail counts are consistent;
- health revision matches expected SHA.

## 9. Final production deployment verification (owner-only)

### 9.1 Preconditions

- PR #133 merge/conflict state resolved by owner process (PR is currently draft/conflicting before merge-resolution work; no merge performed by this runbook).
- Required CI checks green for the exact commit being deployed.
- Schema migration evidence (sections 5-7) complete if runtime requires it.
- No production secrets/config changed outside approved owner process.

### 9.2 Deploy + SHA identity checks

1. Confirm Vercel production deployment is **Ready/Success** for the expected commit.
2. Capture deployment evidence: deployment ID/URL (redacted as needed), commit SHA, environment=production, timestamp.
3. Verify running build identity:
   - `GET /api/health` returns `status=ok` and `revision=<full 40-char SHA>`.
   - `revision` must equal the expected merged/deployed commit SHA. If not equal, deployment is not verified (stale/misrouted build).
4. Existing workflow reference: `.github/workflows/deploy.yml` ("ScholarZone Native GitHub Deployment Verification") waits for `/health` to be healthy **and** current for `EXPECTED_REVISION` (full SHA). Use it as evidence when it runs for the exact expected SHA; do not treat a manual rerun against a different SHA as evidence for this release.

### 9.3 Smoke tests (production)

- `/api/health` (200, correct SHA)
- `/api/scholarships?limit=5&offset=0` (200)
- `/api/scholarships/{id}` from listed result (200)
- `/api/scholarships/stats` (200)
- `/scholarships` and one `/scholarships/{id}` frontend page load (200, no runtime error banner)
- If mentor/study-planner rollout is in scope, run owner-approved authenticated smoke for those endpoints; otherwise record "not in scope / not verified" (do not claim).

### 9.4 Vercel logs / runtime checks

- Confirm no new 5xx spike after deploy.
- Confirm no missing-column migration errors.
- Confirm no SSL mode/certificate mismatch errors for DB connections.
- Confirm CORS/auth behavior unchanged except intended fixes.

### 9.5 Evidence capture checklist

Capture and store (redacted):
- [ ] PR/commit SHA deployed (full SHA).
- [ ] Vercel deployment ID/URL/environment/status.
- [ ] `deploy.yml` verification run URL/ID for exact SHA (or manual equivalent evidence).
- [ ] `/api/health` JSON body showing matching revision.
- [ ] Smoke test outputs (status codes + timestamps).
- [ ] Vercel log excerpt showing clean post-deploy window.
- [ ] DB validate-only/post-migration reports.
- [ ] D-012 preflight post-migration report.
- [ ] Backup/restore evidence refs (section 6).

### 9.6 Explicit non-evidence / known caveats

- **Cancelled deployment verifier run 46044333203 is not evidence** (cancelled != verified). A new run for the exact target SHA is required.
- Prior SSL/503 mismatch was previously reported; master contains certifi/sslmode hardening, but production must still be verified by live health/log evidence on the deployed SHA.
- Green CI on a prior SHA is not evidence for a different SHA.
- Local/CI PG16/PG18 disposable migration tests are not production migration evidence.
- A healthy old revision is not a successful deployment.

## 10. Owner sign-off record (fill in)

- Owner/operator:
- Date/time (UTC):
- Production DB identity verified (redacted ref):
- Backup evidence ref:
- Restore evidence ref:
- Dry-run report ref:
- Apply report ref:
- D-012 preflight (pre/post) refs:
- Deployed SHA:
- Vercel deployment ref:
- Verification run/ref:
- Result: PASS / BLOCKED / ROLLED BACK
- Notes / follow-ups:
