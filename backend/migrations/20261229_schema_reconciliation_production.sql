-- 20261229_schema_reconciliation_production.sql
--
-- Versioned, idempotent production schema reconciliation (PostgreSQL).
--
-- Scope (from 2026-12-29 audit):
--   1. scholarships: add six columns missing in production:
--        legacy_id, departments, eligible_fields, eligible_programmes,
--        academic_provenance, funding_details
--      and create canonical unique index `uq_scholarships_legacy_id`.
--   2. Create the six missing feature tables IF NOT EXISTS:
--        study_plans, study_plan_tasks, mentor_conversations, mentor_messages,
--        official_contacts, scholarship_supervisor_applicability
--   3. professor_profiles.entity_type: add the real-person faculty
--      discriminator column required by the public global supervisor search
--      (defaults existing rows to REAL_PERSON_FACULTY).
--   4. D-012 / detached history:
--        saved_scholarships.scholarship_title_snapshot
--        nullable scholarship_id on saved_scholarships / application_records /
--          professor_outreach_records
--        drop obsolete uq_saved_scholarships_user_scholarship (constraint or
--          index form), create partial unique index
--          uq_saved_scholarships_user_scholarship_active
--
-- Safety:
--   - Additive and idempotent (IF NOT EXISTS / guarded DO blocks).
--   - Duplicate preflight checks fail closed BEFORE any DDL is applied:
--       * duplicate non-null scholarships.legacy_id
--       * duplicate active (user_id, scholarship_id) saved_scholarships rows
--     No rows are deleted, merged, or rewritten.
--   - Obsolete constraint/index removal only targets the exact
--     (user_id, scholarship_id) uniqueness contract on saved_scholarships.
--   - Mentor tables are also covered by 20261222_mentor_conversations_discovery_payload.sql;
--     statements here are idempotent and keep all six tables complete in one artifact.
--
-- DO NOT run against production without an explicit reviewed rollout plan.

BEGIN;

-- Serialize concurrent reconciliation attempts.
SELECT pg_advisory_xact_lock(hashtext('scholarzone_schema_reconciliation_20261229'));

-- ---------------------------------------------------------------------------
-- 0. PREFLIGHT (BLOCKING, read-only)
-- ---------------------------------------------------------------------------

-- 0a) Duplicate scholarships.legacy_id values (only if the column already exists).
DO $$
DECLARE
    dup_groups BIGINT;
    dup_rows BIGINT;
    ex_legacy_id BIGINT;
    ex_count BIGINT;
BEGIN
    IF to_regclass('scholarships') IS NOT NULL
       AND EXISTS (
           SELECT 1
           FROM information_schema.columns
           WHERE table_schema = current_schema()
             AND table_name = 'scholarships'
             AND column_name = 'legacy_id'
       )
    THEN
        SELECT
            COUNT(*)::BIGINT,
            COALESCE(SUM(cnt - 1), 0)::BIGINT
        INTO dup_groups, dup_rows
        FROM (
            SELECT legacy_id, COUNT(*)::BIGINT AS cnt
            FROM scholarships
            WHERE legacy_id IS NOT NULL
            GROUP BY legacy_id
            HAVING COUNT(*) > 1
        ) d;

        IF dup_groups > 0 THEN
            SELECT legacy_id, COUNT(*)::BIGINT
            INTO ex_legacy_id, ex_count
            FROM scholarships
            WHERE legacy_id IS NOT NULL
            GROUP BY legacy_id
            HAVING COUNT(*) > 1
            ORDER BY COUNT(*) DESC, legacy_id ASC
            LIMIT 1;

            RAISE EXCEPTION
                'SCHEMA RECONCILIATION BLOCKED: found % duplicate non-NULL legacy_id group(s) (% excess row(s)) in scholarships. '
                'Example: legacy_id=%, count=%. No rows were deleted. Resolve duplicates manually before applying this migration.',
                dup_groups, dup_rows, ex_legacy_id, ex_count
            USING ERRCODE = '23505',
                  HINT = 'Run the read-only duplicate inventory and resolve legacy_id collisions before applying uq_scholarships_legacy_id.';
        END IF;
    END IF;
END $$;

-- 0b) D-012: duplicate active (non-NULL) saved_shortlist groups.
DO $$
DECLARE
    dup_groups BIGINT;
    dup_rows BIGINT;
    ex_user_id BIGINT;
    ex_scholarship_id BIGINT;
    ex_count BIGINT;
BEGIN
    IF to_regclass('saved_scholarships') IS NOT NULL THEN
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
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 1. scholarships: six missing columns + canonical legacy_id unique index
-- ---------------------------------------------------------------------------

ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS legacy_id INTEGER;
ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS departments JSON;
ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS eligible_fields JSON;
ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS eligible_programmes JSON;
ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS academic_provenance JSON;
ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS funding_details JSON;

CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id
    ON scholarships (legacy_id);

-- Remove any redundant non-canonical UNIQUE constraint on legacy_id (for
-- example an auto-named constraint left by an older inline `INTEGER UNIQUE`
-- startup DDL). The canonical unique index above preserves the invariant.
DO $$
DECLARE
    _cname TEXT;
BEGIN
    FOR _cname IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'scholarships'
          AND n.nspname = current_schema()
          AND c.contype = 'u'
          AND c.conname <> 'uq_scholarships_legacy_id'
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
          ) = ARRAY['legacy_id']::text[]
    LOOP
        EXECUTE format('ALTER TABLE scholarships DROP CONSTRAINT IF EXISTS %I', _cname);
    END LOOP;
END $$;

-- ---------------------------------------------------------------------------
-- 2. Six missing feature tables (IF NOT EXISTS) + indexes
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(255) NOT NULL,
    goal TEXT,
    scholarship_id INTEGER REFERENCES scholarships(id),
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE study_plans
    ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;

CREATE INDEX IF NOT EXISTS ix_study_plans_user_updated
    ON study_plans (user_id, updated_at);

CREATE TABLE IF NOT EXISTS study_plan_tasks (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    priority VARCHAR(16) NOT NULL DEFAULT 'medium',
    due_date DATE,
    status VARCHAR(16) NOT NULL DEFAULT 'open',
    rationale TEXT,
    related_scholarship_id INTEGER REFERENCES scholarships(id),
    position INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_study_plan_tasks_plan_position UNIQUE (plan_id, position)
);

ALTER TABLE study_plan_tasks
    ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;

CREATE INDEX IF NOT EXISTS ix_study_plan_tasks_plan_status
    ON study_plan_tasks (plan_id, status);

-- Existing deployments created from the earlier singular DDL name.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'study_plan_tasks'
          AND n.nspname = current_schema()
          AND c.conname = 'uq_study_plan_task_plan_position'
    ) AND NOT EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'study_plan_tasks'
          AND n.nspname = current_schema()
          AND c.conname = 'uq_study_plan_tasks_plan_position'
    ) THEN
        ALTER TABLE study_plan_tasks
            RENAME CONSTRAINT uq_study_plan_task_plan_position
            TO uq_study_plan_tasks_plan_position;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS mentor_conversations (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(255) NOT NULL DEFAULT 'New conversation',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_message_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_mentor_conversations_user_updated
    ON mentor_conversations (user_id, updated_at);

CREATE TABLE IF NOT EXISTS mentor_messages (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    conversation_id INTEGER NOT NULL REFERENCES mentor_conversations(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    sequence_number INTEGER NOT NULL DEFAULT 0,
    request_id VARCHAR(64),
    source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL,
    provider VARCHAR(64),
    model VARCHAR(128),
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    error VARCHAR(64),
    attempt_id VARCHAR(64),
    discovery_payload JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT uq_mentor_messages_conv_role_request UNIQUE (conversation_id, role, request_id)
);

ALTER TABLE mentor_messages
    ADD COLUMN IF NOT EXISTS source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL;
ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS attempt_id VARCHAR(64);
ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS discovery_payload JSONB;

CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq
    ON mentor_messages (conversation_id, sequence_number);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created
    ON mentor_messages (user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user
    ON mentor_messages (source_user_message_id);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt
    ON mentor_messages (attempt_id);

CREATE TABLE IF NOT EXISTS official_contacts (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE RESTRICT,
    institution_name VARCHAR(255) NOT NULL,
    department_name VARCHAR(255),
    programme_name VARCHAR(255),
    contact_type VARCHAR(64) NOT NULL DEFAULT 'programme_office',
    contact_role VARCHAR(120),
    published_contact_name VARCHAR(255),
    official_email VARCHAR(320),
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    official_contact_url VARCHAR(2048) NOT NULL,
    evidence_source_url VARCHAR(2048) NOT NULL,
    evidence_source_type VARCHAR(32) NOT NULL,
    evidence_summary TEXT,
    retrieved_at TIMESTAMPTZ NOT NULL,
    verified_at TIMESTAMPTZ,
    verification_status VARCHAR(24) NOT NULL DEFAULT 'unverified',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_official_contact_scholarship_url UNIQUE (scholarship_id, official_contact_url)
);

CREATE INDEX IF NOT EXISTS ix_official_contacts_scholarship_id
    ON official_contacts (scholarship_id);
CREATE INDEX IF NOT EXISTS ix_official_contacts_institution
    ON official_contacts (institution_name);
CREATE INDEX IF NOT EXISTS ix_official_contacts_verification
    ON official_contacts (verification_status);

CREATE TABLE IF NOT EXISTS scholarship_supervisor_applicability (
    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
    applicability_status VARCHAR(32) NOT NULL DEFAULT 'APPLICABILITY_UNKNOWN',
    source_url VARCHAR(2048),
    policy_evidence TEXT,
    retrieval_timestamp TIMESTAMPTZ,
    classification_method VARCHAR(64),
    reviewer_status VARCHAR(32) NOT NULL DEFAULT 'unreviewed',
    confidence INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_supervisor_applicability_scholarship UNIQUE (scholarship_id)
);

CREATE INDEX IF NOT EXISTS ix_supervisor_applicability_status
    ON scholarship_supervisor_applicability (applicability_status);
CREATE INDEX IF NOT EXISTS ix_supervisor_applicability_scholarship_id
    ON scholarship_supervisor_applicability (scholarship_id);

-- ---------------------------------------------------------------------------
-- 2b. professor_profiles.entity_type (supervisor discovery discriminator)
-- ---------------------------------------------------------------------------
-- Public global supervisor search filters on
-- ProfessorProfile.entity_type == 'REAL_PERSON_FACULTY'. Additive and
-- idempotent; existing rows inherit the safe faculty default.
ALTER TABLE professor_profiles
    ADD COLUMN IF NOT EXISTS entity_type VARCHAR(32) NOT NULL
    DEFAULT 'REAL_PERSON_FACULTY';

-- ---------------------------------------------------------------------------
-- 3. D-012 / detached history reconciliation
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    IF to_regclass('saved_scholarships') IS NOT NULL THEN
        ALTER TABLE saved_scholarships
            ADD COLUMN IF NOT EXISTS scholarship_title_snapshot VARCHAR(500);
    END IF;
END $$;

-- Relax scholarship_id to NULL-able on detached-history tables (data-preserving).
DO $$
BEGIN
    IF to_regclass('saved_scholarships') IS NOT NULL
       AND EXISTS (
           SELECT 1 FROM information_schema.columns
           WHERE table_schema = current_schema()
             AND table_name = 'saved_scholarships'
             AND column_name = 'scholarship_id'
       )
    THEN
        ALTER TABLE saved_scholarships ALTER COLUMN scholarship_id DROP NOT NULL;
    END IF;

    IF to_regclass('application_records') IS NOT NULL
       AND EXISTS (
           SELECT 1 FROM information_schema.columns
           WHERE table_schema = current_schema()
             AND table_name = 'application_records'
             AND column_name = 'scholarship_id'
       )
    THEN
        ALTER TABLE application_records ALTER COLUMN scholarship_id DROP NOT NULL;
    END IF;

    IF to_regclass('professor_outreach_records') IS NOT NULL
       AND EXISTS (
           SELECT 1 FROM information_schema.columns
           WHERE table_schema = current_schema()
             AND table_name = 'professor_outreach_records'
             AND column_name = 'scholarship_id'
       )
    THEN
        ALTER TABLE professor_outreach_records ALTER COLUMN scholarship_id DROP NOT NULL;
    END IF;
END $$;

-- Drop the obsolete full uniqueness contract on saved_scholarships
-- (user_id, scholarship_id), whether it is a UNIQUE constraint or a
-- standalone unique index. Do not touch the new partial index.
DO $$
DECLARE
    _cname TEXT;
    _iname TEXT;
BEGIN
    IF to_regclass('saved_scholarships') IS NULL THEN
        RETURN;
    END IF;

    FOR _cname IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'saved_scholarships'
          AND n.nspname = current_schema()
          AND c.contype = 'u'
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
          ) = ARRAY['user_id','scholarship_id']::text[]
    LOOP
        EXECUTE format('ALTER TABLE saved_scholarships DROP CONSTRAINT IF EXISTS %I', _cname);
    END LOOP;

    FOR _iname IN
        SELECT idx.relname
        FROM pg_index i
        JOIN pg_class tbl ON tbl.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = tbl.relnamespace
        JOIN pg_class idx ON idx.oid = i.indexrelid
        WHERE tbl.relname = 'saved_scholarships'
          AND n.nspname = current_schema()
          AND i.indisunique = TRUE
          AND i.indisvalid = TRUE
          AND i.indisready = TRUE
          AND i.indpred IS NULL
          AND i.indexprs IS NULL
          AND NOT EXISTS (
                SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid
          )
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = k.attnum
                WHERE k.attnum <> 0
                  AND k.ord <= i.indnkeyatts
          ) = ARRAY['user_id','scholarship_id']::text[]
    LOOP
        EXECUTE format('DROP INDEX IF EXISTS %I', _iname);
    END LOOP;
END $$;

DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship;

DO $$
BEGIN
    IF to_regclass('saved_scholarships') IS NOT NULL THEN
        EXECUTE
            'CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active '
            'ON saved_scholarships (user_id, scholarship_id) '
            'WHERE scholarship_id IS NOT NULL';
    END IF;
END $$;

-- Verification: partial index exists, is unique, and is partial.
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

    IF idx_is_unique IS NOT TRUE THEN
        RAISE EXCEPTION 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active exists but is not UNIQUE. Definition: %', idx_def;
    END IF;

    IF idx_is_partial IS NOT TRUE THEN
        RAISE EXCEPTION 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active exists but is not partial (would reject detached NULL-history rows). Definition: %', idx_def;
    END IF;
END $$;

COMMIT;
