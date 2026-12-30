-- 20261229_schema_reconciliation_production_sqlite.sql
--
-- SQLite companion for 20261229_schema_reconciliation_production.sql.
--
-- Scope:
--   - drop obsolete uq_saved_scholarships_user_scholarship index
--   - create the six missing feature tables/indexes IF NOT EXISTS
--   - D-012 duplicate preflight + partial unique index
--   - canonical unique index uq_scholarships_legacy_id (matching PostgreSQL)
--
-- SQLite limitation:
--   SQLite has no `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` and cannot drop a
--   column NOT NULL constraint in-place. The application startup upgrade in
--   backend/app/database.py (`_upgrade_sqlite_schema`,
--   `_upgrade_saved_scholarships_schema`, `_upgrade_application_outreach_nullable`)
--   remains the idempotent path for:
--     scholarships.legacy_id/departments/eligible_fields/eligible_programmes/
--       academic_provenance/funding_details
--     saved_scholarships.scholarship_title_snapshot
--     nullable saved_scholarships/application_records/professor_outreach_records
--       scholarship_id
--     professor_profiles.entity_type (VARCHAR(32) NOT NULL DEFAULT
--       'REAL_PERSON_FACULTY'), added by the idempotent startup upgrade in
--       backend/app/database.py (_create_supervisor_tables) before any query
--       filters on it. Fresh tables already include the column via
--       app.supervisor_ddl.
--   This script covers the SQLite-supported, idempotent tables/indexes and the
--   D-012 fail-closed preflight/index contract.
--
-- Safety:
--   - No row deletion, merge, or table rewrite.
--   - Duplicate preflight aborts with a clear constraint error before DDL.
--   - DO NOT run against production (PostgreSQL) data stores.

BEGIN TRANSACTION;

-- ---------------------------------------------------------------------------
-- 1. Preflight: legacy_id duplicate values (read-only)
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS temp._schema_legacy_dupes;
CREATE TEMP TABLE temp._schema_legacy_dupes (
    dup_groups INTEGER
        CONSTRAINT 'SCHEMA RECONCILIATION BLOCKED: duplicate non-NULL legacy_id values exist in scholarships; resolve manually before creating uq_scholarships_legacy_id'
        CHECK (dup_groups = 0)
);
INSERT INTO temp._schema_legacy_dupes (dup_groups)
SELECT COUNT(*) FROM (
    SELECT legacy_id
    FROM scholarships
    WHERE legacy_id IS NOT NULL
    GROUP BY legacy_id
    HAVING COUNT(*) > 1
);
DROP TABLE IF EXISTS temp._schema_legacy_dupes;

CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id
    ON scholarships (legacy_id);
DROP INDEX IF EXISTS ux_scholarships_legacy_id;

-- ---------------------------------------------------------------------------
-- 2. Preflight: D-012 duplicate active saved_shortlist groups (read-only)
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS temp._d012_saved_shortlist_dupes;
CREATE TEMP TABLE temp._d012_saved_shortlist_dupes (
    dup_groups INTEGER
        CONSTRAINT 'D-012 MIGRATION BLOCKED: non-NULL duplicate (user_id, scholarship_id) groups exist in saved_scholarships. No rows were deleted. Run backend/scripts/d012_saved_shortlist_preflight.py (read-only) and resolve manually before applying this migration.'
        CHECK (dup_groups = 0)
);
INSERT INTO temp._d012_saved_shortlist_dupes (dup_groups)
SELECT COUNT(*) FROM (
    SELECT user_id, scholarship_id
    FROM saved_scholarships
    WHERE scholarship_id IS NOT NULL
    GROUP BY user_id, scholarship_id
    HAVING COUNT(*) > 1
);
DROP TABLE IF EXISTS temp._d012_saved_shortlist_dupes;

-- Drop obsolete full uniqueness index; create the partial active-row index.
DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship;

CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active
    ON saved_scholarships (user_id, scholarship_id)
    WHERE scholarship_id IS NOT NULL;

-- Verification: partial unique index exists with the expected predicate.
DROP TABLE IF EXISTS temp._d012_verify;
CREATE TEMP TABLE temp._d012_verify (
    ok INTEGER
        CONSTRAINT 'D-012 verification failed: uq_saved_scholarships_user_scholarship_active must exist as a partial unique index on (user_id, scholarship_id) WHERE scholarship_id IS NOT NULL'
        CHECK (ok = 1)
);
INSERT INTO temp._d012_verify (ok)
SELECT CASE WHEN EXISTS (
    SELECT 1
    FROM sqlite_master
    WHERE type = 'index'
      AND name = 'uq_saved_scholarships_user_scholarship_active'
      AND sql LIKE '%UNIQUE%'
      AND sql LIKE '%WHERE%'
      AND sql LIKE '%scholarship_id IS NOT NULL%'
) THEN 1 ELSE 0 END;
DROP TABLE IF EXISTS temp._d012_verify;

-- ---------------------------------------------------------------------------
-- 3. Six missing feature tables (IF NOT EXISTS) + indexes
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(255) NOT NULL,
    goal TEXT,
    scholarship_id INTEGER REFERENCES scholarships(id),
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    version INTEGER NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_study_plans_user_updated
    ON study_plans (user_id, updated_at);

CREATE TABLE IF NOT EXISTS study_plan_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    completed_at DATETIME,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_study_plan_tasks_plan_position UNIQUE (plan_id, position)
);
CREATE INDEX IF NOT EXISTS ix_study_plan_tasks_plan_status
    ON study_plan_tasks (plan_id, status);

CREATE TABLE IF NOT EXISTS mentor_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(255) NOT NULL DEFAULT 'New conversation',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_message_at DATETIME
);
CREATE INDEX IF NOT EXISTS ix_mentor_conversations_user_updated
    ON mentor_conversations (user_id, updated_at);

CREATE TABLE IF NOT EXISTS mentor_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    discovery_payload TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME,
    CONSTRAINT uq_mentor_messages_conv_role_request UNIQUE (conversation_id, role, request_id)
);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq
    ON mentor_messages (conversation_id, sequence_number);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created
    ON mentor_messages (user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user
    ON mentor_messages (source_user_message_id);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt
    ON mentor_messages (attempt_id);

CREATE TABLE IF NOT EXISTS official_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    retrieved_at DATETIME NOT NULL,
    verified_at DATETIME,
    verification_status VARCHAR(24) NOT NULL DEFAULT 'unverified',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_official_contact_scholarship_url UNIQUE (scholarship_id, official_contact_url)
);
CREATE INDEX IF NOT EXISTS ix_official_contacts_scholarship_id
    ON official_contacts (scholarship_id);
CREATE INDEX IF NOT EXISTS ix_official_contacts_institution
    ON official_contacts (institution_name);
CREATE INDEX IF NOT EXISTS ix_official_contacts_verification
    ON official_contacts (verification_status);

CREATE TABLE IF NOT EXISTS scholarship_supervisor_applicability (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
    applicability_status VARCHAR(32) NOT NULL DEFAULT 'APPLICABILITY_UNKNOWN',
    source_url VARCHAR(2048),
    policy_evidence TEXT,
    retrieval_timestamp DATETIME,
    classification_method VARCHAR(64),
    reviewer_status VARCHAR(32) NOT NULL DEFAULT 'unreviewed',
    confidence INTEGER,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_supervisor_applicability_scholarship UNIQUE (scholarship_id)
);
CREATE INDEX IF NOT EXISTS ix_supervisor_applicability_status
    ON scholarship_supervisor_applicability (applicability_status);
CREATE INDEX IF NOT EXISTS ix_supervisor_applicability_scholarship_id
    ON scholarship_supervisor_applicability (scholarship_id);

COMMIT;
