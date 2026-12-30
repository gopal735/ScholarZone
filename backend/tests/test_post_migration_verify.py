"""SQLite (and optional disposable PostgreSQL) tests for post_migration_verify."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "20261229_schema_reconciliation_production.sql"
)
FEATURE_TABLES = (
    "study_plans",
    "study_plan_tasks",
    "mentor_conversations",
    "mentor_messages",
    "official_contacts",
    "scholarship_supervisor_applicability",
)


def _load_verify_module():
    path = BACKEND_DIR / "scripts" / "post_migration_verify.py"
    spec = importlib.util.spec_from_file_location("_a3_post_migration_verify", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _sqlite_url(db_path: Path) -> str:
    return f"sqlite:///{db_path.as_posix()}"


def _create_sqlite_schema(
    db_path: Path,
    *,
    missing_scholarship_column: str | None = None,
    legacy_index: bool = True,
    legacy_index_unique: bool = True,
    missing_feature_table: str | None = None,
    active_index: bool = True,
    obsolete_index: bool = False,
    snapshot_column: bool = True,
    nullable_detached_tables: bool = True,
    duplicate_active_rows: bool = False,
    professor_entity_type: str = "canonical",
):
    scholarship_columns = [
        "id INTEGER PRIMARY KEY AUTOINCREMENT",
        "title VARCHAR(255) NOT NULL",
        "legacy_id INTEGER",
        "departments JSON",
        "eligible_fields JSON",
        "eligible_programmes JSON",
        "academic_provenance JSON",
        "funding_details JSON",
    ]
    if missing_scholarship_column:
        scholarship_columns = [
            column
            for column in scholarship_columns
            if not column.startswith(f"{missing_scholarship_column} ")
        ]

    statements = [
        "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email VARCHAR(255))",
        f"CREATE TABLE scholarships ({', '.join(scholarship_columns)})",
    ]
    if legacy_index:
        unique = "UNIQUE " if legacy_index_unique else ""
        statements.append(
            f"CREATE {unique}INDEX uq_scholarships_legacy_id "
            "ON scholarships (legacy_id)"
        )
    for table in FEATURE_TABLES:
        if table == missing_feature_table:
            continue
        statements.append(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)")

    professor_columns = ["id INTEGER PRIMARY KEY AUTOINCREMENT"]
    if professor_entity_type == "canonical":
        professor_columns.append(
            "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
        )
    elif professor_entity_type == "nullable":
        professor_columns.append(
            "entity_type VARCHAR(32) DEFAULT 'REAL_PERSON_FACULTY'"
        )
    elif professor_entity_type == "wrong_type":
        professor_columns.append(
            "entity_type VARCHAR(16) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
        )
    statements.append(
        f"CREATE TABLE professor_profiles ({', '.join(professor_columns)})"
    )

    nullable = "" if nullable_detached_tables else " NOT NULL"
    saved_columns = [
        "id INTEGER PRIMARY KEY AUTOINCREMENT",
        "user_id INTEGER NOT NULL",
        f"scholarship_id INTEGER{nullable}",
    ]
    if snapshot_column:
        saved_columns.append("scholarship_title_snapshot VARCHAR(500)")
    statements.append(f"CREATE TABLE saved_scholarships ({', '.join(saved_columns)})")
    statements.append(
        f"CREATE TABLE application_records (id INTEGER PRIMARY KEY, scholarship_id INTEGER{nullable})"
    )
    statements.append(
        "CREATE TABLE professor_outreach_records "
        f"(id INTEGER PRIMARY KEY, scholarship_id INTEGER{nullable})"
    )

    if obsolete_index:
        statements.append(
            "CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship "
            "ON saved_scholarships (user_id, scholarship_id)"
        )
    if active_index:
        statements.append(
            "CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship_active "
            "ON saved_scholarships (user_id, scholarship_id) "
            "WHERE scholarship_id IS NOT NULL"
        )

    snapshot_insert = (
        ", scholarship_title_snapshot" if snapshot_column else ""
    )
    snapshot_values = ", 'snapshot'" if snapshot_column else ""
    engine = create_engine(_sqlite_url(db_path))
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))
        if nullable_detached_tables:
            seed_rows = (
                f"(1, NULL{snapshot_values}), (1, NULL{snapshot_values}), "
                f"(1, 10{snapshot_values})"
            )
        else:
            seed_rows = f"(1, 10{snapshot_values})"
        conn.execute(
            text(
                "INSERT INTO saved_scholarships "
                f"(user_id, scholarship_id{snapshot_insert}) "
                f"VALUES {seed_rows}"
            )
        )
        if duplicate_active_rows:
            conn.execute(
                text(
                    "INSERT INTO saved_scholarships "
                    f"(user_id, scholarship_id{snapshot_insert}) "
                    f"VALUES (1, 10{snapshot_values})"
                )
            )
    return engine


def test_verify_engine_reports_success_and_allows_detached_null_history(tmp_path):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(tmp_path / "complete.db")
    try:
        report = verify.verify_engine(engine)
        assert report["ok"] is True
        assert report["failures"] == []
        assert report["read_only"] is True
        assert report["schema_version"] == verify.REPORT_SCHEMA_VERSION
        assert report["checks"]["scholarship_columns"]["missing"] == []
        assert report["checks"]["legacy_id_unique_index"]["ok"] is True
        assert report["checks"]["feature_tables"]["missing"] == []
        assert report["checks"]["professor_entity_type"]["ok"] is True
        assert report["checks"]["professor_entity_type"]["exists"] is True
        d012 = report["checks"]["d012"]
        assert d012["ok"] is True
        assert d012["active_index"]["ok"] is True
        assert d012["obsolete_index_absent"]["ok"] is True
        assert d012["nullable_scholarship_id"]["ok"] is True
        assert d012["scholarship_title_snapshot"]["ok"] is True
        assert d012["duplicate_active_groups"] == {"ok": True, "group_count": 0}
        # Read-only PRAGMA is reset so the pooled connection remains usable.
        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM saved_scholarships")).scalar_one() == 3
    finally:
        engine.dispose()


def test_verify_engine_reports_all_contract_failures(tmp_path):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(
        tmp_path / "broken.db",
        missing_scholarship_column="funding_details",
        legacy_index=False,
        missing_feature_table="mentor_messages",
        active_index=False,
        obsolete_index=False,
        snapshot_column=False,
        nullable_detached_tables=False,
        duplicate_active_rows=True,
    )
    try:
        report = verify.verify_engine(engine)
        assert report["ok"] is False
        assert set(report["failures"]) >= {
            "scholarship_columns",
            "legacy_id_unique_index",
            "feature_tables",
            "d012",
        }
        checks = report["checks"]
        assert "funding_details" in checks["scholarship_columns"]["missing"]
        assert checks["legacy_id_unique_index"]["exists"] is False
        assert checks["feature_tables"]["missing"] == ["mentor_messages"]

        d012 = checks["d012"]
        assert d012["active_index"]["ok"] is False
        assert d012["obsolete_index_absent"]["present"] is False
        assert d012["scholarship_title_snapshot"]["exists"] is False
        for table in (
            "saved_scholarships",
            "application_records",
            "professor_outreach_records",
        ):
            assert d012["nullable_scholarship_id"]["tables"][table]["status"] == "NOT_NULL"
        assert d012["duplicate_active_groups"]["group_count"] == 1
        assert d012["duplicate_active_groups"]["ok"] is False
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("shape", "expected_reason"),
    [
        ("missing", "column_missing"),
        ("nullable", "shape_mismatch"),
        ("wrong_type", "shape_mismatch"),
    ],
)
def test_verify_engine_reports_entity_type_contract_failures(
    tmp_path, shape, expected_reason
):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(
        tmp_path / f"entity_{shape}.db",
        professor_entity_type=shape,
    )
    try:
        report = verify.verify_engine(engine)
        assert report["ok"] is False
        assert "professor_entity_type" in report["failures"]
        check = report["checks"]["professor_entity_type"]
        assert check["ok"] is False
        assert check["reason"] == expected_reason
        if shape == "missing":
            assert check["table_exists"] is True
            assert check["exists"] is False
        else:
            assert check["exists"] is True
            assert check["checks"]["exists"] is True
    finally:
        engine.dispose()


def test_verify_engine_reports_missing_professor_profiles_table(tmp_path):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(tmp_path / "entity_table_missing.db")
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE professor_profiles"))
        report = verify.verify_engine(engine)
        assert report["ok"] is False
        assert "professor_entity_type" in report["failures"]
        check = report["checks"]["professor_entity_type"]
        assert check["ok"] is False
        assert check["table_exists"] is False
        assert check["reason"] == "table_missing"
    finally:
        engine.dispose()


def test_verify_engine_flags_obsolete_d012_index(tmp_path):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(
        tmp_path / "obsolete.db",
        active_index=False,
        obsolete_index=True,
    )
    try:
        report = verify.verify_engine(engine)
        assert report["ok"] is False
        assert "d012" in report["failures"]
        obsolete = report["checks"]["d012"]["obsolete_index_absent"]
        assert obsolete["present"] is True
        assert obsolete["ok"] is False
        assert obsolete["index_names_matched"] == [
            "uq_saved_scholarships_user_scholarship"
        ]
    finally:
        engine.dispose()


def test_verify_engine_rejects_non_unique_legacy_index(tmp_path):
    verify = _load_verify_module()
    engine = _create_sqlite_schema(
        tmp_path / "nonunique.db",
        legacy_index_unique=False,
    )
    try:
        report = verify.verify_engine(engine)
        assert report["ok"] is False
        assert "legacy_id_unique_index" in report["failures"]
        assert report["checks"]["legacy_id_unique_index"]["unique"] is False
    finally:
        engine.dispose()


def test_cli_baseline_round_trip_and_row_count_drift(tmp_path, monkeypatch, capsys):
    verify = _load_verify_module()
    db_path = tmp_path / "baseline.db"
    baseline_path = tmp_path / "baseline.json"
    url = _sqlite_url(db_path)
    engine = _create_sqlite_schema(db_path)
    engine.dispose()

    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")

    exit_code = verify.main(
        ["--database-url", url, "--write-baseline", str(baseline_path)]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert url not in captured.out
    assert url not in captured.err
    baseline_payload = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert baseline_payload["tables"]["saved_scholarships"] == 3
    written_report = json.loads(captured.out)
    assert written_report["mode"] == "write-baseline"
    assert written_report["ok"] is True

    exit_code = verify.main(
        ["--database-url", url, "--baseline-json", str(baseline_path)]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert url not in captured.out
    assert url not in captured.err
    report = json.loads(captured.out)
    assert report["ok"] is True
    assert report["checks"]["row_counts"]["baseline_provided"] is True
    assert all(comparison["ok"] for comparison in report["checks"]["row_counts"]["comparisons"])

    with create_engine(url).begin() as conn:
        conn.execute(text("INSERT INTO scholarships (title) VALUES ('New scholarship')"))

    exit_code = verify.main(
        ["--database-url", url, "--baseline-json", str(baseline_path)]
    )
    captured = capsys.readouterr()
    assert exit_code == 1
    assert url not in captured.out
    failure_report = json.loads(captured.out)
    assert failure_report["ok"] is False
    assert "row_counts" in failure_report["failures"]
    comparison = next(
        item
        for item in failure_report["checks"]["row_counts"]["comparisons"]
        if item["table"] == "scholarships"
    )
    assert comparison["reason"] == "row_count_changed"
    assert comparison["current_count"] == comparison["baseline_count"] + 1


def test_cli_missing_database_url_returns_json_error_without_dsn(monkeypatch, capsys):
    verify = _load_verify_module()
    monkeypatch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
    assert verify.main([]) == 2
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["ok"] is False
    assert payload["failures"] == ["configuration_or_execution_error"]
    assert "postgresql://" not in captured.out
    assert "postgresql://" not in captured.err


def test_sanitize_error_redacts_database_urls():
    verify = _load_verify_module()
    sanitized = verify._sanitize_error(
        "connection failed for postgresql://user:secret@example.neon.tech/db?sslmode=require"
    )
    assert "user:secret" not in sanitized
    assert "example.neon.tech" not in sanitized
    assert "<redacted-database-url>" in sanitized


def _require_psql():
    if not shutil.which("psql"):
        pytest.skip("psql not on PATH")


def _admin_url(test_url: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", parts.query, parts.fragment))


def _db_url(test_url: str, dbname: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", parts.query, parts.fragment))


def _psql(url: str, sql: str | None = None, *, script: str | None = None):
    args = ["psql", url, "-v", "ON_ERROR_STOP=1"]
    if script is not None:
        args.extend(["-f", script])
    else:
        args.extend(["-At", "-c", sql])
    return subprocess.run(args, capture_output=True, text=True, check=True)


@pytest.mark.integration
def test_verify_engine_postgresql_contract_when_disposable_pg_configured():
    _require_psql()
    test_url = os.environ.get("TEST_POSTGRESQL_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRESQL_URL not set")

    from app.test_db_safety import (
        validate_disposable_postgres_url,
        verify_disposable_db_identity,
    )
    from sqlalchemy import create_engine

    allow_flag = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port = int(os.environ.get("TEST_POSTGRESQL_EXPECTED_PORT", "5432"))
    validate_disposable_postgres_url(test_url, allow_flag, expected_port)

    app_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    assert not app_url or test_url != app_url

    admin = _admin_url(test_url)
    suffix = uuid.uuid4().hex[:10]
    dbname = f"sz_verify_{suffix}"
    db_url = _db_url(test_url, dbname)
    sqlalchemy_url = db_url
    if sqlalchemy_url.startswith("postgresql://"):
        sqlalchemy_url = "postgresql+psycopg://" + sqlalchemy_url[len("postgresql://") :]
    created = False
    engine = None
    try:
        _psql(admin, f'CREATE DATABASE "{dbname}"')
        created = True
        engine = create_engine(sqlalchemy_url)
        with engine.connect() as conn:
            verify_disposable_db_identity(conn, dbname)
        base_ddl = (
            "CREATE TABLE users (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY)",
            "CREATE TABLE scholarships (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY, title VARCHAR(255) NOT NULL)",
            "CREATE TABLE application_records (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY, scholarship_id INTEGER NOT NULL)",
            "CREATE TABLE professor_outreach_records (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY, scholarship_id INTEGER NOT NULL)",
            "CREATE TABLE saved_scholarships (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY, user_id INTEGER NOT NULL, scholarship_id INTEGER NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE professor_profiles (id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY, canonical_name VARCHAR(255) NOT NULL)",
            "CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship ON saved_scholarships (user_id, scholarship_id)",
        )
        with engine.begin() as conn:
            for statement in base_ddl:
                conn.execute(text(statement))
        _psql(db_url, script=str(MIGRATION_PATH))
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO saved_scholarships "
                    "(user_id, scholarship_id, scholarship_title_snapshot) "
                    "VALUES (1, NULL, 'detached-a'), (1, NULL, 'detached-b'), (1, 10, 'active')"
                )
            )
        verify = _load_verify_module()
        report = verify.verify_engine(engine)
        assert report["ok"] is True, report
        assert report["failures"] == []
        assert report["checks"]["d012"]["duplicate_active_groups"]["group_count"] == 0
        assert report["checks"]["d012"]["active_index"]["partial"] is True
        assert report["checks"]["d012"]["active_index"]["unique"] is True
        assert report["checks"]["professor_entity_type"]["ok"] is True
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            subprocess.run(
                [
                    "psql",
                    admin,
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)',
                ],
                capture_output=True,
                text=True,
            )
