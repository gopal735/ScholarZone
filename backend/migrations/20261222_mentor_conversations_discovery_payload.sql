-- 20261222_mentor_conversations_discovery_payload.sql
--
-- Mentor PostgreSQL/structured restoration (V17 closure item)
--
-- Purpose:
--   Canonical idempotent PostgreSQL schema artifact for Dream AI Mentor 2.0
--   conversation persistence, including structured discovery snapshot storage
--   (discovery_payload JSONB) used by historical restoration endpoints.
--
-- Covers:
--   - mentor_conversations table
--   - mentor_messages table
--   - discovery_payload JSONB (nullable; full snapshot for historical restore)
--   - attempt_id (retry/stale-attempt isolation)
--   - source_user_message_id (assistant -> source user message linkage)
--   - composite uniqueness (conversation_id, role, request_id) for idempotency
--   - required indexes (conversation lookup, message ordering, user timeline,
--     source linkage, attempt lookup)
--
-- Safety:
--   - Idempotent (CREATE TABLE/INDEX IF NOT EXISTS, ADD COLUMN IF NOT EXISTS,
--     guarded constraint creation).
--   - No destructive data mutation, no row deletion, no table rewrite.
--   - Legacy global UNIQUE(request_id) cleanup is intentionally conservative and
--     only targets exact [request_id] unique constraints/indexes.
--   - DO NOT auto-apply in production without explicit reviewed rollout.
--   - Application startup also contains equivalent idempotent DDL in
--     backend/app/database.py; this artifact is the reviewed migration record.
--
-- Rollback / compatibility note:
--   Columns are additive/nullable. Rolling back code requires no column drop.
--   Dropping discovery_payload would destroy historical structured restoration.

BEGIN;

-- Serialize with application startup migration path.
SELECT pg_advisory_xact_lock(hashtext('scholarzone_mentor_messages_migration_v1'));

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

CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq
    ON mentor_messages (conversation_id, sequence_number);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created
    ON mentor_messages (user_id, created_at);

-- Additive upgrades for existing deployments (idempotent).
ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL;
ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS attempt_id VARCHAR(64);
ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS discovery_payload JSONB;

CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user
    ON mentor_messages (source_user_message_id);
CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt
    ON mentor_messages (attempt_id);

-- Legacy cleanup: remove obsolete global UNIQUE(request_id) constraints/indexes.
-- Only exact [request_id] keys are targeted; composite key is preserved/created.
DO $$
DECLARE
    _schema TEXT;
    _cname TEXT;
    _iname TEXT;
    _composite_exists BOOLEAN;
BEGIN
    SELECT n.nspname INTO _schema
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.oid = 'mentor_messages'::regclass;
    IF _schema IS NULL THEN
        SELECT current_schema() INTO _schema;
    END IF;

    FOR _cname IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'mentor_messages'
          AND n.nspname = _schema
          AND c.contype = 'u'
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
          ) = ARRAY['request_id']::text[]
    LOOP
        EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT IF EXISTS %I', _schema, 'mentor_messages', _cname);
    END LOOP;

    FOR _iname IN
        SELECT idx.relname
        FROM pg_index i
        JOIN pg_class tbl ON tbl.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = tbl.relnamespace
        JOIN pg_class idx ON idx.oid = i.indexrelid
        WHERE tbl.relname = 'mentor_messages'
          AND n.nspname = _schema
          AND i.indisunique = TRUE
          AND i.indisvalid = TRUE
          AND i.indisready = TRUE
          AND i.indpred IS NULL
          AND i.indexprs IS NULL
          AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid)
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = k.attnum
                WHERE k.attnum <> 0 AND k.ord <= i.indnkeyatts
          ) = ARRAY['request_id']::text[]
    LOOP
        EXECUTE format('DROP INDEX IF EXISTS %I.%I', _schema, _iname);
    END LOOP;

    SELECT EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'mentor_messages'
          AND n.nspname = _schema
          AND c.contype = 'u'
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
          ) = ARRAY['conversation_id','role','request_id']::text[]
        UNION ALL
        SELECT 1
        FROM pg_index i
        JOIN pg_class tbl ON tbl.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = tbl.relnamespace
        WHERE tbl.relname = 'mentor_messages'
          AND n.nspname = _schema
          AND i.indisunique = TRUE
          AND i.indisvalid = TRUE
          AND i.indisready = TRUE
          AND i.indpred IS NULL
          AND i.indexprs IS NULL
          AND (
                SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = k.attnum
                WHERE k.attnum <> 0 AND k.ord <= i.indnkeyatts
          ) = ARRAY['conversation_id','role','request_id']::text[]
        LIMIT 1
    ) INTO _composite_exists;

    IF NOT _composite_exists THEN
        EXECUTE format(
            'ALTER TABLE %I.%I ADD CONSTRAINT %I UNIQUE (conversation_id, role, request_id)',
            _schema, 'mentor_messages', 'uq_mentor_messages_conv_role_request'
        );
    END IF;
END $$;

-- Verification (non-destructive): required columns exist.
DO $$
DECLARE
    missing TEXT;
BEGIN
    SELECT string_agg(required.col, ', ') INTO missing
    FROM (
        VALUES ('conversation_id'), ('user_id'), ('role'), ('content'), ('status'),
               ('sequence_number'), ('request_id'), ('source_user_message_id'),
               ('provider'), ('model'), ('prompt_tokens'), ('completion_tokens'),
               ('error'), ('attempt_id'), ('discovery_payload'), ('created_at'), ('completed_at')
    ) AS required(col)
    LEFT JOIN information_schema.columns c
      ON c.table_schema = current_schema()
     AND c.table_name = 'mentor_messages'
     AND c.column_name = required.col
    WHERE c.column_name IS NULL;

    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'Mentor migration verification failed: mentor_messages missing columns: %', missing;
    END IF;
END $$;

COMMIT;
