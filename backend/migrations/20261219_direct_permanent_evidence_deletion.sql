-- 20261219_direct_permanent_evidence_deletion.sql
--
-- Owner decision (2026-12-19, FINAL):
--   DIRECT PERMANENT DELETION WITH PARENT.
--   When permanently deleting a CLOSED scholarship:
--     1) delete ScholarshipEvidence rows first
--     2) delete the Scholarship row
--     3) same atomic DB transaction
--     4) rollback on any failure
-- No evidence archive. No archive table writes. No SET NULL. No hidden retention.
-- No deleting the parent while evidence remains.
--
-- This migration is VERIFICATION/DOCUMENTATION ONLY.
-- It performs NO destructive DDL, NO data deletion, and DOES NOT drop
-- `scholarship_evidence_archive`. Historical archive table/rows may exist in
-- older DBs and must not be silently dropped or erased.

BEGIN;

DO $$
DECLARE
    fk_action "char";
    col_nullable boolean;
    evidence_table regclass;
BEGIN
    evidence_table := to_regclass('public.scholarship_evidence');

    -- Verify scholarship_evidence.scholarship_id is NOT NULL.
    SELECT c.is_nullable = 'YES'
    INTO col_nullable
    FROM information_schema.columns c
    WHERE c.table_schema = 'public'
      AND c.table_name = 'scholarship_evidence'
      AND c.column_name = 'scholarship_id';

    IF col_nullable IS NULL THEN
        RAISE NOTICE 'scholarship_evidence.scholarship_id not found (table may not exist yet); skipping verification.';
    ELSIF col_nullable THEN
        RAISE EXCEPTION 'Policy violation: scholarship_evidence.scholarship_id must be NOT NULL for direct-permanent-delete fail-closed behavior.';
    END IF;

    -- Verify FK action is NO ACTION ('a') or RESTRICT ('r').
    SELECT con.confdeltype
    INTO fk_action
    FROM pg_constraint con
    JOIN pg_class rel ON rel.oid = con.conrelid
    JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
    WHERE con.contype = 'f'
      AND nsp.nspname = 'public'
      AND rel.relname = 'scholarship_evidence'
      AND con.conname = 'fk_scholarship_evidence_scholarship_id';

    IF fk_action IS NULL THEN
        RAISE NOTICE 'FK fk_scholarship_evidence_scholarship_id not found (table/constraint may not exist yet); skipping verification.';
    ELSIF fk_action NOT IN ('a', 'r') THEN
        RAISE EXCEPTION 'Policy violation: scholarship_evidence.scholarship_id FK must be NO ACTION or RESTRICT (got confdeltype=%). CASCADE/SET NULL/SET DEFAULT are forbidden.', fk_action;
    END IF;

    IF evidence_table IS NOT NULL THEN
        EXECUTE 'COMMENT ON TABLE public.scholarship_evidence IS '
            || quote_literal(
                'Authoritative evidence rows. Owner decision 2026-12-19: DIRECT PERMANENT DELETE WITH PARENT scholarship in the same atomic transaction. No archive/no SET NULL/no hidden retention. Historical scholarship_evidence_archive may exist but is not used by runtime code.'
            );
    ELSE
        RAISE NOTICE 'scholarship_evidence table not found; skipping comment.';
    END IF;
END $$;

COMMIT;
