from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def _client(tmp_path, monkeypatch):
    db_path = tmp_path / "cookie.db"
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    from app.database import reset_database_connections

    reset_database_connections()
    return TestClient(app)


def test_logout_clears_session_cookie_attributes(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        reg = client.post("/api/auth/register", json={"email": "cookie@example.com", "password": "correct-horse-9"})
        assert reg.status_code == 200
        assert "scholarzone_session=" in reg.headers.get("set-cookie", "")

        logout = client.post("/api/auth/logout")
        assert logout.status_code == 204
        set_cookie = logout.headers.get("set-cookie", "")
        assert "scholarzone_session=" in set_cookie
        assert "Path=/" in set_cookie
        assert "SameSite=lax" in set_cookie.lower() or "samesite=lax" in set_cookie.lower()
        # Secure is environment-dependent; in test (non-production) it is absent/false.
        assert "Max-Age=0" in set_cookie or "expires=" in set_cookie.lower()
