-- =============================================================================
-- ScholarZone v17 - Supabase security hardening
-- File: backend/scripts/supabase/20261231_supabase_security_hardening.sql
-- =============================================================================
-- STATUS: DESIGN ONLY - NOT APPLIED.
-- Do not execute until this file has been reviewed against the live catalog
-- and approved by the project owner / DBA. See:
--   docs/operations/production/SUPABASE_SECURITY_MIGRATION_PLAN_2026-12-31.md
--
-- Target metadata this file is designed against (2026-12-31):
--   - 31 tables in schema public, all with 0 rows
--   - 3 records in supabase_migrations.schema_migrations
--   - RLS disabled on all 31 tables
--   - anon / authenticated / service_role currently hold no SELECT/INSERT/UPDATE
--     but do hold REFERENCES / TRIGGER / TRUNCATE
--
-- Properties of this script:
--   - Fails closed if the public table set differs from the reviewed allowlist,
--     if any allowlisted table is non-empty, if migration history is not 3,
--     or if unsafe anon/authenticated policies already exist.
--   - Never drops, truncates or resets any table.
--   - Never modifies supabase_migrations records.
--   - Never grants anything to anon, authenticated, service_role or PUBLIC.
--   - Creates roles WITHOUT passwords. The owner sets passwords out-of-band.
--   - Enables RLS but deliberately does NOT use FORCE ROW LEVEL SECURITY.
--   - Adds per-table policies for scholarzone_v17_runtime and a SELECT
--     policy for scholarzone_v17_ro.
--   - Does not use auth.uid() (application auth is custom).
--   - Is transactional and idempotent (safe to re-run after review).
-- =============================================================================

BEGIN;

SET LOCAL statement_timeout = '60s';
SET LOCAL lock_timeout = '5s';

-- -----------------------------------------------------------------------------
-- 1. PREFLIGHT (fail closed)
-- -----------------------------------------------------------------------------
DO $preflight$
DECLARE
    expected_tables constant text[] := ARRAY[
        'approved_sources',
        'application_checklist_items',
        'application_records',
        'contact_templates',
        'content_fingerprints',
        'deleted_closed_scholarships',
        'discovery_candidates',
        'image_reviews',
        'knowledge_edges',
        'knowledge_nodes',
        'maintenance_cursors',
        'maintenance_runs',
        'maintenance_slots',
        'professor_availability',
        'professor_outreach_records',
        'professor_profiles',
        'purge_execution_ledger',
        'saved_scholarships',
        'scholarship_fetch_attempts',
        'scholarship_professor_links',
        'scholarship_restore_records',
        'scholarship_reviews',
        'scholarship_snapshots',
        'scholarship_supervisor_coverage',
        'scholarship_verification_history',
        'scholarships',
        'source_health',
        'student_profiles',
        'supervisor_source_evidence',
        'user_sessions',
        'users'
    ];
    actual_tables text[];
    missing_tables text[];
    unexpected_tables text[];
    offending_owners text[];
    unsafe_policies text[];
    non_empty_tables text[];
    migration_count bigint;
    row_count bigint;
    t text;
BEGIN
    IF current_user IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro') THEN
        RAISE EXCEPTION
            'Preflight failed: apply as the migration owner, not as runtime/read-only role (current_user=%)',
            current_user;
    END IF;

    -- Public base/partitioned tables only. Supabase-managed schemas (auth,
    -- storage, realtime, extensions, graphql, vault, supabase_migrations, ...)
    -- are never in public and are not counted. spatial_ref_sys is excluded
    -- because it is an extension-managed table, not an application table.
    SELECT array_agg(c.relname ORDER BY c.relname)
      INTO actual_tables
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relkind IN ('r', 'p')
       AND c.relname NOT IN ('spatial_ref_sys');

    SELECT array_agg(e ORDER BY e)
      INTO missing_tables
      FROM unnest(expected_tables) AS e
     WHERE NOT (e = ANY (COALESCE(actual_tables, ARRAY[]::text[])));

    SELECT array_agg(a ORDER BY a)
      INTO unexpected_tables
      FROM unnest(COALESCE(actual_tables, ARRAY[]::text[])) AS a
     WHERE NOT (a = ANY (expected_tables));

    IF actual_tables IS NULL
       OR COALESCE(array_length(actual_tables, 1), 0) <> array_length(expected_tables, 1)
       OR missing_tables IS NOT NULL
       OR unexpected_tables IS NOT NULL THEN
        RAISE EXCEPTION
            'Preflight failed: public table set differs from the reviewed 31-table allowlist (expected=%, actual=%, missing=%, unexpected=%)',
            array_length(expected_tables, 1),
            COALESCE(array_length(actual_tables, 1), 0),
            COALESCE(missing_tables, ARRAY[]::text[]),
            COALESCE(unexpected_tables, ARRAY[]::text[]);
    END IF;

    -- The runtime and read-only roles must never own application tables.
    SELECT array_agg(c.relname || ' (owner=' || pg_get_userbyid(c.relowner) || ')' ORDER BY c.relname)
      INTO offending_owners
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relkind IN ('r', 'p')
       AND c.relname = ANY (expected_tables)
       AND pg_get_userbyid(c.relowner) IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro');

    IF offending_owners IS NOT NULL THEN
        RAISE EXCEPTION
            'Preflight failed: runtime/read-only role owns application tables; ownership must remain separate (%)',
            offending_owners;
    END IF;

    -- If client-facing policies already exist, stop and require manual review.
    SELECT array_agg(p.tablename || '.' || p.policyname ORDER BY p.tablename, p.policyname)
      INTO unsafe_policies
      FROM pg_policies p
     WHERE p.schemaname = 'public'
       AND p.tablename = ANY (expected_tables)
       AND (p.roles && ARRAY['anon', 'authenticated', 'service_role']::name[]
            OR 'public'::name = ANY (p.roles));

    IF unsafe_policies IS NOT NULL THEN
        RAISE EXCEPTION
            'Preflight failed: existing policies target anon/authenticated/service_role/PUBLIC; review before applying (%)',
            unsafe_policies;
    END IF;

    -- Target metadata says all 31 tables have 0 rows.
    FOREACH t IN ARRAY expected_tables LOOP
        EXECUTE format('SELECT count(*) FROM public.%I', t) INTO row_count;
        IF row_count <> 0 THEN
            non_empty_tables := array_append(non_empty_tables, format('%s=%s', t, row_count));
        END IF;
    END LOOP;

    IF non_empty_tables IS NOT NULL THEN
        RAISE EXCEPTION
            'Preflight failed: target metadata expects 0 rows in every allowlisted table; non-empty: %',
            non_empty_tables;
    END IF;

    -- Read-only consistency check on migration history (never modified here).
    IF to_regclass('supabase_migrations.schema_migrations') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM supabase_migrations.schema_migrations' INTO migration_count;
        IF migration_count <> 3 THEN
            RAISE EXCEPTION
                'Preflight failed: expected 3 migration-history records, found %',
                migration_count;
        END IF;
    ELSE
        RAISE NOTICE
            'supabase_migrations.schema_migrations not present; migration-history count check skipped';
    END IF;

    RAISE NOTICE
        'Preflight passed: 31 allowlisted public tables, 0 rows, no unsafe policies or owners';
END
$preflight$;

-- -----------------------------------------------------------------------------
-- 2. ROLES (no passwords are set or stored here)
-- -----------------------------------------------------------------------------
-- The project owner must set passwords out-of-band, e.g. interactively:
--   ALTER ROLE scholarzone_v17_runtime PASSWORD '<from-secret-store>';
--   ALTER ROLE scholarzone_v17_ro      PASSWORD '<from-secret-store>';
-- and must never commit them. The application must be granted membership in /
-- configured to connect as scholarzone_v17_runtime (or use its credentials).
-- -----------------------------------------------------------------------------
DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scholarzone_v17_runtime') THEN
        EXECUTE 'CREATE ROLE scholarzone_v17_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scholarzone_v17_ro') THEN
        EXECUTE 'CREATE ROLE scholarzone_v17_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS';
    END IF;
END
$roles$;

-- Enforce attributes on existing roles without touching passwords.
ALTER ROLE scholarzone_v17_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE scholarzone_v17_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

-- -----------------------------------------------------------------------------
-- 3. SCHEMA PRIVILEGES
-- -----------------------------------------------------------------------------
-- Direct schema privileges are removed from Supabase client roles. PUBLIC
-- keeps the PostgreSQL default USAGE on schema public; table ACLs and RLS are
-- the security boundary for application tables.
REVOKE ALL PRIVILEGES ON SCHEMA public FROM anon, authenticated, service_role;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO scholarzone_v17_runtime, scholarzone_v17_ro;
REVOKE CREATE ON SCHEMA public FROM scholarzone_v17_runtime, scholarzone_v17_ro;

-- -----------------------------------------------------------------------------
-- 4. DEFAULT PRIVILEGES for future objects created by the migration owner
-- -----------------------------------------------------------------------------
-- ALTER DEFAULT PRIVILEGES only affects the role that executes this block
-- (current_user). Run this script as the schema/migration owner.
DO $default_acl$
BEGIN
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL PRIVILEGES ON TABLES FROM PUBLIC, anon, authenticated, service_role',
        current_user);
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL PRIVILEGES ON SEQUENCES FROM PUBLIC, anon, authenticated, service_role',
        current_user);
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL PRIVILEGES ON FUNCTIONS FROM PUBLIC, anon, authenticated, service_role',
        current_user);
END
$default_acl$;

-- -----------------------------------------------------------------------------
-- 5. PER-TABLE HARDENING (31 allowlisted tables)
-- -----------------------------------------------------------------------------
-- For each table:
--   * revoke ALL privileges (including REFERENCES, TRIGGER, TRUNCATE) from
--     anon, authenticated, service_role and PUBLIC
--   * enable RLS (never FORCE - the owner must remain separate and bypass RLS)
--   * add one ALL policy for scholarzone_v17_runtime and one SELECT policy
--     for scholarzone_v17_ro (authorization stays at the FastAPI layer;
--     no auth.uid() usage)
--   * grant runtime SELECT/INSERT/UPDATE/DELETE and read-only role SELECT
-- -----------------------------------------------------------------------------

-- approved_sources
REVOKE ALL PRIVILEGES ON TABLE public.approved_sources FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.approved_sources ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_approved_sources ON public.approved_sources;
CREATE POLICY sz_v17_runtime_all_approved_sources ON public.approved_sources
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_approved_sources ON public.approved_sources;
CREATE POLICY sz_v17_ro_select_approved_sources ON public.approved_sources
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.approved_sources TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.approved_sources TO scholarzone_v17_ro;

-- application_checklist_items
REVOKE ALL PRIVILEGES ON TABLE public.application_checklist_items FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.application_checklist_items ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_application_checklist_items ON public.application_checklist_items;
CREATE POLICY sz_v17_runtime_all_application_checklist_items ON public.application_checklist_items
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_application_checklist_items ON public.application_checklist_items;
CREATE POLICY sz_v17_ro_select_application_checklist_items ON public.application_checklist_items
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.application_checklist_items TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.application_checklist_items TO scholarzone_v17_ro;

-- application_records
REVOKE ALL PRIVILEGES ON TABLE public.application_records FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.application_records ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_application_records ON public.application_records;
CREATE POLICY sz_v17_runtime_all_application_records ON public.application_records
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_application_records ON public.application_records;
CREATE POLICY sz_v17_ro_select_application_records ON public.application_records
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.application_records TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.application_records TO scholarzone_v17_ro;

-- contact_templates
REVOKE ALL PRIVILEGES ON TABLE public.contact_templates FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.contact_templates ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_contact_templates ON public.contact_templates;
CREATE POLICY sz_v17_runtime_all_contact_templates ON public.contact_templates
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_contact_templates ON public.contact_templates;
CREATE POLICY sz_v17_ro_select_contact_templates ON public.contact_templates
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.contact_templates TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.contact_templates TO scholarzone_v17_ro;

-- content_fingerprints
REVOKE ALL PRIVILEGES ON TABLE public.content_fingerprints FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.content_fingerprints ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_content_fingerprints ON public.content_fingerprints;
CREATE POLICY sz_v17_runtime_all_content_fingerprints ON public.content_fingerprints
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_content_fingerprints ON public.content_fingerprints;
CREATE POLICY sz_v17_ro_select_content_fingerprints ON public.content_fingerprints
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.content_fingerprints TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.content_fingerprints TO scholarzone_v17_ro;

-- deleted_closed_scholarships
REVOKE ALL PRIVILEGES ON TABLE public.deleted_closed_scholarships FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.deleted_closed_scholarships ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_deleted_closed_scholarships ON public.deleted_closed_scholarships;
CREATE POLICY sz_v17_runtime_all_deleted_closed_scholarships ON public.deleted_closed_scholarships
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_deleted_closed_scholarships ON public.deleted_closed_scholarships;
CREATE POLICY sz_v17_ro_select_deleted_closed_scholarships ON public.deleted_closed_scholarships
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.deleted_closed_scholarships TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.deleted_closed_scholarships TO scholarzone_v17_ro;

-- discovery_candidates
REVOKE ALL PRIVILEGES ON TABLE public.discovery_candidates FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.discovery_candidates ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_discovery_candidates ON public.discovery_candidates;
CREATE POLICY sz_v17_runtime_all_discovery_candidates ON public.discovery_candidates
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_discovery_candidates ON public.discovery_candidates;
CREATE POLICY sz_v17_ro_select_discovery_candidates ON public.discovery_candidates
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.discovery_candidates TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.discovery_candidates TO scholarzone_v17_ro;

-- image_reviews
REVOKE ALL PRIVILEGES ON TABLE public.image_reviews FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.image_reviews ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_image_reviews ON public.image_reviews;
CREATE POLICY sz_v17_runtime_all_image_reviews ON public.image_reviews
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_image_reviews ON public.image_reviews;
CREATE POLICY sz_v17_ro_select_image_reviews ON public.image_reviews
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.image_reviews TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.image_reviews TO scholarzone_v17_ro;

-- knowledge_edges
REVOKE ALL PRIVILEGES ON TABLE public.knowledge_edges FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.knowledge_edges ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_knowledge_edges ON public.knowledge_edges;
CREATE POLICY sz_v17_runtime_all_knowledge_edges ON public.knowledge_edges
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_knowledge_edges ON public.knowledge_edges;
CREATE POLICY sz_v17_ro_select_knowledge_edges ON public.knowledge_edges
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.knowledge_edges TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.knowledge_edges TO scholarzone_v17_ro;

-- knowledge_nodes
REVOKE ALL PRIVILEGES ON TABLE public.knowledge_nodes FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.knowledge_nodes ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_knowledge_nodes ON public.knowledge_nodes;
CREATE POLICY sz_v17_runtime_all_knowledge_nodes ON public.knowledge_nodes
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_knowledge_nodes ON public.knowledge_nodes;
CREATE POLICY sz_v17_ro_select_knowledge_nodes ON public.knowledge_nodes
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.knowledge_nodes TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.knowledge_nodes TO scholarzone_v17_ro;

-- maintenance_cursors
REVOKE ALL PRIVILEGES ON TABLE public.maintenance_cursors FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.maintenance_cursors ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_maintenance_cursors ON public.maintenance_cursors;
CREATE POLICY sz_v17_runtime_all_maintenance_cursors ON public.maintenance_cursors
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_maintenance_cursors ON public.maintenance_cursors;
CREATE POLICY sz_v17_ro_select_maintenance_cursors ON public.maintenance_cursors
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.maintenance_cursors TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.maintenance_cursors TO scholarzone_v17_ro;

-- maintenance_runs
REVOKE ALL PRIVILEGES ON TABLE public.maintenance_runs FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.maintenance_runs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_maintenance_runs ON public.maintenance_runs;
CREATE POLICY sz_v17_runtime_all_maintenance_runs ON public.maintenance_runs
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_maintenance_runs ON public.maintenance_runs;
CREATE POLICY sz_v17_ro_select_maintenance_runs ON public.maintenance_runs
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.maintenance_runs TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.maintenance_runs TO scholarzone_v17_ro;

-- maintenance_slots
REVOKE ALL PRIVILEGES ON TABLE public.maintenance_slots FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.maintenance_slots ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_maintenance_slots ON public.maintenance_slots;
CREATE POLICY sz_v17_runtime_all_maintenance_slots ON public.maintenance_slots
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_maintenance_slots ON public.maintenance_slots;
CREATE POLICY sz_v17_ro_select_maintenance_slots ON public.maintenance_slots
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.maintenance_slots TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.maintenance_slots TO scholarzone_v17_ro;

-- professor_availability
REVOKE ALL PRIVILEGES ON TABLE public.professor_availability FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.professor_availability ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_professor_availability ON public.professor_availability;
CREATE POLICY sz_v17_runtime_all_professor_availability ON public.professor_availability
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_professor_availability ON public.professor_availability;
CREATE POLICY sz_v17_ro_select_professor_availability ON public.professor_availability
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.professor_availability TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.professor_availability TO scholarzone_v17_ro;

-- professor_outreach_records
REVOKE ALL PRIVILEGES ON TABLE public.professor_outreach_records FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.professor_outreach_records ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_professor_outreach_records ON public.professor_outreach_records;
CREATE POLICY sz_v17_runtime_all_professor_outreach_records ON public.professor_outreach_records
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_professor_outreach_records ON public.professor_outreach_records;
CREATE POLICY sz_v17_ro_select_professor_outreach_records ON public.professor_outreach_records
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.professor_outreach_records TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.professor_outreach_records TO scholarzone_v17_ro;

-- professor_profiles
REVOKE ALL PRIVILEGES ON TABLE public.professor_profiles FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.professor_profiles ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_professor_profiles ON public.professor_profiles;
CREATE POLICY sz_v17_runtime_all_professor_profiles ON public.professor_profiles
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_professor_profiles ON public.professor_profiles;
CREATE POLICY sz_v17_ro_select_professor_profiles ON public.professor_profiles
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.professor_profiles TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.professor_profiles TO scholarzone_v17_ro;

-- purge_execution_ledger
REVOKE ALL PRIVILEGES ON TABLE public.purge_execution_ledger FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.purge_execution_ledger ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_purge_execution_ledger ON public.purge_execution_ledger;
CREATE POLICY sz_v17_runtime_all_purge_execution_ledger ON public.purge_execution_ledger
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_purge_execution_ledger ON public.purge_execution_ledger;
CREATE POLICY sz_v17_ro_select_purge_execution_ledger ON public.purge_execution_ledger
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.purge_execution_ledger TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.purge_execution_ledger TO scholarzone_v17_ro;

-- saved_scholarships
REVOKE ALL PRIVILEGES ON TABLE public.saved_scholarships FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.saved_scholarships ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_saved_scholarships ON public.saved_scholarships;
CREATE POLICY sz_v17_runtime_all_saved_scholarships ON public.saved_scholarships
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_saved_scholarships ON public.saved_scholarships;
CREATE POLICY sz_v17_ro_select_saved_scholarships ON public.saved_scholarships
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.saved_scholarships TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.saved_scholarships TO scholarzone_v17_ro;

-- scholarship_fetch_attempts
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_fetch_attempts FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_fetch_attempts ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_fetch_attempts ON public.scholarship_fetch_attempts;
CREATE POLICY sz_v17_runtime_all_scholarship_fetch_attempts ON public.scholarship_fetch_attempts
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_fetch_attempts ON public.scholarship_fetch_attempts;
CREATE POLICY sz_v17_ro_select_scholarship_fetch_attempts ON public.scholarship_fetch_attempts
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_fetch_attempts TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_fetch_attempts TO scholarzone_v17_ro;

-- scholarship_professor_links
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_professor_links FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_professor_links ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_professor_links ON public.scholarship_professor_links;
CREATE POLICY sz_v17_runtime_all_scholarship_professor_links ON public.scholarship_professor_links
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_professor_links ON public.scholarship_professor_links;
CREATE POLICY sz_v17_ro_select_scholarship_professor_links ON public.scholarship_professor_links
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_professor_links TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_professor_links TO scholarzone_v17_ro;

-- scholarship_restore_records
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_restore_records FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_restore_records ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_restore_records ON public.scholarship_restore_records;
CREATE POLICY sz_v17_runtime_all_scholarship_restore_records ON public.scholarship_restore_records
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_restore_records ON public.scholarship_restore_records;
CREATE POLICY sz_v17_ro_select_scholarship_restore_records ON public.scholarship_restore_records
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_restore_records TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_restore_records TO scholarzone_v17_ro;

-- scholarship_reviews
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_reviews FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_reviews ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_reviews ON public.scholarship_reviews;
CREATE POLICY sz_v17_runtime_all_scholarship_reviews ON public.scholarship_reviews
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_reviews ON public.scholarship_reviews;
CREATE POLICY sz_v17_ro_select_scholarship_reviews ON public.scholarship_reviews
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_reviews TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_reviews TO scholarzone_v17_ro;

-- scholarship_snapshots
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_snapshots FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_snapshots ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_snapshots ON public.scholarship_snapshots;
CREATE POLICY sz_v17_runtime_all_scholarship_snapshots ON public.scholarship_snapshots
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_snapshots ON public.scholarship_snapshots;
CREATE POLICY sz_v17_ro_select_scholarship_snapshots ON public.scholarship_snapshots
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_snapshots TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_snapshots TO scholarzone_v17_ro;

-- scholarship_supervisor_coverage
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_supervisor_coverage FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_supervisor_coverage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_supervisor_coverage ON public.scholarship_supervisor_coverage;
CREATE POLICY sz_v17_runtime_all_scholarship_supervisor_coverage ON public.scholarship_supervisor_coverage
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_supervisor_coverage ON public.scholarship_supervisor_coverage;
CREATE POLICY sz_v17_ro_select_scholarship_supervisor_coverage ON public.scholarship_supervisor_coverage
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_supervisor_coverage TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_supervisor_coverage TO scholarzone_v17_ro;

-- scholarship_verification_history
REVOKE ALL PRIVILEGES ON TABLE public.scholarship_verification_history FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarship_verification_history ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarship_verification_history ON public.scholarship_verification_history;
CREATE POLICY sz_v17_runtime_all_scholarship_verification_history ON public.scholarship_verification_history
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarship_verification_history ON public.scholarship_verification_history;
CREATE POLICY sz_v17_ro_select_scholarship_verification_history ON public.scholarship_verification_history
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarship_verification_history TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarship_verification_history TO scholarzone_v17_ro;

-- scholarships
REVOKE ALL PRIVILEGES ON TABLE public.scholarships FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.scholarships ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_scholarships ON public.scholarships;
CREATE POLICY sz_v17_runtime_all_scholarships ON public.scholarships
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_scholarships ON public.scholarships;
CREATE POLICY sz_v17_ro_select_scholarships ON public.scholarships
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.scholarships TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.scholarships TO scholarzone_v17_ro;

-- source_health
REVOKE ALL PRIVILEGES ON TABLE public.source_health FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.source_health ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_source_health ON public.source_health;
CREATE POLICY sz_v17_runtime_all_source_health ON public.source_health
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_source_health ON public.source_health;
CREATE POLICY sz_v17_ro_select_source_health ON public.source_health
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.source_health TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.source_health TO scholarzone_v17_ro;

-- student_profiles
REVOKE ALL PRIVILEGES ON TABLE public.student_profiles FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.student_profiles ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_student_profiles ON public.student_profiles;
CREATE POLICY sz_v17_runtime_all_student_profiles ON public.student_profiles
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_student_profiles ON public.student_profiles;
CREATE POLICY sz_v17_ro_select_student_profiles ON public.student_profiles
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.student_profiles TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.student_profiles TO scholarzone_v17_ro;

-- supervisor_source_evidence
REVOKE ALL PRIVILEGES ON TABLE public.supervisor_source_evidence FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.supervisor_source_evidence ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_supervisor_source_evidence ON public.supervisor_source_evidence;
CREATE POLICY sz_v17_runtime_all_supervisor_source_evidence ON public.supervisor_source_evidence
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_supervisor_source_evidence ON public.supervisor_source_evidence;
CREATE POLICY sz_v17_ro_select_supervisor_source_evidence ON public.supervisor_source_evidence
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.supervisor_source_evidence TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.supervisor_source_evidence TO scholarzone_v17_ro;

-- user_sessions
REVOKE ALL PRIVILEGES ON TABLE public.user_sessions FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.user_sessions ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_user_sessions ON public.user_sessions;
CREATE POLICY sz_v17_runtime_all_user_sessions ON public.user_sessions
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_user_sessions ON public.user_sessions;
CREATE POLICY sz_v17_ro_select_user_sessions ON public.user_sessions
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.user_sessions TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.user_sessions TO scholarzone_v17_ro;

-- users
REVOKE ALL PRIVILEGES ON TABLE public.users FROM anon, authenticated, service_role, PUBLIC;
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sz_v17_runtime_all_users ON public.users;
CREATE POLICY sz_v17_runtime_all_users ON public.users
    FOR ALL TO scholarzone_v17_runtime
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS sz_v17_ro_select_users ON public.users;
CREATE POLICY sz_v17_ro_select_users ON public.users
    FOR SELECT TO scholarzone_v17_ro
    USING (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.users TO scholarzone_v17_runtime;
GRANT SELECT ON TABLE public.users TO scholarzone_v17_ro;

-- -----------------------------------------------------------------------------
-- 6. SEQUENCES owned by allowlisted tables
-- -----------------------------------------------------------------------------
-- Only sequences owned by the allowlisted tables (serial / identity) are
-- touched. Runtime gets USAGE + SELECT; read-only role gets no sequence grants.
DO $sequences$
DECLARE
    expected_tables constant text[] := ARRAY[
        'approved_sources',
        'application_checklist_items',
        'application_records',
        'contact_templates',
        'content_fingerprints',
        'deleted_closed_scholarships',
        'discovery_candidates',
        'image_reviews',
        'knowledge_edges',
        'knowledge_nodes',
        'maintenance_cursors',
        'maintenance_runs',
        'maintenance_slots',
        'professor_availability',
        'professor_outreach_records',
        'professor_profiles',
        'purge_execution_ledger',
        'saved_scholarships',
        'scholarship_fetch_attempts',
        'scholarship_professor_links',
        'scholarship_restore_records',
        'scholarship_reviews',
        'scholarship_snapshots',
        'scholarship_supervisor_coverage',
        'scholarship_verification_history',
        'scholarships',
        'source_health',
        'student_profiles',
        'supervisor_source_evidence',
        'user_sessions',
        'users'
    ];
    seq record;
    touched integer := 0;
BEGIN
    FOR seq IN
        SELECT DISTINCT sn.nspname AS seq_schema, s.relname AS seq_name
          FROM pg_class t
          JOIN pg_namespace tn ON tn.oid = t.relnamespace
          JOIN pg_depend d ON d.refobjid = t.oid
                          AND d.refclassid = 'pg_class'::regclass
                          AND d.classid = 'pg_class'::regclass
                          AND d.deptype IN ('a', 'i')
          JOIN pg_class s ON s.oid = d.objid AND s.relkind = 'S'
          JOIN pg_namespace sn ON sn.oid = s.relnamespace
         WHERE tn.nspname = 'public'
           AND t.relname = ANY (expected_tables)
    LOOP
        EXECUTE format(
            'REVOKE ALL PRIVILEGES ON SEQUENCE %I.%I FROM anon, authenticated, service_role, PUBLIC',
            seq.seq_schema, seq.seq_name);
        EXECUTE format(
            'GRANT USAGE, SELECT ON SEQUENCE %I.%I TO scholarzone_v17_runtime',
            seq.seq_schema, seq.seq_name);
        touched := touched + 1;
    END LOOP;

    RAISE NOTICE 'Sequence hardening applied to % sequence(s) owned by allowlisted tables', touched;
END
$sequences$;

COMMIT;
