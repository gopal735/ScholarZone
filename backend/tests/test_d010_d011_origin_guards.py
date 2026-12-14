from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def _client(tmp_path, monkeypatch):
    db_path = tmp_path / "origin2.db"
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    monkeypatch.setenv(
        "SCHOLARZONE_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    from app.database import reset_database_connections

    reset_database_connections()
    return TestClient(app)


def _auth(client: TestClient, email: str):
    res = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-9"})
    assert res.status_code == 200


def test_dashboard_mutation_rejects_bad_origin(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        _auth(client, "bad@example.com")
        r = client.put(
            "/api/dashboard/profile",
            json={"profile": {"citizenship": "Nepal"}},
            headers={"Origin": "https://evil.example"},
        )
        assert r.status_code == 403


def test_dashboard_mutation_rejects_bad_referer_when_origin_missing(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        _auth(client, "badref@example.com")
        r = client.put(
            "/api/dashboard/profile",
            json={"profile": {"citizenship": "Nepal"}},
            headers={"Referer": "https://evil.example/attack"},
        )
        assert r.status_code == 403


def test_dashboard_mutation_allows_trusted_referer_when_origin_missing(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        _auth(client, "goodref@example.com")
        r = client.put(
            "/api/dashboard/profile",
            json={"profile": {"citizenship": "Nepal"}},
            headers={"Referer": "http://localhost:5173/dashboard"},
        )
        assert r.status_code == 200


def test_dashboard_mutation_allows_missing_origin_and_referer(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        _auth(client, "noorigin@example.com")
        r = client.put("/api/dashboard/profile", json={"profile": {"citizenship": "Nepal"}})
        assert r.status_code == 200
