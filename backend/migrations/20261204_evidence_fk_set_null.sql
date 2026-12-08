-- Make scholarship_id nullable and change FK to SET NULL for evidence preservation
-- This allows evidence rows to be preserved in-place when scholarship is deleted
-- (no-backup policy: evidence preserved in-place, not copied to archive)

-- Step 1: Drop ALL existing FK constraints on scholarship_evidence.scholarship_id
-- The original migration (20261124_scholarship_evidence.sql) created the FK inline
-- without an explicit name, so PostgreSQL auto-generated a name like:
-- scholarship_evidence_scholarship_id_fkey
-- The archive migration (20261124_scholarship_evidence_archive.sql) created
-- fk_scholarship_evidence_scholarship_id with ON DELETE NO ACTION
-- The ORM model expects: fk_scholarship_evidence_scholarship_id with ON DELETE SET NULL
-- We must drop ALL FKs from scholarship_evidence to scholarships on scholarship_id column.

DO $$
DECLARE
    fk_record RECORD;
BEGIN
    FOR fk_record IN
        SELECT con.conname
        FROM pg_constraint con
        JOIN pg_class tbl ON tbl.oid = con.conrelid
        JOIN pg_namespace nsp ON nsp.oid = tbl.relnamespace
        WHERE con.contype = 'f'
          AND con.conrelid = 'scholarship_evidence'::regclass
          AND con.confrelid = 'scholarships'::regclass
          AND nsp.nspname = 'public'
          -- Verify this FK references the scholarship_id column
          AND EXISTS (
              SELECT 1
              FROM pg_attribute att
              WHERE att.attrelid = con.conrelid
                AND att.attnum = ANY(con.conkey)
                AND att.attname = 'scholarship_id'
          )
    LOOP
        EXECUTE format('ALTER TABLE scholarship_evidence DROP CONSTRAINT IF EXISTS %I', fk_record.conname);
    END LOOP;
END $$;

-- Step 2: Make scholarship_id nullable (idempotent: safe if already nullable)
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'scholarship_evidence'
          AND column_name = 'scholarship_id'
          AND is_nullable = 'NO'
    ) THEN
        ALTER TABLE scholarship_evidence ALTER COLUMN scholarship_id DROP NOT NULL;
    END IF;
END $$;

-- Step 3: Add new FK with ON DELETE SET NULL (idempotent: drops any existing with same name first)
DO $$
BEGIN
    -- Drop if exists (handles case where name matches but definition differs)
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_scholarship_evidence_scholarship_id'
          AND conrelid = 'scholarship_evidence'::regclass
    ) THEN
        ALTER TABLE scholarship_evidence DROP CONSTRAINT fk_scholarship_evidence_scholarship_id;
    END IF;
END $$;

ALTER TABLE scholarship_evidence
ADD CONSTRAINT fk_scholarship_evidence_scholarship_id
    FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE SET NULL;

-- Verify the final FK definition matches intent
DO $$
DECLARE
    confdeltype_char char;
BEGIN
    SELECT confdeltype INTO confdeltype_char
    FROM pg_constraint
    WHERE conname = 'fk_scholarship_evidence_scholarship_id'
      AND conrelid = 'scholarship_evidence'::regclass;
    
    -- 'n' = SET NULL, 'r' = RESTRICT, 'c' = CASCADE, 'a' = NO ACTION
    IF confdeltype_char IS NULL OR confdeltype_char != 'n' THEN
        RAISE EXCEPTION 'FK fk_scholarship_evidence_scholarship_id does not have ON DELETE SET NULL (confdeltype=%s)', confdeltype_char;
    END IF;
END $$;

-- Note: Existing scholarship_id values remain valid. Rows with NULL scholarship_id
-- are preserved as independent historical evidence records.