# Task 3 — Production DB Read-Only Inventory (Template)

**Status:** NOT EXECUTED (template only). **NO PROD DB ACCESS / NO WRITES.**

## Metadata
- Date (UTC):
- Operator:
- PR/commit context:
- Production target identity (redacted): project=  branch=  db=  host=
- Access mode: read-only endpoint / protected workflow

## Safety
- [ ] Read-only only. No DDL/DML/migration apply/purge.
- [ ] No secrets/DSNs/passwords/tokens recorded.
- [ ] D-012 duplicates treated as manual review only (NO auto-delete).
- [ ] Forbidden migration NOT used: `backend/migrations/20261204_evidence_fk_set_null.sql`.

## Commands / Runs (record actual)
| Check | Command / Workflow Run URL | Exit | Result |
|---|---|---:|---|
| Env config presence | `python backend/scripts/env_config_check.py` |  |  |
| DB state (read-only) | `python backend/scripts/db_state.py` |  |  |
| D-012 preflight (read-only) | `python backend/scripts/d012_saved_shortlist_preflight.py --json` |  |  |
| Migration validate-only | `python backend/migrate_schema.py --validate-only --report` |  |  |
| Migration dry-run | `python backend/migrate_schema.py --dry-run --report` |  |  |
| Optional workflow | `.github/workflows/db-state-check.yml` run URL |  |  |

## Legacy ID / Scholarship Identity
- `scholarships.legacy_id` column present:
- `uq_scholarships_legacy_id` index present:
- Duplicate non-null legacy_id groups (must be 0):
- Notes (redacted):

## D-012 Saved Shortlist
- Index `uq_saved_scholarships_user_scholarship_active` present/unique/partial:
- Non-NULL duplicate (user_id, scholarship_id) group_count:
- Non-NULL excess rows:
- Detached NULL scholarship_id history row count (informational, preserved):
- If group_count > 0: STOP. Manual review only. No auto-delete.

## Mentor Schema
- `mentor_conversations` present:
- `mentor_messages` present:
- `discovery_payload` column present:
- Other required mentor columns/indexes/FKs:

## Study Planner Schema
- `study_plans` present:
- `study_plan_tasks` present:
- Required columns present (incl. `scholarship_id` / `related_scholarship_id`):
- Required indexes/FKs:

## Supervisor Schema
- Tables present per `backend/app/supervisor_ddl.py` / `backend/app/schema_manifest.json`:
- FK/readiness checks:
- Gate 3 dependency notes:

## Outcome
- Overall: PASS / BLOCKED / FAIL
- Blocking findings:
- Owner action required:
