-- 20270102_scholarship_evidence.sql
--
-- Versioned, idempotent bootstrap for the authoritative scholarship_evidence
-- table (PostgreSQL).
--
-- Scope:
--   - Create ONLY the scholarship_evidence table, matching the
--     ScholarshipEvidence ORM model exactly (including the NO ACTION foreign
--     key to scholarships and the unique evidence-per-cycle constraint).
--   - Create its indexes IF NOT EXISTS.
--   - Grant SELECT, INSERT, UPDATE, DELETE to scholarzone_runtime only when
--     that role exists, plus USAGE on the id sequence when present.
--
-- Safety:
--   - Additive and idempotent (CREATE TABLE IF NOT EXISTS / CREATE INDEX IF
--     NOT EXISTS). No existing table is altered or dropped, so pre-existing
--     scholarship_evidence data is never modified.
--   - No archive or additional scholarship content fields are introduced.
--   - The foreign key stays ON DELETE NO ACTION (fail closed); no nullifying
--     delete behavior is introduced.
--   - DO NOT run against production without an explicit reviewed rollout plan.

BEGIN;

SELECT pg_advisory_xact_lock(hashtext('scholarzone_scholarship_evidence_20270102'));

CREATE TABLE IF NOT EXISTS scholarship_evidence (
    id SERIAL NOT NULL,
    scholarship_id INTEGER NOT NULL,
    application_cycle VARCHAR(128) NOT NULL,
    official_domain VARCHAR(255) NOT NULL,
    official_url VARCHAR(2048) NOT NULL,
    source_title VARCHAR(512) NOT NULL,
    deadline DATE,
    deadline_precision VARCHAR(32) NOT NULL DEFAULT 'day',
    supporting_excerpt TEXT NOT NULL,
    excerpt_hash VARCHAR(64) NOT NULL,
    retrieval_date DATE NOT NULL,
    reviewer VARCHAR(120) NOT NULL,
    decision VARCHAR(64) NOT NULL,
    provenance TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id),
    CONSTRAINT fk_scholarship_evidence_scholarship_id
        FOREIGN KEY (scholarship_id)
        REFERENCES scholarships (id)
        ON DELETE NO ACTION
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarship_evidence_cycle
    ON scholarship_evidence (scholarship_id, application_cycle);
CREATE INDEX IF NOT EXISTS ix_scholarship_evidence_scholarship_id
    ON scholarship_evidence (scholarship_id);
CREATE INDEX IF NOT EXISTS ix_scholarship_evidence_deadline
    ON scholarship_evidence (deadline);

DO $$
DECLARE
    evidence_sequence text;
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'scholarzone_runtime'
    ) THEN
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE scholarship_evidence
            TO scholarzone_runtime;
        evidence_sequence := pg_get_serial_sequence('scholarship_evidence', 'id');
        IF evidence_sequence IS NOT NULL THEN
            EXECUTE format(
                'GRANT USAGE ON SEQUENCE %s TO scholarzone_runtime',
                evidence_sequence
            );
        END IF;
    END IF;
END $$;

COMMIT;
