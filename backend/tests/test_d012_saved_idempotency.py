from __future__ import annotations

from datetime import datetime, timezone
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError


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


def _make_client(tmp_path, name: str = "d012.db"):
    from fastapi.testclient import TestClient

    from app.main import app

    db_path = tmp_path / name
    original = {
        "SCHOLARZONE_DATABASE_URL": os.environ.get("SCHOLARZONE_DATABASE_URL"),
        "SCHOLARZONE_ENVIRONMENT": os.environ.get("SCHOLARZONE_ENVIRONMENT"),
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED": os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"),
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE": os.environ.get("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"),
    }

    _reset_runtime_db()
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "false"
    _reset_runtime_db()

    from app.database import init_database

    init_database()
    client = TestClient(app)
    return client, original


def _restore(client, original: dict) -> None:
    from app.database import get_db as _get_db
    from app.main import app

    client.close()
    app.dependency_overrides.pop(_get_db, None)
    for key, value in original.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _reset_runtime_db()


def _seed_user_and_scholarship(*, email: str = "d012@example.com", title: str = "D012 Scholarship"):
    from app.database import get_session_factory
    from app.models import Scholarship, User
    from app.services.auth import hash_password

    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        user = User(email=email, password_hash=hash_password("correct-horse-9"), is_active=True)
        scholarship = Scholarship(
            title=title,
            country="Testland",
            degree="Master",
            funding="Fully funded",
            official_source="Example University",
            official_source_url=f"https://example.com/{title.lower().replace(' ', '-')}",
            status="open",
            verification_status="active",
            is_verified=True,
            updated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        db.add(user)
        db.add(scholarship)
        db.commit()
        db.refresh(user)
        db.refresh(scholarship)
        return user.id, scholarship.id
    finally:
        db.close()


def _login(client, email: str = "d012@example.com", password: str = "correct-horse-9"):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200, response.text
    return response


def _save(client, scholarship_id: int):
    return client.post(
        "/api/dashboard/saved",
        params={"scholarship_id": scholarship_id},
        headers={"Origin": "http://localhost:5173"},
    )


def _delete_saved(client, scholarship_id: int):
    return client.delete(
        f"/api/dashboard/saved/{scholarship_id}",
        headers={"Origin": "http://localhost:5173"},
    )


def _count_rows(user_id: int, scholarship_id: int | None = None) -> int:
    from app.database import get_session_factory
    from app.models import SavedScholarship

    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        stmt = select(SavedScholarship).where(SavedScholarship.user_id == user_id)
        if scholarship_id is not None:
            stmt = stmt.where(SavedScholarship.scholarship_id == scholarship_id)
        return len(list(db.execute(stmt).scalars().all()))
    finally:
        db.close()


def test_d012_saved_unique_index_exists_and_is_partial(tmp_path):
    client, original = _make_client(tmp_path, "d012-index.db")
    try:
        from app.database import get_session_factory

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            rows = db.execute(
                text("SELECT name, sql FROM sqlite_master WHERE type='index' AND name = :name"),
                {"name": "uq_saved_scholarships_user_scholarship_active"},
            ).mappings().all()
            assert len(rows) == 1
            sql = (rows[0]["sql"] or "").lower()
            assert "unique index" in sql
            assert "saved_scholarships" in sql
            assert "user_id" in sql
            assert "scholarship_id" in sql
            assert "where" in sql
            assert "scholarship_id is not null" in sql
        finally:
            db.close()
    finally:
        _restore(client, original)


def test_d012_first_save_creates_one_row_and_returns_count(tmp_path):
    client, original = _make_client(tmp_path, "d012-first.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship()
        _login(client)

        response = _save(client, scholarship_id)

        assert response.status_code == 200, response.text
        assert response.json() == {"scholarship_id": scholarship_id, "saved": True, "saved_count": 1}
        assert _count_rows(user_id, scholarship_id) == 1
    finally:
        _restore(client, original)


def test_d012_repeated_save_is_idempotent(tmp_path):
    client, original = _make_client(tmp_path, "d012-repeat.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship()
        _login(client)

        first = _save(client, scholarship_id)
        second = _save(client, scholarship_id)

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert first.json()["saved_count"] == 1
        assert second.json()["saved_count"] == 1
        assert second.json()["saved"] is True
        assert _count_rows(user_id, scholarship_id) == 1
    finally:
        _restore(client, original)


def test_d012_duplicate_insert_is_blocked_by_db_and_endpoint_stays_idempotent(tmp_path):
    client, original = _make_client(tmp_path, "d012-race.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship(email="race@example.com")
        _login(client, email="race@example.com")

        first = _save(client, scholarship_id)
        assert first.status_code == 200, first.text

        # Race-like duplicate insert attempt at DB level: unique partial index must reject it.
        from app.database import get_session_factory
        from app.models import SavedScholarship

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            db.add(SavedScholarship(user_id=user_id, scholarship_id=scholarship_id, scholarship_title_snapshot="dup"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
        finally:
            db.close()

        # Endpoint remains idempotent after duplicate was attempted/blocked.
        after = _save(client, scholarship_id)
        assert after.status_code == 200, after.text
        assert after.json() == {"scholarship_id": scholarship_id, "saved": True, "saved_count": 1}
        assert _count_rows(user_id, scholarship_id) == 1
    finally:
        _restore(client, original)


def test_d012_cap_enforcement_blocks_new_row_but_existing_save_is_idempotent(tmp_path, monkeypatch):
    client, original = _make_client(tmp_path, "d012-cap.db")
    try:
        import app.routers.dashboard as dashboard_router
        import app.services.dashboard as dashboard_service

        monkeypatch.setattr(dashboard_router, "MAX_SAVED_ITEMS", 2)
        monkeypatch.setattr(dashboard_service, "MAX_SAVED_ITEMS", 2)

        from app.database import get_session_factory
        from app.models import SavedScholarship, Scholarship, User
        from app.services.auth import hash_password

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            user = User(email="cap@example.com", password_hash=hash_password("correct-horse-9"), is_active=True)
            db.add(user)
            db.flush()
            scholarships = []
            for i in range(3):
                row = Scholarship(
                    title=f"Cap Scholarship {i}",
                    country="Testland",
                    degree="Master",
                    funding="Fully funded",
                    official_source="Example University",
                    official_source_url=f"https://example.com/cap-{i}",
                    status="open",
                    verification_status="active",
                    is_verified=True,
                )
                db.add(row)
                scholarships.append(row)
            db.commit()
            for row in [user, *scholarships]:
                db.refresh(row)
            user_id = user.id
            s1, s2, s3 = [row.id for row in scholarships]

            # Fill to cap directly.
            db.add(SavedScholarship(user_id=user_id, scholarship_id=s1, scholarship_title_snapshot="s1"))
            db.add(SavedScholarship(user_id=user_id, scholarship_id=s2, scholarship_title_snapshot="s2"))
            db.commit()
        finally:
            db.close()

        _login(client, email="cap@example.com")

        blocked = _save(client, s3)
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["detail"] == "You can save up to 2 scholarships."
        assert _count_rows(user_id) == 2

        # Existing saved row remains idempotent even when at cap.
        existing = _save(client, s1)
        assert existing.status_code == 200, existing.text
        assert existing.json()["saved"] is True
        assert existing.json()["saved_count"] == 2
        assert _count_rows(user_id) == 2
    finally:
        _restore(client, original)


def test_d012_detached_null_history_rows_preserved_and_count_is_consistent(tmp_path):
    client, original = _make_client(tmp_path, "d012-detached.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship(email="detached@example.com", title="Real Scholarship")
        _login(client, email="detached@example.com")

        from app.database import get_session_factory
        from app.models import SavedScholarship

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            db.add(
                SavedScholarship(
                    user_id=user_id,
                    scholarship_id=None,
                    scholarship_title_snapshot="Old deleted scholarship",
                )
            )
            db.commit()
        finally:
            db.close()

        response = _save(client, scholarship_id)
        assert response.status_code == 200, response.text
        assert response.json()["saved_count"] == 2

        # DB contains both detached history row and active row.
        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            rows = list(
                db.execute(
                    select(SavedScholarship)
                    .where(SavedScholarship.user_id == user_id)
                    .order_by(SavedScholarship.id.asc())
                ).scalars()
            )
            assert len(rows) == 2
            assert any(row.scholarship_id is None and row.scholarship_title_snapshot == "Old deleted scholarship" for row in rows)
            assert any(row.scholarship_id == scholarship_id for row in rows)
        finally:
            db.close()

        listed = client.get("/api/dashboard/saved", headers={"Origin": "http://localhost:5173"})
        assert listed.status_code == 200, listed.text
        body = listed.json()
        # Endpoint returns scholarship_id values for all saved rows (including detached NULL-history rows).
        assert scholarship_id in body["scholarship_ids"]
        assert body["scholarship_ids"].count(None) == 1
        assert body["count"] == 2
        assert len(body["scholarship_ids"]) == body["count"]

        dashboard = client.get("/api/dashboard", headers={"Origin": "http://localhost:5173"})
        assert dashboard.status_code == 200, dashboard.text
        saved_items = dashboard.json()["saved"]
        names = [item["scholarship"]["name"] for item in saved_items]
        assert "Old deleted scholarship" in names
        assert "Real Scholarship" in names
    finally:
        _restore(client, original)


def test_d012_delete_is_idempotent_and_removes_duplicate_rows(tmp_path):
    client, original = _make_client(tmp_path, "d012-delete.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship(email="delete@example.com")
        _login(client, email="delete@example.com")

        first = _save(client, scholarship_id)
        assert first.status_code == 200, first.text

        # Simulate legacy duplicate rows (pre-D-012) by temporarily dropping the unique index.
        # This keeps the test real while exercising delete cleanup of duplicate rows.
        from app.database import get_session_factory
        from app.models import SavedScholarship

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            db.execute(text("DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship_active"))
            db.add(SavedScholarship(user_id=user_id, scholarship_id=scholarship_id, scholarship_title_snapshot="legacy-dup"))
            db.commit()
            rows_before = list(
                db.execute(
                    select(SavedScholarship).where(
                        SavedScholarship.user_id == user_id,
                        SavedScholarship.scholarship_id == scholarship_id,
                    )
                ).scalars()
            )
            assert len(rows_before) == 2
        finally:
            db.close()

        deleted = _delete_saved(client, scholarship_id)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json() == {"scholarship_id": scholarship_id, "saved": False, "saved_count": 0}
        assert _count_rows(user_id, scholarship_id) == 0

        # Idempotent delete when nothing exists.
        deleted_again = _delete_saved(client, scholarship_id)
        assert deleted_again.status_code == 200, deleted_again.text
        assert deleted_again.json() == {"scholarship_id": scholarship_id, "saved": False, "saved_count": 0}
        assert _count_rows(user_id, scholarship_id) == 0
    finally:
        _restore(client, original)


def test_d012_list_and_count_endpoints_stay_consistent(tmp_path):
    client, original = _make_client(tmp_path, "d012-consistency.db")
    try:
        from app.database import get_session_factory
        from app.models import SavedScholarship, Scholarship, User
        from app.services.auth import hash_password

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            user = User(email="consistency@example.com", password_hash=hash_password("correct-horse-9"), is_active=True)
            db.add(user)
            db.flush()
            scholarships = []
            for i in range(3):
                row = Scholarship(
                    title=f"Consistency Scholarship {i}",
                    country="Testland",
                    degree="Master",
                    funding="Fully funded",
                    official_source="Example University",
                    official_source_url=f"https://example.com/consistency-{i}",
                    status="open",
                    verification_status="active",
                    is_verified=True,
                )
                db.add(row)
                scholarships.append(row)
            db.commit()
            for row in [user, *scholarships]:
                db.refresh(row)
            user_id = user.id
            ids = [row.id for row in scholarships]

            # Mix of active and detached rows; count/list must agree on authoritative count.
            db.add(SavedScholarship(user_id=user_id, scholarship_id=ids[0], scholarship_title_snapshot="s0"))
            db.add(SavedScholarship(user_id=user_id, scholarship_id=ids[1], scholarship_title_snapshot="s1"))
            db.add(SavedScholarship(user_id=user_id, scholarship_id=None, scholarship_title_snapshot="detached"))
            db.commit()
        finally:
            db.close()

        _login(client, email="consistency@example.com")

        listed = client.get("/api/dashboard/saved", headers={"Origin": "http://localhost:5173"})
        assert listed.status_code == 200, listed.text
        body = listed.json()
        # Count is authoritative and includes detached NULL-history rows.
        assert body["count"] == 3
        assert body["count"] == _count_rows(user_id)
        # list endpoint returns one row per saved record (including detached NULL scholarship_id).
        assert len(body["scholarship_ids"]) == body["count"]
        assert sorted([value for value in body["scholarship_ids"] if value is not None]) == sorted(ids[:2])
        assert body["scholarship_ids"].count(None) == 1

        # Dashboard payload reflects the same saved rows.
        dashboard = client.get("/api/dashboard", headers={"Origin": "http://localhost:5173"})
        assert dashboard.status_code == 200, dashboard.text
        dashboard_body = dashboard.json()
        assert len(dashboard_body["saved"]) == 3
    finally:
        _restore(client, original)


def test_d012_upgrade_fails_closed_when_active_duplicate_rows_exist(tmp_path):
    client, original = _make_client(tmp_path, "d012-dup-startup.db")
    try:
        user_id, scholarship_id = _seed_user_and_scholarship(email="dup-startup@example.com", title="Dup Startup")

        from app.database import _upgrade_saved_scholarships_schema, get_engine

        engine = get_engine()
        with engine.begin() as conn:
            conn.execute(text("DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship_active"))
            conn.execute(
                text(
                    """
                    INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot)
                    VALUES (:user_id, :scholarship_id, :title)
                    """
                ),
                {"user_id": user_id, "scholarship_id": scholarship_id, "title": "Dup Startup"},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot)
                    VALUES (:user_id, :scholarship_id, :title)
                    """
                ),
                {"user_id": user_id, "scholarship_id": scholarship_id, "title": "Dup Startup"},
            )

        with pytest.raises(RuntimeError) as excinfo:
            _upgrade_saved_scholarships_schema(engine)

        message = str(excinfo.value)
        assert "D-012 migration blocked" in message
        assert "duplicate active saved_scholarships rows exist" in message

        # No auto-delete/remediation: duplicate rows must remain.
        with engine.connect() as conn:
            remaining = conn.execute(
                text(
                    """
                    SELECT COUNT(*) AS row_count
                    FROM saved_scholarships
                    WHERE user_id = :user_id AND scholarship_id = :scholarship_id
                    """
                ),
                {"user_id": user_id, "scholarship_id": scholarship_id},
            ).scalar_one()
        assert remaining == 2
    finally:
        _restore(client, original)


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


def _psql(url: str, sql: str | None = None, *, script: str | None = None):
    args = ["psql", url, "-v", "ON_ERROR_STOP=1"]
    if script is not None:
        args.extend(["-f", script])
    else:
        args.extend(["-At", "-c", sql])
    return subprocess.run(args, capture_output=True, text=True, check=True)


@pytest.mark.integration
def test_d012_postgres_migration_applies_partial_index_and_preserves_detached_history():
    _require_psql()
    test_url = os.environ.get("TEST_POSTGRESQL_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRESQL_URL not set")

    from app.test_db_safety import (
        validate_disposable_postgres_url,
        verify_disposable_db_identity,
    )
    from sqlalchemy import create_engine

    allow_flag = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port = int(os.environ.get("TEST_POSTGRESQL_EXPECTED_PORT", "5432"))
    validate_disposable_postgres_url(test_url, allow_flag, expected_port)

    app_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    assert not app_url or test_url != app_url

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "20261221_saved_shortlist_unique_active_d012.sql"
    )
    assert migration_path.is_file()

    admin = _admin_url(test_url)
    suffix = uuid.uuid4().hex[:10]
    dbname = f"sz_d012_{suffix}"
    db_url = _db_url(test_url, dbname)
    created = False
    engine = None
    try:
        _psql(admin, f'CREATE DATABASE "{dbname}"')
        created = True

        engine = create_engine(db_url)
        with engine.connect() as conn:
            verify_disposable_db_identity(conn, dbname)

        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE saved_scholarships (
                        id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                        user_id INTEGER NOT NULL,
                        scholarship_id INTEGER,
                        scholarship_title_snapshot VARCHAR(500),
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
            )

        _psql(db_url, script=str(migration_path))
        # Re-apply is idempotent.
        _psql(db_url, script=str(migration_path))

        with engine.begin() as conn:
            indexes = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = current_schema() "
                        "AND tablename = 'saved_scholarships'"
                    )
                )
            }
            assert "uq_saved_scholarships_user_scholarship_active" in indexes

            conn.execute(
                text(
                    "INSERT INTO saved_scholarships "
                    "(user_id, scholarship_id, scholarship_title_snapshot) "
                    "VALUES (1, NULL, 'detached-a')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO saved_scholarships "
                    "(user_id, scholarship_id, scholarship_title_snapshot) "
                    "VALUES (1, NULL, 'detached-b')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO saved_scholarships "
                    "(user_id, scholarship_id, scholarship_title_snapshot) "
                    "VALUES (1, 10, 'active')"
                )
            )

        # Duplicate active save is rejected by the partial unique index.
        with engine.connect() as conn:
            with pytest.raises(IntegrityError):
                with conn.begin():
                    conn.execute(
                        text(
                            "INSERT INTO saved_scholarships "
                            "(user_id, scholarship_id, scholarship_title_snapshot) "
                            "VALUES (1, 10, 'active-duplicate')"
                        )
                    )

        with engine.connect() as conn:
            detached_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM saved_scholarships "
                    "WHERE scholarship_id IS NULL"
                )
            ).scalar_one()
            assert detached_count == 2
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            subprocess.run(
                [
                    "psql",
                    admin,
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)',
                ],
                capture_output=True,
                text=True,
            )
