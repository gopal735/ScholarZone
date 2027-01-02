"""Safety regression tests for the closed-deletion schema bootstrap artifacts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, inspect, text

from app.models import DeletedClosedScholarship
from scripts import bootstrap_closed_deletion_schema as bootstrap

REPO = Path(__file__).resolve().parents[2]
MIGRATION = (
    REPO
    / "backend"
    / "migrations"
    / "20270102_deleted_closed_scholarships.sql"
)
WORKFLOW = REPO / ".github" / "workflows" / "production-schema-bootstrap.yml"
REPORT_KEYS = {
    "schema_version",
    "operation",
    "target_table",
    "mode",
    "environment",
    "dialect",
    "table_present_before",
    "table_created",
    "table_present_after",
    "runtime_role",
    "runtime_role_present",
    "grants_applied",
    "grants_would_apply",
    "privileges",
    "status",
    "refusal_reason",
    "error_type",
}


def _migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _sqlite_engine(path: Path):
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE keep_me (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        )
        connection.execute(text("INSERT INTO keep_me (id, value) VALUES (1, 'one')"))
        connection.execute(text("INSERT INTO keep_me (id, value) VALUES (2, 'two')"))
    return engine


def _report(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestMigrationSqlSafety:
    def test_create_table_matches_orm_columns_exactly(self):
        sql = _migration_sql()
        match = re.search(
            r"CREATE TABLE IF NOT EXISTS deleted_closed_scholarships \((.*?)\);",
            sql,
            re.DOTALL,
        )
        assert match is not None
        columns = {}
        for line in match.group(1).splitlines():
            entry = line.strip().rstrip(",")
            if not entry or entry.upper().startswith("PRIMARY KEY"):
                continue
            name, definition = entry.split(None, 1)
            columns[name] = definition
        assert list(columns) == [
            column.name for column in DeletedClosedScholarship.__table__.columns
        ]
        assert columns["id"].upper() == "SERIAL NOT NULL"
        assert columns["deleted_at"].upper() == "TIMESTAMPTZ NOT NULL DEFAULT NOW()"
        for forbidden in (
            "archive",
            "archived_at",
            "content",
            "description",
            "eligibility",
            "benefits",
        ):
            assert forbidden not in columns

    def test_only_target_table_and_orm_indexes_are_created_idempotently(self):
        sql = _migration_sql()
        assert re.findall(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", sql) == [
            "deleted_closed_scholarships"
        ]
        created_indexes = set(
            re.findall(
                r"CREATE INDEX IF NOT EXISTS\s+(\w+)\s+ON\s+(\w+)", sql
            )
        )
        orm_table = DeletedClosedScholarship.__table__
        expected = {(index.name, "deleted_closed_scholarships") for index in orm_table.indexes}
        assert created_indexes == expected
        for keyword in ("ALTER TABLE", "DROP TABLE", "DROP INDEX", "TRUNCATE"):
            assert keyword not in sql

    def test_runtime_grant_is_conditional_on_role_existence(self):
        sql = _migration_sql()
        flat = " ".join(sql.split())
        assert "FROM pg_roles WHERE rolname = 'scholarzone_runtime'" in flat
        assert (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "
            "deleted_closed_scholarships TO scholarzone_runtime"
        ) in flat
        assert "IF EXISTS ( SELECT 1 FROM pg_roles" in flat


class TestBootstrapScriptSafety:
    def test_dry_run_is_default_and_does_not_create_or_alter_tables(
        self, tmp_path, monkeypatch
    ):
        engine = _sqlite_engine(tmp_path / "dry.db")
        report_path = tmp_path / "dry-report.json"
        monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
        monkeypatch.setenv(
            "SCHOLARZONE_DATABASE_URL",
            "postgresql://user:dry-run-secret@db.example.org/neondb",
        )
        try:
            code = bootstrap.main(["--report", str(report_path)], engine=engine)
            assert code == 0
            assert inspect(engine).get_table_names() == ["keep_me"]
            report = _report(report_path)
        finally:
            engine.dispose()
        assert set(report) <= REPORT_KEYS
        assert report["mode"] == "dry-run"
        assert report["status"] == "ok"
        assert report["table_present_before"] is False
        assert report["table_created"] is False
        assert report["table_present_after"] is False
        assert report["grants_applied"] is False
        raw = report_path.read_text(encoding="utf-8")
        assert "dry-run-secret" not in raw
        assert "postgresql://" not in raw

    def test_live_apply_requires_production_environment(self, tmp_path, monkeypatch):
        engine = _sqlite_engine(tmp_path / "env-gate.db")
        report_path = tmp_path / "env-report.json"
        monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
        try:
            code = bootstrap.main(
                [
                    "--apply",
                    "--confirm-production",
                    "--report",
                    str(report_path),
                ],
                engine=engine,
            )
            assert code == 1
            assert "deleted_closed_scholarships" not in inspect(engine).get_table_names()
            report = _report(report_path)
        finally:
            engine.dispose()
        assert report["status"] == "refused"
        assert report["refusal_reason"] == "environment_not_production"

    def test_live_apply_requires_explicit_confirmation(self, tmp_path, monkeypatch):
        engine = _sqlite_engine(tmp_path / "confirm-gate.db")
        report_path = tmp_path / "confirm-report.json"
        monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
        try:
            code = bootstrap.main(
                ["--apply", "--report", str(report_path)], engine=engine
            )
            assert code == 1
            assert "deleted_closed_scholarships" not in inspect(engine).get_table_names()
            report = _report(report_path)
        finally:
            engine.dispose()
        assert report["status"] == "refused"
        assert report["refusal_reason"] == "confirmation_required"

    def test_live_apply_creates_only_target_table_idempotently(
        self, tmp_path, monkeypatch
    ):
        engine = _sqlite_engine(tmp_path / "apply.db")
        first_report_path = tmp_path / "apply-first.json"
        second_report_path = tmp_path / "apply-second.json"
        monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "production")
        try:
            first_code = bootstrap.main(
                [
                    "--apply",
                    "--confirm-production",
                    "--report",
                    str(first_report_path),
                ],
                engine=engine,
            )
            assert first_code == 0
            tables_after_first = set(inspect(engine).get_table_names())
            assert tables_after_first == {"keep_me", "deleted_closed_scholarships"}
            columns = {
                column["name"]: column
                for column in inspect(engine).get_columns("deleted_closed_scholarships")
            }
            assert set(columns) == {
                column.name for column in DeletedClosedScholarship.__table__.columns
            }
            assert columns["deleted_at"]["nullable"] is False
            with engine.connect() as connection:
                assert (
                    connection.execute(text("SELECT COUNT(*) FROM keep_me")).scalar()
                    == 2
                )

            second_code = bootstrap.main(
                [
                    "--apply",
                    "--confirm-production",
                    "--report",
                    str(second_report_path),
                ],
                engine=engine,
            )
            assert second_code == 0
            assert set(inspect(engine).get_table_names()) == tables_after_first
            with engine.connect() as connection:
                assert (
                    connection.execute(text("SELECT COUNT(*) FROM keep_me")).scalar()
                    == 2
                )
        finally:
            engine.dispose()
        first = _report(first_report_path)
        second = _report(second_report_path)
        assert set(first) <= REPORT_KEYS
        assert first["mode"] == "apply"
        assert first["status"] == "ok"
        assert first["table_created"] is True
        assert first["table_present_after"] is True
        assert first["grants_applied"] is False
        assert second["table_created"] is False
        assert second["table_present_before"] is True
        assert second["table_present_after"] is True

    def test_script_has_no_arbitrary_sql_or_destructive_ddl_entrypoint(self):
        source = Path(bootstrap.__file__).read_text(encoding="utf-8")
        assert "--sql" not in source
        assert "DeletedClosedScholarship.__table__.create" in source
        assert "checkfirst=True" in source
        for forbidden in (
            "DROP TABLE",
            "ALTER TABLE",
            "TRUNCATE",
            "DELETE FROM",
            "bulk_save_objects",
        ):
            assert forbidden not in source


class _FakeResult:
    def __init__(self, scalar):
        self._scalar = scalar

    def scalar(self):
        return self._scalar


class _FakeDialect:
    name = "postgresql"


class _FakeConnection:
    dialect = _FakeDialect()

    def __init__(self, role_exists: bool):
        self.role_exists = role_exists
        self.calls: list[tuple[str, dict | None]] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if "pg_roles" in sql:
            return _FakeResult(self.role_exists)
        return None


class TestPostgresRuntimeGrants:
    def test_grant_applies_only_when_role_exists(self):
        connection = _FakeConnection(role_exists=True)
        assert bootstrap._apply_runtime_grants(connection) is True
        statements = [sql for sql, _ in connection.calls]
        assert any("FROM pg_roles" in sql for sql in statements)
        assert any(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "
            "deleted_closed_scholarships TO scholarzone_runtime" in sql
            for sql in statements
        )
        role_queries = [params for sql, params in connection.calls if "pg_roles" in sql]
        assert role_queries == [{"role": "scholarzone_runtime"}]

    def test_grant_skipped_when_role_absent(self):
        connection = _FakeConnection(role_exists=False)
        assert bootstrap._apply_runtime_grants(connection) is False
        statements = [sql for sql, _ in connection.calls]
        assert len(statements) == 1
        assert "pg_roles" in statements[0]


class TestBootstrapWorkflowSafety:
    def _workflow(self) -> tuple[dict, dict]:
        data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        triggers = data.get("on") or data.get(True)
        return data, triggers

    def test_dispatch_only_master_production_environment_and_confirmation(self):
        data, triggers = self._workflow()
        assert set(triggers) == {"workflow_dispatch"}
        inputs = triggers["workflow_dispatch"]["inputs"]
        assert inputs["mode"]["type"] == "choice"
        assert inputs["mode"]["options"] == ["dry-run", "apply"]
        assert inputs["mode"]["default"] == "dry-run"
        assert "confirm_production" in inputs
        assert not any("sql" in name.lower() for name in inputs)
        job = data["jobs"]["bootstrap"]
        assert job["environment"] == "production"
        text = WORKFLOW.read_text(encoding="utf-8")
        assert "refs/heads/master" in text
        assert job["steps"][0]["name"] == "Verify repository and ref"
        assert "refs/heads/master" in str(job["steps"][0]["run"])

    def test_secret_is_passed_via_env_only_and_report_is_sanitized(self):
        data, _ = self._workflow()
        job = data["jobs"]["bootstrap"]
        steps = [step for step in job["steps"] if isinstance(step, dict)]
        for step in steps:
            run = str(step.get("run", ""))
            assert "secrets." not in run
            assert "${{ inputs." not in run
            assert "${{ secrets." not in run
        assert any(
            step.get("env", {}).get("SCHOLARZONE_DATABASE_URL")
            == "${{ secrets.PRODUCTION_MIGRATION_DATABASE_URL }}"
            for step in steps
        )
        assert any(
            "scripts/bootstrap_closed_deletion_schema.py" in str(step.get("run", ""))
            and "--confirm-production" in str(step.get("run", ""))
            for step in steps
        )
        upload = next(
            step
            for step in steps
            if str(step.get("uses", "")).startswith("actions/upload-artifact@")
        )
        assert "closed_deletion_schema_bootstrap_report.json" in str(
            upload.get("with", {}).get("path")
        )
        assert upload["with"]["if-no-files-found"] == "error"
        assert any(
            "report.get(\"status\") != \"ok\"" in str(step.get("run", ""))
            for step in steps
        )
