-- 20261222_mentor_conversations_discovery_payload_sqlite.sql
--
-- Mentor PostgreSQL/structured restoration (SQLite companion / local-test parity)
--
-- Purpose:
--   Idempotent SQLite schema artifact for Mentor conversation persistence so
--   local/test SQLite environments have the same contract as PostgreSQL:
--   mentor_conversations/messages tables, discovery_payload snapshot storage,
--   attempt_id, source_user_message_id, and composite (conversation_id, role,
--   request_id) uniqueness.
--
-- Notes:
--   - discovery_payload is stored as TEXT on SQLite (JSON string/object handled
--     by SQLAlchemy JSON/JSONB variant in models; PG uses JSONB).
--   - SQLite cannot ADD CONSTRAINT on existing tables; composite uniqueness is
--     enforced by a unique index when creating fresh tables or as an idempotent
--     index for existing deployments.
--   - No destructive data mutation. DO NOT run against production data stores.

BEGIN TRANSACTION;

CREATE TABLE IF NOT EXISTS mentor_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title VARCHAR(255) NOT NULL DEFAULT 'New conversation',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_message_at DATETIME
);
CREATE INDEX IF NOT EXISTS ix_mentor_conversations_user_updated ON mentor_conversations (user_id, updated_at);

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

CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq ON mentor_messages (conversation_id, sequence_number);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created ON mentor_messages (user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user ON mentor_messages (source_user_message_id);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt ON mentor_messages (attempt_id);

-- Existing-table upgrades are handled by application startup DDL in database.py
-- (SQLite ALTER TABLE ADD COLUMN lacks IF NOT EXISTS on older versions).
-- This artifact documents the canonical contract and is safe for fresh DBs.

-- Composite uniqueness guard for existing deployments (idempotent).
CREATE UNIQUE INDEX IF NOT EXISTS uq_mentor_messages_conv_role_request
    ON mentor_messages (conversation_id, role, request_id);

COMMIT;
