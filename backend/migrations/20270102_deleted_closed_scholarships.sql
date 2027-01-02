-- 20270102_deleted_closed_scholarships.sql
--
-- Versioned, idempotent tombstone table for permanently deleted closed
-- scholarships (PostgreSQL).
--
-- Scope:
--   - Create ONLY the minimal deleted_closed_scholarships tombstone table,
--     matching the DeletedClosedScholarship ORM model exactly.
--   - Create its four indexes IF NOT EXISTS.
--   - Grant SELECT, INSERT, UPDATE, DELETE to scholarzone_runtime only when
--     that role exists.
--
-- Safety:
--   - Additive and idempotent (CREATE TABLE IF NOT EXISTS / CREATE INDEX IF
--     NOT EXISTS). No table is altered or dropped.
--   - No archive or scholarship content fields are stored; only identity
--     tombstones (URL, legacy id, title/country/degree identity, fingerprint,
--     deletion reason/timestamp).
--   - DO NOT run against production without an explicit reviewed rollout plan.

BEGIN;

SELECT pg_advisory_xact_lock(hashtext('scholarzone_deleted_closed_scholarships_20270102'));

CREATE TABLE IF NOT EXISTS deleted_closed_scholarships (
    id SERIAL NOT NULL,
    legacy_id INTEGER,
    official_source_url VARCHAR(2048),
    application_link VARCHAR(2048),
    title VARCHAR(255),
    country VARCHAR(120),
    degree VARCHAR(255),
    deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reason VARCHAR(120),
    record_fingerprint VARCHAR(64),
    PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_deleted_closed_scholarships_legacy_id
    ON deleted_closed_scholarships (legacy_id);
CREATE INDEX IF NOT EXISTS ix_deleted_closed_scholarships_official_source_url
    ON deleted_closed_scholarships (official_source_url);
CREATE INDEX IF NOT EXISTS ix_deleted_closed_scholarships_url
    ON deleted_closed_scholarships (official_source_url);
CREATE INDEX IF NOT EXISTS ix_deleted_closed_scholarships_record_fingerprint
    ON deleted_closed_scholarships (record_fingerprint);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'scholarzone_runtime'
    ) THEN
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE deleted_closed_scholarships
            TO scholarzone_runtime;
    END IF;
END $$;

COMMIT;
