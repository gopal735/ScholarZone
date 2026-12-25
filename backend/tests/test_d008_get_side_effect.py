from __future__ import annotations

from datetime import datetime, timezone
import os

from sqlalchemy import select


def _reset_runtime_db() -> None:
    from app.core.config import get_settings
    from app.database import get_engine, get_session_factory

    settings = get_settings()
    cache_clear = getattr(settings, "cache_clear", None)
    if callable(cache_clear):
        cache_clear()
    settings_fn_clear = getattr(get_settings, "cache_clear", None)
    if callable(settings_fn_clear):
        settings_fn_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()


def _make_client(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import app

    db_path = tmp_path / "d008.db"
    original_db = os.environ.get("SCHOLARZONE_DATABASE_URL")
    original_env = os.environ.get("SCHOLARZONE_ENVIRONMENT")
    original_req = os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED")
    original_req_img = os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE")

    _reset_runtime_db()
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "false"
    _reset_runtime_db()

    from app.database import init_database

    init_database()
    client = TestClient(app)
    return client, {
        "SCHOLARZONE_DATABASE_URL": original_db,
        "SCHOLARZONE_ENVIRONMENT": original_env,
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED": original_req,
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE": original_req_img,
    }


def _restore(original: dict):
    from app.database import get_db as _get_db
    from app.main import app

    app.dependency_overrides.pop(_get_db, None)
    for key in (
        "SCHOLARZONE_ENVIRONMENT",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE",
        "SCHOLARZONE_DATABASE_URL",
    ):
        value = original.get(key)
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _reset_runtime_db()


def test_get_scholarship_detail_does_not_persist_null_list_normalization(tmp_path):
    """D-008: GET detail must normalize NULL list fields in response only.

    The endpoint must not dirty ORM objects / commit / bump updated_at when
    legacy rows contain NULL list JSON fields.
    """
    client, original = _make_client(tmp_path)
    try:
        # Arrange: insert a scholarship with NULL list fields directly.
        from app.database import get_session_factory
        from app.models import Scholarship

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            row = Scholarship(
                title="D008 Null Lists",
                country="Testland",
                degree="Master",
                funding="Fully funded",
                official_source="Example",
                official_source_url="https://example.com/d008",
                status="open",
                verification_status="active",
                is_verified=True,
                eligibility=None,
                benefits=None,
                coverage=None,
                requirements=None,
                documents=None,
                application_method=None,
                updated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            scholarship_id = row.id
            before = row.updated_at
        finally:
            db.close()

        # Act: call GET twice.
        r1 = client.get(f"/api/scholarships/{scholarship_id}")
        assert r1.status_code == 200, r1.text
        b1 = r1.json()
        r2 = client.get(f"/api/scholarships/{scholarship_id}")
        assert r2.status_code == 200, r2.text
        b2 = r2.json()

        # Response normalization is allowed.
        for key in ("eligibility", "benefits", "coverage", "requirements", "documents", "application_method"):
            assert b1[key] == []
            assert b2[key] == []

        # Assert: persisted DB values remain NULL and updated_at unchanged.
        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            persisted = db.execute(select(Scholarship).where(Scholarship.id == scholarship_id)).scalar_one()
            assert persisted.eligibility is None
            assert persisted.benefits is None
            assert persisted.coverage is None
            assert persisted.requirements is None
            assert persisted.documents is None
            assert persisted.application_method is None
            after = persisted.updated_at
            if after.tzinfo is None:
                after = after.replace(tzinfo=timezone.utc)
            before_cmp = before
            if before_cmp.tzinfo is None:
                before_cmp = before_cmp.replace(tzinfo=timezone.utc)
            assert after == before_cmp
        finally:
            db.close()
    finally:
        client.close()
        _restore(original)
