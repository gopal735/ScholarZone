# Least-Privilege Database Role Remediation Runbook (Owner-Run)

- Date: 2026-12-29
- Scope: ScholarZone production PostgreSQL reader role (`scholarzone_readonly` or replacement)
- Artifact: `backend/scripts/remediate_readonly_role.sql`
- Status: **Owner/ DBA run only. Not executed in this session. No production DB connection, role change, commit, or push was performed.**
- Requires explicit owner approval before running in production.

## Why

Production currently has a role named `scholarzone_readonly` with `CREATEROLE=true`,
`CREATEDB=true`, `REPLICATION=true`, `BYPASSRLS=true`, and `CREATE` on the database.
That is not least-privilege. A true read-only application/audit reader must have only:

- Login (if used directly by an application connection) and no privileged attributes:
  `NOSUPERUSER`, `NOCREATEROLE`, `NOCREATEDB`, `NOREPLICATION`, `NOBYPASSRLS`.
- `CONNECT` on the target database (no `CREATE`, no `TEMP` requirement).
- `USAGE` on the target schema (no `CREATE`).
- `SELECT` on tables in `public` only — **no** `INSERT`, `UPDATE`, `DELETE`,
  `TRUNCATE`, `REFERENCES`, or `TRIGGER`.
- No memberships in privileged roles and no `PUBLIC` write escalation path.

This remediation hardens an existing reader role or creates a replacement role,
revokes the broad attributes/privileges, grants the minimum above, and fails loudly
(rolling back the transaction) if any forbidden privilege remains.

## What this does NOT solve

- This does **not** resolve production migration or backup/restore blockers
  (schema drift, Task 3 read-only inventory, Task 4 encrypted backup/restore evidence,
  Task 5 deploy/health, Task 6 purge approval). Those remain separate owner-run work.
- This does **not** rotate credentials automatically and does **not** edit application
  config/secret stores. Credential rotation and connection-string updates are separate,
  approved steps.
- This does **not** harden other roles, revoke `PUBLIC` `CONNECT`/`TEMP`, or audit
  `SECURITY DEFINER` functions and other schemas.

## Before you start (preflight, read-only)

1. Obtain explicit owner approval and a change window.
2. Confirm which role the application actually connects as. Check config/secret
   **names only** (never print values), e.g. inspect the deployed environment's
   `DATABASE_URL`/`SCHOLARZONE_DATABASE_URL` role portion, or ask in the DB:
   ```sql
   SELECT usename, application_name, client_addr, state
   FROM pg_stat_activity
   WHERE datname = current_database()
   ORDER BY backend_start DESC;
   ```
   Do not dump connection strings or logs containing DSNs. If the app uses the owner
   role instead of the reader, this remediation will not change app behavior until
   the connection is switched to the reader role (approval required).
3. Capture the current state as evidence (redacted) using the inspection queries at
   the top of `backend/scripts/remediate_readonly_role.sql`.
4. Take/confirm a current backup or have restore confidence for the target database
   per the production backup runbook (this script is transactional, but changes are
   still production changes).
5. Decide: harden `scholarzone_readonly` in place, or create a replacement reader
   role (e.g. `scholarzone_reader_v2`) by editing the `SET LOCAL scholarzone.reader_role`
   line in the script, then cut over the application connection.

## Apply (owner/DBA only, single transaction)

Run from the repo root with the owner DSN supplied via your secret tooling. **Never
echo, log, or print the DSN or any password.**

```powershell
psql "$env:SCHOLARZONE_OWNER_DSN" -v ON_ERROR_STOP=1 -f backend/scripts/remediate_readonly_role.sql
```

The script:

1. Prints current role attributes, memberships, and database/schema/table ACLs.
2. Creates the reader role if absent (configurable via `scholarzone.reader_role`,
   `scholarzone.target_database`, `scholarzone.target_schema`; default
   `scholarzone_readonly` / current database / `public`).
3. Runs `ALTER ROLE ... NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`.
4. Revokes role memberships and all non-reader database/schema/table/sequence grants.
5. Revokes `CREATE` on database/schema and table write privileges from `PUBLIC`.
6. Grants `CONNECT` on database, `USAGE` on schema, `SELECT` on all tables in `public`,
   and sets default table privileges for future objects created by the running role.
7. Verifies attributes, memberships, and privileges; raises an error and rolls back
   if anything forbidden remains.
8. Commits only if verification passes.

The script never contains credentials and never runs `ALTER ROLE ... PASSWORD`.

## Verify after commit

Run as owner (not as the application):

```sql
SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
FROM pg_roles
WHERE rolname = 'scholarzone_readonly';
-- Expected: all boolean columns false.

SELECT has_database_privilege('scholarzone_readonly', current_database(), 'CONNECT') AS can_connect,
       has_database_privilege('scholarzone_readonly', current_database(), 'CREATE')  AS can_create_db,
       has_schema_privilege('scholarzone_readonly', 'public', 'USAGE')                AS can_use_schema,
       has_schema_privilege('scholarzone_readonly', 'public', 'CREATE')               AS can_create_schema;
-- Expected: t, f, t, f.
```

Confirm writes are rejected and reads succeed:

```sql
SET ROLE scholarzone_readonly;
SELECT count(*) FROM public.scholarships;        -- expected: succeeds
INSERT INTO public.scholarships DEFAULT VALUES;  -- expected: ERROR: permission denied
CREATE TABLE public.should_fail (id int);        -- expected: ERROR: permission denied
RESET ROLE;
```

Then verify through the actual application connection:
- Confirm the connection role is `scholarzone_readonly` (see preflight query).
- Run a read-only API/health check (e.g. `/api/health`, `/api/scholarships/stats`).
- Confirm no write path is needed by this role. If a write is needed, stop and
  re-scope — do not grant broad attributes back.

## Credential rotation (optional, separate approved step)

1. Rotate the reader credential interactively as owner/DBA: run `\password scholarzone_readonly`
   in `psql` (prompts without echoing; do not pass a password on the command line or
   in SQL files).
2. Update the application connection string in the secret manager (not in git).
3. Restart/redeploy the app and re-run the verification above.
4. Never print secrets, DSNs, or tokens in tickets, logs, chat, or evidence files.

## Rollback plan

- Because the script is a single transaction, failures during apply/verification
  leave the database unchanged.
- If the application breaks after commit and rollback is approved, restore the
  pre-change state captured during inspection:
  - Use the captured ACLs/attributes evidence; restore only the minimum required
    application grants or memberships needed to restore service.
  - Do **not** re-grant `BYPASSRLS`, `REPLICATION`, `CREATEDB`, or `CREATEROLE` unless
    the owner explicitly approves an incident rollback.
  - If you created a replacement role, switch the connection back and drop the
    replacement only after confirming no sessions use it:
    `SELECT pg_terminate_backend(pid) ...` / `DROP ROLE <role>` per owner procedure.
- Re-run the verification section after any rollback action.

## References

- Script: `backend/scripts/remediate_readonly_role.sql`
- Artifact test: `backend/tests/test_readonly_role_remediation_artifact.py`
- Related production blockers: `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md`
