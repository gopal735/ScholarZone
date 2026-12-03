import os
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")

from datetime import date
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Scholarship
from app.models_supervisor import ScholarshipSupervisorApplicability
from app.services.supervisor_applicability import (
    APPLICABILITY_VALUES,
    classify_applicability,
    ensure_applicability_row,
)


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


def _mk(db, sid):
    s = Scholarship(
        id=sid,
        title=f"S{sid}",
        country="X",
        degree="PhD",
        funding="F",
        description="d",
        status="open",
        deadline_date=date(2027, 6, 30),
        deadline_precision="exact",
        eligibility=[],
        coverage=[],
        requirements=[],
        documents=[],
        official_source="U",
        official_source_url="https://u.edu/x",
        is_verified=True,
        verification_status="active",
        is_archived=False,
        image_url="https://u.edu/logo.png",
    )
    db.add(s)
    db.commit()


def test_default_unknown_not_inferred_from_degree(db):
    _mk(db, 1)
    sch = db.get(Scholarship, 1)
    cls = classify_applicability(sch, official_text=None)
    assert cls["applicability_status"] == "APPLICABILITY_UNKNOWN"
    assert cls["applicability_status"] in APPLICABILITY_VALUES


def test_unknown_row_created(db):
    _mk(db, 2)
    sch = db.get(Scholarship, 2)
    row = ensure_applicability_row(db, sch.id)
    db.commit()
    assert row.applicability_status == "APPLICABILITY_UNKNOWN"
    assert db.query(ScholarshipSupervisorApplicability).count() == 1
