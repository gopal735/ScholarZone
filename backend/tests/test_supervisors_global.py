"""Regression tests for the global supervisor search and coverage report endpoints."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

from app.core import config as config_module
from app.core.rate_limit import supervisor_read_limiter
from app.database import get_db
from app.main import app
from app.models import Base, Scholarship
from app.models_supervisor import (
    ProfessorProfile,
    ScholarshipProfessorLink,
    ScholarshipSupervisorCoverage,
)
from app.services.supervisor_status import (
    ProfessorRelationshipType,
    RelationshipVerificationStatus,
)


@pytest.fixture
def pin_gates():
    original = {
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED": os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"),
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE": os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"),
        "SCHOLARZONE_PUBLIC_ALLOW_THIRD_PARTY_IMAGE": os.environ.get("SCHOLARZONE_PUBLIC_ALLOW_THIRD_PARTY_IMAGE"),
    }
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_ALLOW_THIRD_PARTY_IMAGE"] = "false"
    if hasattr(config_module, "get_settings"):
        try:
            config_module.get_settings.cache_clear()
        except Exception:
            pass
    yield
    for key, value in original.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    if hasattr(config_module, "get_settings"):
        try:
            config_module.get_settings.cache_clear()
        except Exception:
            pass


@pytest.fixture
def db(pin_gates):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    supervisor_read_limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def _seed_scholarship(session, **overrides):
    base = {
        "title": "Test Scholarship 1",
        "country": "Germany",
        "degree": "Master",
        "funding": "Fully Funded",
        "status": "open",
        "deadline_date": date(2027, 6, 30),
        "deadline_precision": "exact",
        "eligibility": [],
        "coverage": [],
        "requirements": [],
        "documents": [],
        "official_source": "Test University 1",
        "official_source_url": "https://uni1.edu/programmes/1",
        "is_verified": True,
        "verification_status": "active",
        "image_url": "https://uni1.edu/logo.png",
    }
    base.update(overrides)
    row = Scholarship(**base)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _seed_professor(session, name="Dr Ada Lovelace", institution="Test University 1"):
    profile = ProfessorProfile(
        canonical_name=name,
        title="Professor",
        institution_name=institution,
        department_name="Computer Science",
        official_profile_url="https://uni1.edu/people/ada-lovelace",
        official_email="a.lovelace@uni1.edu",
        official_email_verified=True,
        research_areas=["Machine Learning", "Computer Vision"],
        last_verified_at=datetime.now(timezone.utc),
        profile_status="active",
        entity_type="REAL_PERSON_FACULTY",
    )
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


def _seed_link(session, scholarship, professor):
    link = ScholarshipProfessorLink(
        scholarship_id=scholarship.id,
        professor_id=professor.id,
        relationship_type=str(ProfessorRelationshipType.POTENTIAL_SUPERVISOR),
        evidence_source_url="https://uni1.edu/people/faculty",
        evidence_source_type="official_department_page",
        evidence_quote_or_summary="Listed on the faculty page.",
        retrieved_at=datetime.now(timezone.utc),
        verified_at=datetime.now(timezone.utc),
        verification_status=str(RelationshipVerificationStatus.VERIFIED),
        confidence=80,
    )
    session.add(link)
    session.commit()
    session.refresh(link)
    return link


def test_empty_search_returns_zero(client):
    resp = client.post("/supervisors/search", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0
    assert body["items"] == []


def test_seeded_verified_link_appears(client, db):
    sch = _seed_scholarship(db)
    prof = _seed_professor(db)
    _seed_link(db, sch, prof)
    resp = client.post("/supervisors/search", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["official_name"] == "Dr Ada Lovelace"
    assert body["items"][0]["scholarship_id"] == sch.id


def test_degree_filter_other_excludes_master(client, db):
    _seed_scholarship(db, degree="Master")
    resp = client.post("/supervisors/search", json={"degree_levels": ["OTHER"]})
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


def test_degree_filter_master_includes_ma_text(client, db):
    sch = _seed_scholarship(db, degree="MA in Economics")
    prof = _seed_professor(db)
    _seed_link(db, sch, prof)
    resp = client.post("/supervisors/search", json={"degree_levels": ["MASTER"]})
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


def test_coverage_report_includes_seeded(client, db):
    sch = _seed_scholarship(db)
    prof = _seed_professor(db)
    _seed_link(db, sch, prof)
    resp = client.get("/supervisors/coverage-report")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_eligible"] == 1
    assert body["open_count"] == 1
    ids = [s["scholarship_id"] for s in body["scholarships"]]
    assert sch.id in ids


def test_coverage_report_does_not_leak_error_summary(client, db):
    sch = _seed_scholarship(db)
    cov = ScholarshipSupervisorCoverage(scholarship_id=sch.id, status="source_blocked")
    cov.last_error_summary = "SECRET internal path /admin"
    db.add(cov)
    db.commit()
    resp = client.get("/supervisors/coverage-report")
    assert resp.status_code == 200
    assert "SECRET" not in resp.text
    assert "last_error_summary" not in resp.text
