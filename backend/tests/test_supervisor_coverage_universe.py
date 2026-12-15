"""Coverage universe reconciliation tests."""

import os

os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Scholarship
from app.models_supervisor import ScholarshipSupervisorCoverage
from app.services.supervisor_coverage import supervisor_universe_report


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _mk(db, sid, status="open", archived=False, vs="active"):
    s = Scholarship(
        id=sid,
        title=f"S{sid}",
        country="X",
        degree="Master",
        funding="F",
        description="d",
        status=status,
        deadline_date=date(2027, 6, 30),
        deadline_precision="exact",
        eligibility=[],
        coverage=[],
        requirements=[],
        documents=[],
        official_source="U",
        official_source_url=f"https://u.edu/{sid}",
        is_verified=True,
        verification_status=vs,
        is_archived=archived,
        image_url="https://u.edu/logo.png",
    )
    db.add(s)
    db.commit()


def test_universe_excludes_closed_and_counts_uncovered(db):
    for i in range(1, 11):
        _mk(db, i, status="closed" if i in (2, 9) else "open")
    # coverage row for an eligible and one orphan (closed id 2)
    db.add(ScholarshipSupervisorCoverage(scholarship_id=1, status="source_blocked", verified_supervisor_count=0, evidence_state="partial"))
    db.add(ScholarshipSupervisorCoverage(scholarship_id=2, status="source_blocked", verified_supervisor_count=0, evidence_state="partial"))
    db.commit()

    rep = supervisor_universe_report(db)
    assert rep["universe_size"] == 8  # 10 total - 2 closed
    assert rep["covered_in_universe"] == 1
    assert rep["coverage_rows_outside_universe"] == [2]
    assert rep["uncovered_in_universe"] == [i for i in range(1, 11) if i not in (1, 2, 9)]
    assert len(rep["uncovered_in_universe"]) == 7


def test_no_duplicate_coverage_counted(db):
    _mk(db, 1, status="open")
    db.add(ScholarshipSupervisorCoverage(scholarship_id=1, status="source_blocked", verified_supervisor_count=0, evidence_state="partial"))
    db.commit()
    # unique constraint prevents duplicate
    try:
        db.add(ScholarshipSupervisorCoverage(scholarship_id=1, status="source_blocked", verified_supervisor_count=0, evidence_state="partial"))
        db.commit()
        assert False, "duplicate should fail"
    except Exception:
        db.rollback()
    rep = supervisor_universe_report(db)
    assert rep["covered_in_universe"] == 1
