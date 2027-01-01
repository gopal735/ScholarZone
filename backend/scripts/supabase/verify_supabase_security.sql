-- =============================================================================
-- ScholarZone v17 - Supabase security VERIFICATION (READ-ONLY)
-- File: backend/scripts/supabase/verify_supabase_security.sql
-- =============================================================================
-- STATUS: DESIGN ONLY - NOT APPLIED.
-- Every statement in this file is a SELECT. It changes no data, roles, grants,
-- policies or settings. It is intended to be run on the reviewed target after
-- the owner has applied 20261231_supabase_security_hardening.sql.
--
-- Expected results are noted above each query. Catalog queries are not a
-- substitute for checking the Supabase Dashboard (Data API / Storage /
-- Realtime / API keys), which must be done by the project owner.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Table set matches the reviewed 31-table allowlist
--    Expected: actual_table_count = expected_table_count = 31,
--              unexpected_tables = {}, missing_tables = {}
-- -----------------------------------------------------------------------------
WITH allowlist(table_name) AS (
    VALUES
        ('approved_sources'),
        ('application_checklist_items'),
        ('application_records'),
        ('contact_templates'),
        ('content_fingerprints'),
        ('deleted_closed_scholarships'),
        ('discovery_candidates'),
        ('image_reviews'),
        ('knowledge_edges'),
        ('knowledge_nodes'),
        ('maintenance_cursors'),
        ('maintenance_runs'),
        ('maintenance_slots'),
        ('professor_availability'),
        ('professor_outreach_records'),
        ('professor_profiles'),
        ('purge_execution_ledger'),
        ('saved_scholarships'),
        ('scholarship_fetch_attempts'),
        ('scholarship_professor_links'),
        ('scholarship_restore_records'),
        ('scholarship_reviews'),
        ('scholarship_snapshots'),
        ('scholarship_supervisor_coverage'),
        ('scholarship_verification_history'),
        ('scholarships'),
        ('source_health'),
        ('student_profiles'),
        ('supervisor_source_evidence'),
        ('user_sessions'),
        ('users')
),
actual AS (
    SELECT c.relname AS table_name
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relkind IN ('r', 'p')
       AND c.relname NOT IN ('spatial_ref_sys')
)
SELECT (SELECT count(*) FROM actual) AS actual_table_count,
       (SELECT count(*) FROM allowlist) AS expected_table_count,
       ARRAY(SELECT table_name FROM actual
              WHERE table_name NOT IN (SELECT table_name FROM allowlist)
              ORDER BY table_name) AS unexpected_tables,
       ARRAY(SELECT table_name FROM allowlist
              WHERE table_name NOT IN (SELECT table_name FROM actual)
              ORDER BY table_name) AS missing_tables;

-- -----------------------------------------------------------------------------
-- 2. RLS mode and ownership
--    Expected: rls_enabled = true on all 31 tables, rls_forced = false,
--              owner is NOT scholarzone_v17_runtime / scholarzone_v17_ro.
--    Table owners and superusers bypass RLS, so the owner must stay separate.
-- -----------------------------------------------------------------------------
WITH allowlist(table_name) AS (
    VALUES
        ('approved_sources'), ('application_checklist_items'), ('application_records'),
        ('contact_templates'), ('content_fingerprints'), ('deleted_closed_scholarships'),
        ('discovery_candidates'), ('image_reviews'), ('knowledge_edges'),
        ('knowledge_nodes'), ('maintenance_cursors'), ('maintenance_runs'),
        ('maintenance_slots'), ('professor_availability'), ('professor_outreach_records'),
        ('professor_profiles'), ('purge_execution_ledger'), ('saved_scholarships'),
        ('scholarship_fetch_attempts'), ('scholarship_professor_links'), ('scholarship_restore_records'),
        ('scholarship_reviews'), ('scholarship_snapshots'), ('scholarship_supervisor_coverage'),
        ('scholarship_verification_history'), ('scholarships'), ('source_health'),
        ('student_profiles'), ('supervisor_source_evidence'), ('user_sessions'),
        ('users')
)
SELECT c.relname AS table_name,
       pg_get_userbyid(c.relowner) AS owner,
       c.relrowsecurity AS rls_enabled,
       c.relforcerowsecurity AS rls_forced
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relkind IN ('r', 'p')
   AND c.relname IN (SELECT table_name FROM allowlist)
 ORDER BY c.relname;

-- Expected: tables_without_rls = 0, tables_with_force_rls = 0
WITH allowlist(table_name) AS (
    VALUES
        ('approved_sources'), ('application_checklist_items'), ('application_records'),
        ('contact_templates'), ('content_fingerprints'), ('deleted_closed_scholarships'),
        ('discovery_candidates'), ('image_reviews'), ('knowledge_edges'),
        ('knowledge_nodes'), ('maintenance_cursors'), ('maintenance_runs'),
        ('maintenance_slots'), ('professor_availability'), ('professor_outreach_records'),
        ('professor_profiles'), ('purge_execution_ledger'), ('saved_scholarships'),
        ('scholarship_fetch_attempts'), ('scholarship_professor_links'), ('scholarship_restore_records'),
        ('scholarship_reviews'), ('scholarship_snapshots'), ('scholarship_supervisor_coverage'),
        ('scholarship_verification_history'), ('scholarships'), ('source_health'),
        ('student_profiles'), ('supervisor_source_evidence'), ('user_sessions'),
        ('users')
)
SELECT count(*) FILTER (WHERE NOT c.relrowsecurity) AS tables_without_rls,
       count(*) FILTER (WHERE c.relforcerowsecurity) AS tables_with_force_rls,
       count(*) FILTER (WHERE pg_get_userbyid(c.relowner) IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro')) AS tables_owned_by_app_roles
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relkind IN ('r', 'p')
   AND c.relname IN (SELECT table_name FROM allowlist);

-- -----------------------------------------------------------------------------
-- 3. Policies
--    Expected: one runtime policy per table named sz_v17_runtime_all_<table>,
--              role = scholarzone_v17_runtime, cmd = ALL,
--              qual = true, with_check = true; and one read-only policy named
--              sz_v17_ro_select_<table>, role = scholarzone_v17_ro,
--              cmd = SELECT, qual = true.
-- -----------------------------------------------------------------------------
SELECT schemaname, tablename, policyname, roles, cmd, qual, with_check
  FROM pg_policies
 WHERE schemaname = 'public'
 ORDER BY tablename, policyname;

-- Expected: ZERO rows (no policy may target anon/authenticated/service_role/PUBLIC)
SELECT tablename, policyname, roles, cmd
  FROM pg_policies
 WHERE schemaname = 'public'
   AND (roles && ARRAY['anon', 'authenticated', 'service_role']::name[]
        OR 'public'::name = ANY (roles))
 ORDER BY tablename, policyname;

-- Expected: runtime_policy_count = 1 for every allowlisted table
WITH allowlist(table_name) AS (
    VALUES
        ('approved_sources'), ('application_checklist_items'), ('application_records'),
        ('contact_templates'), ('content_fingerprints'), ('deleted_closed_scholarships'),
        ('discovery_candidates'), ('image_reviews'), ('knowledge_edges'),
        ('knowledge_nodes'), ('maintenance_cursors'), ('maintenance_runs'),
        ('maintenance_slots'), ('professor_availability'), ('professor_outreach_records'),
        ('professor_profiles'), ('purge_execution_ledger'), ('saved_scholarships'),
        ('scholarship_fetch_attempts'), ('scholarship_professor_links'), ('scholarship_restore_records'),
        ('scholarship_reviews'), ('scholarship_snapshots'), ('scholarship_supervisor_coverage'),
        ('scholarship_verification_history'), ('scholarships'), ('source_health'),
        ('student_profiles'), ('supervisor_source_evidence'), ('user_sessions'),
        ('users')
),
runtime_policies AS (
    SELECT tablename, count(*) AS policy_count
      FROM pg_policies
     WHERE schemaname = 'public'
       AND 'scholarzone_v17_runtime'::name = ANY (roles)
     GROUP BY tablename
)
SELECT a.table_name,
       COALESCE(r.policy_count, 0) AS runtime_policy_count
  FROM allowlist a
  LEFT JOIN runtime_policies r ON r.tablename = a.table_name
 ORDER BY a.table_name;

-- -----------------------------------------------------------------------------
-- 4. Table grants
-- -----------------------------------------------------------------------------
-- 4a. Direct table grants for the relevant roles.
--     Expected: anon/authenticated/service_role/PUBLIC have no rows;
--               scholarzone_v17_runtime has DELETE, INSERT, SELECT, UPDATE;
--               scholarzone_v17_ro has SELECT only.
SELECT table_name, grantee,
       string_agg(privilege_type, ', ' ORDER BY privilege_type) AS direct_privileges
  FROM information_schema.role_table_grants
 WHERE table_schema = 'public'
   AND grantee IN ('PUBLIC', 'anon', 'authenticated', 'service_role',
                   'scholarzone_v17_runtime', 'scholarzone_v17_ro')
 GROUP BY table_name, grantee
 ORDER BY table_name, grantee;

-- 4b. Expected: direct_table_privileges = 0 for anon/authenticated/service_role
SELECT r.role_name, count(g.privilege_type) AS direct_table_privileges
  FROM (VALUES ('anon'), ('authenticated'), ('service_role')) AS r(role_name)
  LEFT JOIN information_schema.role_table_grants g
    ON g.grantee = r.role_name
   AND g.table_schema = 'public'
 GROUP BY r.role_name
 ORDER BY r.role_name;

-- 4c. Expected: no column-level grants to client roles/PUBLIC
SELECT table_name, column_name, grantee, privilege_type
  FROM information_schema.column_privileges
 WHERE table_schema = 'public'
   AND grantee IN ('PUBLIC', 'anon', 'authenticated', 'service_role')
 ORDER BY table_name, column_name, grantee, privilege_type;

-- 4d. Effective privilege matrix (has_table_privilege includes PUBLIC/role inheritance).
--     Expected:
--       anon/authenticated/service_role/PUBLIC: all six flags false
--       scholarzone_v17_runtime: select/insert/update/delete true;
--                                truncate/references/trigger false
--       scholarzone_v17_ro: select true; everything else false
WITH allowlist(table_name) AS (
    VALUES
        ('approved_sources'), ('application_checklist_items'), ('application_records'),
        ('contact_templates'), ('content_fingerprints'), ('deleted_closed_scholarships'),
        ('discovery_candidates'), ('image_reviews'), ('knowledge_edges'),
        ('knowledge_nodes'), ('maintenance_cursors'), ('maintenance_runs'),
        ('maintenance_slots'), ('professor_availability'), ('professor_outreach_records'),
        ('professor_profiles'), ('purge_execution_ledger'), ('saved_scholarships'),
        ('scholarship_fetch_attempts'), ('scholarship_professor_links'), ('scholarship_restore_records'),
        ('scholarship_reviews'), ('scholarship_snapshots'), ('scholarship_supervisor_coverage'),
        ('scholarship_verification_history'), ('scholarships'), ('source_health'),
        ('student_profiles'), ('supervisor_source_evidence'), ('user_sessions'),
        ('users')
),
roles(role_name) AS (
    VALUES ('anon'), ('authenticated'), ('service_role'),
           ('scholarzone_v17_runtime'), ('scholarzone_v17_ro')
)
SELECT a.table_name,
       r.role_name,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'SELECT') AS can_select,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'INSERT') AS can_insert,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'UPDATE') AS can_update,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'DELETE') AS can_delete,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'TRUNCATE') AS can_truncate,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'REFERENCES') AS can_references,
       has_table_privilege(r.role_name, format('public.%I', a.table_name), 'TRIGGER') AS can_trigger
  FROM allowlist a
 CROSS JOIN roles r
 ORDER BY a.table_name, r.role_name;

-- -----------------------------------------------------------------------------
-- 5. Sequence grants
-- -----------------------------------------------------------------------------
-- 5a. Direct sequence ACLs (owner implicit ACL included) for relevant roles.
--     Expected: no anon/authenticated/service_role/PUBLIC rows;
--               runtime has SELECT, USAGE; read-only role has no rows.
SELECT n.nspname AS schema_name,
       c.relname AS sequence_name,
       pg_get_userbyid(c.relowner) AS owner,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       a.privilege_type
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('s', c.relowner))) AS a
 WHERE n.nspname = 'public'
   AND c.relkind = 'S'
   AND (a.grantee = 0
        OR pg_get_userbyid(a.grantee) IN ('anon', 'authenticated', 'service_role',
                                          'scholarzone_v17_runtime', 'scholarzone_v17_ro'))
 ORDER BY c.relname, grantee, a.privilege_type;

-- 5b. Effective sequence privileges per role.
--     Expected: anon/authenticated/service_role/PUBLIC = false,
--               scholarzone_v17_runtime = true, scholarzone_v17_ro = false.
WITH public_sequences AS (
    SELECT c.oid, c.relname
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relkind = 'S'
)
SELECT s.relname AS sequence_name,
       has_sequence_privilege('anon', s.oid, 'USAGE') AS anon_usage,
       has_sequence_privilege('authenticated', s.oid, 'USAGE') AS authenticated_usage,
       has_sequence_privilege('service_role', s.oid, 'USAGE') AS service_role_usage,
       has_sequence_privilege('scholarzone_v17_runtime', s.oid, 'USAGE') AS runtime_usage,
       has_sequence_privilege('scholarzone_v17_ro', s.oid, 'USAGE') AS ro_usage
  FROM public_sequences s
 ORDER BY s.relname;

-- -----------------------------------------------------------------------------
-- 6. Role attributes and ownership
-- -----------------------------------------------------------------------------
-- Expected for runtime/ro: rolsuper=false, rolcreatedb=false, rolcreaterole=false,
-- rolreplication=false, rolbypassrls=false, rolcanlogin=true.
-- anon/authenticated should not have bypassrls/super; service_role typically
-- has rolbypassrls=true (Supabase platform default - do not grant it app use).
SELECT rolname,
       rolcanlogin,
       rolsuper,
       rolcreatedb,
       rolcreaterole,
       rolreplication,
       rolbypassrls,
       rolinherit,
       rolconnlimit,
       rolvaliduntil,
       rolconfig
  FROM pg_roles
 WHERE rolname IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro',
                   'anon', 'authenticated', 'service_role')
 ORDER BY rolname;

-- Expected: ZERO rows (runtime/ro must not inherit any other role)
SELECT member.rolname AS member_role, granted.rolname AS member_of
  FROM pg_auth_members am
  JOIN pg_roles member ON member.oid = am.member
  JOIN pg_roles granted ON granted.oid = am.roleid
 WHERE member.rolname IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro')
 ORDER BY member.rolname, granted.rolname;

-- Expected: ZERO rows (runtime/ro own no tables, sequences or views in public)
SELECT c.relname, c.relkind, pg_get_userbyid(c.relowner) AS owner
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relkind IN ('r', 'p', 'S', 'v', 'm')
   AND pg_get_userbyid(c.relowner) IN ('scholarzone_v17_runtime', 'scholarzone_v17_ro')
 ORDER BY c.relname;

-- -----------------------------------------------------------------------------
-- 7. Schema privileges
-- -----------------------------------------------------------------------------
-- Explicit schema grants on public. Expected: no anon/authenticated/service_role
-- rows; USAGE granted to scholarzone_v17_runtime and scholarzone_v17_ro;
-- CREATE not granted to either application role.
SELECT grantor, grantee, privilege_type, is_grantable
  FROM information_schema.schema_privileges
 WHERE table_schema = 'public'
 ORDER BY grantee, privilege_type;

-- Effective schema flags. Note: USAGE may still be true for anon via the
-- PostgreSQL/PUBLIC default on schema public; table ACLs and RLS are the
-- boundary for application tables. Expected CREATE = false for all listed roles.
SELECT r.role_name,
       has_schema_privilege(r.role_name, 'public', 'USAGE') AS public_usage,
       has_schema_privilege(r.role_name, 'public', 'CREATE') AS public_create
  FROM (VALUES ('anon'), ('authenticated'), ('service_role'),
               ('scholarzone_v17_runtime'), ('scholarzone_v17_ro')) AS r(role_name)
 ORDER BY r.role_name;

-- -----------------------------------------------------------------------------
-- 8. Default ACLs
-- -----------------------------------------------------------------------------
-- Default privileges for objects created later by migration owners.
-- Expected: no grantee anon/authenticated/service_role/PUBLIC on tables,
-- sequences or functions in schema public.
SELECT pg_get_userbyid(d.defaclrole) AS owner_role,
       COALESCE(n.nspname, '<all schemas>') AS schema_name,
       CASE d.defaclobjtype
           WHEN 'r' THEN 'tables'
           WHEN 'S' THEN 'sequences'
           WHEN 'f' THEN 'functions'
           WHEN 'T' THEN 'types'
           WHEN 'n' THEN 'schemas'
           ELSE d.defaclobjtype::text
       END AS object_type,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       a.privilege_type
  FROM pg_default_acl d
  LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
 CROSS JOIN LATERAL aclexplode(d.defaclacl) AS a
 WHERE d.defaclnamespace = 0
    OR n.nspname = 'public'
 ORDER BY owner_role, schema_name, object_type, grantee, a.privilege_type;

-- Expected: ZERO rows (no default ACL grants to client roles/PUBLIC)
SELECT pg_get_userbyid(d.defaclrole) AS owner_role,
       COALESCE(n.nspname, '<all schemas>') AS schema_name,
       d.defaclobjtype,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       a.privilege_type
  FROM pg_default_acl d
  LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
 CROSS JOIN LATERAL aclexplode(d.defaclacl) AS a
 WHERE (d.defaclnamespace = 0 OR n.nspname = 'public')
   AND (a.grantee = 0
        OR pg_get_userbyid(a.grantee) IN ('anon', 'authenticated', 'service_role'))
 ORDER BY owner_role, schema_name, grantee, a.privilege_type;

-- -----------------------------------------------------------------------------
-- 9. PostgREST / Data API exposure (catalog view; Dashboard check still needed)
-- -----------------------------------------------------------------------------
-- Expected: either no pgrst settings in the database (config lives in the
-- Supabase platform) or db_schemas not containing public. The owner must verify
-- in the Supabase Dashboard whether the Data API is enabled and whether
-- api.schemas includes public, and disable Data API / Storage / Realtime if unused.
SELECT current_setting('pgrst.db_schemas', true) AS pgrst_db_schemas,
       current_setting('pgrst.db_anon_role', true) AS pgrst_db_anon_role,
       current_setting('pgrst.db_extra_search_path', true) AS pgrst_db_extra_search_path;

SELECT r.rolname AS setting_role, s.setdatabase, s.setconfig
  FROM pg_db_role_setting s
  LEFT JOIN pg_roles r ON r.oid = s.setrole
 WHERE EXISTS (
       SELECT 1
         FROM unnest(s.setconfig) AS cfg
        WHERE cfg ILIKE 'pgrst.%'
           OR cfg ILIKE 'role.%'
 )
 ORDER BY r.rolname;

-- -----------------------------------------------------------------------------
-- 10. Supplemental exposure inventory (informational)
-- -----------------------------------------------------------------------------
-- SECURITY DEFINER functions in public (expected: only reviewed trigger helpers,
-- e.g. scholarzone_record_image_mutation; no unexpected definer routines).
SELECT n.nspname AS schema_name,
       p.proname AS function_name,
       pg_get_userbyid(p.proowner) AS owner,
       p.prosecdef AS security_definer,
       p.proacl
  FROM pg_proc p
  JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'public'
   AND p.prosecdef
 ORDER BY p.proname;

-- Views in public (expected: none unless explicitly reviewed).
SELECT schemaname, viewname, viewowner
  FROM pg_views
 WHERE schemaname = 'public'
 ORDER BY viewname;

-- Publication membership for app tables (Realtime). Expected: no app tables in
-- any publication unless Realtime is intentionally in use.
SELECT pubname, schemaname, tablename
  FROM pg_publication_tables
 WHERE schemaname = 'public'
 ORDER BY pubname, tablename;
