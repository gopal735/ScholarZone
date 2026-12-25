"""Outreach detached-history regression test.

Verifies that professor_outreach_records preserves multiple detached historical
records (scholarship_id IS NULL) for the same (user_id, professor_id) pair.

PostgreSQL's default NULL-distinct semantics for UNIQUE constraints means
NULL != NULL, so multiple rows with NULL scholarship_id are allowed.
This is the intended behavior: when a scholarship is deleted, the retention
engine sets scholarship_id to NULL to preserve the student's outreach history.
The current full unique constraint (not partial) correctly allows this.

New outreach creation via API requires scholarship_id, so this does not
enable ambiguous new records - it only preserves historical detached records.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, User  # noqa: E402
from app.models_supervisor import ProfessorOutreachRecord, ProfessorProfile, ScholarshipProfessorLink  # noqa: E402
from app.services.auth import hash_password  # noqa: E402
from app.services.supervisor_status import RelationshipVerificationStatus  # noqa: E402
from app.test_db_safety import (  # noqa: E402
    validate_disposable_postgres_url,
    verify_disposable_db_identity,
)
from fastapi.testclient import TestClient

PASSWORD = "outreach-test-1"
_seq = iter(range(6000, 7000))


def _make_user(db, prefix="outreach"):
    u = User(
        email=f"{prefix}{next(_seq)}@example.com",
        password_hash=hash_password(PASSWORD),
        is_active=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _make_professor(db, user_id: int, name: str = "Prof. Test"):
    prof = ProfessorProfile(
        canonical_name=name,
        title="Professor",
        institution_name="Test University",
        department_name="Computer Science",
        official_profile_url=f"https://test.edu/people/{name.lower().replace(' ', '-')}",
        official_email=f"{name.lower().replace(' ', '.')}@test.edu",
        official_email_verified=True,
        profile_status="verified",
    )
    db.add(prof)
    db.commit()
    db.refresh(prof)
    return prof


def _api_client(tmp_path, name="outreach.db"):
    engine = create_engine(f"sqlite:///{tmp_path / name}")
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    def override_get_db():
        yield session

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return engine, session, previous_override, client


def _teardown(engine, session, previous_override, client):
    client.close()
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    session.close()
    engine.dispose()


def _require_psql():
    if not shutil.which("psql"):
        pytest.skip("psql not on PATH")


def _admin_url(test_url: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", parts.query, parts.fragment))


def _db_url(test_url: str, dbname: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", parts.query, parts.fragment))


def _psql(url: str, sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["psql", url, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True,
        text=True,
        check=True,
    )


# ---------------------------------------------------------------------------
# SQLite test: verifies the ORM-level behavior matches expectation
# ---------------------------------------------------------------------------
def test_outreach_detached_history_multiple_nulls_allowed_sqlite(tmp_path):
    """SQLite test: multiple NULL scholarship_id rows for same user/professor are allowed."""
    engine, session, prev, client = _api_client(tmp_path, "outreach-nulls.db")
    user = _make_user(session)
    prof = _make_professor(session, user.id)
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        login = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert login.status_code == 200, login.text

        # Create first detached historical record (scholarship_id = NULL)
        rec1 = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=None,
            professor_id=prof.id,
            status="completed",
            draft_subject="Historical outreach 1",
            draft_body="This was for a scholarship that no longer exists",
            version=1,
        )
        session.add(rec1)
        session.commit()
        session.refresh(rec1)

        # Create second detached historical record (scholarship_id = NULL)
        # Same user_id, same professor_id, NULL scholarship_id
        rec2 = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=None,
            professor_id=prof.id,
            status="completed",
            draft_subject="Historical outreach 2",
            draft_body="Another historical outreach for a deleted scholarship",
            version=1,
        )
        session.add(rec2)
        session.commit()
        session.refresh(rec2)

        # Both should exist - NULL != NULL in unique constraint
        rows = session.execute(
            select(ProfessorOutreachRecord).where(
                ProfessorOutreachRecord.user_id == user.id,
                ProfessorOutreachRecord.professor_id == prof.id,
            )
        ).scalars().all()
        assert len(rows) == 2
        assert all(r.scholarship_id is None for r in rows)
        assert {r.draft_subject for r in rows} == {"Historical outreach 1", "Historical outreach 2"}

        # But a non-NULL duplicate should fail
        from sqlalchemy.exc import IntegrityError
        from app.models import Scholarship

        # First, create an active record with a scholarship
        active_scholarship_id = 99999
        session.add(
            Scholarship(
                id=active_scholarship_id,
                title="Active scholarship",
                country="Testland",
                degree="PhD",
                funding="Full",
                deadline_precision="month",
                status="open",
                verification_status="active",
                is_verified=True,
            )
        )
        session.commit()
        rec_active = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=active_scholarship_id,
            professor_id=prof.id,
            status="not_contacted",
            draft_subject="Active outreach",
            version=1,
        )
        session.add(rec_active)
        session.commit()

        # Try to create another with same (user_id, scholarship_id, professor_id)
        rec_dup = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=active_scholarship_id,
            professor_id=prof.id,
            status="not_contacted",
            draft_subject="Duplicate active",
            version=1,
        )
        session.add(rec_dup)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    finally:
        _teardown(engine, session, prev, client)


# ---------------------------------------------------------------------------
# PostgreSQL test: proves the actual database behavior
# ---------------------------------------------------------------------------
@pytest.mark.integration
def test_outreach_detached_history_multiple_nulls_allowed_postgres(tmp_path):
    """PostgreSQL test: multiple NULL scholarship_id rows for same user/professor are allowed.

    This is the critical regression test. It proves that:
    1. The full unique constraint UNIQUE(user_id, scholarship_id, professor_id)
       allows multiple rows with NULL scholarship_id (PostgreSQL NULL semantics)
    2. This preserves detached historical outreach records when scholarships are deleted
    3. Active records with non-NULL scholarship_id are still deduplicated correctly
    """
    _require_psql()
    test_url = os.environ.get("TEST_POSTGRESQL_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRESQL_URL not set")

    allow_flag = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port = int(os.environ.get("TEST_POSTGRESQL_EXPECTED_PORT", "5432"))
    validate_disposable_postgres_url(test_url, allow_flag, expected_port)

    # Never touch app-configured DB
    app_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    assert not app_url or test_url != app_url

    admin = _admin_url(test_url)
    suffix = uuid.uuid4().hex[:10]
    dbname = f"sz_outreach_{suffix}"
    db_url = _db_url(test_url, dbname)
    created = False
    engine = None
    try:
        _psql(admin, f'CREATE DATABASE "{dbname}"')
        created = True

        engine = create_engine(db_url)
        with engine.connect() as conn:
            verify_disposable_db_identity(conn, dbname)
        Base.metadata.create_all(bind=engine)

        Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        session = Session()
        try:
            user = User(
                email=f"outreach{suffix}@example.com",
                password_hash=hash_password(PASSWORD),
                is_active=True,
            )
            session.add(user)
            session.commit()
            session.refresh(user)

            prof = ProfessorProfile(
                canonical_name="Prof. PostgreSQL Test",
                title="Professor",
                institution_name="Test University",
                department_name="Computer Science",
                official_profile_url="https://test.edu/people/prof-postgresql-test",
                official_email="prof.postgresql@test.edu",
                official_email_verified=True,
                profile_status="verified",
            )
            session.add(prof)
            session.commit()
            session.refresh(prof)

            # Create multiple detached historical records (scholarship_id = NULL)
            # Same user_id, same professor_id, NULL scholarship_id
            detached_records = []
            for i in range(3):
                rec = ProfessorOutreachRecord(
                    user_id=user.id,
                    scholarship_id=None,
                    professor_id=prof.id,
                    status="completed",
                    draft_subject=f"Detached historical outreach {i+1}",
                    draft_body=f"This record was detached when scholarship was deleted (index {i+1})",
                    version=1,
                )
                session.add(rec)
                detached_records.append(rec)
            session.commit()

            # Verify all 3 detached records exist
            for rec in detached_records:
                session.refresh(rec)
            rows = session.execute(
                select(ProfessorOutreachRecord).where(
                    ProfessorOutreachRecord.user_id == user.id,
                    ProfessorOutreachRecord.professor_id == prof.id,
                )
            ).scalars().all()
            assert len(rows) == 3
            assert all(r.scholarship_id is None for r in rows)
            subjects = {r.draft_subject for r in rows}
            assert subjects == {
                "Detached historical outreach 1",
                "Detached historical outreach 2",
                "Detached historical outreach 3",
            }

            # Verify non-NULL duplicate is rejected
            from sqlalchemy.exc import IntegrityError
            from app.models import Scholarship

            active_scholarship_id = 88888
            session.add(
                Scholarship(
                    id=active_scholarship_id,
                    title="Active scholarship",
                    country="Testland",
                    degree="PhD",
                    funding="Full",
                    deadline_precision="month",
                    status="open",
                    verification_status="active",
                    is_verified=True,
                )
            )
            session.commit()
            rec_active = ProfessorOutreachRecord(
                user_id=user.id,
                scholarship_id=active_scholarship_id,
                professor_id=prof.id,
                status="not_contacted",
                draft_subject="Active outreach with scholarship",
                version=1,
            )
            session.add(rec_active)
            session.commit()

            rec_dup = ProfessorOutreachRecord(
                user_id=user.id,
                scholarship_id=active_scholarship_id,
                professor_id=prof.id,
                status="not_contacted",
                draft_subject="Duplicate active outreach",
                version=1,
            )
            session.add(rec_dup)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            # Verify the active record still exists and is unique
            active_rows = session.execute(
                select(ProfessorOutreachRecord).where(
                    ProfessorOutreachRecord.user_id == user.id,
                    ProfessorOutreachRecord.professor_id == prof.id,
                    ProfessorOutreachRecord.scholarship_id == active_scholarship_id,
                )
            ).scalars().all()
            assert len(active_rows) == 1
            assert active_rows[0].draft_subject == "Active outreach with scholarship"

        finally:
            session.close()
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            subprocess.run(
                ["psql", admin, "-v", "ON_ERROR_STOP=1", "-c", f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'],
                capture_output=True,
                text=True,
            )


# ---------------------------------------------------------------------------
# Test: API-level behavior for detached history
# ---------------------------------------------------------------------------
def test_outreach_api_returns_detached_history_sqlite(tmp_path):
    """SQLite test: API returns detached NULL-history outreach records."""
    engine, session, prev, client = _api_client(tmp_path, "outreach-api.db")
    user = _make_user(session)
    prof = _make_professor(session, user.id)
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        login = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert login.status_code == 200, login.text

        # Create detached historical record
        rec1 = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=None,
            professor_id=prof.id,
            status="completed",
            draft_subject="Old deleted scholarship outreach",
            version=1,
        )
        session.add(rec1)
        session.commit()

        # Create active record
        rec2 = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=77777,
            professor_id=prof.id,
            status="not_contacted",
            draft_subject="Active scholarship outreach",
            version=1,
        )
        session.add(rec2)
        session.commit()

        # List outreach records via API
        resp = client.get("/outreach", headers={"Origin": "http://localhost:5173"})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) == 2

        # Both should be returned - one with NULL scholarship_id, one with non-NULL
        scholarship_ids = {r["scholarship_id"] for r in data}
        assert None in scholarship_ids
        assert 77777 in scholarship_ids

        subjects = {r["draft_subject"] for r in data}
        assert subjects == {"Old deleted scholarship outreach", "Active scholarship outreach"}

    finally:
        _teardown(engine, session, prev, client)


# ---------------------------------------------------------------------------
# Test: New outreach creation requires scholarship_id (prevents ambiguity)
# ---------------------------------------------------------------------------
def test_outreach_create_requires_scholarship_id_sqlite(tmp_path):
    """SQLite test: POST /outreach requires scholarship_id, preventing ambiguous NULL creation."""
    from app.models import Scholarship
    from app.models_supervisor import ScholarshipProfessorLink
    from app.services.supervisor_status import ProfessorRelationshipType, RelationshipVerificationStatus
    from datetime import datetime, timezone

    engine, session, prev, client = _api_client(tmp_path, "outreach-create.db")
    user = _make_user(session)
    prof = _make_professor(session, user.id)
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        login = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert login.status_code == 200, login.text

        # Create a scholarship that the professor is verified for
        scholarship = Scholarship(
            id=12345,
            title="Test Scholarship",
            country="Testland",
            degree="PhD",
            funding="Full",
            deadline_precision="month",
            status="open",
            verification_status="active",
            is_verified=True,
        )
        session.add(scholarship)
        session.commit()

        # Create verified professor-scholarship link
        link = ScholarshipProfessorLink(
            scholarship_id=scholarship.id,
            professor_id=prof.id,
            relationship_type=str(ProfessorRelationshipType.POTENTIAL_SUPERVISOR),
            evidence_source_url="https://test.edu/people/faculty",
            evidence_source_type="official_department_page",
            retrieved_at=datetime.now(timezone.utc),
            verified_at=datetime.now(timezone.utc),
            verification_status=str(RelationshipVerificationStatus.VERIFIED),
        )
        session.add(link)
        session.commit()

        # Try to create outreach without scholarship_id - should fail validation
        resp = client.post(
            "/outreach",
            json={
                "professor_id": prof.id,
                "draft_subject": "Test",
                "draft_body": "Test",
            },
            headers={"Origin": "http://localhost:5173"},
        )
        # Should be 422 (validation error) because scholarship_id is required
        assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"

        # Create with valid scholarship_id - should succeed (verified link already exists above).
        resp = client.post(
            "/outreach",
            json={
                "scholarship_id": 12345,
                "professor_id": prof.id,
                "draft_subject": "Valid outreach",
                "draft_body": "Valid body",
            },
            headers={"Origin": "http://localhost:5173"},
        )
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["scholarship_id"] == 12345
        assert data["professor_id"] == prof.id

    finally:
        _teardown(engine, session, prev, client)
