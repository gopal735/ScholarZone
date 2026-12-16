"""Regression tests for the canonical tombstone lock.

The critical property: a SQLite check/write must hold the database write lock
(BEGIN IMMEDIATE) from before the tombstone read through the protected write,
and PostgreSQL must receive a deterministic signed 64-bit advisory lock key.
No path may silently run unlocked.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.database import _install_sqlite_begin_immediate
from app.models import Base
from app.services import tombstone_locking as tl


def _engine(url: str, *, timeout: float = 5.0):
    eng = create_engine(
        url,
        isolation_level=None,
        connect_args={"check_same_thread": False, "timeout": timeout},
    )
    _install_sqlite_begin_immediate(eng)
    return eng


@pytest.fixture()
def engine(tmp_path):
    eng = _engine(f"sqlite:///{tmp_path / 'lock.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _key(**overrides):
    base = dict(
        official_source_url="https://example.org/scholarships/2026",
        application_link=None,
        legacy_id=None,
        title="Example Scholarship",
        country="Germany",
        degree="Master",
    )
    base.update(overrides)
    return tl.compute_canonical_lock_key(**base)


def test_lock_key_is_deterministic_and_signed_64bit():
    k1 = _key()
    k2 = _key()
    assert k1 == k2
    assert 0 <= k1 <= 2**63 - 1
    # Inputs that would overflow a naive 64-bit hash still clamp into range.
    big = _key(
        official_source_url="https://example.org/" + "x" * 5000,
        title="T" * 5000,
        country="C" * 5000,
    )
    assert 0 <= big <= 2**63 - 1


def test_fresh_session_acquires_and_begins_immediate(engine, session_factory):
    s = session_factory()
    try:
        tl.acquire_tombstone_lock(s, _key())
        assert s.in_transaction()
        # The transaction must be IMMEDIATE: prove a second writer is blocked.
        s2 = create_engine(
            f"sqlite:///{engine.url.database}",
            isolation_level=None,
            connect_args={"check_same_thread": False, "timeout": 0.0},
        )
        try:
            with s2.connect() as conn2:
                with pytest.raises(Exception) as exc:
                    conn2.exec_driver_sql("BEGIN IMMEDIATE")
                assert "locked" in str(exc.value).lower() or "busy" in str(exc.value).lower()
        finally:
            s2.dispose()
    finally:
        s.rollback()
        s.close()


def test_autobegun_transaction_is_still_immediate(engine, session_factory):
    s = session_factory()
    try:
        # Simulate a caller that already ran a read before acquiring.
        s.execute(text("SELECT 1"))
        assert s.in_transaction()
        tl.acquire_tombstone_lock(s, _key())  # must not raise, must not double-begin
        s.execute(text("SELECT 1"))
    finally:
        s.rollback()
        s.close()


def test_commit_and_rollback_release_the_write_lock(engine, session_factory):
    s1 = session_factory()
    tl.acquire_tombstone_lock(s1, _key())
    s1.commit()

    s2 = session_factory()
    try:
        tl.acquire_tombstone_lock(s2, _key())  # would fail if the lock were still held
        s2.rollback()
    finally:
        s2.close()

    s3 = session_factory()
    tl.acquire_tombstone_lock(s3, _key())
    s3.rollback()
    s3.close()


def test_rollback_releases_lock_for_next_transaction(engine, session_factory):
    s1 = session_factory()
    tl.acquire_tombstone_lock(s1, _key())
    s1.rollback()

    s2 = session_factory()
    try:
        tl.acquire_tombstone_lock(s2, _key())
        s2.commit()
    finally:
        s2.close()


def test_rejects_non_integer_and_out_of_range_keys(session_factory):
    s = session_factory()
    try:
        with pytest.raises(tl.LockError):
            tl.acquire_tombstone_lock(s, True)
        with pytest.raises(tl.LockError):
            tl.acquire_tombstone_lock(s, 2**63)
        with pytest.raises(tl.LockError):
            tl.acquire_tombstone_lock(s, "1")
        with pytest.raises(tl.LockError):
            tl.acquire_tombstone_lock(s, -1)
    finally:
        s.rollback()
        s.close()


def test_untagged_sqlite_engine_fails_closed(tmp_path):
    # An engine created without the IMMEDIATE listener must not be trusted.
    eng = create_engine(f"sqlite:///{tmp_path / 'plain.db'}", future=True)
    SF = sessionmaker(bind=eng)
    s = SF()
    try:
        with pytest.raises(tl.LockError):
            tl.acquire_tombstone_lock(s, _key())
    finally:
        s.rollback()
        s.close()
        eng.dispose()


def test_postgresql_uses_transaction_scoped_advisory_lock(monkeypatch):
    calls = {}

    class FakeDialect:
        name = "postgresql"

    class FakeEngine:
        dialect = FakeDialect()

    class FakeSession:
        def get_bind(self):
            return FakeEngine()

        def execute(self, stmt, params=None):
            calls["stmt"] = str(stmt)
            calls["params"] = params

    tl.acquire_tombstone_lock(FakeSession(), 123)
    assert "pg_advisory_xact_lock" in calls["stmt"]
    assert calls["params"] == {"key": 123}


def test_unknown_dialect_fails_closed():
    class FakeDialect:
        name = "oracle"

    class FakeEngine:
        dialect = FakeDialect()

    class FakeSession:
        def get_bind(self):
            return FakeEngine()

        def execute(self, *a, **k):  # pragma: no cover - must not be called
            raise AssertionError("execute must not be called for an unsupported dialect")

    with pytest.raises(tl.LockError):
        tl.acquire_tombstone_lock(FakeSession(), 1)


def test_upsert_on_sqlite_does_not_emit_postgresql_sql(tmp_path):
    """The real catalogue-ingestion path must not run PostgreSQL-only lock SQL."""
    eng = _engine(f"sqlite:///{tmp_path / 'seed.db'}")
    Base.metadata.create_all(eng)
    executed = []

    @event.listens_for(eng, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    SF = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    s = SF()
    try:
        from app.data.verified_scholarships import VERIFIED_SCHOLARSHIPS
        from app.services.scholarship_ingestion import (
            ScholarshipIngestionRecord,
            upsert_verified_scholarships,
        )

        rec = VERIFIED_SCHOLARSHIPS[0]
        record = ScholarshipIngestionRecord(
            name=rec.name,
            country=rec.country,
            degree_levels=rec.degree_levels,
            funding_type=rec.funding_type,
            official_source_url=rec.official_source_url,
        )
        created, _ = upsert_verified_scholarships(s, [record])
        assert created == 1
        s.commit()
    finally:
        s.close()

    assert not any("pg_advisory" in stmt for stmt in executed), [
        stmt for stmt in executed if "pg_advisory" in stmt
    ]