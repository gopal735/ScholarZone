"""Regression tests for the PostgreSQL engine policy.

Covers Supabase shared transaction pooler handling (port 6543), the small
default connection pool for ordinary PostgreSQL, pool override validation,
and removal of provider-specific wording from production config errors.
"""

from unittest.mock import MagicMock

import certifi
import pytest
from sqlalchemy.pool import NullPool

from app.database import engine_for

_POOLER_URL = "postgresql://user:pass@db.example.org:6543/postgres"
_ORDINARY_URL = "postgresql://user:pass@db.example.org:5432/postgres"


def _configure_production(monkeypatch, database_url: str) -> None:
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", database_url)


@pytest.fixture(autouse=True)
def _clear_pool_overrides(monkeypatch):
    for name in (
        "SCHOLARZONE_DB_POOL_SIZE",
        "SCHOLARZONE_DB_MAX_OVERFLOW",
        "SCHOLARZONE_DB_POOL_RECYCLE",
    ):
        monkeypatch.delenv(name, raising=False)


def _capture_create_engine(monkeypatch):
    captured = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr("app.database.create_engine", fake_create_engine)
    return captured


def test_port_6543_uses_nullpool_and_disables_prepared_statements(monkeypatch):
    _configure_production(monkeypatch, _POOLER_URL)
    captured = _capture_create_engine(monkeypatch)

    engine_for(_POOLER_URL)

    kwargs = captured["kwargs"]
    assert kwargs["poolclass"] is NullPool
    assert kwargs["connect_args"]["prepare_threshold"] is None
    assert "pool_size" not in kwargs
    assert "max_overflow" not in kwargs
    assert "pool_recycle" not in kwargs
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["connect_args"]["connect_timeout"] == 10
    assert captured["url"].endswith("sslmode=verify-full")
    assert kwargs["connect_args"]["sslrootcert"] == certifi.where()


def test_ordinary_postgres_uses_small_pool_and_keeps_ssl_policy(monkeypatch):
    _configure_production(monkeypatch, _ORDINARY_URL)
    captured = _capture_create_engine(monkeypatch)

    engine_for(_ORDINARY_URL)

    kwargs = captured["kwargs"]
    assert kwargs["pool_size"] == 2
    assert kwargs["max_overflow"] == 1
    assert kwargs["pool_recycle"] == 300
    assert kwargs["pool_timeout"] == 10
    assert kwargs["pool_pre_ping"] is True
    assert "poolclass" not in kwargs
    assert kwargs["connect_args"]["connect_timeout"] == 10
    assert kwargs["connect_args"]["sslrootcert"] == certifi.where()
    assert captured["url"].endswith("sslmode=verify-full")


def test_ordinary_postgres_honours_pool_overrides(monkeypatch):
    _configure_production(monkeypatch, _ORDINARY_URL)
    monkeypatch.setenv("SCHOLARZONE_DB_POOL_SIZE", "5")
    monkeypatch.setenv("SCHOLARZONE_DB_MAX_OVERFLOW", "3")
    monkeypatch.setenv("SCHOLARZONE_DB_POOL_RECYCLE", "120")
    captured = _capture_create_engine(monkeypatch)

    engine_for(_ORDINARY_URL)

    kwargs = captured["kwargs"]
    assert kwargs["pool_size"] == 5
    assert kwargs["max_overflow"] == 3
    assert kwargs["pool_recycle"] == 120


@pytest.mark.parametrize(
    "name",
    (
        "SCHOLARZONE_DB_POOL_SIZE",
        "SCHOLARZONE_DB_MAX_OVERFLOW",
        "SCHOLARZONE_DB_POOL_RECYCLE",
    ),
)
@pytest.mark.parametrize("value", ("not-a-number", "0", "-1", "1.5"))
def test_invalid_pool_override_fails_closed(monkeypatch, name, value):
    _configure_production(monkeypatch, _ORDINARY_URL)
    monkeypatch.setenv(name, value)

    with pytest.raises(RuntimeError, match=name):
        engine_for(_ORDINARY_URL)


def test_production_missing_database_error_does_not_mention_neon():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
        patch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
        from app.core.config import get_settings

        with pytest.raises(RuntimeError) as excinfo:
            get_settings()

    message = str(excinfo.value)
    assert "PostgreSQL" in message
    assert "Neon" not in message


def test_production_sqlite_error_does_not_mention_neon():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
        patch.setenv("SCHOLARZONE_DATABASE_URL", "sqlite:///backend/scholarzone.db")
        from app.core.config import get_settings

        with pytest.raises(RuntimeError) as excinfo:
            get_settings()

    message = str(excinfo.value)
    assert "PostgreSQL" in message
    assert "Neon" not in message
