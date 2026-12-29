# Production Remaining Tasks Evidence (2026-12-29)

**Scope:** factual documentation/evidence report only. NO production DB access, NO deploy, NO purge executed.
**Workspace:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
**Branch:** `release/v17-final-production-readiness` (PR #133 -> `master`)
**PR:** https://github.com/gopal735/ScholarZone/pull/133

## Task 1 - CI GREEN (VERIFIED)

- Latest pushed CI-evidenced head: `8f72c4567370be88837096681fb1ba5c2f92ad24` ("docs: record fba202fc CI-green evidence for PR 133").
- Local `HEAD` = `origin/release/v17-final-production-readiness` = PR #133 `headRefOid` = `8f72c4567370be88837096681fb1ba5c2f92ad24` (verified).
- GitHub Actions runs for `8f72c456` (8/8 completed, all success):

| Workflow | Event | Run ID | Status | Conclusion | URL |
|---|---|---:|---|---|---|
| Zero-Paid Dependency Guard | pull_request | 52538392872 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538392872 |
| Minimal CI Test | pull_request | 52538392794 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538392794 |
| Test Workflow | pull_request | 52538392827 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538392827 |
| Catalogue Snapshot Generation | pull_request | 52538392666 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538392666 |
| ScholarZone CI | pull_request | 52538392700 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538392700 |
| Test Workflow | push | 52538386221 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538386221 |
| Minimal CI Test | push | 52538386211 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538386211 |
| ScholarZone CI | push | 52538386235 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52538386235 |

- Rerun note (observed): push ScholarZone CI run 52538386235 initially had a cancelled `Frontend E2E Smoke` job (timeout). Failed jobs were rerun with `gh run rerun 52538386235 --repo gopal735/ScholarZone --failed`; final run conclusion is `success`.
- `gh pr checks 133 --repo gopal735/ScholarZone` (verified 2026-12-29): 74 checks, 72 pass, 2 skipping (Netlify header/redirect rules), 0 fail, 0 pending/cancelled.

**Historical green evidence (same PR line):**
- `fba202fc919702c12091375fc70379a9c8c3bdf4` — 8/8 GitHub Actions runs completed success (PR body evidence).
- `37ba96e37cec556d9df052363f79819251394abd` — 8/8 GitHub Actions runs completed success.
- `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` — 8/8 GitHub Actions runs completed success (commit-status API also reported success contexts for Vercel/Netlify deploy preview at time of capture).
- `f29a7485ebd73cab4697d6ba1f4914b89d3e16b8` — 8/8 GitHub Actions runs completed success (prior captured head).

## Task 2 - PR release evidence published (VERIFIED for published state; refreshed after this push)

- PR #133 body was previously published with CI-evidenced head references (`b4e6e973` / `f29a7485` evidence chain).
- This session refreshes PR body to include `8f72c4567370be88837096681fb1ba5c2f92ad24` as latest fully green head (including run 52538386235 rerun note) after the docs commit is pushed.
- Verification method: `gh pr edit 133 --repo gopal735/ScholarZone --body-file PR_BODY.md` then `gh pr view 133 --repo gopal735/ScholarZone --json headRefOid,body,url,state`.

## Task 3 - Production DB read-only inventory (PARTIALLY VERIFIED via prior owner-approved read-only inventory; current-session apply/re-inventory BLOCKED)

> **Update 2026-12-29 (later session):** a prior owner-approved read-only production inventory (`SET TRANSACTION READ ONLY`) is captured in `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md` (see "Production read-only verification" section below). The facts confirm the missing-column/missing-table drift. This session still had **no production DB connection/credential**, so reconcile-migration apply, post-apply inventory, and role remediation were **not executed**.

**Required (owner-side, not executed):** production read-only inventory for `legacy_id`, D-012/index/duplicate state, Mentor/Study Planner & Supervisor schema/FK verification.

**Local/code evidence (available now):**
- `backend/app/models.py`: `Scholarship.legacy_id` defined as nullable unique/indexed legacy mapping and tombstone keeps legacy_id.
- `backend/migrate_schema.py`: enforces/validates `uq_scholarships_legacy_id` and `detect_duplicate_legacy_ids()` (blocks duplicate non-null legacy_id values before unique-index creation).
- `backend/scripts/db_state.py`: read-only duplicate/DB-state checks (incl. legacy_id duplicate checks).
- `backend/app/study_planner_readiness.py`: requires tables `study_plans` / `study_plan_tasks` and required columns including `scholarship_id` / `related_scholarship_id`.
- `backend/app/main.py`: production startup checks those study_planner tables/columns (fail-closed/readiness guard).
- `backend/app/supervisor_ddl.py` + `backend/app/schema_manifest.json`: supervisor table/DDL/schema manifest definitions.
- Gate 2/3 read-only inspection code/docs exist: `backend/app/services/purge_preflight/gate2_identity.py`, `backend/app/services/purge_preflight/gate3_dependencies.py`, `docs/operations/purge/GATE2_IDENTITY.md`, `docs/operations/purge/GATE3_DEPENDENCIES.md`.

**D-012 (factual):** `D-012` IS referenced in codebase/docs. Traceability: `docs/D001_D016_TRACEABILITY_MATRIX_V17.md` defines D-012 as V17 saved-shortlist active-row idempotency contract (partial unique index `uq_saved_scholarships_user_scholarship_active` on `saved_scholarships(user_id, scholarship_id) WHERE scholarship_id IS NOT NULL`, detached `scholarship_id IS NULL` history preserved, fail-closed duplicate guard). Artifacts: `backend/migrations/20261221_saved_shortlist_unique_active_d012.sql`, `backend/migrations/20261221_saved_shortlist_unique_active_d012_sqlite.sql`, `backend/scripts/d012_saved_shortlist_preflight.py`, model/database/test references. Closest production-read-only check for D-012 is the D-012 preflight script / migration validation (no auto-delete). Legacy_id unique-index/duplicate verification is separate (migrate_schema + db_state + Gate 2/3).

**Blocker:** no production read-only DB credential/endpoint available in workspace/session. Cannot run `backend/scripts/db_state.py` / Gate 2/3 / D-012 preflight against production without approved read-only access.

**OWNER ACTION:** provide read-only production DB access (or dispatch protected read-only workflow) and run read-only inventory: legacy_id uniqueness/duplicates, D-012 preflight/index/duplicate-group check, Mentor/Study Planner + Supervisor schema/FK verification, Gate 2/3 evidence capture.

## Task 4 - Real production backup & restore evidence (BLOCKED)

- Synthetic CI backup/restore drill exists and is green in ScholarZone CI runs (PG16/PG18). This is synthetic/disposable CI evidence, not real production backup evidence.
- Real production encrypted backup + isolated non-production restore evidence: **not present** in workspace/session.
- Evidence path/code exists: `.github/workflows/production-purge-preflight.yml` (Gate 4, `production-backup` env), `backend/app/services/purge_preflight/gate4_backup.py`, `docs/operations/purge/GATE4_BACKUP.md`, `docs/operations/purge/REQUIRED_GITHUB_CONFIGURATION.md`, `docs/operations/purge/recovery_procedure.md`.
- **Blocker:** missing/unknown production-backup environment/secrets and no approved execution.
- **Production backup observation (2026-12-29, from prior read-only inventory):** no automatic snapshot schedule; one manual snapshot timestamp `2026-10-10` created `2026-10-11`; Neon branch history retention 6 hours. Gate 4 remains **BLOCKED**; no backup/restore was created or executed in either session.

**OWNER ACTION:** configure `production-backup` env/secrets and run Gate 4 preflight; store/download evidence artifacts (encrypted backup, checksum/signature/fingerprint, restore-test pass, PITR/logical locator evidence as applicable).

## Task 5 - Production health & deployment problem resolution (PARTIALLY OBSERVED / BLOCKED for fix)

**Read-only probes (2026-12-29):**

| URL | HTTP | Content-Type | Observation |
|---|---:|---|---|
| `https://scholarzone-fwzj.vercel.app/` | 200 | `text/html; charset=utf-8` | Frontend HTML served. |
| `https://scholarzone-fwzj.vercel.app/health` | 200 | `text/html; charset=utf-8` | SPA fallback HTML (not API health JSON). |
| `https://scholarzone-fwzj.vercel.app/api/health` | 200 | `application/json` | `{"status":"ok","revision":"1217adfd66cf57b74a94edee8990cf155cf526b1"}` |
| `https://scholarzone-fwzj.vercel.app/api/scholarships/stats` | 200 | `application/json` | `{"total":333,"countries":45,"open":268,"closing_soon":9,"upcoming":54,"verified_active":306,"fully_funded":100,"with_image":313,"with_official_source":328}` |
| `https://scholarzone-fwzj.vercel.app/api/scholarships?limit=1&page=1` | 500 | `application/json` | Empty/500 response body (no detail payload captured). |
| `https://scholarzone-fwzj.vercel.app/api/scholarships/1` | 500 | `application/json` | Empty/500 response body (no detail payload captured). |

**Interpretation (factual, initial workspace-only probes):** deployed API is reachable and reports revision `1217adfd66cf57b74a94edee8990cf155cf526b1`. `/api/health` and `/api/scholarships/stats` return 200 JSON; list/detail scholarship endpoints return HTTP 500. Root cause was not diagnosable from workspace-only probes.

**Root cause confirmed (2026-12-29, read-only Vercel log inspection):** recent production logs show `psycopg.errors.UndefinedColumn: column scholarships.legacy_id does not exist` for `GET /api/scholarships` and `GET /api/scholarships/1`, confirming the missing-column root cause. `GET /api/scholarships/stats` (aggregate) and `/api/health` remain 200. See `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`.

**Verification of deployed state (read-only):** Vercel project `scholarzone-fwzj` (`prj_NLC71y3rKRIOduTla785AzEOEFL5`, scope `gopal735s-projects`); current production deployment `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp` (READY, target production, created `2026-12-24T09:12:22Z`, URL `scholarzone-fwzj-qmw0842w7-gopal735s-projects.vercel.app`, alias `scholarzone-fwzj.vercel.app`). Deployed commit is `1217adfd66cf57b74a94edee8990cf155cf526b1` (older master commit), NOT PR #133 head `143745fc...`; deployment metadata `gitDirty=1`. The fix/deploy remains owner-gated.

**Blocker for remediation:** no production DB connection/credential in this session (cannot apply migration/run preflight), and no authorized deploy/merge; production env-pull returned `[SENSITIVE]` placeholders only.

**OWNER ACTION:** inspect Vercel function logs for list/detail 500; verify production DB env/`sslmode` (`verify-full`/`verify-ca` as code expects), DB connectivity/schema readiness, deploy currently approved revision after evidence gates, and run deploy verification workflow.

## Task 6 - Purge readiness (BLOCKED - owner approval + gates evidence required)

- Gates 1-7 code/docs exist in repo. Gate 1/2 integration tests run in CI (disposable PG) as part of ScholarZone CI; this is not production preflight evidence.
- Full production preflight (Gates 2-6 with production-readonly/backup evidence, Gate 7 safety, manifest/provenance) is **not executed** here.
- Mandatory blockers: owner approval missing; production-readonly/backup envs + secrets not confirmed; real backup/restore evidence missing; production DB inventory not completed; current purge scope must be re-confirmed (manifest is fixed to historical 34 IDs in code; do not assume scope).
- **Purge-evidence relations observation (2026-12-29, prior read-only inventory):** relation names `scholarship_evidence`, `scholarship_evidence_archive`, `scholarships_evidence`, `evidence_registry` are absent in the non-system schema. Gate 6 remains **BLOCKED**; **NO PURGE**; no deletion.

**NO PURGE EXECUTED.** No production data was modified.

**OWNER ACTION:** obtain explicit owner approval; configure/confirm required envs/secrets; run `production-purge-preflight.yml` / PR107 preflight path as applicable; review gate results/artifacts before any destructive action.

## Production read-only verification (2026-12-29, later session)

**Scope:** read-only verification only. No production DB mutation, no deploy, no migration apply, no role change, no purge. Full details: `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`.

### A. Vercel production deployment verification (VERIFIED, read-only)

| Item | Observation |
|---|---|
| Project | `scholarzone-fwzj` (`prj_NLC71y3rKRIOduTla785AzEOEFL5`, scope `gopal735s-projects`) |
| Current production deployment | `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp` |
| Deployment URL | `scholarzone-fwzj-qmw0842w7-gopal735s-projects.vercel.app` |
| Alias | `scholarzone-fwzj.vercel.app` |
| State / target | `READY` / production |
| Created | `2026-12-24T09:12:22Z` |
| Deployed commit | `1217adfd66cf57b74a94edee8990cf155cf526b1` (older master commit) — **NOT** PR #133 head `143745fc...` |
| Deployment metadata | `gitDirty=1` |

Read-only HTTP probes against the alias:

| Endpoint | HTTP | Observation |
|---|---:|---|
| `/api/health` | 200 | revision `1217adfd66cf57b74a94edee8990cf155cf526b1` |
| `/api/scholarships/stats` | 200 | total `333` |
| `/api/scholarships?limit=1&page=1` | 500 | matches missing-column error in logs |
| `/api/scholarships/1` | 500 | matches missing-column error in logs |
| `/api/v2/countries` | 200 | count `37` |

**Vercel log confirmation:** recent production logs show `psycopg.errors.UndefinedColumn: column scholarships.legacy_id does not exist` for `GET /api/scholarships` and `GET /api/scholarships/1`. This directly confirms the missing-column root cause.

**Production env observation:** production env contains `DATABASE_URL` and `SCHOLARZONE_DATABASE_URL`, but Vercel CLI returned `[SENSITIVE]` placeholders. Hostname/database/Neon endpoint/branch identity is **not verifiable** via authorized env-pull. No secrets printed.

### B. Prior read-only production inventory (owner-approved, `SET TRANSACTION READ ONLY`)

| Area | Observation |
|---|---|
| Neon target | Project ScholarZone, branch `production`, database `neondb`, PostgreSQL 18 |
| Public schema | 31 public tables |
| Scholarship records | 339 |
| `scholarships` columns | 62 in DB vs 68 in ORM |
| Missing columns (6) | `legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details` |
| Missing index | `uq_scholarships_legacy_id` absent |
| Missing tables (6) | `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages` (planner/mentor, 4); `official_contacts`, `scholarship_supervisor_applicability` (supervisor, 2) |

Supervisor existing counts:

| Table | Rows |
|---|---:|
| `professor_profiles` | 0 |
| `scholarship_professor_links` | 0 |
| `supervisor_source_evidence` | 0 |
| `scholarship_supervisor_coverage` | 0 |
| `contact_templates` | 3 |
| `professor_outreach_records` | 0 |
| `image_reviews` | 1 |

D-012 state:

| Check | Observation |
|---|---|
| Expected partial index `uq_saved_scholarships_user_scholarship_active` | Missing |
| Old `uq_saved_scholarships_user_scholarship` | Present |
| `saved_scholarships.scholarship_id` | `NOT NULL` |
| `scholarship_title_snapshot` | Missing |
| `application_records.scholarship_id` | `NOT NULL` |
| `professor_outreach_records.scholarship_id` | `NOT NULL` |
| Saved rows | 3 |
| Active duplicate groups | 0 |
| Detached NULL rows | 0 |

Role posture: `scholarzone_readonly` has `CREATEROLE`/`CREATEDB`/`REPLICATION`/`BYPASSRLS` true and database `CREATE` true — **not least-privilege**.

Backup posture: no automatic snapshot schedule; one manual snapshot timestamp `2026-10-10` created `2026-10-11`; branch history retention 6 hours; Gate 4 **BLOCKED**; no backup/restore created.

Purge evidence: relation names `scholarship_evidence`, `scholarship_evidence_archive`, `scholarships_evidence`, `evidence_registry` absent in non-system schema; Gate 6 **BLOCKED**; **NO PURGE**; no deletion.

## Local schema reconciliation & role remediation artifacts (uncommitted at time of writing)

| Artifact | Purpose | Status |
|---|---|---|
| `backend/migrations/20261229_schema_reconciliation_production.sql` / `_sqlite.sql` | Idempotent, fail-closed reconciliation: 6 scholarship columns + canonical unique index, 6 feature tables, D-012 snapshot/nullable/obsolete-index/partial-index repair with duplicate-active preflight; **no row deletion/merge** | Added locally, **not applied to production** |
| `backend/migrate_schema.py` | Plans/validates D-012 objects and snapshot | Updated locally |
| `backend/app/database.py` | Canonical legacy index | Updated locally |
| `backend/app/models.py` | Constraint naming / table args fix | Updated locally |
| `backend/app/supervisor_ddl.py` | Naming consistency | Updated locally |
| `backend/schema_manifest.json` | Expanded manifest + nullable corrections | Updated locally |
| `backend/scripts/remediate_readonly_role.sql` + `docs/operations/production/LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md` | Least-privilege role remediation (owner-run) | Added locally, **not applied** |

New/extended tests: `test_schema_manifest.py`, `test_schema_reconciliation_migration.py`, `test_detached_history_schema.py`, `test_supervisor_applicability_ddl.py`, `test_readonly_role_remediation_artifact.py`, plus extensions to D-012 and mentor tests.

Local test results: **73 passed, 3 skipped** (initial schema/migrate/D-012 run); **27 passed, 2 skipped** (additional targeted run); role artifact test **4 passed**. PostgreSQL disposable tests skipped where `psql` / `TEST_POSTGRESQL_URL` absent.

## Remaining blocked / owner actions (updated 2026-12-29)

- No production DB connection/credential in this session: cannot apply migration, verify Neon branch identity, rotate role, backup/restore, run production preflight, or deploy.
- Migration apply requires backup/restore evidence + explicit owner approval; **do not claim it is done**.
- PR #133 is draft; deployed commit is still old `1217adfd`; no merge/release performed.
- Gate 6 NO PURGE decision pending.
- Local schema/role changes are uncommitted (no commit/push performed).

## Execution-ready artifacts added (local, docs-only)

- `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md` — owner-run packet for Tasks 3-6 (no prod access).
- `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md` — read-only verification findings (sections A/B + log confirmation).
- `docs/operations/production/LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md` — owner-run least-privilege role remediation runbook (not applied).
- `docs/operations/production/templates/TASK3_PRODUCTION_DB_READONLY_INVENTORY_TEMPLATE.md`
- `docs/operations/production/templates/TASK4_BACKUP_RESTORE_EVIDENCE_TEMPLATE.md`
- `docs/operations/production/templates/TASK5_DEPLOY_HEALTH_VERIFICATION_TEMPLATE.md`
- `docs/operations/production/templates/TASK6_PURGE_READINESS_DECISION_RECORD.md`

## Commands / evidence used (no secrets)

```text
git -C ".../ScholarZone-v17-final-release" status --short --branch
git -C ".../ScholarZone-v17-final-release" log --oneline -5
git -C ".../ScholarZone-v17-final-release" rev-parse HEAD
gh pr view 133 --repo gopal735/ScholarZone --json number,headRefOid,body,url,state
gh pr checks 133 --repo gopal735/ScholarZone --json name,bucket,state,link
gh run list --repo gopal735/ScholarZone --commit 8f72c4567370be88837096681fb1ba5c2f92ad24 --limit 20 --json databaseId,name,status,conclusion,event,url
gh run rerun 52538386235 --repo gopal735/ScholarZone --failed  (observed; reran cancelled Frontend E2E Smoke job)
Read-only HTTP probes (2026-12-29): /, /health, /api/health, /api/scholarships/stats, /api/scholarships?limit=1&page=1, /api/scholarships/1
Code inspection (rg/Get-Content): manifest.py, d012_saved_shortlist_preflight.py, migrate_schema.py, db_state.py, purge readiness docs
```

## Safety statement

- No production DB credentials used.
- No production DB queries executed.
- No deploy, migration, backup restore, or purge executed.
- No secrets printed.
