# Supabase Security Migration Plan — 2026-12-31

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Status:** DESIGN / DOCUMENTATION ONLY — **NOT APPLIED**. No SQL was executed against Supabase or any database. No cloud, secret, role, or policy change. No commit.
- **Files:**
  - `backend/scripts/supabase/20261231_supabase_security_hardening.sql` — target-only migration (transactional, idempotent, fail-closed preflight)
  - `backend/scripts/supabase/verify_supabase_security.sql` — read-only verification queries
- **Input design:** `docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`

## 1. Target metadata this design assumes

| Item | Assumed target value |
|---|---|
| Public application tables | 31 (0 rows each) |
| Migration-history records | 3 (`supabase_migrations.schema_migrations`) |
| RLS | Disabled on all 31 tables |
| `anon` / `authenticated` / `service_role` | No SELECT/INSERT/UPDATE; hold REFERENCES / TRIGGER / TRUNCATE |

These values were supplied as target metadata; they were **not** re-queried in this task. The table inventory is the tentative 31-table list reconstructed in the investigation doc. If the live catalog differs, the migration refuses to run.

## 2. Reviewed 31-table allowlist

`approved_sources`, `application_checklist_items`, `application_records`, `contact_templates`, `content_fingerprints`, `deleted_closed_scholarships`, `discovery_candidates`, `image_reviews`, `knowledge_edges`, `knowledge_nodes`, `maintenance_cursors`, `maintenance_runs`, `maintenance_slots`, `professor_availability`, `professor_outreach_records`, `professor_profiles`, `purge_execution_ledger`, `saved_scholarships`, `scholarship_fetch_attempts`, `scholarship_professor_links`, `scholarship_restore_records`, `scholarship_reviews`, `scholarship_snapshots`, `scholarship_supervisor_coverage`, `scholarship_verification_history`, `scholarships`, `source_health`, `student_profiles`, `supervisor_source_evidence`, `user_sessions`, `users`.

Tables in §3.3 of the investigation (`scholarship_image_audit`, `scholarship_image_audit_context`, `scholarship_evidence`, `study_plans`, `study_plan_tasks`, `mentor_*`, `official_contacts`, `scholarship_supervisor_applicability`, `scholarship_evidence_archive`) are **not** in the allowlist. If any exist, the preflight aborts and the allowlist must be re-reviewed.

## 3. Preflight (fail closed)

Before any change, the migration checks and raises an exception if any of these is false:

1. Session role is not `scholarzone_v17_runtime` or `scholarzone_v17_ro`.
2. The set of `public` base/partitioned tables equals the 31-table allowlist (excluding `spatial_ref_sys`, and all Supabase-managed schemas such as `auth`, `storage`, `realtime`, `extensions`, `graphql`, `vault`, `supabase_migrations`).
3. Neither app role owns any allowlisted table.
4. No existing policy on an allowlisted table targets `anon`, `authenticated`, `service_role`, or `PUBLIC`.
5. Every allowlisted table has 0 rows (matches target metadata).
6. If `supabase_migrations.schema_migrations` exists, it has exactly 3 records. If absent (non-Supabase test environment), this check is skipped with a notice.

The script never drops, truncates, or resets tables and never modifies migration-history records.

## 4. Design decisions

### 4.1 Separate least-privilege roles

| Role | Attributes | Password |
|---|---|---|
| `scholarzone_v17_runtime` | LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS | **None set by SQL** |
| `scholarzone_v17_ro` | LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS | **None set by SQL** |

- The migration creates roles only if missing and re-asserts attributes; it never sets or changes passwords.
- The owner must set passwords out-of-band (`ALTER ROLE ... PASSWORD`, from a secret store), grant/inject them into the app connection securely, and **never commit passwords**.
- `scholarzone_v17_runtime` must not be a table/sequence owner. The migration owner (e.g. `postgres`/`supabase_admin`) remains a separate role.
- PostgreSQL **table owners and superusers bypass RLS**. That is why the app runtime role is separate from the owner and why `FORCE ROW LEVEL SECURITY` is deliberately **not** used (forcing it would also subject the owner connection to RLS without owner policies).
- `service_role` bypasses RLS by design in Supabase; it must never be used by the application or exposed to clients.

### 4.2 Privilege model

**Revoked from `anon`, `authenticated`, `service_role` (and `PUBLIC` on tables/sequences):**

- All table privileges: SELECT, INSERT, UPDATE, DELETE, **TRUNCATE, REFERENCES, TRIGGER** (idempotent `REVOKE ALL PRIVILEGES ...` per table).
- All privileges on sequences owned by the allowlisted tables.
- Direct `ALL` on schema `public`; `CREATE` on schema `public` from `PUBLIC`.
- Default privileges for objects the migration owner creates later in `public`: tables, sequences, functions revoked from `PUBLIC`, `anon`, `authenticated`, `service_role`.
- **Nothing is granted to `anon`, `authenticated`, `service_role`, or `PUBLIC`.**

**Granted:**

| Grantee | Schema | Tables | Sequences |
|---|---|---|---|
| `scholarzone_v17_runtime` | USAGE (no CREATE) | SELECT, INSERT, UPDATE, DELETE only | USAGE, SELECT (owned by allowlisted tables) |
| `scholarzone_v17_ro` | USAGE (no CREATE) | SELECT only | none |

No DDL privileges are granted to the runtime role. Note: PostgreSQL default `USAGE` on schema `public` for `PUBLIC` is left intact to avoid breaking unrelated platform roles; table ACLs + RLS are the boundary. This is verified explicitly.

### 4.3 RLS and policies

- `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` on all 31 allowlisted tables. **No** `FORCE ROW LEVEL SECURITY`.
- Two table-specific policies per table:
  - `sz_v17_runtime_all_<table>`: `FOR ALL TO scholarzone_v17_runtime USING (true) WITH CHECK (true)`.
  - `sz_v17_ro_select_<table>`: `FOR SELECT TO scholarzone_v17_ro USING (true)` (without it, the read-only role's SELECT grant would be blocked by RLS).
- No policy is created for `anon`, `authenticated`, `service_role`, or `PUBLIC`.
- No `auth.uid()` or Supabase Auth assumptions: ScholarZone uses custom application auth (`users` + opaque `user_sessions`), so authorization remains at the FastAPI layer. RLS here is a Supabase exposure boundary, not the app authorization layer.
- Existing policies for client roles cause the preflight to abort rather than being silently removed.

### 4.4 Idempotency and transaction

- Whole script runs in a single transaction (`BEGIN` / `COMMIT`) with `statement_timeout=60s` and `lock_timeout=5s`.
- `CREATE ROLE` guarded by existence checks; `ALTER ROLE` re-asserts attributes; `REVOKE`/`GRANT` statements are repeatable; own policies are `DROP POLICY IF EXISTS` then recreated.
- Re-running after a reviewed first application is safe; preflight still enforces table set, row count, and no client policies.

## 5. Verification (read-only script)

Run `verify_supabase_security.sql` after applying. It covers:

1. Table set vs. allowlist.
2. RLS enabled / `relforcerowsecurity=false` / owner is not an app role.
3. All policies, zero client-role policies, one runtime policy and one read-only SELECT policy per table.
4. Direct and effective table grants (including TRUNCATE/REFERENCES/TRIGGER flags), column-level grants.
5. Sequence ACLs and effective sequence privileges.
6. Role attributes, role memberships, and object ownership for the two app roles.
7. Explicit/effective schema privileges.
8. Default ACLs for `public`/global defaults.
9. PostgREST/Data API catalog settings (`pgrst.*`) and role settings.
10. Supplemental inventory: SECURITY DEFINER functions, views, publication membership (Realtime).

Expected results are documented next to each query.

## 6. Owner actions outside SQL (not performed here)

- Review both files against a live read-only catalog dump first (table list, owners, ACLs, default ACLs, migration history, Data API config).
- Confirm the target project identity (production vs. legacy) and take a backup/snapshot.
- Apply as the schema/migration owner, **not** as the runtime role.
- Set strong passwords for `scholarzone_v17_runtime` and `scholarzone_v17_ro` via secret store / interactive session; configure the FastAPI database URL to use the runtime role (or grant role membership); never commit secrets.
- In the Supabase Dashboard, check and, if unused, **disable the Data API (PostgREST), Storage, and Realtime**; confirm `public` is not an exposed schema; rotate/retire legacy anon and service_role keys; confirm no key is in client bundles or CI secrets.
- Re-run `verify_supabase_security.sql` and confirm the expected outputs; run backend smoke tests (health, catalogue read, authenticated user-scoped call) if the project is retained.

## 7. Rollback outline (owner, after review)

- Re-enable the previous state only with a change record: RLS is reversible per table with `ALTER TABLE ... DISABLE ROW LEVEL SECURITY`; `DROP POLICY` removes the runtime policies.
- Re-grant only specifically required privileges after review; do not restore broad `anon`/`authenticated` grants.
- Default ACL changes and revokes are reversible by explicit `GRANT`/`ALTER DEFAULT PRIVILEGES` only if a verified need exists.
- Do not drop tables or migration history as part of rollback.

## 8. Validation performed in this task

- Static SQL parsed with `pglast` (PostgreSQL parser): both files parsed OK (migration: 262 statements; verification: 24 statements). All four `DO` block PL/pgSQL bodies also parsed OK with `pglast.parse_plpgsql`.
- Statement audit: 31 table revokes, 31 RLS enables, 31 runtime policies, 31 read-only SELECT policies (unique names, max length 51), 31 runtime DML grants, 31 read-only SELECT grants; allowlists match across blocks; verification contains SELECT statements only.
- No local PostgreSQL server/binary (`psql`, `docker`, `initdb`) was available on this machine and `pgserver` had no compatible distribution, so the scripts were **not executed against a live PostgreSQL instance**. They must be reviewed and executed only by the owner against the audited target.
- No Supabase connection, no SQL execution, no cloud/secret changes, no commit.

## 9. Open items before any application

1. Reconcile the live 31-table list with the allowlist (especially runtime-created `scholarship_image_audit*` tables).
2. Confirm live role/ACL/owner state and default ACLs.
3. Confirm Data API exposure and whether the project is still needed.
4. Decide app connection cutover to `scholarzone_v17_runtime` (including password handling and Vercel env changes — out of scope here).
5. Owner/DBA approval and backup before executing the migration.
