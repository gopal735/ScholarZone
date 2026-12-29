# Production Remaining Tasks Evidence (2026-12-29)

**Scope:** factual documentation/evidence report only. NO production DB access, NO deploy, NO purge executed.
**Workspace:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
**Branch:** `release/v17-final-production-readiness` (PR #133 -> `master`)
**Local HEAD at evidence capture:** `f29a7485ebd73cab4697d6ba1f4914b89d3e16b8` ("docs: record final PR 133 publication head SHA")
**Remote/PR head (verified):** `origin/release/v17-final-production-readiness` = PR #133 `headRefOid` = `f29a7485ebd73cab4697d6ba1f4914b89d3e16b8` (same as local HEAD).

## Task 1 - CI GREEN (VERIFIED)

- CI-evidenced code/docs-refresh commit: `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` ("docs: refresh PR 133 release evidence status", PR 133, `release/v17-final-production-readiness`).
- GitHub Actions runs for `b4e6e973` (8/8 completed, all success; no non-success/non-completed runs in this set):

| Workflow | Event | Run ID | Status | Conclusion | URL |
|---|---|---:|---|---|---|
| ScholarZone CI | push | 51736485302 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736485302 |
| ScholarZone CI | pull_request | 51736492438 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736492438 |
| Catalogue Snapshot Generation | pull_request | 51736492502 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736492502 |
| Zero-Paid Dependency Guard | pull_request | 51736492505 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736492505 |
| Test Workflow | push | 51736485475 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736485475 |
| Test Workflow | pull_request | 51736492566 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736492566 |
| Minimal CI Test | push | 51736485373 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736485373 |
| Minimal CI Test | pull_request | 51736492568 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/51736492568 |

- Commit status API (`gh api repos/gopal735/ScholarZone/commits/b4e6e97368d8834c0c6a2e6ef8926dc088b803cb/status`): `state=success`, `total_count=2`; contexts: `Vercel` = success ("Deployment has completed"), `netlify/schollarzone/deploy-preview` = success ("Deploy Preview canceled.").

**Latest PR head CI (verified 2026-12-29):** `f29a7485ebd73cab4697d6ba1f4914b89d3e16b8` (current PR #133 head, same as local HEAD) has 8/8 GitHub Actions runs completed/success (no in-progress, no failed):

| Workflow | Event | Run ID | Status | Conclusion | URL |
|---|---|---:|---|---|---|
| ScholarZone CI | pull_request | 52520426192 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520426192 |
| Catalogue Snapshot Generation | pull_request | 52520426505 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520426505 |
| Test Workflow | pull_request | 52520426332 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520426332 |
| Minimal CI Test | pull_request | 52520426382 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520426382 |
| Zero-Paid Dependency Guard | pull_request | 52520426244 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520426244 |
| ScholarZone CI | push | 52520413197 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520413197 |
| Test Workflow | push | 52520413212 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520413212 |
| Minimal CI Test | push | 52520413304 | completed | success | https://github.com/gopal735/ScholarZone/actions/runs/52520413304 |

- `gh pr checks 133 --repo gopal735/ScholarZone`: all reported checks pass (includes ScholarZone CI jobs, Gate 1/2 PG16/PG18, build/smoke, frontend lint/tests/E2E, backup/restore drills PG16/PG18, Vercel, Netlify preview canceled/skipped headers). No failing/pending checks observed.

## Task 2 - PR release evidence published

- `PR_BODY.md` updated and committed in chain: `0dfaa64a46cd4cfdef6796565ddbc5c1c8367159` ("docs: publish PR 133 CI-green release evidence", PR_BODY.md) and follow-up docs-only commits `f6eba1cf` / `f29a7485` on same PR branch.
- Pushed to `origin/release/v17-final-production-readiness`: verified (`git ls-remote` shows `f29a7485ebd73cab4697d6ba1f4914b89d3e16b8`).
- PR #133 body publication check (`gh pr view 133 --repo gopal735/ScholarZone --json number,headRefOid,body`): PR exists, headRefOid=`f29a7485ebd73cab4697d6ba1f4914b89d3e16b8` (same as local HEAD), body contains `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` = YES. **Actual result:** PR body IS published on PR #133 and references current head `f29a7485` with CI evidence anchored to `b4e6e973`. No publish failure.

## Task 3 - Production DB read-only inventory (BLOCKED - no production RO DB access in session)

**Required (owner-side, not executed):** production read-only inventory for `legacy_id`, D-012/index/duplicate state, Mentor/Study Planner & Supervisor schema/FK verification.

**Local/code evidence (available now):**
- `backend/app/models.py`: `Scholarship.legacy_id` defined as nullable unique/indexed legacy mapping (`legacy_id`, line ~25) and tombstone keeps legacy_id.
- `backend/migrate_schema.py`: enforces/validates `uq_scholarships_legacy_id` and `detect_duplicate_legacy_ids()` (blocks duplicate non-null legacy_id values before unique-index creation; read-only duplicate detection helpers present).
- `backend/scripts/db_state.py`: read-only duplicate/DB-state checks (incl. legacy_id duplicate checks).
- `backend/app/study_planner_readiness.py`: requires tables `study_plans` / `study_plan_tasks` and required columns including `scholarship_id` / `related_scholarship_id`.
- `backend/app/main.py`: production startup checks those study_planner tables/columns (fail-closed/readiness guard).
- `backend/app/supervisor_ddl.py` + `backend/app/schema_manifest.json`: supervisor table/DDL/schema manifest definitions.
- Gate 2/3 read-only inspection code/docs exist: `backend/app/services/purge_preflight/gate2_identity.py`, `backend/app/services/purge_preflight/gate3_dependencies.py`, `docs/operations/purge/GATE2_IDENTITY.md`, `docs/operations/purge/GATE3_DEPENDENCIES.md`.

**D-012 (factual):** `D-012` IS referenced in codebase/docs (not absent). Evidence: `docs/D001_D016_TRACEABILITY_MATRIX_V17.md` defines D-012 as V17 saved-shortlist active-row idempotency contract (partial unique index `uq_saved_scholarships_user_scholarship_active` on `saved_scholarships(user_id, scholarship_id) WHERE scholarship_id IS NOT NULL`, detached `scholarship_id IS NULL` history preserved, fail-closed duplicate guard). Artifacts: `backend/migrations/20261221_saved_shortlist_unique_active_d012.sql`, `backend/migrations/20261221_saved_shortlist_unique_active_d012_sqlite.sql`, `backend/scripts/d012_saved_shortlist_preflight.py`, model/database/test references. Closest production-read-only check for D-012 is the D-012 preflight script / migration validation (no auto-delete). Legacy_id unique-index/duplicate verification is separate (migrate_schema + db_state + Gate 2/3).

**Blocker:** no production read-only DB credential/endpoint available in workspace/session; GitHub environment/secret presence not confirmable here (gh secret/env commands permission-limited; not attempted against secrets). Cannot run `backend/scripts/db_state.py` / Gate 2/3 / D-012 preflight against production without `SCHOLARZONE_DATABASE_URL_RO` (or approved production-readonly env). 

**OWNER ACTION:** provide read-only production DB access (or dispatch protected read-only workflow) and run read-only inventory: legacy_id uniqueness/duplicates, D-012 preflight/index/duplicate-group check, Mentor/Study Planner + Supervisor schema/FK verification, Gate 2/3 evidence capture.

## Task 4 - Real production backup & restore evidence (BLOCKED)

- Synthetic CI backup/restore drill exists and is green for `b4e6e973` / PR CI context (PG16/PG18 backup/restore drill jobs visible in ScholarZone CI runs). This is synthetic/disposable CI evidence, not real production backup evidence.
- Real production encrypted backup + isolated non-production restore evidence: **not present** in workspace/session.
- Evidence path/code exists: `.github/workflows/production-purge-preflight.yml` (Gate 4, `production-backup` env), `backend/app/services/purge_preflight/gate4_backup.py`, `docs/operations/purge/GATE4_BACKUP.md`, `docs/operations/purge/REQUIRED_GITHUB_CONFIGURATION.md`, `docs/operations/purge/recovery_procedure.md`; migration workflow expects backup/restore-test evidence.
- **Blocker:** missing/unknown production-backup environment/secrets (DB backup URL, GPG recipient/fingerprint/key, durable storage creds, restore-test PG creds, Neon API/PITR verification) and no approved execution.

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

**Interpretation (factual):** deployed API is reachable and reports revision `1217adfd66cf57b74a94edee8990cf155cf526b1`. `/api/health` and `/api/scholarships/stats` return 200 JSON; list/detail scholarship endpoints return HTTP 500. This differs from older README note (stale revision `f085b718...`, stats 500) but confirms an active production issue on list/detail endpoints. Root cause not diagnosable from workspace-only probes.

**Blocker:** no Vercel/deploy credentials, no production runtime logs/env access, no production DB access.

**OWNER ACTION:** inspect Vercel function logs for list/detail 500; verify production DB env/`sslmode` (`verify-full`/`verify-ca` as code expects), DB connectivity/schema readiness, deploy currently approved revision after evidence gates, and run deploy verification workflow.

## Task 6 - Purge readiness (BLOCKED - owner approval + gates evidence required)

- Gates 1-7 code/docs exist in repo. Gate 1/2 integration tests run in CI (disposable PG) as part of ScholarZone CI; this is not production preflight evidence.
- Full production preflight (Gates 2-6 with production-readonly/backup evidence, Gate 7 safety, manifest/provenance) is **not executed** here.
- Mandatory blockers: owner approval missing; production-readonly/backup envs + secrets not confirmed; real backup/restore evidence missing; production DB inventory not completed; current purge scope must be re-confirmed (manifest is fixed to historical 34 IDs in code; do not assume scope).

**NO PURGE EXECUTED.** No production data was modified.

**OWNER ACTION:** obtain explicit owner approval; configure/confirm required envs/secrets; run `production-purge-preflight.yml` / PR107 preflight path as applicable; review gate results/artifacts before any destructive action.

## Commands / evidence used (no secrets)

```text
git -C ".../ScholarZone-v17-final-release" status --short
git -C ".../ScholarZone-v17-final-release" log --oneline -5
git -C ".../ScholarZone-v17-final-release" branch --show-current
git -C ".../ScholarZone-v17-final-release" rev-parse HEAD
git -C ".../ScholarZone-v17-final-release" ls-remote --heads origin release/v17-final-production-readiness
gh pr view 133 --repo gopal735/ScholarZone --json number,title,headRefOid,body,...
gh pr checks 133 --repo gopal735/ScholarZone
gh run list --repo gopal735/ScholarZone --commit f29a7485ebd73cab4697d6ba1f4914b89d3e16b8 --limit 20 --json databaseId,headSha,name,status,conclusion,event,url
gh run view 51736485302 --repo gopal735/ScholarZone --json ... (b4e6e973 evidence context)
gh api repos/gopal735/ScholarZone/commits/b4e6e97368d8834c0c6a2e6ef8926dc088b803cb/status
Read-only HTTP probes (Invoke-WebRequest): /, /health, /api/health, /api/scholarships/stats, /api/scholarships?limit=1&page=1, /api/scholarships/1
Code inspection (rg/Select-String/Get-Content): backend/app/models.py, backend/migrate_schema.py, backend/app/study_planner_readiness.py, backend/app/main.py, docs/D001_D016_TRACEABILITY_MATRIX_V17.md, D-012 migration/preflight files
```

## Safety statement

- No production DB credentials used.
- No production DB queries executed.
- No deploy, migration, backup restore, or purge executed.
- No secrets printed.
