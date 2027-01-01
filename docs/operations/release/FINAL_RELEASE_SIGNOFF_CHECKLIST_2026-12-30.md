# Final Release Sign-Off Checklist (2026-12-30)

- Repository: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- Release line: `release/v17-final-production-readiness` -> `master`
- Release PR: #133 — https://github.com/gopal735/ScholarZone/pull/133 (draft; not merged)
- Document status: **DRAFT — NOT A SIGN-OFF. No production approval is granted by this document.**
- Scope: local documentation only. No production access, migration apply, deploy, role change, backup/restore, credential rotation, cleanup, or purge was performed in producing this checklist.

## 1. Current status

**Engineering fixes are committed in PR #133. The production release is NOT approved and NOT complete.**

Blocking owner-controlled items remain pending:

- Owner secrets/configuration for the production preflight and backup workflows.
- Gate 4 production backup/restore evidence.
- Applying the schema reconciliation migration to production.
- Least-privilege DB role hardening and credential cutover.
- Controlled production deployment of the approved SHA.
- Post-deploy verification on production.
- Final human review and owner approval of PR #133.

> Release note: the `ProfessorProfile.entity_type` fix is committed in `c7c24ff1` on the `release/v17-final-production-readiness` branch and pushed to PR #133. These final documentation files are committed on the same release branch before the release line is final.

### Latest verification pass — 2027-01-01 (head `3b36ef40`)

- **Production database identity remains UNVERIFIED.** Vercel Production env values are marked sensitive; authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`). No Production credential was available; no historical Neon credential was used as a fallback. New environment-scoped secret names and guardrails are in place per commit `3b36ef40`.
- **No Production verification was performed** (no Production backup, restore, dry-run, migration apply, or live API smoke test) because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and are not current Production verification.
- **Current application CI on head `3b36ef40`:** 84 checks total = 79 pass, 5 skipped, 0 pending, 0 failing (workflow run IDs `53018158594`, `53018165558`); backend full suite (`backend-tests`) passed; frontend 43 test files / 714 tests passed, 0 skipped/failed; `npm run build` succeeded (vite 8.3.3, 172 modules; `INEFFECTIVE_DYNAMIC_IMPORT` warning; no env vars required); `npm audit` 14 advisories (4 moderate, 8 high, 2 critical) — dependency maintenance item, not a build failure; disposable PostgreSQL 16/17 schema reconciliation jobs passed (27 each; 1 warning). No Production test was simulated.
- **Live Production API:** `/api/health` 200 revision `1217adfd`; `/api/scholarships/stats` 200 total=333; list/detail remain 500 due to missing `scholarships.legacy_id` and release columns; migration not applied; ID-level parity unproven.
- **Preview deployment:** NOT performed/authorized; Vercel Git integration connected to `master`, current Production alias CLI-created, auto-deploy-on-merge unexercised.
- **Backup preservation:** historical encrypted backup intact; local copy and private key outside repo; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; second approved secure copy not made; no external upload.
- **Owner actions remain:** identify actual Production provider/host and configure all new environment-scoped secrets; authorize/perform Production identity verification; provide/approve current Production backup; after backup authorize read-only dry-run and schema diff; approve migration separately; only then run migration and live smoke; Supabase target remains unverified and requires separate authorization/credentials; approve second backup copy destination/custodian and Free-plan RPO acceptance.

## 2. Completed engineering deliverables

| Deliverable | Paths | Status |
| --- | --- | --- |
| Gate 4 hardening | `backend/app/services/purge_preflight/gate4_backup.py`, `.github/scripts/gate4_backup.py`, `.github/workflows/production-purge-preflight.yml`, `docs/operations/purge/GATE4_BACKUP.md`, `backend/tests/test_gate4_backup_hardening.py` | Delivered (local tests) — production run pending |
| Smoke workflow expansion | `.github/workflows/deploy.yml`, `backend/tests/test_deploy_smoke_workflow_contract.py` | Delivered (local tests) — production execution pending |
| Migration verification tooling | `backend/scripts/post_migration_verify.py`, `backend/scripts/d012_saved_shortlist_preflight.py`, `backend/migrate_schema.py`, `backend/migrations/20261229_schema_reconciliation_production.sql`, `backend/migrations/20261229_schema_reconciliation_production_sqlite.sql`, `docs/operations/production/SCHEMA_RECONCILIATION_20261229_RUNBOOK.md`, `backend/tests/test_post_migration_verify.py`, `backend/tests/test_d012_preflight_report.py`, `backend/tests/test_schema_reconciliation_migration.py` | Delivered (local tests) — production apply pending |
| DB privilege decision package | `docs/operations/production/DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md`, `docs/operations/production/LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md`, `backend/scripts/remediate_readonly_role.sql`, `backend/tests/test_readonly_role_remediation_artifact.py` | Delivered (local tests) — owner/DBA decision and apply pending |
| PR disposition matrix | `docs/operations/release/OPEN_PR_DISPOSITION_MATRIX_2026-12-30.md` | Delivered (owner-only decisions pending) |
| `ProfessorProfile.entity_type` fix | Model: `backend/app/models_supervisor.py`; DDL (PostgreSQL + SQLite): `backend/app/supervisor_ddl.py`; migrations: `backend/migrations/20261229_schema_reconciliation_production.sql`, `backend/migrations/20261229_schema_reconciliation_production_sqlite.sql`; startup upgrade: `backend/app/database.py`; manifest: `backend/schema_manifest.json`; tests: `backend/tests/test_supervisor_applicability_ddl.py`, `backend/tests/test_schema_reconciliation_migration.py`, `backend/tests/test_supervisor_discovery.py` | Fixed in `c7c24ff1` (release branch) — production verification pending reconciliation migration/deploy |
| Mentor / Planner / Supervisor readiness report | `docs/operations/production/MENTOR_PLANNER_SUPERVISOR_READINESS_2026-12-30.md` | Updated to record the `entity_type` fix and remaining production gates |

## 3. Remaining owner-controlled milestones and acceptance gates

| # | Milestone | Acceptance gate | Evidence required |
| --- | --- | --- | --- |
| M1 | Owner secrets and environment configuration | All secrets required by `production-purge-preflight.yml` (Gate 4) and `deploy.yml` exist in the protected GitHub environments; no secret is committed to git | Secret inventory check (names only, no values) |
| M2 | Gate 4 production backup / restore | `gate4-backup` job passes: GPG fingerprint verified, Neon PITR >= 7 days, encrypted dump in durable storage, restore into disposable DB verified, checksum verified, reconciliation checks pass | `gate4_result.json` + `*.sha256` artifact; backup evidence ID |
| M3 | Migration apply (production) | Runbook gates G0-G4 pass: read-only inventory and D-012 preflight CLEAR; dry-run clear; owner approval recorded; migration applied with `ON_ERROR_STOP=1`; post-migration verification `ok == true` with unchanged row counts | `evidence/pre_migration_*.json`, `evidence/post_migration_apply.json`, `evidence/post_migration_verify.json`, `evidence/post_migration_d012_preflight.json` |
| M4 | Role hardening and credential cutover | Owner/DBA decisions D1-D6 recorded; `backend/scripts/remediate_readonly_role.sql` applied in an approved window; role attributes/memberships reduced to least privilege; `PUBLIC TEMPORARY` decision recorded; credentials rotated and verified; runtime role remains separate from reader role | Redacted privilege evidence record in `DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md`, change ticket ID |
| M5 | Controlled production deployment | Owner approves final SHA; PR #133 human review complete; draft removed only after explicit owner approval; deploy workflow runs on the approved SHA and smoke checks pass | Final approved SHA; deployment ID; workflow run URL |
| M6 | Post-deploy verification | Production read-only smoke plus isolated-identity checks pass: Mentor readiness, Mentor conversation flow, Study Planner CRUD, Supervisor public listing and global search with `entity_type` present, OPEN/UPCOMING filter, detached-history readability | `post-deploy-health-logs` artifact; `smoke_summary.json`; verification record |
| M7 | PR #133 final review and merge approval | Head SHA matches approved SHA; CI green on head; PR body refreshed; 0 unresolved review threads; explicit owner approval | PR review record |

## 4. Final Definition of Done

- [ ] Final approved release SHA recorded and matches PR #133 head.
- [ ] PR #133 human review complete; all review threads resolved; CI green on approved SHA.
- [ ] Owner secrets configured in protected environments (no values in git or logs).
- [ ] Gate 4 production backup/restore passed and evidence ID recorded.
- [ ] Reconciliation migration applied to production under recorded owner approval.
- [ ] Post-migration verification passed with unchanged baseline row counts.
- [ ] `professor_profiles.entity_type` verified present in production with `REAL_PERSON_FACULTY` default.
- [ ] DB role hardening decisions D1-D6 signed off; remediation applied and verified.
- [ ] Reader credential rotated and verified; runtime role separated from reader role.
- [ ] Controlled production deployment completed on the approved SHA.
- [ ] Post-deploy public smoke checks passed and artifact archived.
- [ ] Post-deploy authenticated Mentor / Study Planner / Supervisor checks passed with isolated disposable identity.
- [ ] Detached-history readability verified after migration.
- [ ] All evidence archived in the locations listed in section 5.
- [ ] NO PURGE statement affirmed (section 6).
- [ ] Final owner sign-off recorded (section 7).

## 5. Evidence archive locations

| Evidence | Location |
| --- | --- |
| Pre/post migration runbook artifacts | `evidence/` at repository root (per `docs/operations/production/SCHEMA_RECONCILIATION_20261229_RUNBOOK.md`): `pre_migration_row_counts.json`, `pre_migration_d012_preflight.json`, `pre_migration_dry_run.json`, `post_migration_apply.json`, `post_migration_verify.json`, `post_migration_d012_preflight.json`, `post_migration_validate.json` |
| Gate 4 backup artifacts | GitHub Actions artifact `gate4-backup-result` (30-day retention): `gate4_result.json`, `*.sha256`; durable encrypted backup and checksum in `purge-preflight-backups/` prefix of the configured durable storage provider |
| Post-deploy smoke artifacts | GitHub Actions artifact `post-deploy-health-logs` from `.github/workflows/deploy.yml` (`smoke_summary.json`, `smoke_results.tsv`, endpoint JSON files) |
| CI PostgreSQL and contract evidence | GitHub Actions runs for `.github/workflows/ci.yml` on the approved SHA (mentor round-trip, closed deletion, outreach detached-history, migration integration jobs) |
| Role hardening evidence | Redacted evidence record in `docs/operations/production/DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md`; change ticket and redacted ACL capture |
| Engineering decision and disposition records | `docs/operations/release/`, `docs/operations/production/`, `docs/operations/purge/` |
| PR governance evidence | PR #133 checks, review record, and refreshed PR body |

## 6. NO PURGE statement and evidence caution

**NO PURGE:** This release and this checklist do not authorize or include any production purge, deletion, tombstone execution, or cleanup of scholarships, users, saved shortlists, applications, outreach, mentor, planner, or supervisor data. No purge execution gate was run or approved as part of this documentation pass.

**Evidence caution:** Disposable or ephemeral PostgreSQL validation (local containers, CI throwaway databases, synthetic restore drills) proves only that the code and SQL behave correctly on disposable data. It is **not production evidence**. Production readiness requires the actual production backup/restore, migration apply, privilege verification, deployment, and post-deploy checks listed above.

## 7. Final approval record (owner to complete)

| Field | Value |
| --- | --- |
| Final approved SHA | `<TBD — approved release commit SHA>` |
| Deployment ID / workflow run | `<TBD — production deployment identifier>` |
| Backup evidence ID | `<TBD — Gate 4 durable backup evidence reference>` |
| Migration evidence reference | `<TBD — post-migration verification artifact reference>` |
| Owner / approver | `<TBD — name>` |
| Sign-off date (UTC) | `<TBD — YYYY-MM-DD>` |
| Decision | `<TBD — APPROVED / NOT APPROVED>` |
