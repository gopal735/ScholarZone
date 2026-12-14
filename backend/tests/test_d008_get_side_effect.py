from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _make_client(tmp_path, monkeypatch):
    db_path = tmp_path / "d008.db"
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    from app.database import reset_database_connections

    reset_database_connections()
    return TestClient(app)


def test_get_scholarship_detail_does_not_persist_null_list_normalization(tmp_path, monkeypatch):
    from app.database import get_session_factory, reset_database_connections
    from app.models import Scholarship
    from app.seed import seed_database

    with _make_client(tmp_path, monkeypatch) as client:
        seed_database()
        Session = get_session_factory()
        with Session() as session:
            row = Scholarship(
                title="Null Lists",
                country="Testland",
                degree="Master",
                funding="Full",
                status="open",
                official_source="Example Org",
                official_source_url="https://example.org/null-lists",
                eligibility=None,
                benefits=None,
                coverage=None,
                requirements=None,
                documents=None,
                application_method=None,
                updated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
            )
            session.add(row)
            session.commit()
            scholarship_id = row.id
            before_updated = row.updated_at

        before = client.get(f"/api/scholarships/{scholarship_id}")
        assert before.status_code == 200
        payload = before.json()
        for field in ("eligibility", "benefits", "coverage", "requirements", "documents", "application_method"):
            assert payload[field] == []

        with Session() as session:
            persisted = session.get(Scholarship, scholarship_id)
            assert persisted is not None
            assert persisted.eligibility is None
            assert persisted.benefits is None
            assert persisted.coverage is None
            assert persisted.requirements is None
            assert persisted.documents is None
            assert persisted.application_method is None
            # SQLite may round-trip datetimes as naive; compare instant value.
            persisted_updated = persisted.updated_at
            if persisted_updated.tzinfo is None:
                persisted_updated = persisted_updated.replace(tzinfo=timezone.utc)
            before_cmp = before_updated
            if before_cmp.tzinfo is None:
                before_cmp = before_cmp.replace(tzinfo=timezone.utc)
            assert persisted_updated == before_cmp

        after = client.get(f"/api/scholarships/{scholarship_id}")
        assert after.status_code == 200
        for field in ("eligibility", "benefits", "coverage", "requirements", "documents", "application_method"):
            assert after.json()[field] == []

        with Session() as session:
            persisted = session.get(Scholarship, scholarship_id)
            assert persisted.eligibility is None
            persisted_updated = persisted.updated_at
            if persisted_updated.tzinfo is None:
                persisted_updated = persisted_updated.replace(tzinfo=timezone.utc)
            before_cmp = before_updated
            if before_cmp.tzinfo is None:
                before_cmp = before_cmp.replace(tzinfo=timezone.utc)
            assert persisted_updated == before_cmp

    reset_database_connections()
