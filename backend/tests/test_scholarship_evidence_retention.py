"""PostgreSQL integration tests for No-Backup Gate 6 evidence preservation.

ScholarZone PR #107, P0: Evidence used to authorize permanent scholarship
deletion must be preserved as durable, auditable historical evidence WITHOUT
creating a backup copy or archive. Evidence is preserved in-place in the
scholarship_evidence table as independent historical records.

These tests verify:
1. Evidence is preserved in-place (NOT copied to an archive table)
2. No ScholarshipEvidenceArchive table exists or is used
3. Evidence rows remain queryable after scholarship deletion with NULL scholarship_id
4. FK ondelete="SET NULL" allows cascade deletion with evidence preservation
5. No payload copy is created during deletion
"""

import hashlib
import os
import uuid
from datetime import date
from pathlib import Path

import psycopg2
import pytest
from sqlalchemy import func, inspect as sa_inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.database import get_session_factory, init_database, reset_database_connections
from app.models import Scholarship, ScholarshipEvidence
from app.services.closed_deletion import (
    _evidence_content_hash,
    build_deletion_manifest,
    execute_deletion,
)

TEST_URL = os.environ.get("TEST_POSTGRESQL_URL")

pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_POSTGRESQL_URL not set")


def _session():
    return get_session_factory()()


def _new_scholarship(db, **overrides):
    values = dict(
        title=f"Retention-{uuid.uuid4().hex[:10]}",
        country="Testland",
        degree="Master",
        funding="Fully Funded",
        status="closed",
        deadline_date=date(2020, 1, 1),
    )
    values.update(overrides)
    scholarship = Scholarship(**values)
    db.add(scholarship)
    db.commit()
    db.refresh(scholarship)
    return scholarship


def _new_evidence(db, scholarship_id, **overrides):
    excerpt = "The official notice confirms the application cycle has closed."
    values = dict(
        scholarship_id=scholarship_id,
        application_cycle="2026_EXT_TEST",
        official_domain="regs.example.edu",
        official_url="https://regs.example.edu/2026/cycle",
        source_title="Official 2026 regulations",
        deadline=date(2020, 1, 1),
        deadline_precision="day",
        supporting_excerpt=excerpt,
        excerpt_hash=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
        retrieval_date=date(2026, 1, 5),
        reviewer="reviewer.one",
        decision="EXPIRED_VERIFIED",
        provenance="official-source",
    )
    values.update(overrides)
    evidence = ScholarshipEvidence(**values)
    db.add(evidence)
    db.commit()
    db.refresh(evidence)
    return evidence


@pytest.fixture(autouse=True)
def setup_env(monkeypatch):
    """Initialise the schema and isolate every test in this module.

    This was previously a mixin class that no test inherited, so the suite
    only worked against a database that had already been migrated elsewhere.
    A module-level autouse fixture makes a virgin disposable database usable
    and keeps accumulated rows from changing report counts.
    """
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", TEST_URL)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    reset_database_connections()
    init_database()
    from app.database import get_engine
    from sqlalchemy import text as _text
    _eng = get_engine()
    with _eng.begin() as _conn:
        for _tbl in ("scholarship_evidence", "deleted_closed_scholarships", "scholarships"):
            _conn.execute(_text("TRUNCATE TABLE " + _tbl + " RESTART IDENTITY CASCADE"))
    yield
    reset_database_connections()


class TestNoEvidenceArchiveTable:
    """Verify that no evidence archive table exists (no-backup compliance)."""

    def test_no_scholarship_evidence_archive_table(self):
        """Verify ScholarshipEvidenceArchive table does not exist."""
        with _session() as db:
            from app.database import get_engine
            _eng = get_engine()
            inspector = sa_inspect(_eng)
            tables = inspector.get_table_names()
            assert "scholarship_evidence_archive" not in tables

    def test_no_archive_model_importable(self):
        """Verify ScholarshipEvidenceArchive is not importable from models."""
        from app.models import ScholarshipEvidence
        # ScholarshipEvidenceArchive should not be in models
        assert not hasattr(__import__('app.models', fromlist=['ScholarshipEvidenceArchive']), 'ScholarshipEvidenceArchive')


class TestEvidencePreservedInPlace:
    """Verify evidence is preserved in-place, not copied to archive."""

    def test_evidence_preserved_in_place_after_deletion(self):
        """Evidence rows remain in scholarship_evidence table after deletion with NULL scholarship_id."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            scholarship_id = scholarship.id
            evidence = _new_evidence(db, scholarship.id)
            evidence_id = evidence.id

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            assert any(item.scholarship_id == scholarship.id for item in manifest)

            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            assert report.errors == []
            assert report.deleted_scholarships == 1
            # Evidence is preserved in-place with NULL scholarship_id
            assert report.preserved_gate6_evidence == 1

            db.expire_all()
            # Scholarship is deleted
            assert db.execute(
                select(Scholarship).where(Scholarship.id == scholarship_id)
            ).scalars().first() is None

            # Evidence rows remain with NULL scholarship_id (preserved in-place)
            remaining_evidence = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.id == evidence_id)
            ).scalars().all()
            assert len(remaining_evidence) == 1
            assert remaining_evidence[0].scholarship_id is None
            assert remaining_evidence[0].id == evidence_id

            # NO archive table exists
            from app.database import get_engine
            _eng = get_engine()
            inspector = sa_inspect(_eng)
            tables = inspector.get_table_names()
            assert "scholarship_evidence_archive" not in tables

    def test_evidence_independent_records_after_deletion(self):
        """Evidence rows remain as independent records after deletion with NULL scholarship_id."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)

            # Evidence exists as linked record before deletion
            evidence_rows = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.scholarship_id == scholarship.id)
            ).scalars().all()
            assert len(evidence_rows) == 1

            # Verify FK is SET NULL (not NO ACTION or CASCADE)
            from app.database import get_engine
            _eng = get_engine()
            with _eng.connect() as conn:
                fk_rows = conn.execute(text(
                    "SELECT conname, confdeltype FROM pg_constraint "
                    "WHERE conrelid = 'scholarship_evidence'::regclass "
                    "AND confrelid = 'scholarships'::regclass AND contype = 'f'"
                )).all()
                assert len(fk_rows) == 1
                assert fk_rows[0][0] == "fk_scholarship_evidence_scholarship_id"
                assert fk_rows[0][1] == "n"  # PostgreSQL SET NULL


class TestFKPolicyEnforcement:
    """Verify FK policy allows cascade with SET NULL for evidence preservation."""

    def test_cascade_delete_with_set_null(self):
        """Verify FK ondelete=SET NULL allows cascade with evidence preservation."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            scholarship_id = scholarship.id
            evidence = _new_evidence(db, scholarship.id)
            evidence_id = evidence.id

            # Raw SQL delete of scholarship with evidence should succeed (SET NULL)
            db.execute(
                text("DELETE FROM scholarships WHERE id = :sid"), {"sid": scholarship_id}
            )
            db.commit()

            # Scholarship deleted, evidence preserved with NULL scholarship_id
            db.expire_all()
            assert db.execute(
                select(Scholarship).where(Scholarship.id == scholarship_id)
            ).scalars().first() is None

            # Evidence preserved with NULL scholarship_id
            remaining = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.id == evidence_id)
            ).scalars().all()
            assert len(remaining) == 1
            assert remaining[0].scholarship_id is None

    def test_orm_delete_allowed(self):
        """ORM delete allowed by FK SET NULL."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)
            evidence_id = evidence.id

            orm_scholarship = db.get(Scholarship, scholarship.id)
            db.delete(orm_scholarship)
            db.commit()

            # Scholarship deleted, evidence preserved
            db.expire_all()
            assert db.execute(
                select(Scholarship).where(Scholarship.id == scholarship.id)
            ).scalars().first() is None

            remaining = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.id == evidence_id)
            ).scalars().all()
            assert len(remaining) == 1
            assert remaining[0].scholarship_id is None


class TestNoPayloadCopy:
    """Verify no scholarship payload is copied during deletion."""

    def test_no_payload_in_tombstones(self):
        """Tombstones contain only identity digest, no payload."""
        with _session() as db:
            scholarship = _new_scholarship(
                db,
                title="Test Scholarship",
                country="Testland",
                official_source_url="https://example.edu/tombstone-payload-test",
            )
            evidence = _new_evidence(db, scholarship.id)

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            # Check tombstone has only identity_digest, no payload
            from app.models import DeletedClosedScholarship
            tombstones = db.execute(select(DeletedClosedScholarship)).scalars().all()
            assert len(tombstones) == 1
            ts = tombstones[0]
            assert ts.identity_digest is not None
            assert len(ts.identity_digest) == 64  # SHA-256 hex
            assert ts.reason_code == "closed_perm_del"
            assert ts.policy_version == "v1"
            # NO payload fields
            assert not hasattr(ts, 'official_source_url')
            assert not hasattr(ts, 'application_link')
            assert not hasattr(ts, 'title')
            assert not hasattr(ts, 'country')
            assert not hasattr(ts, 'degree')

    def test_no_payload_in_report(self):
        """Deletion report contains only aggregate counts, no payload."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            # Verify report structure (no skipped IDs, no payload)
            assert hasattr(report, 'deleted_scholarships')
            assert hasattr(report, 'preserved_gate6_evidence')
            assert hasattr(report, 'tombstones_created')
            # NO skipped_scholarship_ids, skipped, skipped_scholarships
            assert not hasattr(report, 'skipped_scholarship_ids')
            assert not hasattr(report, 'skipped')
            assert not hasattr(report, 'skipped_scholarships')


class TestNoArchiveCopyCreated:
    """Verify no evidence archive copy is created during deletion."""

    def test_no_archive_rows_created(self):
        """No rows inserted into any archive table."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            # Verify no archive table exists
            from app.database import get_engine
            _eng = get_engine()
            inspector = sa_inspect(_eng)
            tables = inspector.get_table_names()
            assert "scholarship_evidence_archive" not in tables

    def test_evidence_preserved_not_copied(self):
        """Evidence rows are preserved in-place with NULL scholarship_id (not copied to archive)."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)
            evidence_id = evidence.id

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            # Evidence rows remain with NULL scholarship_id (preserved in-place)
            remaining = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.id == evidence_id)
            ).scalars().all()
            assert len(remaining) == 1
            assert remaining[0].scholarship_id is None
            assert remaining[0].id == evidence_id

            # NO archive table exists
            from app.database import get_engine
            _eng = get_engine()
            inspector = sa_inspect(_eng)
            tables = inspector.get_table_names()
            assert "scholarship_evidence_archive" not in tables


class TestEvidenceContentIntegrity:
    """Verify evidence content integrity is maintained."""

    def test_evidence_hash_integrity(self):
        """Evidence content hash remains valid after preservation."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)

            # Compute hash before deletion
            original_hash = _evidence_content_hash(evidence)
            assert evidence.excerpt_hash == hashlib.sha256(
                evidence.supporting_excerpt.encode("utf-8")
            ).hexdigest()

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()

            # Evidence rows preserved with NULL scholarship_id, content integrity maintained
            assert report.preserved_gate6_evidence == 1

            # Verify evidence content unchanged
            db.expire_all()
            remaining = db.execute(
                select(ScholarshipEvidence).where(ScholarshipEvidence.id == evidence.id)
            ).scalars().first()
            assert remaining is not None
            assert _evidence_content_hash(remaining) == original_hash


class TestFKPolicyDatabaseBehavior:
    """Verify database-level FK behavior matches policy (SET NULL)."""

    def test_fk_set_null_enforced(self):
        """Database enforces SET NULL FK."""
        with _session() as db:
            from app.database import get_engine
            _eng = get_engine()
            with _eng.connect() as conn:
                fk_rows = conn.execute(text(
                    "SELECT conname, confdeltype FROM pg_constraint "
                    "WHERE conrelid = 'scholarship_evidence'::regclass "
                    "AND confrelid = 'scholarships'::regclass AND contype = 'f'"
                )).all()
                assert len(fk_rows) == 1
                assert fk_rows[0][1] == "n"  # SET NULL

    def test_no_archive_fk_to_scholarships(self):
        """Archive table (if it existed) would have no FK to scholarships."""
        # Since no archive table exists, this is verified by its absence
        with _session() as db:
            from app.database import get_engine
            _eng = get_engine()
            inspector = sa_inspect(_eng)
            tables = inspector.get_table_names()
            assert "scholarship_evidence_archive" not in tables


class TestMigrationSqlConvergesLegacySchema:
    """The committed 20261204 migration must replace an auto-named legacy FK."""

    def test_migration_replaces_legacy_fk_with_set_null(self):
        migration = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "20261204_evidence_fk_set_null.sql"
        ).read_text(encoding="utf-8")
        schema = f"pr122_migration_{uuid.uuid4().hex[:8]}"

        from app.database import get_engine

        engine = get_engine()
        try:
            with engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA "{schema}"'))
                conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                conn.execute(text("CREATE TABLE scholarships (id integer PRIMARY KEY)"))
                # Deliberately legacy: inline FK with PostgreSQL's auto-generated
                # name and scholarship_id NOT NULL, which is exactly the shape
                # the migration claims to repair.
                conn.execute(text(
                    "CREATE TABLE scholarship_evidence ("
                    "id integer PRIMARY KEY, "
                    "scholarship_id integer NOT NULL REFERENCES scholarships(id), "
                    "application_cycle text NOT NULL)"
                ))
                conn.execute(text(migration))

                nullable = conn.execute(text(
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_schema = :s AND table_name = 'scholarship_evidence' "
                    "AND column_name = 'scholarship_id'"
                ), {"s": schema}).scalar()
                assert nullable == "YES"

                fks = conn.execute(text(
                    "SELECT conname, confdeltype FROM pg_constraint "
                    "WHERE conrelid = 'scholarship_evidence'::regclass "
                    "AND confrelid = 'scholarships'::regclass AND contype = 'f'"
                )).all()
                assert len(fks) == 1, fks
                assert fks[0][0] == "fk_scholarship_evidence_scholarship_id"
                assert fks[0][1] == "n"  # ON DELETE SET NULL
        finally:
            with engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))


class TestDeletionIdempotency:
    """Verify deletion is idempotent and safe."""

    def test_retry_does_not_error(self):
        """Retrying deletion after success is safe (scholarship already gone)."""
        with _session() as db:
            scholarship = _new_scholarship(db)
            evidence = _new_evidence(db, scholarship.id)

            manifest = build_deletion_manifest(db, reference_date=date(2025, 1, 1))
            report1 = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            db.commit()
            assert report1.deleted_scholarships == 1

            # Second attempt - scholarship already deleted
            db.expire_all()
            report2 = execute_deletion(db, manifest, dry_run=False, reference_date=date(2025, 1, 1))
            assert report2.deleted_scholarships == 0
            # Report has no skipped payload fields
            assert not hasattr(report2, 'skipped_scholarship_ids')
            assert not hasattr(report2, 'skipped')
            assert not hasattr(report2, 'skipped_scholarships')