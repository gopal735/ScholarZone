from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def _client(tmp_path, monkeypatch):
    db_path = tmp_path / "d012.db"
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    from app.database import reset_database_connections

    reset_database_connections()
    return TestClient(app)


def test_save_scholarship_is_idempotent_when_row_exists(tmp_path, monkeypatch):
    # D-012: application-level duplicate save must not create multiple rows.
    # Full concurrent PostgreSQL race proof is environment-blocked; this guards
    # the existing idempotency behavior and the integrity-error fallback path.
    from app.database import get_session_factory, reset_database_connections
    from app.models import Scholarship
    from app.seed import seed_database

    with _client(tmp_path, monkeypatch) as client:
        seed_database()
        Session = get_session_factory()
        with Session() as session:
            scholarship_id = session.query(Scholarship.id).order_by(Scholarship.id.asc()).first()[0]

        reg = client.post("/api/auth/register", json={"email": "d012@example.com", "password": "correct-horse-9"})
        assert reg.status_code == 200

        first = client.post(f"/api/dashboard/saved?scholarship_id={scholarship_id}")
        second = client.post(f"/api/dashboard/saved?scholarship_id={scholarship_id}")
        assert first.status_code == 200
        assert second.status_code == 200
        assert second.json()["saved_count"] == 1

        listed = client.get("/api/dashboard/saved")
        assert listed.status_code == 200
        assert listed.json()["count"] == 1

    reset_database_connections()
