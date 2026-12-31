# V17 Final Production Release Report

**STATUS: BLOCKED — NOT RELEASED**

- **Report date:** 2026-12-31
- **Repository:** `gopal735/ScholarZone` (local: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`)
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133
- **PR state:** OPEN, DRAFT, not merged
- **Initial SHA:** `c7c24ff16bf99a58f317528d0fbb223344f31103`
- **Current code SHA:** `04da21f6a386143af9d78a9236935c88af025e6b` (provider-aware Gates 2/3/4 refactor; previous code SHA `72c50291eb9d9d4a057130db116e9f5694f54b01`)
- **Verification workflow commit:** `a969c47c6da575b2e38c061ab073729a9594f62a`
- **Current PR head:** `a969c47c6da575b2e38c061ab073729a9594f62a` (documentation-only commit follows)
- **`origin/master` merge-base:** `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **Documentation commit:** the commit that adds this report update and refreshes `PR_BODY.md` is docs-only; it contains no code, workflow, or production changes.

This report records the actual state of the V17 release line. The engineering work is committed and CI-green on `72c50291`, with the provider-aware Gate 2/3/4 refactor on `04da21f6` and the schema reconciliation verification workflow on `a969c47c`, but the production release is blocked by missing owner-supplied secrets, missing Gate 4 backup/restore evidence, an unexecuted production schema dry-run caused by an invalid production/read-only database URL, unapplied production schema changes, unperformed deployment promotion, and unexecuted post-deploy smoke verification. No production release has occurred.

## 1. Code and CI evidence

### 1.1 Workflow runs for `72c50291eb9d9d4a057130db116e9f5694f54b01`

All 10 GitHub Actions workflow runs recorded for `72c50291eb9d9d4a057130db116e9f5694f54b01` completed with conclusion `success`:

| Event | Workflow | Run ID |
|---|---|---:|
| pull_request | ScholarZone CI | 52825375332 |
| pull_request | Test Workflow | 52825375353 |
| pull_request | Minimal CI Test | 52825375436 |
| pull_request | Catalogue Snapshot Generation | 52825375340 |
| pull_request | Zero-Paid Dependency Guard | 52825375331 |
| push | ScholarZone CI | 52825369709 |
| push | Test Workflow | 52825369824 |
| push | Minimal CI Test | 52825369774 |
| push | Catalogue Snapshot Generation | 52825369770 |
| push | Zero-Paid Dependency Guard | 52825369794 |

### 1.2 Provider-aware Gates 2/3/4 refactor (`04da21f6a386143af9d78a9236935c88af025e6b`)

Commit `04da21f6` ("refactor(purge): make Gates 2-4 provider-aware for Neon and PostgreSQL") contains:

- `DATABASE_PROVIDER` is required for runtime gates.
- Neon-specific expectations are scoped to `provider=neon`.
- Generic PostgreSQL identity support was added.
- Gate 3 identity verification was added.
- Gate 4 PITR is provider-dispatched.
- Targeted tests as reported: **103 passed, 9 skipped**.

No behavior beyond what this commit reports is claimed.

### 1.3 Schema reconciliation verification workflow (`a969c47c6da575b2e38c061ab073729a9594f62a`)

- Adds `.github/workflows/v17-schema-reconciliation-verification.yml`.
- Disposable PostgreSQL 16 reconciliation tests pass on push and PR runs: **27 passed, 1 warning** (run IDs `52923717357` and `52923722703`).
- The workflow's production-readonly dry-run job was initially blocked by branch protection.

### 1.4 PR checks

- For `72c50291`: **75 pass, 3 skipping, 0 pending, 0 fail** (78 total). The 3 skipping checks are the Netlify checks: Header rules, Pages changed, Redirect rules.
- For current PR head `a969c47c`: **75 pass, 2 skipped, 3 neutral, 0 pending, 0 fail** (80 total). The 2 skipped checks are the Production Read-Only Dry Run jobs in the push and PR runs of V17 Schema Reconciliation Verification; the 3 neutral checks are the Netlify checks (Header rules, Pages changed, Redirect rules).

### 1.5 Tests

- Required test modules: **303 passed, 7 environment-gated skipped** across the 12 required modules.
- The broader non-integration test run was **not completed**; no claim is made that the full suite has passed.
- Provider-aware refactor targeted tests as reported: **103 passed, 9 skipped**.

## 2. Review fixes already committed (`72c50291`)

The review-finding commit `72c50291` ("fix(release): close V17 review findings and remove diagnostics") includes:

- `entity_type` schema migration and verification (`backend/migrate_schema.py`, `backend/scripts/post_migration_verify.py`).
- Retention partial-batch processing (`backend/app/services/retention_engine.py`).
- Restore credential handling moved out of process argv (`backend/scripts/pg_restore.py`, `scripts/restore_drill.py`).
- Backup crypto backend changes (`backend/app/services/backup_crypto.py`).
- Gate 2 optional Neon branch-name handling when the database does not expose `neon.branch_name` (`backend/app/services/purge_preflight/gate2_identity.py`).
- Workflow safety changes (`.github/workflows/deploy.yml`, `database-backup.yml`, `restore-drill.yml`) and removal of temporary probe/provisioning scripts.

## 3. Production dry-run attempts

- Master `Student Dashboard Schema` dry-run (`apply=false`), run `52924574473`: failed because the `production` environment lacked the expected database identity environment variables.
- After adding those environment secrets, run `52925050699`: failed with a database host mismatch because the configured production database URL host was `127.0.0.1`, not the expected Neon host.
- Temporary release-branch access to the `production-readonly` environment was added and run `52930722659` was dispatched. The `production-readonly` URL also resolved to `127.0.0.1`, so the read-only dry-run failed and the D-012 preflight was skipped. The temporary branch policy was removed and the environment was restored.
- Conclusion: the production schema dry-run and the D-012 production preflight remain unexecuted until a valid production/read-only database URL is configured. **No migration was applied.**

## 4. Vercel state

- Production branch: `master`.
- `autoAssignCustomDomains=false`.
- Production build skip was removed.
- Current production domain still points to `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp` / SHA `1217adfd66cf57b74a94edee8990cf155cf526b1` (the old master deployment).
- **No promotion or production deploy occurred.**

**Mechanism caveat:** turning auto-assign off only prevents automatic promotion; it does not prevent Production-target deployment creation.

## 5. Neon identity (read-only probe)

| Field | Observed |
|---|---|
| Project | `noisy-voice-39538737` |
| Branch | `br-weathered-river-ayi29isd` |
| Database | `neondb` |
| Host | `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech` |
| PostgreSQL version | 180007 |
| `neon.branch_name` GUC | null (expected branch name: `production`) |

Project ID and branch ID were verified via the read-only probe. The expected branch name is `production`; the `neon.branch_name` GUC is null on this branch.

## 6. Production database state

Observed state (no application schema DDL/DML applied in this release work):

- 31 public tables.
- 339 scholarships.
- Six missing `scholarships` columns: `legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details`.
- Six missing feature tables: `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_supervisor_applicability`.
- Missing `professor_profiles.entity_type`.
- Missing D-012 partial index (`uq_saved_scholarships_user_scholarship_active`).
- Missing `uq_scholarships_legacy_id`.

## 7. Database roles and runtime credential

- Created least-privilege roles: `scholarzone_v17_ro` and `scholarzone_v17_backup`.
- Existing `scholarzone_readonly` remains overprivileged and unmodified.
- Runtime database credential is still `neondb_owner`.
- Least-privilege runtime credential cutover was **not performed**.

## 8. GitHub environment configuration (names only — no values)

- `production-readonly` has the 5 required names: `SCHOLARZONE_DATABASE_URL_RO`, `EXPECTED_NEON_PROJECT_ID`, `EXPECTED_NEON_BRANCH_ID`, `EXPECTED_NEON_BRANCH_NAME`, `EXPECTED_DATABASE_NAME`.
- `production-backup` has `SCHOLARZONE_DATABASE_URL_BACKUP`, the 5 expected identity names (`EXPECTED_NEON_PROJECT_ID`, `EXPECTED_NEON_BRANCH_ID`, `EXPECTED_NEON_BRANCH_NAME`, `EXPECTED_DATABASE_NAME`, `EXPECTED_DATABASE_HOST`), and the 4 GPG names (`GPG_PRIVATE_KEY`, `GPG_PUBLIC_KEY`, `GPG_RECIPIENT`, `GPG_EXPECTED_FINGERPRINT`). GPG fingerprint: `74EC73F13E9C7FD416F241C5F03516C5F3E35F01`.
- `production` has the 4 `EXPECTED_*` names: `EXPECTED_NEON_PROJECT_ID`, `EXPECTED_NEON_BRANCH_ID`, `EXPECTED_NEON_BRANCH_NAME`, `EXPECTED_DATABASE_NAME`. These were added during the production dry-run attempts.

Only names are recorded here; no secret values appear in this report.

## 9. Missing Gate 4 prerequisites (exact names)

Gate 4 has **not run**. Not configured in this environment:

- `NEON_API_KEY`
- `RESTORE_TEST_PGHOST`
- `RESTORE_TEST_PGPORT`
- `RESTORE_TEST_PGUSER`
- `RESTORE_TEST_PGPASSWORD`
- `DURABLE_STORAGE_PROVIDER`
- `DURABLE_STORAGE_BUCKET`
- `DURABLE_STORAGE_REGION`
- `DURABLE_STORAGE_CREDENTIAL`
- `DURABLE_STORAGE_CREDENTIAL_SECRET`
- Azure conditionals (only if Azure is chosen): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`

No S3 or Azure credentials are available in this environment, and no Neon API key is available. Neon PITR therefore remains **unverified**.

## 10. Gate status

| Gate / milestone | Status |
|---|---|
| Gate 4 (production backup & verification) | **NOT RUN.** No encrypted production backup, no remote checksum verification, no isolated restore evidence; PITR unverified. |
| Gate 2 / 3 / 5 / 6 full workflow runs | **Not executed on master.** |
| Production schema dry-run / D-012 production preflight | **NOT EXECUTED.** Attempts failed at database identity/host validation because the configured production/read-only URL host was `127.0.0.1`. |
| Migration dry-run / apply | **NOT performed; no migration applied.** |
| Production deployment promotion | **NOT performed.** |
| 13-check production smoke for the new release | **NOT run.** |
| PR merge | **Not merged.** PR #133 remains OPEN and DRAFT. |

## 11. Safety statement

- **NO PURGE** is active; no purge was run or approved.
- No scholarship rows were deleted.
- `backend/migrations/20261204_evidence_fk_set_null.sql` was **not applied**.
- No migration was applied.
- No force-push was performed.
- No direct commit to `master` was made.
- The worktree was clean before this report was added.
- No secret values are included in this report or in the refreshed `PR_BODY.md`.

## 12. Exact prerequisites to unblock the release

1. Owner-provided `NEON_API_KEY`.
2. Owner-provided durable S3 or Azure bucket and credentials (`DURABLE_STORAGE_*`, plus the Azure conditionals if Azure is selected).
3. An isolated restore target (or an isolated Postgres service) with `RESTORE_TEST_PG*` values.
4. A valid production/read-only database URL configured in the environments (the current values resolve to `127.0.0.1`) so the production schema dry-run and D-012 preflight can execute.
5. With those in place: run the production schema dry-run and D-012 preflight, run Gate 4 (encrypted production backup, remote checksum verification, isolated restore verification, PITR verification), then merge PR #133, apply the schema reconciliation migration, promote the deployment, and run the post-deploy smoke checks.

This release **cannot complete without these prerequisites**. No claim is made that the release can proceed without them.
