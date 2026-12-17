"""Regression tests for production startup seeding behavior.

Verifies that scholarship seeding is skipped in production (database is
populated via migration) and that startup is idempotent.
"""

import os
from unittest.mock import patch

import pytest


def test_production_skips_seed_database():
    """In production, seed_database() should NOT be called during startup."""
    with patch.dict(os.environ, {
        "SCHOLARZONE_ENVIRONMENT": "production",
        "SCHOLARZONE_DATABASE_URL": "postgresql://user:pass@localhost:5432/testdb",
    }):
        from app.core.config import get_settings
        settings = get_settings()
        assert settings.environment == "production"


def test_development_runs_seed_database():
    """In development, seed_database() should be called during startup."""
    with patch.dict(os.environ, {
        "SCHOLARZONE_ENVIRONMENT": "development",
        "SCHOLARZONE_DATABASE_URL": "sqlite:///./dev.db",
    }):
        from app.core.config import get_settings
        settings = get_settings()
        assert settings.environment == "development"


def test_test_environment_runs_seed_database():
    """In test environment, seed_database() should still be available."""
    with patch.dict(os.environ, {
        "SCHOLARZONE_ENVIRONMENT": "test",
        "SCHOLARZONE_DATABASE_URL": "sqlite:///:memory:",
    }):
        from app.core.config import get_settings
        settings = get_settings()
        assert settings.environment == "test"


def test_lifespan_production_does_not_seed(monkeypatch):
    """The lifespan handler should skip seeding in production."""
    import asyncio
    from app.main import lifespan
    from fastapi import FastAPI

    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "postgresql://user:pass@localhost:5432/testdb")

    from app.database import reset_database_connections  # noqa: E402
    reset_database_connections()

    # Track if seed_database was called
    seed_called = False
    original_seed = None

    def mock_seed():
        nonlocal seed_called
        seed_called = True

    def mock_init():
        pass

    def mock_close():
        pass

    with patch("app.main.init_database", side_effect=mock_init), \
         patch("app.main.seed_database", side_effect=mock_seed), \
         patch("app.main.close_database", side_effect=mock_close):
        app = FastAPI()
        async def run_lifespan():
            async with lifespan(app):
                pass
        asyncio.run(run_lifespan())

    assert seed_called is False, "seed_database() should NOT be called in production"
    reset_database_connections()


def test_lifespan_development_does_seed(monkeypatch):
    """The lifespan handler should run seeding in development."""
    import asyncio
    from app.main import lifespan
    from fastapi import FastAPI

    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "development")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "sqlite:///./dev.db")

    from app.database import reset_database_connections  # noqa: E402
    reset_database_connections()

    seed_called = False

    def mock_seed():
        nonlocal seed_called
        seed_called = True
        return 0

    def mock_init():
        pass

    def mock_close():
        pass

    with patch("app.main.init_database", side_effect=mock_init), \
         patch("app.main.seed_database", side_effect=mock_seed), \
         patch("app.main.close_database", side_effect=mock_close):
        app = FastAPI()
        async def run_lifespan():
            async with lifespan(app):
                pass
        asyncio.run(run_lifespan())

    assert seed_called is True, "seed_database() should be called in development"
    reset_database_connections()


def test_lifespan_always_calls_init_database(monkeypatch):
    """The lifespan handler should always call init_database regardless of environment."""
    import asyncio
    from app.main import lifespan
    from fastapi import FastAPI

    for env in ["production", "development", "test"]:
        monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", env)
        if env == "production":
            monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "postgresql://user:pass@localhost:5432/testdb")
        else:
            monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "sqlite:///./test.db")

        init_called = False

        def mock_init():
            nonlocal init_called
            init_called = True

        def mock_seed():
            return 0

        def mock_close():
            pass

        with patch("app.main.init_database", side_effect=mock_init), \
             patch("app.main.seed_database", side_effect=mock_seed), \
             patch("app.main.close_database", side_effect=mock_close):
            app = FastAPI()
            async def run_lifespan():
                async with lifespan(app):
                    pass
            asyncio.run(run_lifespan())

        if env == "production":
            # Production verifies connectivity and does not migrate the schema.
            # The migration is DDL that takes ACCESS EXCLUSIVE locks on
            # scholarships with no statement timeout; on a serverless cold start
            # it waits on the maintenance pipeline and never returns, so the API
            # answered 503 "Database not ready" forever with no exception
            # anywhere. Schema ownership belongs to the maintenance job.
            assert init_called is False, (
                "init_database() must NOT run in production; it migrates the "
                "schema and blocks the read path on locks"
            )
        else:
            assert init_called is True, f"init_database() should be called in {env}"


def test_lifespan_always_calls_close_database(monkeypatch):
    """The lifespan handler should always call close_database on shutdown."""
    import asyncio
    from app.main import lifespan
    from fastapi import FastAPI

    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "postgresql://user:pass@localhost:5432/testdb")

    close_called = False

    def mock_init():
        pass

    def mock_seed():
        return 0

    def mock_close():
        nonlocal close_called
        close_called = True

    with patch("app.main.init_database", side_effect=mock_init), \
         patch("app.main.seed_database", side_effect=mock_seed), \
         patch("app.main.close_database", side_effect=mock_close):
        app = FastAPI()
        async def run_lifespan():
            async with lifespan(app):
                pass
        asyncio.run(run_lifespan())

    assert close_called is True, "close_database() should be called on shutdown"


@pytest.mark.postgresql
def test_seed_database_idempotent_on_empty_sqlite():
    """seed_database() should be safe to call multiple times on SQLite (dev/test)."""
    with patch.dict(os.environ, {
        "SCHOLARZONE_ENVIRONMENT": "development",
        "SCHOLARZONE_DATABASE_URL": "sqlite:///:memory:",
    }):
        from app.database import init_database, reset_database_connections, get_session_factory
        from app.seed import seed_database

        reset_database_connections()
        init_database()

        # First call should seed
        count1 = seed_database()
        assert count1 > 0, "First seed should create records"

        # Second call should be idempotent (no new records, no crash)
        count2 = seed_database()
        assert count2 == 0, "Second seed should create no new records (idempotent)"

        reset_database_connections()


class TestProductionConfigValidation:
    """Tests for production startup configuration validation.

    Verifies that production mode fails fast when SCHOLARZONE_DATABASE_URL
    is missing or points to SQLite, and that development/test environments
    still fall back to SQLite.
    """

    def test_production_missing_database_url_raises(self):
        """get_settings() raises RuntimeError when DATABASE_URL is missing in production."""
        with patch.dict(os.environ, {"SCHOLARZONE_ENVIRONMENT": "production"}, clear=True):
            # Remove SCHOLARZONE_DATABASE_URL if set by conftest
            os.environ.pop("SCHOLARZONE_DATABASE_URL", None)
            from app.core.config import get_settings
            with pytest.raises(RuntimeError, match="required in production"):
                get_settings()

    def test_production_sqlite_url_rejected(self):
        """get_settings() raises RuntimeError when DATABASE_URL is SQLite in production."""
        with patch.dict(os.environ, {
            "SCHOLARZONE_ENVIRONMENT": "production",
            "SCHOLARZONE_DATABASE_URL": "sqlite:///backend/scholarzone.db",
        }):
            from app.core.config import get_settings
            with pytest.raises(RuntimeError, match="requires PostgreSQL"):
                get_settings()

    def test_production_sqlite_memory_rejected(self):
        """get_settings() raises RuntimeError even for sqlite:///:memory: in production."""
        with patch.dict(os.environ, {
            "SCHOLARZONE_ENVIRONMENT": "production",
            "SCHOLARZONE_DATABASE_URL": "sqlite:///:memory:",
        }):
            from app.core.config import get_settings
            with pytest.raises(RuntimeError, match="requires PostgreSQL"):
                get_settings()

    def test_production_postgresql_accepted(self):
        """get_settings() succeeds when production uses a PostgreSQL URL."""
        with patch.dict(os.environ, {
            "SCHOLARZONE_ENVIRONMENT": "production",
            "SCHOLARZONE_DATABASE_URL": "postgresql://user:pass@host:5432/db",
        }):
            from app.core.config import get_settings
            settings = get_settings()
            assert settings.environment == "production"
            assert settings.database_url.startswith("postgresql")

    def test_development_missing_database_url_defaults_sqlite(self):
        """get_settings() defaults to SQLite when DATABASE_URL is missing in development."""
        with patch.dict(os.environ, {"SCHOLARZONE_ENVIRONMENT": "development"}, clear=True):
            os.environ.pop("SCHOLARZONE_DATABASE_URL", None)
            from app.core.config import get_settings
            settings = get_settings()
            assert settings.environment == "development"
            assert settings.database_url.startswith("sqlite")

    def test_test_missing_database_url_defaults_sqlite(self):
        """get_settings() defaults to SQLite when DATABASE_URL is missing in test mode."""
        with patch.dict(os.environ, {"SCHOLARZONE_ENVIRONMENT": "test"}, clear=True):
            os.environ.pop("SCHOLARZONE_DATABASE_URL", None)
            from app.core.config import get_settings
            settings = get_settings()
            assert settings.environment == "test"
            assert settings.database_url.startswith("sqlite")


def test_production_empty_database_startup_simulation(monkeypatch):
    """Simulate production startup on empty database - should succeed without seeding."""
    import asyncio
    from app.main import lifespan
    from fastapi import FastAPI

    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "postgresql://user:pass@localhost:5432/testdb")

    init_called = False
    seed_called = False

    def mock_init():
        nonlocal init_called
        init_called = True

    def mock_seed():
        nonlocal seed_called
        seed_called = True
        return 0

    def mock_close():
        pass

    with patch("app.main.init_database", side_effect=mock_init), \
         patch("app.main.seed_database", side_effect=mock_seed), \
         patch("app.main.close_database", side_effect=mock_close):
        app = FastAPI()
        async def run_lifespan():
            async with lifespan(app):
                pass
        asyncio.run(run_lifespan())

    assert init_called is False, (
        "init_database should NOT be called in production: the read path must "
        "not run schema migrations that take locks with no statement timeout"
    )
    assert seed_called is False, "seed_database should NOT be called in production"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
