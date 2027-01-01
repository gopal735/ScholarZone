# DB Privilege Decision Package — 2026-12-30 (Work Order A5)

- Repository: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- Branch: `release/v17-final-production-readiness`
- Status: **DRAFT FOR DBA / OWNER REVIEW — no production DB access performed in this session**
- Scope: privilege decision package for `scholarzone_readonly`, preflight table access, `PUBLIC TEMPORARY`, runtime role separation, credential cutover, and legacy Supabase decision.
- Safety: no production SQL run, no credential changed, no deploy, no commit, and no push performed in this work order.

## 1. Decisions requested (owner/DBA sign-off)

| ID | Decision | Recommendation | Owner/DBA decision |
|---|---|---|---|
| D1 | Approve the current/target privilege matrix for `scholarzone_readonly` and apply `backend/scripts/remediate_readonly_role.sql` in an approved window. | Approve after backup/restore confidence and change ticket. | PENDING |
| D2 | Choose preflight table-access model: blanket `SELECT` on all `public` tables, explicit table allowlist, or narrow views/functions for Gate 3 counts. | Prefer narrow views/functions; do not blanket-grant sensitive tables. | PENDING |
| D3 | Retain or revoke `PUBLIC TEMPORARY` on the production database. | Retain for this change; separate explicit decision if revocation is desired. | PENDING |
| D4 | Confirm a separate write-capable runtime role for `SCHOLARZONE_DATABASE_URL`; never use the reader role for the API runtime. | Approve role separation and least-privilege runtime grants. | PENDING |
| D5 | Approve credential rotation and connection cutover window for the reader role (and separately the runtime role if rotating it). | Rotate reader credential only after the role change is verified. | PENDING |
| D6 | Retire/rotate legacy Supabase project or credentials, if any exist outside the repository. | Retire/rotate; do not enable RLS on Neon tables without a policy design. | PENDING |

## 2. Background facts used for this package

- `scholarzone_readonly` is a **preflight/read-only role**, not the runtime application role.
- The production runtime reads `SCHOLARZONE_DATABASE_URL` and requires write capability for account, session, saved, application, mentor, and planner paths (`backend/app/core/config.py:73-85`, `backend/app/database.py`, `backend/app/models.py:674-1104`).
- The existing remediation SQL was validated on a disposable PostgreSQL 18 instance: it removed the dangerous role attributes and left `CONNECT` + `USAGE` + `SELECT` only. `PUBLIC TEMPORARY` persists because PostgreSQL grants it to `PUBLIC` by default and the script intentionally does not revoke it.
- Current production stack is Neon PostgreSQL (project `ScholarZone`, branch `production`, database `neondb`, PostgreSQL 18 per the 2026-12-29 read-only inventory). Supabase is not current runtime infrastructure.
- Prior production observation (2026-12-29): `scholarzone_readonly` had `CREATEROLE=true`, `CREATEDB=true`, `REPLICATION=true`, `BYPASSRLS=true`, and `CREATE` on the database.

## 3. Current vs target privilege matrix (`scholarzone_readonly`)

| Attribute / privilege | Production observed 2026-12-29 | Target after remediation | Verification expectation |
|---|---|---|---|
| `LOGIN` | (existing role; login posture not re-verified here) | `LOGIN` | `rolcanlogin = true` |
| `SUPERUSER` | false (not reported as true) | `NOSUPERUSER` | `rolsuper = false` |
| `CREATEROLE` | **true** | `NOCREATEROLE` | `rolcreaterole = false` |
| `CREATEDB` | **true** | `NOCREATEDB` | `rolcreatedb = false` |
| `REPLICATION` | **true** | `NOREPLICATION` | `rolreplication = false` |
| `BYPASSRLS` | **true** | `NOBYPASSRLS` | `rolbypassrls = false` |
| Role memberships | not fully audited in prior inventory | none | `pg_auth_members` has no row for the reader |
| `CONNECT` on target database | likely yes / not least-privilege | `CONNECT` only | `has_database_privilege(reader, db, 'CONNECT') = true` |
| `CREATE` on target database | **true** | revoked from role and `PUBLIC` | `has_database_privilege(..., 'CREATE') = false` |
| `TEMP` on target database (PUBLIC) | present | **retained for decision D3** | `has_database_privilege('public', db, 'TEMP') = true` |
| `USAGE` on `public` schema | not verified as minimal | `USAGE` only | `has_schema_privilege(..., 'USAGE') = true` |
| `CREATE` on `public` schema | not verified as minimal | revoked from role and `PUBLIC` | `has_schema_privilege(..., 'CREATE') = false` |
| Table `SELECT` | broad read access assumed | `SELECT` on approved catalogue/preflight tables only (D2) | explicit allowlist assertion |
| Table write privileges (`INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER`) | not least-privilege | none | `has_table_privilege` returns false for every write privilege |
| Sequence privileges | not verified as minimal | none | `has_sequence_privilege(..., 'USAGE'/'UPDATE') = false` |
| Function/other-schema privileges | not audited by prior script | audit required; see §4.5 and §4.6 | Gate 2 privilege audit / manual query |

The validated disposable PostgreSQL 18 run of `backend/scripts/remediate_readonly_role.sql` confirmed the target: attributes are all false except login; memberships are gone; database is `CONNECT` only; schema is `USAGE` only; tables are `SELECT` only (the current script grants `SELECT` on all tables in `public`; see D2); sequence access is removed; `PUBLIC TEMPORARY` remains true.

## 4. Audit findings and required audit queries

### 4.1 Role attributes and memberships (audit result)

- Prior inventory observed four dangerous attributes (`CREATEROLE`, `CREATEDB`, `REPLICATION`, `BYPASSRLS`) and database `CREATE`.
- The remediation SQL removes those attributes and revokes direct role memberships.
- Required evidence query:

```sql
SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin,
       rolreplication, rolbypassrls, rolconnlimit
FROM pg_roles
WHERE rolname = 'scholarzone_readonly';

SELECT granted.rolname AS granted_role, m.admin_option, m.inherit_option, m.set_option
FROM pg_auth_members m
JOIN pg_roles granted ON granted.oid = m.roleid
JOIN pg_roles member ON member.oid = m.member
WHERE member.rolname = 'scholarzone_readonly';
```

### 4.2 Database and schema ACLs, including PUBLIC

```sql
SELECT datname, datacl,
       has_database_privilege('scholarzone_readonly', datname, 'CONNECT') AS reader_connect,
       has_database_privilege('scholarzone_readonly', datname, 'CREATE')  AS reader_create,
       has_database_privilege('public', datname, 'TEMP')                 AS public_temp
FROM pg_database
WHERE datname = current_database();

SELECT nspname, nspacl,
       has_schema_privilege('scholarzone_readonly', nspname, 'USAGE')  AS reader_usage,
       has_schema_privilege('scholarzone_readonly', nspname, 'CREATE') AS reader_create
FROM pg_namespace
WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
ORDER BY nspname;
```

Audit requirement: enumerate all non-system schemas, not only `public`. The existing remediation script only targets the configured schema (default `public`); any other schema granted to the reader or `PUBLIC` remains a gap unless explicitly audited.

### 4.3 Table and sequence privileges

```sql
SELECT c.relname, c.relkind, c.relacl,
       has_table_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'SELECT') AS reader_select,
       has_table_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'INSERT') AS reader_insert,
       has_table_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'UPDATE') AS reader_update,
       has_table_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'DELETE') AS reader_delete,
       has_table_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'TRUNCATE') AS reader_truncate
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
ORDER BY c.relname;

SELECT n.nspname, c.relname, c.relacl,
       has_sequence_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'USAGE')  AS reader_usage,
       has_sequence_privilege('scholarzone_readonly', format('%I.%I', n.nspname, c.relname), 'UPDATE') AS reader_update
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind = 'S'
ORDER BY c.relname;
```

### 4.4 PUBLIC privileges audit (all object types)

```sql
SELECT 'database' AS object_type, datname AS object_name, acl.grantee,
       CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END AS grantee_name,
       acl.privilege_type
FROM pg_database d
LEFT JOIN LATERAL aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) acl ON true
WHERE d.datname = current_database();

SELECT 'schema' AS object_type, n.nspname AS object_name, acl.grantee,
       CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END AS grantee_name,
       acl.privilege_type
FROM pg_namespace n
LEFT JOIN LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) acl ON true
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast');

-- Repeat the same aclexplode pattern for pg_class.relacl and pg_proc.proacl.
```

Note: `PUBLIC TEMPORARY` is a database-level privilege. `PUBLIC` cannot create objects in the `public` schema unless `CREATE` on schema is also granted; the remediation script revokes schema `CREATE` from `PUBLIC`.

### 4.5 Function and routine EXECUTE gaps

- PostgreSQL grants `EXECUTE` on functions/routines to `PUBLIC` by default. The remediation script does **not** revoke function EXECUTE; it only handles database/schema/table/sequence privileges.
- Gate 2 (`backend/app/services/purge_preflight/gate2_identity.py`) audits routines across non-system schemas and flags SECURITY DEFINER, mutating, dynamic-SQL, trigger, and uncertain routines the reader can execute. Any such routine must be reviewed; public `EXECUTE` on a harmless `SECURITY INVOKER` read-only function is treated as acceptable by that gate.
- Required audit query:

```sql
SELECT n.nspname, p.proname, p.prosecdef, p.prokind,
       has_function_privilege('scholarzone_readonly', p.oid, 'EXECUTE') AS reader_execute,
       p.proacl
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY n.nspname, p.proname;
```

- If any SECURITY DEFINER or mutating routine is executable by the reader, restrict its `EXECUTE` grant or remove the reader's access before applying the remediation in production.

### 4.6 Other-schema and default-privilege gaps

```sql
SELECT nspname, nspacl
FROM pg_namespace
WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
ORDER BY nspname;

SELECT defaclrole::regrole AS owner_role,
       defaclnamespace::regnamespace AS schema_name,
       defaclobjtype,
       defaclacl
FROM pg_default_acl;
```

- The remediation script's `ALTER DEFAULT PRIVILEGES` applies only to the role executing the script. If tables are created by a different owner role, default privileges for that role remain a gap; run the default-privilege statements as the schema owner or add owner-specific statements.
- Restrictive database ACLs (`CONNECT` on other databases) are outside the remediation script's target. `PUBLIC` default `CONNECT` should be reviewed separately if database isolation is required.

## 5. Preflight table allowlist recommendation (D2 — owner/DBA decision required)

### 5.1 Tables actually queried by the gate/preflight code

| Consumer | Connection variable | Tables queried | Notes |
|---|---|---|---|
| Purge preflight Gate 2 (`gate2_identity.py`) | `SCHOLARZONE_DATABASE_URL_RO` | `scholarships`; system catalogs (`pg_roles`, `pg_auth_members`, `pg_proc`, `pg_trigger`, `pg_depend`, `pg_settings`, `information_schema.*`) | `get_target_records()` selects a wide set of `scholarships` columns (`purge_preflight/database.py:258-287`). Gate 2 also calls `has_table_privilege` on `scholarships`. |
| Purge preflight Gate 3 (`gate3_dependencies.py`) | `SCHOLARZONE_DATABASE_URL_RO` | Catalog FKs; **every table with an FK referencing `scholarships.id`** | `get_all_foreign_keys()` reads `pg_constraint`/`pg_class`/`pg_attribute`; `count_references()` then runs `SELECT COUNT(*)` against each referencing table (`database.py:289-445`). Any permission error fails the gate closed. |
| Purge preflight Gate 4 (`gate4_backup.py`) | `SCHOLARZONE_DATABASE_URL_BACKUP` | Uses backup role / `pg_dump`; not the readonly role | Do not grant backup privileges to the reader. |
| Purge preflight Gate 5 (`gate5_classification.py`) | `SCHOLARZONE_DATABASE_URL_RO` | `scholarships` | `get_target_records()` only. |
| Purge preflight Gate 6 (`gate6_cycle_validation.py`) | `SCHOLARZONE_DATABASE_URL_RO` | `scholarships`, `scholarship_evidence` | Evidence lookup reads `scholarship_evidence` (`database.py:566-588`). |
| D-012 saved-shortlist preflight (`backend/scripts/d012_saved_shortlist_preflight.py`) | `SCHOLARZONE_DATABASE_URL` (operator-provided read-only URL) | `saved_scholarships`; catalog index queries | Reads `user_id`/`scholarship_id` counts and duplicate groups; no notes/content. |
| `backend/scripts/db_state.py` (Task 3 read-only check) | `SCHOLARZONE_DATABASE_URL` | `scholarships`, `scholarship_verification_history`, `scholarship_reviews` | Read-only inventory helper, not part of the purge-gate runtime. |

Gate 3's own known dependency/count table set (from `gate3_dependencies.py` policy list) includes:

- `application_records`
- `saved_scholarships`
- `discovery_candidates`
- `professor_outreach_records`
- `scholarship_professor_links`
- `scholarship_supervisor_coverage`
- `supervisor_source_evidence`
- `official_contacts`
- `scholarship_snapshots`
- `scholarship_fetch_attempts`
- `scholarship_verification_history`
- `scholarship_reviews`
- `image_reviews`
- `scholarship_restore_records`
- `scholarship_evidence`
- `scholarship_supervisor_applicability`
- `study_plans`
- `study_plan_tasks`

Some of these tables are absent in production per the 2026-12-29 inventory (e.g., `study_plans`, `study_plan_tasks`, `mentor_*`, `official_contacts`, `scholarship_supervisor_applicability`), but they remain in the gate policy and may exist after schema reconciliation.

### 5.2 Catalogue vs sensitive table distinction

| Class | Tables | Why |
|---|---|---|
| Public/catalogue and provenance | `scholarships`, `scholarship_evidence`, `scholarship_verification_history`, `scholarship_reviews`, `scholarship_snapshots`, `scholarship_fetch_attempts`, `image_reviews`, `scholarship_restore_records`, `image_reviews`-adjacent audit data, `content_fingerprints`, `approved_sources`, `source_health`, `knowledge_nodes`, `knowledge_edges`, `maintenance_*` | Shared catalogue/verification/maintenance state; no student-owned private payload. Still internal, not all needed by gates. |
| Sensitive student/user data | `users` (`email`, `password_hash`), `user_sessions` (`token_hash`), `student_profiles` (profile `payload`), `application_records` (free-text `notes`, application history), `application_checklist_items`, `saved_scholarships` (`user_id`, shortlist), `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages` (`content`, `discovery_payload`) | Private user data. Blanket `SELECT` exposes content even if a gate only counts IDs. |
| Sensitive outreach/contact data | `professor_outreach_records`, `professor_profiles`, `professor_availability`, `official_contacts`, `supervisor_source_evidence` | Outreach notes/contact details; Gate 3 only needs reference counts in some of these. |

### 5.3 Recommendation and tradeoff

**Minimum gates-only allowlist (preferred direction):**

1. `scholarships` — required by Gates 2, 5, 6; Gate 2 expects table-level `SELECT`.
2. `scholarship_evidence` — required by Gate 6.
3. `saved_scholarships` — only for the separate D-012 preflight; restrict to columns `(user_id, scholarship_id)` or a view if column-level grants are viable.
4. Gate 3 requires counting rows in every discovered FK child table. The least-privilege way to support that without exposing private columns is a **dedicated view or SECURITY DEFINER function** that returns only counts for the supplied target IDs, plus a small code change in `Gate 3` to use it. That is the recommended design but requires owner/DBA approval and a code change.
5. Until that design exists, Gate 3 will fail closed if the reader lacks `SELECT` on the child tables. That fail-closed outcome is preferable to silently granting blanket access to `users`, `user_sessions`, `student_profiles`, `mentor_messages`, `application_records`, or outreach tables.

**Interim options requiring explicit owner/DBA sign-off:**

- **Option A (recommended):** narrow views/functions for Gate 3 dependency counts and Gate 6 evidence; reader gets `SELECT` only on the views/functions and the three catalogue/preflight tables above. Gate 3 remains blocked until the code change is implemented.
- **Option B (broader, no code change):** grant `SELECT` on the explicit Gate 3 dependency table set in §5.1, *excluding* `users`, `user_sessions`, `student_profiles`, `mentor_*`, and private profile payloads where possible. Accept that this exposes user-linked IDs/notes in `application_records`, `saved_scholarships`, `professor_outreach_records`, and `study_plans`. Requires documented risk acceptance.
- **Option C (broadest, not recommended):** retain `GRANT SELECT ON ALL TABLES IN SCHEMA public` as the current script does. Reject unless the owner explicitly accepts exposure of `users.password_hash`, `user_sessions.token_hash`, `student_profiles.payload`, `application_records.notes`, and `mentor_messages.content` to the preflight role.

**Decision status: OWNER/DBA DECISION REQUIRED.** Do not assume blanket `SELECT` is acceptable.

Implementation note for the current script: `backend/scripts/remediate_readonly_role.sql` still performs `GRANT SELECT ON ALL TABLES IN SCHEMA ...`; that is the existing validated behavior. If D2 chooses Option A or B, update the script to grant only the approved tables/views rather than applying it unchanged.

## 6. PUBLIC TEMPORARY decision record (D3)

- **Current state:** `PUBLIC` has `TEMP` on the target database (PostgreSQL default). The validated remediation run preserved it; `has_database_privilege('public', current_database(), 'TEMP')` returned true.
- **Why it exists:** PostgreSQL grants `TEMP`/`TEMPORARY` on new databases to `PUBLIC` unless explicitly revoked. It is separate from table `SELECT`/write privileges.
- **Scope/impact of retaining it:**
  - Any role with `CONNECT` can create temporary tables/objects in its session-private temporary schema.
  - It does not grant access to `public` tables, sequences, or functions.
  - It can consume temporary disk/storage and is a potential resource-abuse vector if untrusted roles can connect; connection admission is therefore the more important control.
  - Revoking it from `PUBLIC` would require granting `TEMP` explicitly to any role (including a future runtime role) that relies on temporary objects; otherwise those workloads could fail.
- **Decision:** retain `PUBLIC TEMPORARY` for this remediation. **Do not revoke it automatically** in `remediate_readonly_role.sql`. If the owner later wants revocation, handle it as a separate change with a workload check (including ORM/migration/temp-table usage), explicit role grants, and post-change tests.
- **Verification query:**

```sql
SELECT has_database_privilege('public', current_database(), 'TEMP') AS public_temp;
```

## 7. Runtime write-capable role (D4)

### 7.1 Why the readonly role must not be used by the runtime API

The API reads `SCHOLARZONE_DATABASE_URL` (production config requires PostgreSQL) and writes student/account data on normal requests. Using `scholarzone_readonly` would either break those paths (permission denied on `INSERT`/`UPDATE`/`DELETE`) or force granting write privileges back to the reader, defeating the purpose of the read-only role. The two roles must remain separate:

- `SCHOLARZONE_DATABASE_URL_RO` → preflight/audit reader.
- `SCHOLARZONE_DATABASE_URL` → runtime application role.

### 7.2 Required privileges for the runtime role (least privilege)

| Privilege | Required | Reason |
|---|---|---|
| `LOGIN` | yes | Application connects directly. |
| `NOSUPERUSER`, `NOCREATEROLE`, `NOCREATEDB`, `NOREPLICATION`, `NOBYPASSRLS` | yes | Do not give cluster/DDL escalation. |
| `CONNECT` on target database | yes | Runtime connection. |
| `USAGE` on `public` schema | yes | Access objects. |
| `CREATE` on database/schema | no | DDL belongs to migrations/owner role. |
| `SELECT`, `INSERT`, `UPDATE`, `DELETE` on runtime tables | yes | Auth/account/session, saved shortlist, application workspace, mentor, planner, and catalogue maintenance paths. Grant per table; avoid `TRUNCATE`. |
| `SELECT`/`USAGE` on sequences used by identity/default columns | yes (where applicable) | `INSERT` into identity/serial-backed tables uses the sequence; verify with `has_sequence_privilege` on the real schema. |
| `EXECUTE` on application functions | only explicitly needed | Prefer `PUBLIC` defaults only for harmless functions; do not grant broad function `EXECUTE` blindly. |
| `TEMP` (currently via `PUBLIC`) | keep unless separately revoked | Temporary objects may be used by ORM/migrations/tools; no evidence of runtime dependency was collected here. |

Runtime write paths observed in models include: `users`/`user_sessions` (account/session), `student_profiles`, `saved_scholarships`, `application_records`, `application_checklist_items`, `mentor_conversations`/`mentor_messages`, `study_plans`/`study_plan_tasks`, and supervisor/outreach tables (`backend/app/models.py:674-1104`). The runtime role should be provisioned/verified with its own credential; do not reuse the reader credential.

**Verification for the runtime role:** run only against a disposable/staging copy or with read-only metadata queries. Check `has_table_privilege(runtime_role, 'public.users', 'INSERT')` etc.; never run write smoke tests against production without owner approval.

## 8. Credential rotation and connection-cutover checklist (D5)

No credential value or DSN may be printed, logged, pasted into tickets, or stored in this document.

### Before

- [ ] Owner approval/change ticket; maintenance window for the DB connection cutover.
- [ ] Confirm target identity with read-only queries (record names/IDs only; redact host credentials):
  ```sql
  SELECT current_database(), current_user, inet_server_addr(), inet_server_port();
  ```
- [ ] Confirm backup/restore confidence per Task 4 (or document the accepted risk in the change record).
- [ ] Capture redacted pre-change evidence: role attributes, memberships, database/schema/table/sequence/function ACLs, `PUBLIC TEMP` state.
- [ ] Confirm which secret names are used by the preflight workflows (`production-readonly` environment: `SCHOLARZONE_DATABASE_URL_RO`) and separately by the runtime (`SCHOLARZONE_DATABASE_URL`). Do not mix them.
- [ ] Prepare the reader credential rotation method (`\password` interactively as owner/DBA or equivalent secret-manager workflow). Do not put a password on the command line.

### During

- [ ] Apply `backend/scripts/remediate_readonly_role.sql` as the owner/DBA from an approved host, with `ON_ERROR_STOP=1`, inside its `BEGIN`/`COMMIT` transaction; the script rolls back on verification failure.
- [ ] Confirm the script rejected wrong-database and self/owner-role guards (the hardened script now fails closed on these).
- [ ] Rotate the reader credential interactively; update the `SCHOLARZONE_DATABASE_URL_RO` secret in the protected environment/secret manager (never in git).
- [ ] If the runtime role is also being rotated, perform that as a separate approved step and update `SCHOLARZONE_DATABASE_URL` separately; do not change the runtime role in the same action unless the change ticket covers it.
- [ ] Restart/redeploy the affected backend/preflight job only after the secret update is complete.

### After

- [ ] Verify role attributes/memberships and database/schema/table/sequence privileges (expected: all dangerous attributes false; `CONNECT`/`USAGE`/`SELECT` only; no write privileges; no memberships).
- [ ] Verify `PUBLIC TEMPORARY` remains true (decision D3) and note it in evidence.
- [ ] Verify reads succeed and writes/DDL fail with `SET ROLE scholarzone_readonly; SELECT ...; INSERT ...; CREATE TABLE ...; RESET ROLE;`.
- [ ] Run preflight health checks that use the reader (as approved): `/api/health`, `/api/scholarships/stats`, and gate read-only checks where applicable.
- [ ] Confirm old reader credential is no longer valid if rotated.
- [ ] Record the redacted evidence fields below.

### Redacted evidence record (fill only with non-secret values)

| Field | Value |
|---|---|
| UTC timestamp (before/during/after) | |
| Operator / DBA | |
| Change ticket / approval ID | |
| Environment | production |
| Neon project/branch/database identity (names/IDs only) | |
| Role name (`scholarzone_readonly` / replacement) | |
| Role attributes verified (all false except login?) | |
| Membership count verified | |
| Database/schema/table/sequence privilege assertions | |
| `PUBLIC TEMPORARY` observed state | |
| Read smoke test result | |
| Write/DDL rejection result | |
| Secret manager item/version (redacted, no value) | |
| Rollback performed? (Y/N, time, reason) | |
| Old credential invalidated? (Y/N, time) | |
| Evidence artifact path + SHA-256 | |

### Rollback

- The apply transaction is atomic: failures during apply/verification roll back database changes.
- If service breaks after commit and rollback is approved, restore only the pre-captured minimum grants/memberships needed for the reader; do not restore `CREATEROLE`, `CREATEDB`, `REPLICATION`, or `BYPASSRLS` without explicit incident approval.
- If a replacement role was used, switch the connection back and drop the replacement only after confirming no sessions use it.
- Re-run the verification queries after any rollback.

## 9. Supabase legacy decision (D6)

### Verification result

- No current runtime dependency found in this repository: no `supabase` package in `backend/requirements.txt`, no `SUPABASE_URL`/`SUPABASE_KEY` runtime configuration, and no `CREATE POLICY`/`ROW LEVEL SECURITY` policy definitions in tracked SQL. Repository search for `supabase` found only a CI guard string in `.github/workflows/zero-paid-guard.yml` and guard text in legacy insertion scripts.
- Production inventory and prior verification identify Neon PostgreSQL (project `ScholarZone`, branch `production`, database `neondb`) as the current production database. The prior production verification observed `DATABASE_URL` and `SCHOLARZONE_DATABASE_URL` as the Vercel database-related environment names; no Supabase runtime integration is present.
- Therefore Supabase is **not current runtime infrastructure** based on repository evidence and the prior production verification record.

### Recommendation

1. Treat Supabase as legacy. If any Supabase project, API keys, database password, or service-role key still exists in owner/provider accounts, **rotate/revoke the credentials and retire the project** after confirming there are no unrecorded integrations or backups that require it.
2. Do not use the Supabase project as a production fallback or shadow database.
3. **Do not enable RLS on the 31 Neon tables as part of this work.** RLS requires a designed set of policies per table and role, policy tests, and an application-access review; enabling it without policy design can break the runtime and does not replace the role-based least-privilege controls described in this package.
4. If RLS is considered in the future, create a separate design/decision record covering table-by-table policies, `FORCE ROW LEVEL SECURITY`, service-role behavior, and regression tests on a disposable database first.

## 10. References and artifacts

- Remediation SQL: `backend/scripts/remediate_readonly_role.sql`
- Remediation runbook: `docs/operations/production/LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md`
- Prior production read-only verification: `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`
- Tasks 3-6 execution packet: `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md`
- Gate implementations: `backend/app/services/purge_preflight/gate2_identity.py`, `gate3_dependencies.py`, `gate5_classification.py`, `gate6_cycle_validation.py`, `database.py`, `config.py`
- Runtime models: `backend/app/models.py`
- Runtime DB config: `backend/app/core/config.py`, `backend/app/database.py`, `backend/app/database_readonly.py`
- Tests: `backend/tests/test_readonly_role_remediation_artifact.py`

## 11. Sign-off

| Role | Name | Decision | Date (UTC) |
|---|---|---|---|
| Database owner / DBA | | | |
| Application owner | | | |
| Security owner | | | |
