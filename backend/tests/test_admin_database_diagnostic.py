"""Unit tests for the temporary read-only production database diagnostic."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import admin_diagnostics

TOKEN = "unit-test-diagnostic-token"
PATH = "/admin/database-diagnostic"
SECRET_USER = "fake_secret_user"
SECRET_PASSWORD = "fake_secret_password"


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeConnection:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.statements: list[str] = []
        self.rolled_back = False

    @contextmanager
    def begin_nested(self):
        yield self

    def execute(self, statement, *args, **kwargs):
        sql = str(statement)
        self.statements.append(sql)
        if self.fail and "SELECT version()" in sql:
            raise RuntimeError(
                "raw failure postgresql://fake_secret_user:fake_secret_password@host/db"
            )
        if "SET TRANSACTION READ ONLY" in sql:
            return _FakeResult(None)
        if "SET LOCAL statement_timeout" in sql:
            return _FakeResult(None)
        if "SELECT version()" in sql:
            return _FakeResult(("PostgreSQL 17.1 on aarch64-unknown-linux-gnu",))
        if "SELECT current_database()" in sql:
            return _FakeResult(("neondb",))
        if "SELECT current_user" in sql:
            return _FakeResult(("neondb_owner",))
        if "inet_server_addr()" in sql:
            return _FakeResult(("203.0.113.10",))
        if "pg_stat_ssl" in sql:
            return _FakeResult((True, "TLSv1.3", "TLS_AES_256_GCM_SHA384"))
        if "neon.project_id" in sql:
            return _FakeResult(("snowy-forest-12345",))
        if "information_schema.tables" in sql:
            return _FakeResult((14,))
        if "SELECT COUNT(*) FROM public.scholarships" in sql:
            return _FakeResult((42,))
        return _FakeResult(None)

    def rollback(self):
        self.rolled_back = True


class _FakeEngine:
    def __init__(self, *, fail: bool = False):
        self.connection = _FakeConnection(fail=fail)

    @contextmanager
    def connect(self):
        yield self.connection


@pytest.fixture()
def diagnostic_app(monkeypatch):
    monkeypatch.setenv(
        "SCHOLARZONE_DATABASE_URL",
        f"postgresql://{SECRET_USER}:{SECRET_PASSWORD}@ep-unit-test.neon.tech/testdb"
        "?sslmode=require&password=fake_secret_password",
    )
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    fake_engine = _FakeEngine()
    monkeypatch.setattr(admin_diagnostics, "get_engine", lambda: fake_engine)

    app = FastAPI()
    app.include_router(admin_diagnostics.router)
    return app, fake_engine


def test_route_is_absent_from_openapi_schema(diagnostic_app):
    app, _ = diagnostic_app
    assert PATH not in app.openapi()["paths"]


def test_route_returns_404_when_token_is_not_configured(diagnostic_app, monkeypatch):
    app, _ = diagnostic_app
    monkeypatch.delenv("SCHOLARZONE_DIAGNOSTIC_TOKEN", raising=False)

    response = TestClient(app).get(PATH, headers={"Authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 404


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
    ],
)
def test_route_rejects_missing_or_wrong_bearer_token(
    diagnostic_app, monkeypatch, headers
):
    app, _ = diagnostic_app
    monkeypatch.setenv("SCHOLARZONE_DIAGNOSTIC_TOKEN", TOKEN)

    response = TestClient(app).get(PATH, headers=headers)

    assert response.status_code == 401


def test_route_returns_sanitized_metadata_for_valid_token(diagnostic_app, monkeypatch):
    app, fake_engine = diagnostic_app
    monkeypatch.setenv("SCHOLARZONE_DIAGNOSTIC_TOKEN", TOKEN)

    response = TestClient(app).get(PATH, headers={"Authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["connection_host"] == "ep-unit-test.neon.tech"
    assert payload["current_database"] == "neondb"
    assert payload["postgresql_version"].startswith("PostgreSQL")
    assert payload["inet_server_addr"] == "203.0.113.10"
    assert payload["current_user"] == "neondb_owner"
    assert payload["ssl"] == {
        "enabled": True,
        "version": "TLSv1.3",
        "cipher": "TLS_AES_256_GCM_SHA384",
    }
    assert payload["neon_project_id"] == "snowy-forest-12345"
    assert payload["public_table_count"] == 14
    assert payload["scholarships_count"] == 42
    assert payload["provider_classification"] == "neon"
    assert payload["read_only_transaction"] is True

    serialized = response.text
    assert SECRET_USER not in serialized
    assert SECRET_PASSWORD not in serialized
    assert "postgresql://" not in serialized
    assert TOKEN not in serialized
    assert fake_engine.connection.rolled_back is True

    forbidden = ("insert ", "update ", "delete ", "create ", "alter ", "drop ", "truncate ")
    for statement in fake_engine.connection.statements:
        lowered = statement.lower()
        assert not any(word in lowered for word in forbidden)


def test_route_does_not_expose_raw_exception_on_query_failure(diagnostic_app, monkeypatch):
    app, _ = diagnostic_app
    monkeypatch.setenv("SCHOLARZONE_DIAGNOSTIC_TOKEN", TOKEN)
    monkeypatch.setattr(admin_diagnostics, "get_engine", lambda: _FakeEngine(fail=True))

    response = TestClient(app).get(PATH, headers={"Authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Read-only database diagnostic failed."}
    assert "raw failure" not in response.text
    assert SECRET_PASSWORD not in response.text
    assert "postgresql://" not in response.text
