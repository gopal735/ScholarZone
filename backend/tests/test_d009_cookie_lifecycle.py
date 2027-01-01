from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def _reset_runtime_db() -> None:
    from app.core.config import get_settings
    from app.database import get_engine, get_session_factory

    for fn in (get_settings, get_engine, get_session_factory):
        clear = getattr(fn, "cache_clear", None)
        if callable(clear):
            clear()


def _make_client(tmp_path, *, env: str = "test"):
    from app.main import app

    db_path = tmp_path / f"d009-{env}.db"
    original = {k: os.environ.get(k) for k in (
        "SCHOLARZONE_DATABASE_URL",
        "SCHOLARZONE_ENVIRONMENT",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED",
        "SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE",
    )}
    _reset_runtime_db()
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["SCHOLARZONE_ENVIRONMENT"] = env
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "false"
    os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "false"
    _reset_runtime_db()

    from app.database import init_database

    init_database()
    client = TestClient(app)
    return client, original


def _restore(client: TestClient, original: dict) -> None:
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


def _register(client: TestClient, email: str = "cookie@example.com", password: str = "correct-horse-9"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:5173"},
    )


def _login(client: TestClient, email: str = "cookie@example.com", password: str = "correct-horse-9"):
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:5173"},
    )


def _set_cookie_headers(response) -> list[str]:
    # Starlette/HTTPX test client exposes headers as list via get_list on some versions.
    raw = getattr(response.headers, "get_list", None)
    if callable(raw):
        values = raw("set-cookie")
        if values:
            return values
    value = response.headers.get("set-cookie")
    return [value] if value else []


def test_d009_local_http_uses_legacy_cookie_name_and_secure_attrs(tmp_path):
    client, original = _make_client(tmp_path, env="test")
    try:
        reg = _register(client)
        assert reg.status_code == 200, reg.text
        cookies = "\n".join(_set_cookie_headers(reg)).lower()
        assert "scholarzone_session=" in cookies
        # In non-production test env we must not emit __Host- cookie (requires Secure).
        assert "__host-scholarzone_session=" not in cookies
        assert "httponly" in cookies
        assert "path=/" in cookies
        assert "samesite=lax" in cookies
        # Non-production/test must not be marked Secure.
        assert "secure" not in cookies.replace("samesite", "")

        # Session cookie authenticates follow-up request.
        me = client.get("/api/dashboard")
        assert me.status_code == 200, me.text
    finally:
        _restore(client, original)


def test_d009_logout_revokes_session_server_side_and_clears_cookie(tmp_path):
    client, original = _make_client(tmp_path, env="test")
    try:
        reg = _register(client, "logout@example.com")
        assert reg.status_code == 200, reg.text
        assert client.get("/api/dashboard").status_code == 200

        logout = client.post("/api/auth/logout", headers={"Origin": "http://localhost:5173"})
        assert logout.status_code == 204, logout.text
        set_cookie = "\n".join(_set_cookie_headers(logout)).lower()
        assert "scholarzone_session=" in set_cookie
        assert "path=/" in set_cookie
        assert "samesite=lax" in set_cookie
        assert ("max-age=0" in set_cookie) or ("expires=" in set_cookie)

        # Old cookie value must not authenticate after logout (server-side revocation).
        # TestClient keeps cookies by default; clear client cookies then replay old value manually.
        old_cookie = reg.cookies.get("scholarzone_session")
        client.cookies.clear()
        if old_cookie:
            client.cookies.set("scholarzone_session", old_cookie, path="/")
        denied = client.get("/api/dashboard")
        assert denied.status_code == 401
    finally:
        _restore(client, original)


def test_d009_expired_session_is_rejected(tmp_path):
    client, original = _make_client(tmp_path, env="test")
    try:
        reg = _register(client, "expiry@example.com")
        assert reg.status_code == 200, reg.text
        assert client.get("/api/dashboard").status_code == 200

        from app.database import get_session_factory
        from app.models import UserSession

        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            session = db.query(UserSession).first()
            assert session is not None
            session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        finally:
            db.close()

        denied = client.get("/api/dashboard")
        assert denied.status_code == 401
    finally:
        _restore(client, original)


def test_d009_secure_mode_uses_host_cookie_and_clears_legacy_on_logout(tmp_path, monkeypatch):
    client, original = _make_client(tmp_path, env="test")
    try:
        # Simulate secure production cookie mode without switching to production DB settings.
        import app.dependencies as dependencies
        import app.routers.auth as auth_router
        import app.services.auth as auth_service
        import app.services.request_origin as request_origin

        def _cookie_secure() -> bool:
            return True

        def _session_cookie_name() -> str:
            return "__Host-scholarzone_session"

        def _session_cookie_names() -> tuple[str, ...]:
            return ("__Host-scholarzone_session", "scholarzone_session")

        def _session_cookie_kwargs() -> dict[str, object]:
            return {
                "httponly": True,
                "samesite": "lax",
                "secure": True,
                "path": "/",
            }

        for mod in (auth_service, auth_router, dependencies, request_origin):
            if hasattr(mod, "cookie_secure"):
                monkeypatch.setattr(mod, "cookie_secure", _cookie_secure)
            if hasattr(mod, "session_cookie_name"):
                monkeypatch.setattr(mod, "session_cookie_name", _session_cookie_name)
            if hasattr(mod, "session_cookie_names"):
                monkeypatch.setattr(mod, "session_cookie_names", _session_cookie_names)
            if hasattr(mod, "session_cookie_kwargs"):
                monkeypatch.setattr(mod, "session_cookie_kwargs", _session_cookie_kwargs)

        reg = _register(client, "secure@example.com")
        assert reg.status_code == 200, reg.text
        set_cookie = "\n".join(_set_cookie_headers(reg)).lower()
        assert "__host-scholarzone_session=" in set_cookie
        assert "secure" in set_cookie
        assert "httponly" in set_cookie
        assert "path=/" in set_cookie
        assert "samesite=lax" in set_cookie
        # Legacy cookie should be explicitly cleared during migration.
        assert "scholarzone_session=" in set_cookie

        # Auth works using secure cookie.
        client.cookies.clear()
        host_cookie = reg.cookies.get("__Host-scholarzone_session")
        assert host_cookie
        client.cookies.set("__Host-scholarzone_session", host_cookie, path="/")
        ok = client.get("/api/dashboard")
        assert ok.status_code == 200, ok.text

        logout = client.post("/api/auth/logout", headers={"Origin": "http://localhost:5173"})
        assert logout.status_code == 204, logout.text
        logout_cookies = "\n".join(_set_cookie_headers(logout)).lower()
        # Both names cleared with matching path/security attributes context.
        assert "__host-scholarzone_session=" in logout_cookies
        assert "scholarzone_session=" in logout_cookies
        assert "path=/" in logout_cookies
    finally:
        _restore(client, original)


def test_d009_legacy_cookie_accepted_when_preferred_cookie_invalid(tmp_path, monkeypatch):
    client, original = _make_client(tmp_path, env="test")
    try:
        # Create a valid session under legacy/test mode.
        reg = _register(client, "dual@example.com")
        assert reg.status_code == 200, reg.text
        legacy = reg.cookies.get("scholarzone_session")
        assert legacy

        # Simulate secure mode where preferred host cookie is read first.
        import app.dependencies as dependencies
        import app.routers.auth as auth_router
        import app.services.auth as auth_service
        import app.services.request_origin as request_origin

        def _cookie_secure() -> bool:
            return True

        def _session_cookie_name() -> str:
            return "__Host-scholarzone_session"

        def _session_cookie_names() -> tuple[str, ...]:
            return ("__Host-scholarzone_session", "scholarzone_session")

        for mod in (auth_service, auth_router, dependencies, request_origin):
            if hasattr(mod, "cookie_secure"):
                monkeypatch.setattr(mod, "cookie_secure", _cookie_secure)
            if hasattr(mod, "session_cookie_name"):
                monkeypatch.setattr(mod, "session_cookie_name", _session_cookie_name)
            if hasattr(mod, "session_cookie_names"):
                monkeypatch.setattr(mod, "session_cookie_names", _session_cookie_names)

        client.cookies.clear()
        client.cookies.set("__Host-scholarzone_session", "invalid-token", path="/")
        client.cookies.set("scholarzone_session", legacy, path="/")

        # Preferred is invalid; legacy should still authenticate (migration/conflict handling).
        resp = client.get("/api/dashboard")
        assert resp.status_code == 200, resp.text
    finally:
        _restore(client, original)
