-- Migration: saved_scholarships_unique_constraint
-- Version: 20261210
-- Purpose: Add partial unique constraint on saved_scholarships(user_id, scholarship_id)
--          WHERE scholarship_id IS NOT NULL to enforce idempotent saves while
--          allowing NULL scholarship_id for detached history rows.
-- Idempotent: safe to run repeatedly on PostgreSQL 16 and 18.
-- Preflight: refuses to apply if non-NULL duplicates exist.

-- 1. PREFLIGHT CHECK: Detect non-NULL duplicates before creating constraint
DO $$
DECLARE
    dup_count BIGINT;
    dup_example RECORD;
BEGIN
    -- Count duplicate (user_id, scholarship_id) pairs where scholarship_id IS NOT NULL
    SELECT COUNT(*) INTO dup_count
    FROM (
        SELECT user_id, scholarship_id, COUNT(*) as cnt
        FROM saved_scholarships
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
    ) dupes;

    IF dup_count > 0 THEN
        -- Fetch one example for the error message
        SELECT user_id, scholarship_id, COUNT(*) as cnt
        INTO dup_example
        FROM saved_scholarships
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
        LIMIT 1;

        RAISE EXCEPTION
            'MIGRATION BLOCKED: % non-NULL duplicate (user_id, scholarship_id) pairs found in saved_scholarships. '
            'Example: user_id=%, scholarship_id=%, count=%. '
            'Run the duplicate remediation script before applying this migration. '
            'No silent deletion will be performed.',
            dup_count, dup_example.user_id, dup_example.scholarship_id, dup_example.cnt
        USING ERRCODE = '23505';
    END IF;
END $$;

-- 2. Create the partial unique index (idempotent)
-- Allows multiple NULL scholarship_id rows per user (detached history)
-- Enforces uniqueness only for non-NULL scholarship_id
CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_nonnull
    ON saved_scholarships (user_id, scholarship_id)
    WHERE scholarship_id IS NOT NULL;

-- 3. Verify the index was created successfully
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = current_schema()
        AND tablename = 'saved_scholarships'
        AND indexname = 'uq_saved_scholarships_user_scholarship_nonnull'
    ) THEN
        RAISE EXCEPTION 'Migration verification failed: partial unique index was not created';
    END IF;
END $$;

-- 4. Document the constraint in a comment for future maintainers
COMMENT ON INDEX uq_saved_scholarships_user_scholarship_nonnull IS
    'D-012: Partial unique constraint enforcing idempotent saves. '
    'Allows multiple NULL scholarship_id rows (detached history) but prevents '
    'duplicate non-NULL (user_id, scholarship_id) pairs. Created 2026-12-10.';
