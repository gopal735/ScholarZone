-- Make scholarship_id nullable and change FK to SET NULL for evidence preservation
-- This allows evidence rows to be preserved in-place when scholarship is deleted
-- (no-backup policy: evidence preserved in-place, not copied to archive)

-- Step 1: Drop the existing FK constraint
ALTER TABLE scholarship_evidence
DROP CONSTRAINT IF EXISTS fk_scholarship_evidence_scholarship_id;

-- Step 2: Make scholarship_id nullable
ALTER TABLE scholarship_evidence
ALTER COLUMN scholarship_id DROP NOT NULL;

-- Step 3: Add new FK with ON DELETE SET NULL
ALTER TABLE scholarship_evidence
ADD CONSTRAINT fk_scholarship_evidence_scholarship_id
    FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE SET NULL;

-- Note: Existing scholarship_id values remain valid. Rows with NULL scholarship_id
-- are preserved as independent historical evidence records.