-- 20261221_saved_shortlist_unique_active_d012_sqlite.sql
--
-- D-012: saved_shortlist uniqueness (SQLite variant)
--
-- Purpose:
--   Enforce idempotent shortlist saves at DB level for non-detached rows.
--   Contract/name MUST match backend/app/models.py (SavedScholarship.__table_args__):
--     partial unique index `uq_saved_scholarships_user_scholarship_active`
--     on `saved_scholarships(user_id, scholarship_id) WHERE scholarship_id IS NOT NULL`
--
-- Safety:
--   - Idempotent (CREATE UNIQUE INDEX IF NOT EXISTS + existence check).
--   - PREFLIGHT FAILS (RAISE(ABORT)) if non-NULL duplicate (user_id, scholarship_id)
--     rows exist. NO automatic deletion/remediation is performed.
--   - Detached history rows are preserved: rows with scholarship_id IS NULL are NOT
--     covered by this partial index and remain allowed (multiple NULLs per user).
--   - Does NOT touch/deduplicate data; it only blocks unsafe application.
--
-- Compatibility:
--   - SQLite 3.8.0+ (partial indexes). Project supports both PostgreSQL and SQLite.
--   - Primary PostgreSQL migration:
--       backend/migrations/20261221_saved_shortlist_unique_active_d012.sql
--
-- DO NOT run against production without an explicit reviewed rollout plan.

BEGIN TRANSACTION;

-- 1) PREFLIGHT (BLOCKING): detect non-NULL duplicates.
--    The migration refuses to apply when duplicates exist because deleting/merging
--    shortlist rows is a product/data decision that must not be automated here.
DROP TABLE IF EXISTS temp._d012_saved_shortlist_dupes;
CREATE TEMP TABLE temp._d012_saved_shortlist_dupes AS
SELECT user_id, scholarship_id, COUNT(*) AS cnt
FROM saved_scholarships
WHERE scholarship_id IS NOT NULL
GROUP BY user_id, scholarship_id
HAVING COUNT(*) > 1;

SELECT CASE
    WHEN EXISTS (SELECT 1 FROM temp._d012_saved_shortlist_dupes) THEN
        RAISE(
            ABORT,
            'D-012 MIGRATION BLOCKED: non-NULL duplicate (user_id, scholarship_id) groups exist in saved_scholarships. No rows were deleted. Run backend/scripts/d012_saved_shortlist_preflight.py (read-only) to inventory duplicates, then resolve manually before applying this migration.'
        )
END;

-- 2) Apply contract index (idempotent).
--    Partial unique index keeps detached NULL-history rows legal.
CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active
    ON saved_scholarships (user_id, scholarship_id)
    WHERE scholarship_id IS NOT NULL;

-- 3) Verification: index exists.
SELECT CASE
    WHEN NOT EXISTS (
        SELECT 1
        FROM sqlite_master
        WHERE type = 'index'
          AND name = 'uq_saved_scholarships_user_scholarship_active'
    ) THEN
        RAISE(ABORT, 'D-012 verification failed: index uq_saved_scholarships_user_scholarship_active was not created')
END;

-- 4) Verification: index is partial (guards against accidental full unique index).
--    sqlite_master.sql contains the WHERE clause for partial indexes.
SELECT CASE
    WHEN NOT EXISTS (
        SELECT 1
        FROM sqlite_master
        WHERE type = 'index'
          AND name = 'uq_saved_scholarships_user_scholarship_active'
          AND sql LIKE '%WHERE%'
          AND sql LIKE '%scholarship_id IS NOT NULL%'
    ) THEN
        RAISE(ABORT, 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active exists but is not the expected partial index (would reject detached NULL-history rows)')
END;

DROP TABLE IF EXISTS temp._d012_saved_shortlist_dupes;

COMMIT;
