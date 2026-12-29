# Production Tasks 3-6 Execution Packet (Owner-Run, Read-Only Where Applicable)

- Date: 2026-12-29
- PR: #133 `release/v17-final-production-readiness` -> `master` (https://github.com/gopal735/ScholarZone/pull/133)
- Repo: `gopal735/ScholarZone`
- Workspace evidence source: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- Status: **NO PROD DB / NO DEPLOY / NO PURGE EXECUTED**

## Safety / Redaction Rules

- Redact all secrets, DSNs, tokens, passwords, private keys, and credential-bearing URLs.
- Production access is NOT available in this session. No production DB query/mutation, no deploy, no purge, no migration apply, no secret/config changes were performed.
- D-012 duplicates are **manual review only**. **NO auto-delete**.
- Forbidden migration (do not run as remediation): `backend/migrations/20261204_evidence_fk_set_null.sql`.
- Purge execution is **NOT authorized** by this packet.

## Baseline (Verified CI Evidence)

Historical green heads (same PR line):
- `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` — 8/8 GitHub Actions runs success (recorded in `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md`).
- `37ba96e37cec556d9df052363f79819251394abd` — 8/8 GitHub Actions runs success (recorded in `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md` / PR body history).
- `fba202fc919702c12091375fc70379a9c8c3bdf4` — 8/8 GitHub Actions runs success (recorded in PR body history).

Latest CI-evidenced head (verified 2026-12-29): `8f72c4567370be88837096681fb1ba5c2f92ad24` ("docs: record fba202fc CI-green evidence for PR 133"), pushed, matches PR #133 `headRefOid`.

`gh run list --repo gopal735/ScholarZone --commit 8f72c4567370be88837096681fb1ba5c2f92ad24 --limit 20 --json databaseId,name,status,conclusion,event,url`:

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

Rerun note (observed): push ScholarZone CI run 52538386235 initially had a cancelled `Frontend E2E Smoke` job (timeout). Owner/operator reran failed jobs with `gh run rerun 52538386235 --repo gopal735/ScholarZone --failed`; final run conclusion is `success` (https://github.com/gopal735/ScholarZone/actions/runs/52538386235).

PR checks (verified 2026-12-29, `gh pr checks 133 --repo gopal735/ScholarZone`): 74 checks total, 72 pass, 2 skipping (Netlify header/redirect rules), 0 fail, 0 pending/cancelled.

## Live Production Read-Only Probe (Observed 2026-12-29, no fix attempted)

| URL | HTTP | Observed |
|---|---:|---|
| `https://scholarzone-fwzj.vercel.app/api/health` | 200 | `{"status":"ok","revision":"1217adfd66cf57b74a94edee8990cf155cf526b1"}` |
| `https://scholarzone-fwzj.vercel.app/api/scholarships/stats` | 200 | JSON totals returned (200) |
| `https://scholarzone-fwzj.vercel.app/api/scholarships?limit=1&page=1` | 500 | Server error |
| `https://scholarzone-fwzj.vercel.app/api/scholarships/1` | 500 | Server error |
| `https://scholarzone-fwzj.vercel.app/health` | 200 | SPA HTML (not API health JSON) |

Interpretation (factual): API is reachable and reports revision `1217adfd66cf57b74a94edee8990cf155cf526b1`; stats aggregate works but list/detail return 500. Root cause not diagnosed here (no logs/DB/deploy access).

## Current status (2026-12-29, later session)

- **Production read-only verification:** documented in `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md` and `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md`. Vercel production logs confirm `UndefinedColumn: column scholarships.legacy_id does not exist` for list/detail 500s. Deployed commit remains old `1217adfd` (`gitDirty=1`), not PR #133 head `143745fc...`.
- **Prior owner-approved read-only DB inventory:** records schema drift (6 missing `scholarships` columns, 6 missing tables, D-012 partial index missing, NOT NULL columns, non-least-privilege `scholarzone_readonly`, no automatic snapshot schedule, Gate 4/Gate 6 blocked).
- **Local reconciliation artifacts (not applied):** `backend/migrations/20261229_schema_reconciliation_production.sql` (+ `_sqlite.sql`), updated `backend/migrate_schema.py` / `backend/app/database.py` / `models.py` / `supervisor_ddl.py` / `schema_manifest.json`.
- **Role remediation artifact (owner-run, not applied):** `backend/scripts/remediate_readonly_role.sql` + `docs/operations/production/LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md`.
- **Still blocked:** Tasks 3 (apply/re-verify), 4, 5, 6 remain owner-gated; no production DB access, migration apply, deploy, role change, backup/restore, or purge was performed.

## Task 3 — Production DB Read-Only Inventory (OWNER-ONLY, BLOCKED)

**Goal:** collect read-only evidence for legacy_id, D-012/index/duplicates, and Mentor / Study Planner / Supervisor schema/FK readiness.

**Hard limits:** read-only only. No writes, no migration apply, no delete, no purge, no secret changes. Stop on D-012 duplicates (manual review only).

### Preconditions
- Approved read-only production DB access (or approved protected workflow environment with `SCHOLARZONE_DATABASE_URL_RO` / expected identity secrets configured per `docs/operations/purge/REQUIRED_GITHUB_CONFIGURATION.md`).
- Confirm identity fields match expected Neon project/branch/db/host before running any inspection.
- Use redacted output only (names/presence/counts/hashes/IDs as appropriate; no DSN/password/token).

### Commands / checks (owner-run)
1. Env/config presence only (no values): `python backend/scripts/env_config_check.py`
2. Read-only DB state (rolls back): `python backend/scripts/db_state.py`
3. D-012 preflight (read-only; exit 0 clear / 1 blocking duplicates / 2 error): `python backend/scripts/d012_saved_shortlist_preflight.py --json`
4. Migration validation (no apply): `python backend/migrate_schema.py --validate-only --report` and `python backend/migrate_schema.py --dry-run --report` (NO `--apply`; production dry-run requires `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` and `SCHOLARZONE_EXPECTED_DB_HOST`; duplicate legacy_id blocks).
5. Reconciliation migration review (not applied): `backend/migrations/20261229_schema_reconciliation_production.sql` — idempotent, fail-closed reconciliation for 6 scholarship columns + canonical unique index, 6 feature tables, D-012 snapshot/nullable/obsolete-index/partial-index repair with duplicate-active preflight; **no row deletion/merge**. Apply only after backup/restore evidence + explicit owner approval per runbook section 7.
6. Limited workflow option (db_state/d012/env_config_check only): `.github/workflows/db-state-check.yml`.

### SQL/read checks (redacted evidence)
- `scholarships.legacy_id` column exists; `uq_scholarships_legacy_id` index exists; duplicate non-null legacy_id groups = 0.
- D-012 partial unique index `uq_saved_scholarships_user_scholarship_active` on `saved_scholarships(user_id, scholarship_id) WHERE scholarship_id IS NOT NULL` exists/unique/partial as expected; non-NULL duplicate groups = 0; detached NULL `scholarship_id` history count recorded (informational, preserved).
- Mentor tables/columns present per readiness: `mentor_conversations`, `mentor_messages`, `discovery_payload` (and other required columns per migration/schema manifest/readiness code).
- Study Planner: `study_plans`, `study_plan_tasks` tables/required columns/indexes present; `scholarship_id` / `related_scholarship_id` columns present as required by `backend/app/study_planner_readiness.py`.
- Supervisor tables/FKs present per `backend/app/supervisor_ddl.py`, `backend/app/schema_manifest.json`, and Gate 3 dependency expectations.

### Evidence to capture
- Command/run ID/URL, UTC timestamp, operator, redacted target identity (project/branch/db/host names only), exit codes, and JSON/report artifacts.
- For D-012: group_count/excess_rows and whether index present/unique/partial. If duplicates exist: STOP and escalate for manual review; do not delete.

## Task 4 — Real Production Backup & Restore Evidence (OWNER-ONLY, BLOCKED)

**Goal:** obtain real encrypted production backup + isolated non-production restore evidence (not synthetic CI drill).

**Hard limits:** no production data mutation/purge. Restore target must be isolated non-production and identity-verified.

### Preconditions
- `production-backup` environment configured per `docs/operations/purge/REQUIRED_GITHUB_CONFIGURATION.md` (GPG recipient/fingerprint/key material, durable storage, restore-test PG creds, expected Neon identity, optional NEON_API_KEY for PITR verification).
- `production-readonly` / expected identity values configured as required by workflow.

### Execution path
- Run `.github/workflows/production-purge-preflight.yml` Gate 4 path (or PR107 preflight path as applicable) with approved inputs.
- Synthetic CI disposable drills (ScholarZone CI backup/restore drill jobs) are useful regression evidence but **NOT sufficient** for Task 4.

### Required evidence
- Workflow run URL/ID, SHA/ref, environment, UTC timestamps.
- Backup artifact ref/object key (redacted), SHA-256 checksum, GPG recipient + fingerprint verified.
- Restore target non-prod identity redacted proof (project/branch/db/host class), restore_test_passed=true.
- Schema/row/target verification, FK/migration/readiness verification as emitted.
- PITR status/source (authoritative when NEON_API_KEY available; otherwise UNVERIFIED is not sufficient for final readiness).
- Durable storage write/read proof and retention note.

## Task 5 — Production Health & Deployment Resolution (OWNER-ONLY, BLOCKED)

**Observed symptom (2026-12-29):** `/api/health` 200 revision `1217adfd66cf57b74a94edee8990cf155cf526b1`; `/api/scholarships/stats` 200; `/api/scholarships?limit=1&page=1` 500; `/api/scholarships/1` 500.

### Triage checklist (owner-run)
1. Confirm deployed revision via `/api/health` and Vercel deployment record; compare to approved release SHA.
2. Inspect Vercel function logs for list/detail 500 stack traces (redact secrets).
3. Confirm DB env/SSL policy (`sslmode` verify-full/verify-ca as expected by code) and DB connectivity from deployed runtime.
4. Run Task 3 read-only inventory for schema drift. Focus: `legacy_id` column/index and migration-added columns; missing columns can cause full-row ORM selects (list/detail) to fail while aggregate stats query still succeeds.
5. If schema drift confirmed: follow `docs/V17_PRODUCTION_MIGRATION_AND_DEPLOY_RUNBOOK.md` / migration runbook with backup/restore evidence and explicit owner approval. Use the reviewed reconciliation migration `backend/migrations/20261229_schema_reconciliation_production.sql` (idempotent, fail-closed; no row deletion/merge) per runbook section 7. Do not use forbidden migration.
6. Verify with `.github/workflows/deploy.yml` smoke checks / read-only probes after approved fix.

### Acceptance criteria
- `/api/scholarships?limit=1&page=1` and `/api/scholarships/{id}` return 200 JSON (or documented expected non-500 behavior).
- `/api/health` and `/api/scholarships/stats` remain healthy.
- Deployed revision matches approved SHA; deploy workflow evidence captured.
- No secrets exposed; no unauthorized purge/migration.

## Task 6 — Purge Readiness / Decision Record (OWNER-ONLY, BLOCKED)

**Hard blockers (all required before any purge execution):**
- Explicit owner approval recorded.
- Tasks 3 and 4 evidence complete and reviewed.
- Production RO/backup envs + secrets confirmed (names/presence only in evidence).
- Scope re-confirmed.
- No active incident / restore confidence acceptable.

### Scope confirmation (must be explicit)
- Fixed 34-ID manifest: `backend/app/services/purge_preflight/manifest.py` (`CANONICAL_TARGET_IDS`, 34 IDs). Treat as reference/contract only; Gate 5 must compare actual live data.
- PR107 dynamic closed-deletion manifest/workflow: `.github/workflows/closed-scholarship-purge-preflight.yml` / `.github/workflows/closed-scholarship-purge-execute.yml` and `docs/operations/purge/`.
- Do not assume scope. Owner must state which scope applies (if any).

### Allowed / not allowed
- Preflight workflows may run only with configured protected environments and approvals.
- **Purge execution NOT authorized.** No `closed-scholarship-purge-execute.yml` run, no production delete/truncate/update.

## Artifact Capture Index

| Task | Artifact | Location / URL | Status |
|---|---|---|---|
| 1 | 8f72c456 CI runs + PR checks | This packet / PR body | Captured (green) |
| 2 | PR #133 release evidence body | https://github.com/gopal735/ScholarZone/pull/133 | To publish after docs commit |
| 3 | Prod DB read-only inventory | `docs/operations/production/templates/TASK3_PRODUCTION_DB_READONLY_INVENTORY_TEMPLATE.md` (to fill) | BLOCKED |
| 4 | Backup/restore evidence | `docs/operations/production/templates/TASK4_BACKUP_RESTORE_EVIDENCE_TEMPLATE.md` (to fill) | BLOCKED |
| 5 | Deploy/health verification | `docs/operations/production/templates/TASK5_DEPLOY_HEALTH_VERIFICATION_TEMPLATE.md` (to fill) | BLOCKED |
| 6 | Purge readiness decision | `docs/operations/production/templates/TASK6_PURGE_READINESS_DECISION_RECORD.md` (to fill) | BLOCKED |
