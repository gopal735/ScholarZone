import os
from datetime import date

import pytest

# SQLite-safe tests use an isolated in-memory DB. PG integration tests below
# are skipped unless TEST_POSTGRESQL_URL is configured.
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")
os.environ.setdefault("SCHOLARZONE_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SCHOLARZONE_PUBLIC_VERIFICATION_REQUIRE_OFFICIAL_SOURCE", "false")
os.environ.setdefault("SCHOLARZONE_PUBLIC_VERIFICATION_REQUIRE_EVIDENCE", "false")

from app.database import get_session_factory, init_database, reset_database_connections
from app.models import Scholarship, ScholarshipEvidence
from app.services.closed_deletion import audit_dependencies, build_deletion_manifest, execute_deletion
from app.services.purge_preflight.gate3_dependencies import run_gate3
from app.services.purge_preflight.database import ForeignKeyInfo, DatabaseIdentity

TEST_POSTGRESQL_URL = os.environ.get("TEST_POSTGRESQL_URL")


@pytest.fixture(autouse=True)
def _db():
    reset_database_connections()
    os.environ["SCHOLARZONE_DATABASE_URL"] = "sqlite:///:memory:"
    reset_database_connections()
    init_database()
    yield
    reset_database_connections()


def _session():
    return get_session_factory()()


def _closed_scholarship(db, *, title="Closed", url="https://example.edu/closed"):
    s = Scholarship(
        title=title,
        country="Testland",
        degree="Master",
        funding="Fully Funded",
        status="closed",
        deadline_date=date(2020, 1, 1),
        official_source_url=url,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def _evidence(db, scholarship_id, *, cycle="2024-2025"):
    row = ScholarshipEvidence(
        scholarship_id=scholarship_id,
        application_cycle=cycle,
        official_domain="example.edu",
        official_url="https://example.edu/scholarship",
        source_title="Official page",
        deadline=date(2020, 1, 1),
        deadline_precision="day",
        supporting_excerpt="Applications closed for 2024-2025 cycle.",
        excerpt_hash="a" * 64,
        retrieval_date=date(2026, 1, 1),
        reviewer="test-reviewer",
        decision="closed",
        provenance="official-site",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@pytest.mark.skipif(not TEST_POSTGRESQL_URL, reason="TEST_POSTGRESQL_URL not set")
def test_direct_permanent_deletion_deletes_evidence_and_scholarship_atomically_pg():
    """Owner decision 2026-12-19: evidence is deleted WITH scholarship, no archive."""
    from app.test_db_safety import (
        validate_disposable_postgres_url,
        verify_disposable_db_identity,
        verify_disposable_db_marker,
        verify_expected_pg_version,
    )
    from app.database import get_engine
    from sqlalchemy import text

    allow = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port_raw = os.environ.get("SCHOLARZONE_TEST_DB_PORT")
    expected_port = int(expected_port_raw) if expected_port_raw else None
    validate_disposable_postgres_url(TEST_POSTGRESQL_URL, allow, expected_port)
    os.environ["SCHOLARZONE_DATABASE_URL"] = TEST_POSTGRESQL_URL
    os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
    reset_database_connections()
    engine = get_engine()
    with engine.connect() as conn:
        verify_disposable_db_identity(conn, "scholarzone_test")
        verify_expected_pg_version(conn, os.environ.get("SCHOLARZONE_EXPECTED_PG_VERSION_NUM"))
        verify_disposable_db_marker(
            conn,
            os.environ.get("SCHOLARZONE_EXPECTED_DB_RUN_ID"),
            os.environ.get("SCHOLARZONE_EXPECTED_DB_MARKER_DIGEST"),
        )
    init_database()
    with engine.begin() as conn:
        verify_disposable_db_identity(conn, "scholarzone_test")
        verify_disposable_db_marker(
            conn,
            os.environ.get("SCHOLARZONE_EXPECTED_DB_RUN_ID"),
            os.environ.get("SCHOLARZONE_EXPECTED_DB_MARKER_DIGEST"),
        )
        for tbl in ("scholarship_evidence_archive", "scholarship_evidence", "deleted_closed_scholarships", "scholarships"):
            exists = conn.execute(text("SELECT to_regclass(:name) IS NOT NULL"), {"name": f"public.{tbl}"}).scalar()
            if exists:
                conn.execute(text("TRUNCATE TABLE " + tbl + " RESTART IDENTITY CASCADE"))
    try:
        with _session() as db:
            s = _closed_scholarship(db)
            e1 = _evidence(db, s.id, cycle="2024-2025")
            e2 = _evidence(db, s.id, cycle="2025-2026")
            sid, e1id, e2id = s.id, e1.id, e2.id

            manifest = build_deletion_manifest(db, reference_date=date(2026, 12, 19))
            target = next(m for m in manifest if m.scholarship_id == sid)

            report = execute_deletion(db, [target], dry_run=False, reference_date=date(2026, 12, 19))
            db.commit()

            assert report.deleted_scholarships == 1
            assert report.deleted_gate6_evidence == 2
            assert not getattr(report, "preserved_gate6_evidence", 0)
            assert report.errors == []

            db.expire_all()
            assert db.get(Scholarship, sid) is None
            assert db.get(ScholarshipEvidence, e1id) is None
            assert db.get(ScholarshipEvidence, e2id) is None

            deps = audit_dependencies(db, sid)
            assert deps["gate6_evidence"] == 0
    finally:
        reset_database_connections()


def test_live_delete_fails_closed_on_sqlite_and_preserves_rows():
    """SQLite cannot provide PostgreSQL row-locking guarantees; live delete must fail closed."""
    with _session() as db:
        s = _closed_scholarship(db, url="https://example.edu/closed-sqlite")
        e = _evidence(db, s.id)

        manifest = build_deletion_manifest(db, reference_date=date(2026, 12, 19))
        target = next(m for m in manifest if m.scholarship_id == s.id)

        report = execute_deletion(db, [target], dry_run=False, reference_date=date(2026, 12, 19))

        assert report.deleted_scholarships == 0
        assert report.deleted_gate6_evidence == 0
        assert any("SQLite" in err or "PostgreSQL" in err for err in report.errors)
        # Both scholarship and evidence remain unchanged after rejection.
        assert db.get(Scholarship, s.id) is not None
        assert db.get(ScholarshipEvidence, e.id) is not None
        assert db.query(ScholarshipEvidence).filter_by(scholarship_id=s.id).count() == 1


def test_dry_run_reports_evidence_count_without_deleting():
    with _session() as db:
        s = _closed_scholarship(db, url="https://example.edu/closed-dry")
        _evidence(db, s.id)

        manifest = build_deletion_manifest(db, reference_date=date(2026, 12, 19))
        target = next(m for m in manifest if m.scholarship_id == s.id)

        report = execute_deletion(db, [target], dry_run=True, reference_date=date(2026, 12, 19))

        assert report.dry_run is True
        assert report.deleted_scholarships == 1  # planned
        assert report.deleted_gate6_evidence == 1  # planned
        assert db.get(Scholarship, s.id) is not None
        remaining = db.query(ScholarshipEvidence).filter_by(scholarship_id=s.id).count()
        assert remaining == 1


@pytest.mark.skipif(not TEST_POSTGRESQL_URL, reason="TEST_POSTGRESQL_URL not set")
def test_direct_permanent_deletion_rolls_back_on_failure_pg(monkeypatch):
    """Atomicity: if scholarship delete fails after evidence delete, both roll back."""
    from app.test_db_safety import (
        validate_disposable_postgres_url,
        verify_disposable_db_identity,
        verify_disposable_db_marker,
        verify_expected_pg_version,
    )
    from app.database import get_engine
    from sqlalchemy import text
    import app.services.closed_deletion as cd

    allow = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port_raw = os.environ.get("SCHOLARZONE_TEST_DB_PORT")
    expected_port = int(expected_port_raw) if expected_port_raw else None
    validate_disposable_postgres_url(TEST_POSTGRESQL_URL, allow, expected_port)
    os.environ["SCHOLARZONE_DATABASE_URL"] = TEST_POSTGRESQL_URL
    os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
    reset_database_connections()
    engine = get_engine()
    with engine.connect() as conn:
        verify_disposable_db_identity(conn, "scholarzone_test")
        verify_expected_pg_version(conn, os.environ.get("SCHOLARZONE_EXPECTED_PG_VERSION_NUM"))
        verify_disposable_db_marker(
            conn,
            os.environ.get("SCHOLARZONE_EXPECTED_DB_RUN_ID"),
            os.environ.get("SCHOLARZONE_EXPECTED_DB_MARKER_DIGEST"),
        )
    init_database()
    with engine.begin() as conn:
        verify_disposable_db_identity(conn, "scholarzone_test")
        verify_disposable_db_marker(
            conn,
            os.environ.get("SCHOLARZONE_EXPECTED_DB_RUN_ID"),
            os.environ.get("SCHOLARZONE_EXPECTED_DB_MARKER_DIGEST"),
        )
        for tbl in ("scholarship_evidence_archive", "scholarship_evidence", "deleted_closed_scholarships", "scholarships"):
            exists = conn.execute(text("SELECT to_regclass(:name) IS NOT NULL"), {"name": f"public.{tbl}"}).scalar()
            if exists:
                conn.execute(text("TRUNCATE TABLE " + tbl + " RESTART IDENTITY CASCADE"))
    try:
        with _session() as db:
            s = _closed_scholarship(db)
            e = _evidence(db, s.id)
            sid, eid = s.id, e.id

            manifest = build_deletion_manifest(db, reference_date=date(2026, 12, 19))
            target = next(m for m in manifest if m.scholarship_id == sid)

            real_delete = cd._delete_gate6_evidence

            def delete_then_boom(session, scholarship_id):
                n = real_delete(session, scholarship_id)
                raise RuntimeError("injected failure after evidence delete")

            monkeypatch.setattr(cd, "_delete_gate6_evidence", delete_then_boom)

            report = execute_deletion(db, [target], dry_run=False, reference_date=date(2026, 12, 19))

            assert report.deleted_scholarships == 0
            assert report.deleted_gate6_evidence == 0
            assert any("injected failure after evidence delete" in err for err in report.errors)

            db.expire_all()
            assert db.get(Scholarship, sid) is not None
            assert db.get(ScholarshipEvidence, eid) is not None
    finally:
        reset_database_connections()


def test_gate3_classifies_evidence_as_direct_permanent_delete():
    class _Accessor:
        def connect_readonly(self):
            class _Conn:
                def __enter__(self_inner):
                    return self_inner
                def __exit__(self_inner, exc_type, exc, tb):
                    return False
            return _Conn()

        def connect_readonly_snapshot(self):
            class _Conn:
                def __enter__(self_inner):
                    return self_inner
                def __exit__(self_inner, exc_type, exc, tb):
                    return False
            return _Conn()

        def verify_identity(self, conn):
            return DatabaseIdentity(
                database_name="scholarzone", server_version="PostgreSQL 16",
                current_user="readonly", server_address="db.example.com",
                server_port=5432, neon_project_id=None, neon_branch_id=None,
                neon_branch_name=None, is_read_only=True, in_transaction=False,
                connection_host="db.example.com", provider="postgres",
                is_in_recovery=False,
            )

        def validate_identity(self, identity):
            return []

        def get_all_foreign_keys(self, conn):
            return [
                ForeignKeyInfo(
                    constraint_name="fk_scholarship_evidence_scholarship_id",
                    table_schema="public",
                    table_name="scholarship_evidence",
                    column_names=["scholarship_id"],
                    referenced_table_schema="public",
                    referenced_table_name="scholarships",
                    referenced_column_names=["id"],
                    on_delete_action="NO ACTION",
                    on_update_action="NO ACTION",
                    is_cascade=False,
                    is_composite=False,
                )
            ]

        def count_references(self, conn, fk, target_ids):
            return 2

        def count_references_per_target(self, conn, fk, target_ids):
            return {target_ids[0]: 2}

        def count_all_references_per_target(self, conn, target_ids):
            return {target_ids[0]: {"public.scholarship_evidence": 2}}

    result = run_gate3(_Accessor(), [999])

    # Gate 3 should PASS (evidence is explicitly handled by direct permanent deletion policy)
    assert result.status == "PASS"
    assert result.safe_to_delete is True
    policy_by_table = {(r["table_name"]): r for r in result.referencing_tables}
    assert "scholarship_evidence" in policy_by_table
    assert policy_by_table["scholarship_evidence"]["aggregate_reference_count"] == 2
    assert result.total_references_to_targets == 2
