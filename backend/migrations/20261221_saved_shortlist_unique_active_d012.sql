-- 20261221_saved_shortlist_unique_active_d012.sql
--
-- D-012: saved_shortlist uniqueness (PostgreSQL)
--
-- Purpose:
--   Enforce idempotent shortlist saves at DB level for non-detached rows.
--   Contract/name MUST match backend/app/models.py (SavedScholarship.__table_args__):
--     partial unique index `uq_saved_scholarships_user_scholarship_active`
--     on `saved_scholarships(user_id, scholarship_id) WHERE scholarship_id IS NOT NULL`
--
-- Safety:
--   - Idempotent (CREATE UNIQUE INDEX IF NOT EXISTS + existence checks).
--   - PREFLIGHT FAILS (raises/aborts) if non-NULL duplicate (user_id, scholarship_id)
--     rows exist. NO automatic deletion/remediation is performed.
--   - Detached history rows are preserved: rows with scholarship_id IS NULL are NOT
--     covered by this partial index and remain allowed (multiple NULLs per user).
--   - Does NOT touch/deduplicate data; it only blocks unsafe application.
--
-- Compatibility:
--   - PostgreSQL (primary). Uses pg_catalog/DO $$ ... $$.
--   - For SQLite, use the companion variant:
--       backend/migrations/20261221_saved_shortlist_unique_active_d012_sqlite.sql
--     (SQLite supports partial unique indexes; variant keeps the same contract.)
--
-- DO NOT run against production without an explicit reviewed rollout plan.

BEGIN;

-- 1) PREFLIGHT (BLOCKING): detect non-NULL duplicates.
--    This is the authoritative safety gate. The migration refuses to apply when
--    duplicates exist because deleting/merging shortlist rows is a product/data
--    decision that must not be automated here.
DO $$
DECLARE
    dup_groups BIGINT;
    dup_rows BIGINT;
    ex_user_id BIGINT;
    ex_scholarship_id BIGINT;
    ex_count BIGINT;
BEGIN
    SELECT
        COUNT(*)::BIGINT,
        COALESCE(SUM(cnt - 1), 0)::BIGINT
    INTO dup_groups, dup_rows
    FROM (
        SELECT user_id, scholarship_id, COUNT(*)::BIGINT AS cnt
        FROM saved_scholarships
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
    ) d;

    IF dup_groups > 0 THEN
        SELECT user_id, scholarship_id, COUNT(*)::BIGINT AS cnt
        INTO ex_user_id, ex_scholarship_id, ex_count
        FROM saved_scholarships
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
        ORDER BY COUNT(*) DESC, user_id ASC, scholarship_id ASC
        LIMIT 1;

        RAISE EXCEPTION
            'D-012 MIGRATION BLOCKED: found % non-NULL duplicate (user_id, scholarship_id) group(s) (% excess row(s)) in saved_scholarships. '
            'Example: user_id=%, scholarship_id=%, count=%. '
            'No rows were deleted. Resolve duplicates manually/reviewed script before applying this migration.',
            dup_groups, dup_rows, ex_user_id, ex_scholarship_id, ex_count
        USING ERRCODE = '23505',
              HINT = 'Run backend/scripts/d012_saved_shortlist_preflight.py (read-only) to inventory duplicates. Do not auto-delete detached/history rows.';
    END IF;
END $$;

-- 2) Apply contract index (idempotent).
--    Partial unique index keeps detached NULL-history rows legal.
CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active
    ON saved_scholarships (user_id, scholarship_id)
    WHERE scholarship_id IS NOT NULL;

-- 3) Verification: index exists and is unique + partial.
DO $$
DECLARE
    idx_exists BOOLEAN;
    idx_is_unique BOOLEAN;
    idx_is_partial BOOLEAN;
    idx_def TEXT;
BEGIN
    SELECT EXISTS (
        SELECT 1
        FROM pg_indexes
        WHERE schemaname = current_schema()
          AND tablename = 'saved_scholarships'
          AND indexname = 'uq_saved_scholarships_user_scholarship_active'
    )
    INTO idx_exists;

    IF NOT idx_exists THEN
        RAISE EXCEPTION 'D-012 verification failed: index uq_saved_scholarships_user_scholarship_active was not created';
    END IF;

    SELECT i.indisunique, (i.indpred IS NOT NULL), pg_get_indexdef(i.indexrelid)
    INTO idx_is_unique, idx_is_partial, idx_def
    FROM pg_class t
    JOIN pg_namespace n ON n.oid = t.relnamespace
    JOIN pg_index i ON i.indrelid = t.oid
    JOIN pg_class ic ON ic.oid = i.indexrelid
    WHERE n.nspname = current_schema()
      AND t.relname = 'saved_scholarships'
      AND ic.relname = 'uq_saved_scholarships_user_scholarship_active';

    IF NOT idx_is_unique THEN
        RAISE EXCEPTION 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active exists but is not UNIQUE. Definition: %', idx_def;
    END IF;

    IF NOT idx_is_partial THEN
        RAISE EXCEPTION 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active exists but is not partial (would reject detached NULL-history rows). Definition: %', idx_def;
    END IF;
END $$;

COMMENT ON INDEX uq_saved_scholarships_user_scholarship_active IS
    'D-012: partial unique index for idempotent saved_shortlist rows. '
    'Enforces UNIQUE(user_id, scholarship_id) only when scholarship_id IS NOT NULL; '
    'detached NULL-history rows are intentionally preserved.';

COMMIT;
