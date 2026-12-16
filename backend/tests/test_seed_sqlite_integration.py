"""Integration regression: the real canonical seed path on disposable SQLite.

Reproduces the original catalogue-snapshot failure
(``pg_advisory_xact_lock`` on SQLite) and proves tombstones are honoured so a
permanently deleted scholarship cannot be resurrected by seeding.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import _install_sqlite_begin_immediate  # noqa: E402
from app.models import Base, DeletedClosedScholarship, Scholarship  # noqa: E402
from app.data.verified_scholarships import VERIFIED_SCHOLARSHIPS  # noqa: E402
from app.data.additional_scholarships import ADDITIONAL_VERIFIED_SCHOLARSHIPS  # noqa: E402
from scripts.seed_real_scholarships import _seed_catalogue  # noqa: E402


def _make_engine(url: str):
    eng = create_engine(
        url,
        isolation_level=None,
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    _install_sqlite_begin_immediate(eng)
    return eng


def _fingerprint(title, country, degree):
    return hashlib.sha256(f"{title}|{country}|{degree}".encode("utf-8")).hexdigest()


def _seed(engine, master_id_map=None):
    executed = []

    @event.listens_for(engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    SF = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    s = SF()
    try:
        created, updated = _seed_catalogue(
            s,
            master_id_map or {},
            {x.official_source_url for x in VERIFIED_SCHOLARSHIPS},
            {x.official_source_url for x in ADDITIONAL_VERIFIED_SCHOLARSHIPS},
            {x.official_source_url for x in VERIFIED_SCHOLARSHIPS}
            | {x.official_source_url for x in ADDITIONAL_VERIFIED_SCHOLARSHIPS},
        )
        s.commit()
    finally:
        s.close()
    return created, updated, executed


def test_seed_real_catalogue_on_sqlite_uses_no_postgresql_lock(tmp_path):
    eng = _make_engine(f"sqlite:///{tmp_path / 'seed.db'}")
    Base.metadata.create_all(eng)
    try:
        created, updated, executed = _seed(eng)
        assert created + updated > 0
        bad = [stmt for stmt in executed if "pg_advisory" in stmt]
        assert bad == [], f"PostgreSQL-only lock SQL executed on SQLite: {bad[:1]}"
    finally:
        eng.dispose()


def test_seed_does_not_resurrect_a_tombstoned_scholarship(tmp_path):
    eng = _make_engine(f"sqlite:///{tmp_path / 'tombstone.db'}")
    Base.metadata.create_all(eng)
    try:
        target = VERIFIED_SCHOLARSHIPS[0]
        SF = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
        s = SF()
        try:
            s.add(
                DeletedClosedScholarship(
                    official_source_url=target.official_source_url,
                    application_link=target.official_source_url,
                    title=target.name,
                    country=target.country,
                    degree=target.degree_levels,
                    legacy_id=getattr(target, "legacy_id", None),
                    reason="closed_permanent_deletion",
                    record_fingerprint=_fingerprint(
                        target.name, target.country, target.degree_levels
                    ),
                )
            )
            s.commit()
        finally:
            s.close()

        created, updated, executed = _seed(eng)
        assert not any("pg_advisory" in stmt for stmt in executed)

        s = SF()
        try:
            row = s.scalar(
                select(Scholarship).where(
                    Scholarship.official_source_url == target.official_source_url
                )
            )
            assert row is None, "tombstoned scholarship was resurrected by seeding"
        finally:
            s.close()
    finally:
        eng.dispose()