-- remediate_readonly_role.sql
--
-- ScholarZone least-privilege reader role remediation (OWNER/DBA RUN ONLY).
--
-- Purpose:
--   Harden an existing read-only reader role (default: scholarzone_readonly) so
--   that it can only CONNECT to the target database, USAGE the target schema,
--   and SELECT from tables in that schema. Removes CREATEROLE, CREATEDB,
--   REPLICATION, BYPASSRLS, CREATE on database/schema, and any write grants.
--   Creates the role if it does not already exist.
--
-- Hard rules:
--   - Run as the database/schema/table owner or a DBA. Never run as the reader.
--   - Run inside a transaction (BEGIN/COMMIT below); any failed verification
--     raises an exception and rolls back all changes.
--   - This script performs NO credential changes. Do not put passwords or
--     connection strings in this file or in shell history.
--   - Review and obtain explicit owner approval before running in production.
--
-- Configurable parameters (edit these SET LOCAL lines before running):
--   scholarzone.reader_role      target reader role name (default scholarzone_readonly)
--   scholarzone.target_database  target database name (empty = current database)
--   scholarzone.target_schema    target schema name (default public)
--
-- Apply:
--   psql "$SCHOLARZONE_OWNER_DSN" -v ON_ERROR_STOP=1 -f backend/scripts/remediate_readonly_role.sql
--
-- Post-apply smoke test (run separately, as owner; see runbook):
--   SET ROLE scholarzone_readonly;
--   SELECT count(*) FROM public.scholarships;     -- expected: succeeds
--   INSERT INTO public.scholarships DEFAULT VALUES; -- expected: ERROR permission denied
--   RESET ROLE;
--
-- Optional credential rotation (separate step, run interactively by operator):
--   \password scholarzone_readonly
--   Then update the application connection string in the secret manager and
--   redeploy/restart. Never echo or paste the new credential into logs.

BEGIN;

SET LOCAL scholarzone.reader_role = 'scholarzone_readonly';
SET LOCAL scholarzone.target_database = '';
SET LOCAL scholarzone.target_schema = 'public';

-- ---------------------------------------------------------------------------
-- 1. INSPECTION (read-only; printed before any change)
-- ---------------------------------------------------------------------------

SELECT current_user AS connected_as,
       current_database() AS connected_database,
       current_setting('transaction_read_only') AS transaction_read_only;

-- Current role attributes.
SELECT rolname,
       rolsuper,
       rolinherit,
       rolcreaterole,
       rolcreatedb,
       rolcanlogin,
       rolreplication,
       rolbypassrls,
       rolconnlimit
FROM pg_roles
WHERE rolname = coalesce(nullif(current_setting('scholarzone.reader_role', true), ''), 'scholarzone_readonly');

-- Roles the reader inherits from (all are revoked below).
SELECT granted.rolname AS reader_is_member_of
FROM pg_auth_members m
JOIN pg_roles granted ON granted.oid = m.roleid
JOIN pg_roles member ON member.oid = m.member
WHERE member.rolname = coalesce(nullif(current_setting('scholarzone.reader_role', true), ''), 'scholarzone_readonly');

-- Database ACL for the target database.
SELECT datname,
       datacl,
       has_database_privilege(current_user, datname, 'CREATE') AS you_can_create
FROM pg_database
WHERE datname = coalesce(nullif(current_setting('scholarzone.target_database', true), ''), current_database());

-- Schema ACL for the target schema.
SELECT nspname,
       nspacl,
       has_schema_privilege(current_user, nspname, 'CREATE') AS you_can_create
FROM pg_namespace
WHERE nspname = coalesce(nullif(current_setting('scholarzone.target_schema', true), ''), 'public');

-- Table-level ACLs in the target schema.
SELECT c.relname,
       c.relkind,
       c.relacl
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = coalesce(nullif(current_setting('scholarzone.target_schema', true), ''), 'public')
  AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
ORDER BY c.relname;

-- ---------------------------------------------------------------------------
-- 2. ROLE HARDENING (idempotent)
-- ---------------------------------------------------------------------------
DO $$
DECLARE
    v_role text := coalesce(nullif(current_setting('scholarzone.reader_role', true), ''), 'scholarzone_readonly');
    v_db text := coalesce(nullif(current_setting('scholarzone.target_database', true), ''), current_database());
    v_schema text := coalesce(nullif(current_setting('scholarzone.target_schema', true), ''), 'public');
    v_membership record;
BEGIN
    IF v_role !~ '^[A-Za-z_][A-Za-z0-9_]*$' THEN
        RAISE EXCEPTION 'Invalid reader role name: %', v_role;
    END IF;
    IF v_db !~ '^[A-Za-z_][A-Za-z0-9_]*$' THEN
        RAISE EXCEPTION 'Invalid database name: %', v_db;
    END IF;
    IF v_schema !~ '^[A-Za-z_][A-Za-z0-9_]*$' THEN
        RAISE EXCEPTION 'Invalid schema name: %', v_schema;
    END IF;

    IF v_db <> current_database() THEN
        RAISE EXCEPTION 'Refusing to run: target database % does not match current database %', v_db, current_database();
    END IF;

    IF v_role = current_user OR v_role = session_user THEN
        RAISE EXCEPTION 'Refusing to run: reader role % must not be the executing role (current_user=%, session_user=%)', v_role, current_user, session_user;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_database WHERE datname = v_db AND pg_get_userbyid(datdba) = v_role
    ) OR EXISTS (
        SELECT 1 FROM pg_namespace WHERE nspname = v_schema AND pg_get_userbyid(nspowner) = v_role
    ) THEN
        RAISE EXCEPTION 'Refusing to run: reader role % must not own target database % or schema %', v_role, v_db, v_schema;
    END IF;

    -- Create the replacement reader role if it does not exist yet.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_role) THEN
        EXECUTE format(
            'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
            v_role
        );
        RAISE NOTICE 'Created reader role %', v_role;
    ELSE
        RAISE NOTICE 'Reader role % exists; hardening in place', v_role;
    END IF;

    -- Remove every privileged role attribute from the reader.
    EXECUTE format(
        'ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
        v_role
    );

    -- Remove inherited/group memberships so no privileged role is inherited.
    FOR v_membership IN
        SELECT granted.rolname AS granted_role
        FROM pg_auth_members m
        JOIN pg_roles granted ON granted.oid = m.roleid
        JOIN pg_roles member ON member.oid = m.member
        WHERE member.rolname = v_role
    LOOP
        EXECUTE format('REVOKE %I FROM %I', v_membership.granted_role, v_role);
        RAISE NOTICE 'Revoked membership of % from %', v_membership.granted_role, v_role;
    END LOOP;

    -- Database privileges: only CONNECT for the reader; no CREATE from PUBLIC.
    -- PUBLIC TEMPORARY is intentionally NOT revoked here; it requires an explicit
    -- owner/DBA decision (see DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md).
    EXECUTE format('REVOKE ALL PRIVILEGES ON DATABASE %I FROM %I', v_db, v_role);
    EXECUTE format('REVOKE CREATE ON DATABASE %I FROM PUBLIC', v_db);
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', v_db, v_role);

    -- Schema privileges: only USAGE for the reader; no CREATE from PUBLIC.
    EXECUTE format('REVOKE ALL PRIVILEGES ON SCHEMA %I FROM %I', v_schema, v_role);
    EXECUTE format('REVOKE CREATE ON SCHEMA %I FROM PUBLIC', v_schema);
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', v_schema, v_role);

    -- Table privileges: SELECT only. Strip all write privileges from reader and PUBLIC.
    EXECUTE format('REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA %I FROM %I', v_schema, v_role);
    EXECUTE format(
        'REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA %I FROM PUBLIC',
        v_schema
    );
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', v_schema, v_role);

    -- Sequence privileges: no sequence access is required for table SELECT.
    EXECUTE format('REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA %I FROM %I', v_schema, v_role);
    EXECUTE format('REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA %I FROM PUBLIC', v_schema);

    -- Default privileges for future objects created by this executing role.
    -- (Run this script as the same role that owns/creates tables, or repeat then.)
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON TABLES FROM %I', v_schema, v_role);
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLES FROM PUBLIC',
        v_schema
    );
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT ON TABLES TO %I', v_schema, v_role);
END $$;

-- ---------------------------------------------------------------------------
-- 3. VERIFICATION (fails loudly; rolls back transaction on violation)
-- ---------------------------------------------------------------------------
DO $$
DECLARE
    v_role text := coalesce(nullif(current_setting('scholarzone.reader_role', true), ''), 'scholarzone_readonly');
    v_db text := coalesce(nullif(current_setting('scholarzone.target_database', true), ''), current_database());
    v_schema text := coalesce(nullif(current_setting('scholarzone.target_schema', true), ''), 'public');
    v_role_row record;
    v_rel record;
    v_rel_name text;
    v_priv text;
    v_write_privs text[] := ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'];
BEGIN
    SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls, rolcanlogin
    INTO v_role_row
    FROM pg_roles
    WHERE rolname = v_role;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Verification failed: role % does not exist', v_role;
    END IF;

    IF v_role_row.rolsuper OR v_role_row.rolcreaterole OR v_role_row.rolcreatedb
       OR v_role_row.rolreplication OR v_role_row.rolbypassrls THEN
        RAISE EXCEPTION 'Verification failed: role % still has privileged attributes (CREATEROLE=%, CREATEDB=%, REPLICATION=%, BYPASSRLS=%, SUPERUSER=%)',
            v_role, v_role_row.rolcreaterole, v_role_row.rolcreatedb,
            v_role_row.rolreplication, v_role_row.rolbypassrls, v_role_row.rolsuper;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_auth_members m
        JOIN pg_roles member ON member.oid = m.member
        WHERE member.rolname = v_role
    ) THEN
        RAISE EXCEPTION 'Verification failed: role % still inherits another role', v_role;
    END IF;

    IF has_database_privilege(v_role, v_db, 'CREATE') THEN
        RAISE EXCEPTION 'Verification failed: role % still has CREATE on database %', v_role, v_db;
    END IF;
    IF NOT has_database_privilege(v_role, v_db, 'CONNECT') THEN
        RAISE EXCEPTION 'Verification failed: role % lacks CONNECT on database %', v_role, v_db;
    END IF;

    IF has_schema_privilege(v_role, v_schema, 'CREATE') THEN
        RAISE EXCEPTION 'Verification failed: role % still has CREATE on schema %', v_role, v_schema;
    END IF;
    IF NOT has_schema_privilege(v_role, v_schema, 'USAGE') THEN
        RAISE EXCEPTION 'Verification failed: role % lacks USAGE on schema %', v_role, v_schema;
    END IF;

    FOR v_rel IN
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = v_schema
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
    LOOP
        v_rel_name := format('%I.%I', v_schema, v_rel.relname);

        FOREACH v_priv IN ARRAY v_write_privs
        LOOP
            IF has_table_privilege(v_role, v_rel_name, v_priv) THEN
                RAISE EXCEPTION 'Verification failed: role % still has % on %', v_role, v_priv, v_rel_name;
            END IF;
        END LOOP;

        IF NOT has_table_privilege(v_role, v_rel_name, 'SELECT') THEN
            RAISE EXCEPTION 'Verification failed: role % lacks SELECT on %', v_role, v_rel_name;
        END IF;
    END LOOP;

    RAISE NOTICE 'Verification passed: role % is least-privilege (CONNECT + USAGE + SELECT only)', v_role;
END $$;

COMMIT;

-- ---------------------------------------------------------------------------
-- 4. POST-COMMIT OPERATOR CHECKS (run separately as owner; never as the app)
-- ---------------------------------------------------------------------------
-- 1) Confirm attributes:
--      SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
--      FROM pg_roles WHERE rolname = 'scholarzone_readonly';
--    Expected: all false.
-- 2) Confirm read succeeds and write is rejected using SET ROLE:
--      SET ROLE scholarzone_readonly;
--      SELECT count(*) FROM public.scholarships;        -- expected: succeeds
--      INSERT INTO public.scholarships DEFAULT VALUES;  -- expected: ERROR permission denied
--      CREATE TABLE public.should_fail (id int);        -- expected: ERROR permission denied
--      RESET ROLE;
-- 3) Confirm the application connection uses this role (see runbook) and update
--    the connection string/secret only after owner approval.
-- 4) Optional credential rotation (do NOT place the credential in this file):
--      \password scholarzone_readonly
--    Then rotate the secret in the secret manager and restart/redeploy the app.
