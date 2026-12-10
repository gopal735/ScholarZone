-- Migration: saved_scholarships_unique_constraint (SQLite variant)
-- Version: 20261210
-- Purpose: Add unique constraint on saved_scholarships(user_id, scholarship_id)
--          For SQLite, this is a full unique constraint (NULL handling differs).
--          Detached rows (NULL scholarship_id) will also be unique per user,
--          which is acceptable for local development/testing.
-- Idempotent: safe to run repeatedly on SQLite.
-- Preflight: refuses to apply if duplicates exist.

-- 1. PREFLIGHT CHECK: Detect duplicates before creating constraint
-- For SQLite, we check ALL duplicates including NULL scholarship_id
-- since SQLite treats NULL as a distinct value for UNIQUE constraints
CREATE TEMP TABLE IF NOT EXISTS _d012_duplicates AS
SELECT user_id, scholarship_id, COUNT(*) as cnt
FROM saved_scholarships
GROUP BY user_id, scholarship_id
HAVING COUNT(*) > 1;

-- Check if duplicates exist
SELECT CASE 
    WHEN EXISTS (SELECT 1 FROM _d012_duplicates) THEN
        RAISE(ABORT, 'MIGRATION BLOCKED: Duplicate (user_id, scholarship_id) pairs found in saved_scholarships. ' ||
            'Example: user_id=' || (SELECT user_id FROM _d012_duplicates LIMIT 1) || 
            ', scholarship_id=' || COALESCE((SELECT CAST(scholarship_id AS TEXT) FROM _d012_duplicates LIMIT 1), 'NULL') || 
            ', count=' || (SELECT cnt FROM _d012_duplicates LIMIT 1) || 
            '. Run the duplicate remediation script before applying this migration. ' ||
            'No silent deletion will be performed.')
    ELSE 0
END;

-- 2. Create the unique index (idempotent)
-- Note: SQLite UNIQUE constraint treats NULL as distinct, so multiple NULL rows per user are allowed
-- This matches PostgreSQL partial index behavior for our use case
CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship
    ON saved_scholarships (user_id, scholarship_id);

-- 3. Verify the index was created
SELECT CASE 
    WHEN NOT EXISTS (
        SELECT 1 FROM sqlite_master
        WHERE type = 'index' AND name = 'uq_saved_scholarships_user_scholarship'
    ) THEN
        RAISE(ABORT, 'Migration verification failed: unique index was not created')
    ELSE 0
END;

-- Cleanup
DROP TABLE IF EXISTS _d012_duplicates;
