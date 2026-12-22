from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient


def _reset_runtime_db() -> None:
    from app.core.config import get_settings
    from app.database import get_engine, get_session_factory

    for fn in (get_settings, get_engine, get_session_factory):
        clear = getattr(fn, "cache_clear", None)
        if callable(clear):
            clear()


@pytest.fixture()
def client(tmp_path):
    from app.main import app

    db_path = tmp_path / "d010.db"
    original = {k: os.environ.get(k) for k in (
        "SCHOLARZONE_DATABASE_URL",
        "SCHOLARZONE_ENVIRONMENT",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE",
    )}
    _reset_runtime_db()
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "false"
    _reset_runtime_db()

    from app.database import init_database

    init_database()
    with TestClient(app) as c:
        yield c

    from app.database import get_db as _get_db

    app.dependency_overrides.pop(_get_db, None)
    for k, v in original.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    _reset_runtime_db()


def _seed_user_and_scholarship():
    from app.database import get_session_factory
    from app.models import Scholarship, User
    from app.services.auth import hash_password

    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        user = User(email="origin@example.com", password_hash=hash_password("correct-horse-9"), is_active=True)
        scholarship = Scholarship(
            title="Origin Test",
            country="Testland",
            degree="Master",
            funding="Fully funded",
            official_source="Example",
            official_source_url="https://example.com/origin",
            status="open",
            verification_status="active",
            is_verified=True,
            updated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        db.add_all([user, scholarship])
        db.commit()
        db.refresh(user)
        db.refresh(scholarship)
        return user.id, scholarship.id
    finally:
        db.close()


def _login(client: TestClient, email: str = "origin@example.com", password: str = "correct-horse-9"):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200, response.text
    return response


def test_cookie_auth_mutation_requires_trusted_origin(client):
    _seed_user_and_scholarship()
    _login(client)

    # Trusted origin is accepted.
    ok = client.post(
        "/api/dashboard/saved?scholarship_id=1",
        headers={"Origin": "http://localhost:5173"},
    )
    assert ok.status_code == 200, ok.text


def test_cookie_auth_mutation_rejects_missing_origin_and_referer(client):
    _seed_user_and_scholarship()
    _login(client)

    # Simulate a credentialled request with no Origin/Referer metadata.
    client.headers.pop("Origin", None)
    client.headers.pop("Referer", None)
    response = client.post("/api/dashboard/saved?scholarship_id=1")
    assert response.status_code == 403
    assert "origin" in response.json()["detail"].lower()


def test_cookie_auth_mutation_rejects_untrusted_origin(client):
    _seed_user_and_scholarship()
    _login(client)

    response = client.post(
        "/api/dashboard/saved?scholarship_id=1",
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert "origin" in response.json()["detail"].lower()


def test_cookie_auth_mutation_rejects_null_origin(client):
    _seed_user_and_scholarship()
    _login(client)

    response = client.post(
        "/api/dashboard/saved?scholarship_id=1",
        headers={"Origin": "null"},
    )
    assert response.status_code == 403


def test_cookie_auth_mutation_accepts_trusted_referer_when_origin_missing(client):
    _seed_user_and_scholarship()
    _login(client)

    client.headers.pop("Origin", None)
    response = client.post(
        "/api/dashboard/saved?scholarship_id=1",
        headers={"Referer": "http://localhost:5173/dashboard"},
    )
    assert response.status_code == 200, response.text


def test_cookie_auth_mutation_rejects_untrusted_referer_when_origin_missing(client):
    _seed_user_and_scholarship()
    _login(client)

    client.headers.pop("Origin", None)
    response = client.post(
        "/api/dashboard/saved?scholarship_id=1",
        headers={"Referer": "https://evil.example/phish"},
    )
    assert response.status_code == 403


def test_missing_origin_is_allowed_when_no_session_cookie_present(client):
    # No login/session cookie: non-browser/machine client may call without Origin.
    response = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "whatever-pass-1"},
    )
    # Request reaches auth logic (401 invalid credentials), not blocked as CSRF/origin.
    assert response.status_code == 401
    assert "origin" not in response.json().get("detail", "").lower()


def test_safe_methods_are_not_blocked_by_origin_guard(client):
    _seed_user_and_scholarship()
    _login(client)

    # GET with bad/missing origin metadata should still work.
    client.headers.pop("Origin", None)
    client.headers.pop("Referer", None)
    response = client.get("/api/dashboard/saved")
    assert response.status_code == 200, response.text


def test_logout_requires_trusted_origin_for_cookie_auth_request(client):
    _seed_user_and_scholarship()
    _login(client)

    client.headers.pop("Origin", None)
    client.headers.pop("Referer", None)
    blocked = client.post("/api/auth/logout")
    assert blocked.status_code == 403

    allowed = client.post("/api/auth/logout", headers={"Origin": "http://localhost:5173"})
    assert allowed.status_code == 204, allowed.text
