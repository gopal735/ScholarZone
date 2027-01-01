"""Tests for the 20261229 schema reconciliation migration artifacts."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
SQLITE_MIGRATION = BACKEND_DIR / "migrations" / "20261229_schema_reconciliation_production_sqlite.sql"
POSTGRES_MIGRATION = BACKEND_DIR / "migrations" / "20261229_schema_reconciliation_production.sql"


def _base_sqlite_connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email VARCHAR(255) NOT NULL
        );
        CREATE TABLE scholarships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title VARCHAR(255) NOT NULL,
            legacy_id INTEGER
        );
        CREATE TABLE saved_scholarships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            scholarship_id INTEGER,
            scholarship_title_snapshot VARCHAR(500),
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship
            ON saved_scholarships (user_id, scholarship_id);
        """
    )
    connection.commit()
    return connection


def test_sqlite_reconciliation_migration_is_idempotent(tmp_path):
    db_path = tmp_path / "reconcile.db"
    setup = _base_sqlite_connection(db_path)
    setup.close()

    script = SQLITE_MIGRATION.read_text(encoding="utf-8")
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(script)
        connection.executescript(script)
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        tables = {row[0] for row in rows}
        assert {
            "study_plans",
            "study_plan_tasks",
            "mentor_conversations",
            "mentor_messages",
            "official_contacts",
            "scholarship_supervisor_applicability",
        } <= tables

        indexes = {
            row[0]: row[1]
            for row in connection.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        assert "uq_saved_scholarships_user_scholarship" not in indexes
        active_sql = (indexes.get("uq_saved_scholarships_user_scholarship_active") or "").lower()
        assert "unique" in active_sql
        assert "where" in active_sql
        assert "scholarship_id is not null" in active_sql
        assert "uq_scholarships_legacy_id" in indexes

        # Multiple detached NULL-history rows remain legal; duplicate active rows fail.
        connection.execute(
            "INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot) "
            "VALUES (1, NULL, 'detached-a')"
        )
        connection.execute(
            "INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot) "
            "VALUES (1, NULL, 'detached-b')"
        )
        connection.execute(
            "INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot) "
            "VALUES (1, 10, 'active')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot) "
                "VALUES (1, 10, 'active-duplicate')"
            )
        connection.rollback()
    finally:
        connection.close()

    # Third run remains a no-op after data exists.
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(script)
    finally:
        connection.close()


def test_sqlite_reconciliation_migration_fails_closed_on_active_duplicates(tmp_path):
    db_path = tmp_path / "dupes.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT);
        CREATE TABLE scholarships (id INTEGER PRIMARY KEY AUTOINCREMENT, legacy_id INTEGER);
        CREATE TABLE saved_scholarships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            scholarship_id INTEGER NOT NULL
        );
        INSERT INTO saved_scholarships (user_id, scholarship_id) VALUES (1, 42);
        INSERT INTO saved_scholarships (user_id, scholarship_id) VALUES (1, 42);
        """
    )
    connection.commit()
    connection.close()

    script = SQLITE_MIGRATION.read_text(encoding="utf-8")
    connection = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError) as excinfo:
            connection.executescript(script)
        assert "D-012 MIGRATION BLOCKED" in str(excinfo.value)
        # No rows were deleted.
        remaining = connection.execute(
            "SELECT COUNT(*) FROM saved_scholarships WHERE user_id = 1 AND scholarship_id = 42"
        ).fetchone()[0]
        assert remaining == 2
    finally:
        connection.close()


def test_migrate_schema_dry_run_plans_d012_reconciliation_read_only(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    import migrate_schema

    engine = create_engine(f"sqlite:///{(tmp_path / 'dryrun.db').as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT)"))
            conn.execute(text(
                "CREATE TABLE scholarships ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, title VARCHAR(255) NOT NULL, legacy_id INTEGER)"
            ))
            conn.execute(text(
                "CREATE TABLE saved_scholarships ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "user_id INTEGER NOT NULL, "
                "scholarship_id INTEGER NOT NULL, "
                "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship "
                "ON saved_scholarships (user_id, scholarship_id)"
            ))

        before_columns = {c["name"] for c in inspect(engine).get_columns("saved_scholarships")}
        report = migrate_schema.dry_run(engine)

        d012 = report["d012_saved_scholarships"]
        assert d012["table_exists"] is True
        assert d012["scholarship_title_snapshot_present"] is False
        assert d012["obsolete_unique_present"] is True
        assert d012["active_index_present"] is False
        planned = " ".join(report["d012_statements"])
        assert "scholarship_title_snapshot" in planned
        assert "DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship" in planned
        assert "uq_saved_scholarships_user_scholarship_active" in planned

        # Dry-run must not mutate schema.
        after_columns = {c["name"] for c in inspect(engine).get_columns("saved_scholarships")}
        assert after_columns == before_columns
        with engine.connect() as conn:
            indexes = {row[1] for row in conn.execute(text("PRAGMA index_list('saved_scholarships')"))}
        assert "uq_saved_scholarships_user_scholarship" in indexes
        assert "uq_saved_scholarships_user_scholarship_active" not in indexes
    finally:
        engine.dispose()


def test_postgres_migration_contains_fail_closed_and_canonical_objects():
    sql = POSTGRES_MIGRATION.read_text(encoding="utf-8")
    for token in (
        "uq_scholarships_legacy_id",
        "legacy_id INTEGER",
        "departments JSON",
        "eligible_fields JSON",
        "eligible_programmes JSON",
        "academic_provenance JSON",
        "funding_details JSON",
        "CREATE TABLE IF NOT EXISTS study_plans",
        "CREATE TABLE IF NOT EXISTS study_plan_tasks",
        "CREATE TABLE IF NOT EXISTS mentor_conversations",
        "CREATE TABLE IF NOT EXISTS mentor_messages",
        "CREATE TABLE IF NOT EXISTS official_contacts",
        "CREATE TABLE IF NOT EXISTS scholarship_supervisor_applicability",
        "ADD COLUMN IF NOT EXISTS entity_type VARCHAR(32) NOT NULL",
        "DEFAULT 'REAL_PERSON_FACULTY'",
        "ADD COLUMN IF NOT EXISTS scholarship_title_snapshot VARCHAR(500)",
        "D-012 MIGRATION BLOCKED",
        "ALTER TABLE saved_scholarships DROP CONSTRAINT IF EXISTS",
        "DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active",
        "uq_study_plan_tasks_plan_position",
    ):
        assert token in sql, f"missing expected token in PostgreSQL migration: {token}"


def test_sqlite_startup_upgrade_adds_professor_entity_type_idempotently(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.database import _create_supervisor_tables
    from app.supervisor_ddl import NEW_TABLE_DDL

    legacy_ddl = "\n".join(
        line
        for line in NEW_TABLE_DDL["professor_profiles"]["sqlite"].splitlines()
        if "entity_type" not in line
    )
    assert "entity_type" not in legacy_ddl

    engine = create_engine(f"sqlite:///{(tmp_path / 'legacy_professor.db').as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(text(f"CREATE TABLE professor_profiles ({legacy_ddl})"))
            conn.execute(text(
                "INSERT INTO professor_profiles "
                "(canonical_name, institution_name, official_profile_url) "
                "VALUES ('Dr Legacy', 'Legacy University', 'https://legacy.edu/people/one')"
            ))
            _create_supervisor_tables(conn)
            _create_supervisor_tables(conn)

        columns = {
            column["name"]: column
            for column in inspect(engine).get_columns("professor_profiles")
        }
        assert "entity_type" in columns
        assert columns["entity_type"]["nullable"] is False
        with engine.connect() as conn:
            value = conn.execute(text(
                "SELECT entity_type FROM professor_profiles WHERE canonical_name = 'Dr Legacy'"
            )).scalar_one()
        assert value == "REAL_PERSON_FACULTY"
    finally:
        engine.dispose()
