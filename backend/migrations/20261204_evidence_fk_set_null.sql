-- Make scholarship_id nullable and change FK to SET NULL for evidence preservation
-- This allows evidence rows to be preserved in-place when scholarship is deleted
-- (no-backup policy: evidence preserved in-place, not copied to archive)

-- Step 1: Drop ALL existing FK constraints on scholarship_evidence.scholarship_id
-- The original migration (20261124_scholarship_evidence.sql) created the FK inline
-- without an explicit name, so PostgreSQL auto-generated a name like:
-- scholarship_evidence_scholarship_id_fkey
-- The ORM model expects: fk_scholarship_evidence_scholarship_id
-- We must drop both if they exist.

DO $$
DECLARE
    constraint_record RECORD;
BEGIN
    FOR constraint_record IN
        SELECT con.conname
        FROM pg_constraint con
        WHERE con.conrelid = 'scholarship_evidence'::regclass
          AND con.contype = 'f'
          AND con.confrelid = 'scholarships'::regclass
          AND con.conkey = ARRAY[
              (SELECT a.attnum
               FROM pg_attribute a
               WHERE a.attrelid = con.conrelid
                 AND a.attname = 'scholarship_id')
          ]::smallint[]
          AND con.confkey = ARRAY[
              (SELECT a.attnum
               FROM pg_attribute a
               WHERE a.attrelid = con.confrelid
                 AND a.attname = 'id')
          ]::smallint[]
    LOOP
        EXECUTE 'ALTER TABLE scholarship_evidence DROP CONSTRAINT IF EXISTS ' || constraint_record.conname;
    END LOOP;
END $$;

-- Step 2: Make scholarship_id nullable
ALTER TABLE scholarship_evidence
ALTER COLUMN scholarship_id DROP NOT NULL;

-- Step 3: Add new FK with ON DELETE SET NULL
ALTER TABLE scholarship_evidence
ADD CONSTRAINT fk_scholarship_evidence_scholarship_id
    FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE SET NULL;

-- Note: Existing scholarship_id values remain valid. Rows with NULL scholarship_id
-- are preserved as independent historical evidence records.