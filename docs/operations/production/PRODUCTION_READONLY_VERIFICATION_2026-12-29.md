# Production Read-Only Verification (2026-12-29)

**Scope:** factual record of read-only production verification only. No production DB mutation, migration apply, deploy, role change, backup/restore, or purge was performed.

**Repo / workspace:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
**PR:** #133 `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133 (draft; not merged)
**Related docs:**
- `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md`
- `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md`
- `docs/V17_PRODUCTION_MIGRATION_AND_DEPLOY_RUNBOOK.md`

## A. Vercel production verification (read-only, VERIFIED)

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

### HTTP probes (read-only, via alias)

| Endpoint | HTTP | Observation |
|---|---:|---|
| `/api/health` | 200 | revision `1217adfd66cf57b74a94edee8990cf155cf526b1` |
| `/api/scholarships/stats` | 200 | total `333` |
| `/api/scholarships?limit=1&page=1` | 500 | matches missing-column error in production logs |
| `/api/scholarships/1` | 500 | matches missing-column error in production logs |
| `/api/v2/countries` | 200 | count `37` |

### Vercel log confirmation

Recent production logs show:

```text
psycopg.errors.UndefinedColumn: column scholarships.legacy_id does not exist
```

for `GET /api/scholarships` and `GET /api/scholarships/1`. This directly confirms the missing-column root cause of the list/detail 500s.

### Production environment observation

- Production env contains `DATABASE_URL` and `SCHOLARZONE_DATABASE_URL`.
- Vercel CLI returned `[SENSITIVE]` placeholders for both.
- Hostname/database/Neon endpoint/branch identity is **not verifiable** via authorized env-pull in this session.
- No secrets were printed.

## B. Prior read-only production inventory (owner-approved, `SET TRANSACTION READ ONLY`)

Captured in a prior owner-approved read-only session using `SET TRANSACTION READ ONLY`.

### Target and schema summary

| Item | Observation |
|---|---|
| Neon project | ScholarZone |
| Branch | `production` |
| Database | `neondb` |
| PostgreSQL version | 18 |
| Public tables | 31 |
| Scholarship records | 339 |
| `scholarships` columns | 62 (DB) vs 68 (ORM) |
| Missing columns | `legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details` |
| Missing index | `uq_scholarships_legacy_id` absent |
| Missing tables (6) | Planner/Mentor: `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`; Supervisor: `official_contacts`, `scholarship_supervisor_applicability` |

### Supervisor existing row counts

| Table | Rows |
|---|---:|
| `professor_profiles` | 0 |
| `scholarship_professor_links` | 0 |
| `supervisor_source_evidence` | 0 |
| `scholarship_supervisor_coverage` | 0 |
| `contact_templates` | 3 |
| `professor_outreach_records` | 0 |
| `image_reviews` | 1 |

### D-012 saved-shortlist state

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

### Role posture

`scholarzone_readonly`: `CREATEROLE=true`, `CREATEDB=true`, `REPLICATION=true`, `BYPASSRLS=true`, and database `CREATE=true` — **not least-privilege**.

### Backup posture

| Item | Observation |
|---|---|
| Automatic snapshot schedule | None |
| Manual snapshot | One, timestamp `2026-10-10`, created `2026-10-11` |
| Branch history retention | 6 hours |
| Gate 4 | **BLOCKED** |
| Backup/restore created | None |

### Purge evidence relations

Relation names `scholarship_evidence`, `scholarship_evidence_archive`, `scholarships_evidence`, `evidence_registry` are **absent** in the non-system schema.

- Gate 6: **BLOCKED**
- **NO PURGE**
- No deletion

## Status summary

| Area | Status |
|---|---|
| Deployed production identity (Vercel) | Verified read-only: `1217adfd...`, READY, `gitDirty=1` |
| Root cause of list/detail 500s | Confirmed via production logs: missing `scholarships.legacy_id` |
| Schema drift (prior read-only inventory) | Recorded; not repaired |
| D-012 state | Recorded; migration not applied |
| Role least-privilege remediation | Owner-run artifact exists; not applied |
| Backup/restore evidence | Gate 4 blocked; none created |
| Purge readiness | Gate 6 blocked; NO PURGE |
| Production mutation in this session | None |

## Not verified / blocked

- No production DB connection or credential in this session: migration apply, post-apply inventory, role remediation, backup/restore, and production preflight were **not** executed.
- Neon branch identity could not be verified through Vercel env-pull (`[SENSITIVE]` placeholders).
- PR #133 is not merged; production still runs the older `1217adfd` commit.
- Migration apply requires backup/restore evidence and explicit owner approval.

## Safety statement

- No production DB credentials used.
- No production DB mutation executed.
- No deploy, migration apply, role change, backup/restore, or purge executed.
- No secrets printed.
