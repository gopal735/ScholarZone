"""Detached-history schema verification for D-012 tables.

Verifies the ORM contract and SQLite schema allow detached history rows
(scholarship_id NULL) while preserving the snapshot fields required to keep a
student's history readable after a scholarship leaves the public catalogue.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import models_supervisor  # noqa: F401 - registers supervisor tables
from app.models import ApplicationRecord, Base, SavedScholarship, User
from app.models_supervisor import ProfessorOutreachRecord, ProfessorProfile


def _session(tmp_path, name="detached-history.db"):
    engine = create_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, Session()


def test_detached_history_columns_are_nullable_in_orm_metadata():
    assert ApplicationRecord.__table__.c.scholarship_id.nullable is True

    saved_columns = SavedScholarship.__table__.c
    assert saved_columns.scholarship_id.nullable is True
    assert "scholarship_title_snapshot" in saved_columns
    assert saved_columns.scholarship_title_snapshot.nullable is True

    assert ProfessorOutreachRecord.__table__.c.scholarship_id.nullable is True


def test_detached_history_rows_can_be_created_with_null_scholarship_id(tmp_path):
    engine, db = _session(tmp_path)
    try:
        user = User(email="detached-schema@example.com", password_hash="hash", is_active=True)
        db.add(user)
        db.flush()

        professor = ProfessorProfile(
            canonical_name="Prof. Detached",
            institution_name="Test University",
            official_profile_url="https://test.edu/people/prof-detached",
        )
        db.add(professor)
        db.flush()

        application = ApplicationRecord(
            user_id=user.id,
            scholarship_id=None,
            state="saved",
            outcome="pending",
            version=1,
            scholarship_name_snapshot="Archived Scholarship",
        )
        saved = SavedScholarship(
            user_id=user.id,
            scholarship_id=None,
            scholarship_title_snapshot="Archived Scholarship",
        )
        outreach = ProfessorOutreachRecord(
            user_id=user.id,
            scholarship_id=None,
            professor_id=professor.id,
            status="completed",
            draft_subject="Historical outreach",
            version=1,
        )
        db.add_all([application, saved, outreach])
        db.commit()
        for row in (application, saved, outreach):
            db.refresh(row)

        assert application.scholarship_id is None
        assert application.scholarship_name_snapshot == "Archived Scholarship"
        assert saved.scholarship_id is None
        assert saved.scholarship_title_snapshot == "Archived Scholarship"
        assert outreach.scholarship_id is None
        assert outreach.draft_subject == "Historical outreach"

        detached_applications = db.execute(
            select(ApplicationRecord).where(ApplicationRecord.scholarship_id.is_(None))
        ).scalars().all()
        assert [row.id for row in detached_applications] == [application.id]
    finally:
        db.close()
        engine.dispose()
