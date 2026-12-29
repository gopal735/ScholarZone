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

## Task 3 - Production DB read-only inventory (BLOCKED - no production RO DB access in session)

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

**Interpretation (factual):** deployed API is reachable and reports revision `1217adfd66cf57b74a94edee8990cf155cf526b1`. `/api/health` and `/api/scholarships/stats` return 200 JSON; list/detail scholarship endpoints return HTTP 500. Root cause not diagnosable from workspace-only probes.

**Blocker:** no Vercel/deploy credentials, no production runtime logs/env access, no production DB access.

**OWNER ACTION:** inspect Vercel function logs for list/detail 500; verify production DB env/`sslmode` (`verify-full`/`verify-ca` as code expects), DB connectivity/schema readiness, deploy currently approved revision after evidence gates, and run deploy verification workflow.

## Task 6 - Purge readiness (BLOCKED - owner approval + gates evidence required)

- Gates 1-7 code/docs exist in repo. Gate 1/2 integration tests run in CI (disposable PG) as part of ScholarZone CI; this is not production preflight evidence.
- Full production preflight (Gates 2-6 with production-readonly/backup evidence, Gate 7 safety, manifest/provenance) is **not executed** here.
- Mandatory blockers: owner approval missing; production-readonly/backup envs + secrets not confirmed; real backup/restore evidence missing; production DB inventory not completed; current purge scope must be re-confirmed (manifest is fixed to historical 34 IDs in code; do not assume scope).

**NO PURGE EXECUTED.** No production data was modified.

**OWNER ACTION:** obtain explicit owner approval; configure/confirm required envs/secrets; run `production-purge-preflight.yml` / PR107 preflight path as applicable; review gate results/artifacts before any destructive action.

## Execution-ready artifacts added (local, docs-only)

- `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md` — owner-run packet for Tasks 3-6 (no prod access).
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
