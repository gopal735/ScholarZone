"""Regression tests for the read-only PostgreSQL SSL policy.

The read-only engine must apply the same canonical policy as the main
application engine: production URLs are upgraded to ``sslmode=verify-full``
and use the certifi CA bundle, while duplicate or unsupported sslmode values
fail closed.
"""

import certifi
import pytest
from sqlalchemy import create_engine as sqlalchemy_create_engine

from app import database_readonly

_READONLY_URL = "postgresql://reader:pass@db.example.org:5432/postgres"


def _configure_production(monkeypatch, database_url: str) -> None:
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL_RO", database_url)


def _capture_create_engine(monkeypatch):
    captured = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        # Return a real, unconnected engine so SQLAlchemy event registration
        # inside get_readonly_engine works without opening a network connection.
        return sqlalchemy_create_engine("sqlite:///:memory:")

    monkeypatch.setattr("app.database_readonly.create_engine", fake_create_engine)
    return captured


@pytest.fixture(autouse=True)
def _clear_readonly_caches():
    database_readonly.get_readonly_engine.cache_clear()
    database_readonly.get_readonly_session_factory.cache_clear()
    yield
    database_readonly.get_readonly_engine.cache_clear()
    database_readonly.get_readonly_session_factory.cache_clear()


def test_production_readonly_require_is_upgraded_to_verify_full(monkeypatch):
    _configure_production(monkeypatch, _READONLY_URL + "?sslmode=require")
    captured = _capture_create_engine(monkeypatch)

    database_readonly.get_readonly_engine()

    assert captured["url"].startswith("postgresql+psycopg://")
    assert captured["url"].endswith("sslmode=verify-full")
    assert captured["kwargs"]["connect_args"]["sslrootcert"] == certifi.where()
    assert captured["kwargs"]["connect_args"]["connect_timeout"] == 10


def test_production_readonly_without_sslmode_defaults_to_verify_full(monkeypatch):
    _configure_production(monkeypatch, _READONLY_URL)
    captured = _capture_create_engine(monkeypatch)

    database_readonly.get_readonly_engine()

    assert captured["url"].endswith("sslmode=verify-full")
    assert captured["kwargs"]["connect_args"]["sslrootcert"] == certifi.where()


def test_production_readonly_explicit_sslrootcert_is_preserved(monkeypatch):
    configured_url = _READONLY_URL + "?sslmode=verify-full&sslrootcert=/custom/ca.pem"
    _configure_production(monkeypatch, configured_url)
    captured = _capture_create_engine(monkeypatch)

    database_readonly.get_readonly_engine()

    assert "sslrootcert" not in captured["kwargs"]["connect_args"]
    assert "sslrootcert=/custom/ca.pem" in captured["url"]


def test_production_readonly_rejects_unsupported_sslmode(monkeypatch):
    _configure_production(monkeypatch, _READONLY_URL + "?sslmode=bogus")

    with pytest.raises(RuntimeError, match="unsupported production database sslmode"):
        database_readonly.get_readonly_engine()


def test_production_readonly_rejects_multiple_sslmode_parameters(monkeypatch):
    _configure_production(
        monkeypatch,
        _READONLY_URL + "?sslmode=require&sslmode=verify-full",
    )

    with pytest.raises(RuntimeError, match="multiple sslmode parameters"):
        database_readonly.get_readonly_engine()
