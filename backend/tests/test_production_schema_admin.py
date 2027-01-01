"""Fingerprint-guard tests for the temporary Production schema admin script.

Most tests exercise fail-closed guards without a database connection. The
execution-method test runs only against a disposable PostgreSQL instance when
``TEST_POSTGRESQL_URL`` and ``SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB=1`` are set.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

REPO = Path(__file__).resolve().parents[2]
ADMIN_SCRIPT = REPO / "backend" / "scripts" / "production_schema_admin.py"

VERIFIED_HOST = "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech"
VERIFIED_DIRECT_HOST = "ep-broad-block-ayrx86zn.c-5.us-east-2.aws.neon.tech"
VERIFIED_DATABASE = "neondb"
UNVERIFIED_HOST = "ep-other-project-123456-pooler.c-5.us-east-2.aws.neon.tech"
PASSWORD = "unit-test-production-admin-secret-7b1f"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "production_schema_admin", ADMIN_SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _url(host: str, database: str, scheme: str = "postgresql") -> str:
    return f"{scheme}://role:{PASSWORD}@{host}:5432/{database}?sslmode=require"


def _run_main(monkeypatch, module, argv, url):
    if url is None:
        monkeypatch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    return module.main(argv)


class TestProductionFingerprintGuard:
    @pytest.mark.parametrize("host", [VERIFIED_HOST, VERIFIED_DIRECT_HOST])
    @pytest.mark.parametrize(
        "scheme", ["postgresql", "postgres", "postgresql+psycopg", "postgresql+psycopg2"]
    )
    def test_verified_fingerprint_is_accepted(self, host, scheme):
        module = _load_module()
        parsed_host, database, port = module.parse_fingerprint(
            _url(host, VERIFIED_DATABASE, scheme)
        )
        assert parsed_host == host
        assert database == VERIFIED_DATABASE
        assert port == 5432

    @pytest.mark.parametrize("host", [VERIFIED_HOST, VERIFIED_DIRECT_HOST])
    @pytest.mark.parametrize("database", ["scholarzone", "neondb_dev", "", "NEOndb"])
    def test_verified_host_with_wrong_database_is_rejected(self, host, database):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, database))
        assert "database" in str(excinfo.value)

    @pytest.mark.parametrize(
        "host",
        [
            UNVERIFIED_HOST,
            "ep-broad-block-ayrx86zn-pooler.c-1.us-east-2.aws.neon.tech",
            "console.neon.tech",
            "neon.tech",
        ],
    )
    def test_unverified_neon_host_is_rejected(self, host):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, VERIFIED_DATABASE))
        assert str(excinfo.value) == "unverified-neon-host"

    @pytest.mark.parametrize(
        "host",
        [
            "localhost",
            "127.0.0.1",
            "10.0.0.5",
            "db.production.example.org",
            "internal-db",
        ],
    )
    def test_unexpected_hosts_are_rejected(self, host):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, VERIFIED_DATABASE))
        assert str(excinfo.value) == "unexpected-host"

    def test_unsupported_scheme_is_rejected(self):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(VERIFIED_HOST, VERIFIED_DATABASE, "mysql"))
        assert str(excinfo.value) == "unsupported-scheme"

    @pytest.mark.parametrize("raw", ["", "   ", None])
    def test_missing_dsn_is_rejected(self, raw):
        module = _load_module()
        with pytest.raises(module.FingerprintError):
            module.parse_fingerprint(raw)

    def test_apply_mode_is_supported_and_fails_closed_without_dsn(self, monkeypatch):
        module = _load_module()
        monkeypatch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
        assert module.main(["--mode", "apply"]) == 2
        assert "apply" in module.SUPPORTED_MODES


class TestApplyModeGuards:
    def test_migration_artifact_hash_matches_reviewed_file(self):
        module = _load_module()
        sql_text, sha256 = module._load_verified_migration_sql()
        assert sha256 == module.MIGRATION_SQL_SHA256
        assert "BEGIN;" in sql_text
        assert "COMMIT;" in sql_text

    def test_tampered_migration_artifact_fails_closed(self, monkeypatch, tmp_path):
        module = _load_module()
        tampered = tmp_path / "tampered.sql"
        tampered.write_text("BEGIN; SELECT 1; COMMIT;", encoding="utf-8")
        monkeypatch.setattr(module, "MIGRATION_SQL", tampered)
        with pytest.raises(module.MigrationArtifactError) as excinfo:
            module._load_verified_migration_sql()
        assert "sha256-mismatch" in str(excinfo.value)

    def test_apply_connection_requires_exact_neon_project_id(self):
        module = _load_module()

        class _Cursor:
            def __init__(self, row):
                self._row = row

            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

            def execute(self, sql):
                self._sql = sql

            def fetchone(self):
                return self._row

        class _Conn:
            def __init__(self, row):
                self._row = row

            def cursor(self):
                return _Cursor(self._row)

        module._verify_apply_connection(
            _Conn(("neondb", "noisy-voice-39538737"))
        )
        for row in (
            ("neondb", "other-project"),
            ("neondb", None),
            ("otherdb", "noisy-voice-39538737"),
        ):
            with pytest.raises(module.ApplyIdentityError):
                module._verify_apply_connection(_Conn(row))

    @pytest.mark.parametrize(
        "neon_project, expected_code",
        [
            ("noisy-voice-39538737", 0),
            ("other-project", 2),
            ("unavailable", 2),
            (None, 2),
        ],
    )
    def test_apply_identity_requires_verified_neon_project(
        self, monkeypatch, neon_project, expected_code
    ):
        module = _load_module()

        class _Conn:
            read_only = False
            autocommit = True

            def rollback(self):
                return None

        facts = {
            "database": "neondb",
            "current_user": "neondb_owner",
            "session_user": "neondb_owner",
            "server_version": "PostgreSQL 18",
            "neon_project_id": neon_project if neon_project is not None else "unavailable",
            "ssl": False,
            "ssl_version": "unavailable",
            "ssl_cipher": "unavailable",
            "role_attributes": None,
            "is_superuser_setting": "off",
            "neon_superuser_member": True,
            "database_privileges": None,
            "scholarships_privileges": None,
        }
        monkeypatch.setattr(module, "_collect_identity", lambda conn: facts)
        assert (
            module._verify_identity_after_connect(
                _Conn(), [], require_neon_project=True
            )
            == expected_code
        )

    @staticmethod
    def _prereq_state(
        table_count=31,
        total_rows=5127,
        scholarships=339,
        missing_tables=None,
        feature_tables=None,
    ):
        return {
            "table_count": table_count,
            "total_rows": total_rows,
            "scholarships_rows": scholarships,
            "key_objects": {
                "required_tables_missing": missing_tables or [],
                "feature_tables_present": feature_tables or [],
            },
        }

    def test_preflight_accepts_expected_baseline(self):
        module = _load_module()
        assert module._preflight_problems(self._prereq_state()) == []

    def test_preflight_rejects_unexpected_counts_and_objects(self):
        module = _load_module()
        problems = module._preflight_problems(
            self._prereq_state(
                table_count=30,
                total_rows=5000,
                scholarships=333,
                missing_tables=["users"],
                feature_tables=["study_plans"],
            )
        )
        assert any("table-count" in p for p in problems)
        assert any("total-rows" in p for p in problems)
        assert any("scholarships-rows" in p for p in problems)
        assert any("required-table-missing=users" in p for p in problems)
        assert any("feature-table-already-present=study_plans" in p for p in problems)


class TestProductionAdminCliFailClosed:
    @staticmethod
    def _run(env_url: str | None, mode: str = "inspect"):
        env = os.environ.copy()
        for key in (
            "SCHOLARZONE_DATABASE_URL",
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER",
            "SCHOLARZONE_EXPECTED_DB_HOST",
            "SCHOLARZONE_ENVIRONMENT",
        ):
            env.pop(key, None)
        if env_url is not None:
            env["SCHOLARZONE_DATABASE_URL"] = env_url
        return subprocess.run(
            [sys.executable, str(ADMIN_SCRIPT), "--mode", mode],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_missing_secret_fails_closed_without_credentials(self):
        result = self._run(None)
        assert result.returncode == 2
        assert "fingerprint_guard: failed" in result.stdout
        assert "SCHOLARZONE_DATABASE_URL is not set" in result.stderr

    @pytest.mark.parametrize(
        "url",
        [
            _url(UNVERIFIED_HOST, VERIFIED_DATABASE),
            _url(VERIFIED_HOST, "otherdb"),
            _url("localhost", VERIFIED_DATABASE),
        ],
    )
    @pytest.mark.parametrize("mode", ["inspect", "dry-run", "apply"])
    def test_rejected_fingerprint_never_leaks_credentials(self, url, mode):
        result = self._run(url, mode)
        assert result.returncode == 2
        assert "fingerprint_guard: failed" in result.stdout
        combined = result.stdout + result.stderr
        assert PASSWORD not in combined
        assert url not in combined
        assert "role:" not in combined


class TestDryRunChildEnvironment:
    def test_build_dry_run_env_sets_gates_without_mutating_base(self):
        module = _load_module()
        base = {
            "SCHOLARZONE_DATABASE_URL": _url(VERIFIED_HOST, VERIFIED_DATABASE),
            "UNRELATED": "value",
        }
        snapshot = dict(base)
        child = module.build_dry_run_env(base, VERIFIED_HOST)
        assert child is not base
        assert base == snapshot
        assert child["SCHOLARZONE_EXPECTED_DB_IDENTIFIER"] == VERIFIED_DATABASE
        assert child["SCHOLARZONE_EXPECTED_DB_HOST"] == VERIFIED_HOST
        assert child["SCHOLARZONE_ENVIRONMENT"] == "production"
        assert child["UNRELATED"] == "value"

    def test_build_dry_run_env_keeps_dsn_unchanged(self):
        module = _load_module()
        url = _url(VERIFIED_HOST, VERIFIED_DATABASE)
        child = module.build_dry_run_env({"SCHOLARZONE_DATABASE_URL": url}, VERIFIED_HOST)
        assert child["SCHOLARZONE_DATABASE_URL"] == url


def _replace_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/" + name, parts.query, parts.fragment))


def _create_minimal_postgres_schema(db_url: str, *, duplicates: bool = False) -> None:
    import psycopg

    conn = psycopg.connect(db_url, autocommit=True)
    try:
        conn.execute(
            """
            CREATE TABLE users (id INTEGER PRIMARY KEY);
            CREATE TABLE scholarships (
                id INTEGER PRIMARY KEY,
                title VARCHAR(255) NOT NULL
            );
            CREATE TABLE saved_scholarships (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                scholarship_id INTEGER NOT NULL REFERENCES scholarships(id)
            );
            CREATE UNIQUE INDEX uq_saved_scholarships_user_scholarship
                ON saved_scholarships (user_id, scholarship_id);
            CREATE TABLE application_records (
                id SERIAL PRIMARY KEY,
                user_id INTEGER,
                scholarship_id INTEGER NOT NULL
            );
            CREATE TABLE professor_outreach_records (
                id SERIAL PRIMARY KEY,
                user_id INTEGER,
                scholarship_id INTEGER NOT NULL
            );
            CREATE TABLE professor_profiles (id SERIAL PRIMARY KEY);
            INSERT INTO users (id) VALUES (1);
            INSERT INTO scholarships (id, title) VALUES (1, 'sample');
            INSERT INTO saved_scholarships (user_id, scholarship_id) VALUES (1, 1);
            """
        )
        if duplicates:
            conn.execute("DROP INDEX uq_saved_scholarships_user_scholarship")
            conn.execute(
                "INSERT INTO saved_scholarships (user_id, scholarship_id) VALUES (1, 1)"
            )
    finally:
        conn.close()


@pytest.mark.skipif(
    not (
        os.environ.get("TEST_POSTGRESQL_URL")
        and os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB") == "1"
    ),
    reason="disposable PostgreSQL TEST_POSTGRESQL_URL not enabled",
)
class TestApplyExecutionDisposablePostgresql:
    def test_exact_migration_applies_in_single_transaction(self):
        import psycopg

        module = _load_module()
        base_url = os.environ["TEST_POSTGRESQL_URL"]
        admin = psycopg.connect(base_url, autocommit=True)
        db_name = f"sz_apply_admin_{uuid.uuid4().hex[:10]}"
        try:
            admin.execute(f'CREATE DATABASE "{db_name}"')
            db_url = _replace_database(base_url, db_name)
            _create_minimal_postgres_schema(db_url)
            sql_text, _ = module._load_verified_migration_sql()
            conn = psycopg.connect(db_url, autocommit=True)
            try:
                module._execute_migration_on_connection(conn, sql_text)
            finally:
                conn.close()

            check = psycopg.connect(db_url, autocommit=True)
            try:
                tables = {
                    row[0]
                    for row in check.execute(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public'"
                    ).fetchall()
                }
                assert set(module.FEATURE_TABLES) <= tables
                columns = {
                    row[0]
                    for row in check.execute(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name = 'scholarships'"
                    ).fetchall()
                }
                assert set(module.SCHOLARSHIP_REQUIRED_COLUMNS) <= columns
                saved_indexes = {
                    row[0]
                    for row in check.execute(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public' AND tablename = 'saved_scholarships'"
                    ).fetchall()
                }
                assert module.ACTIVE_SAVED_INDEX in saved_indexes
                assert module.OBSOLETE_SAVED_INDEX not in saved_indexes
                legacy_indexes = {
                    row[0]
                    for row in check.execute(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = 'public' AND tablename = 'scholarships'"
                    ).fetchall()
                }
                assert module.LEGACY_ID_INDEX in legacy_indexes
            finally:
                check.close()
        finally:
            try:
                admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
            finally:
                admin.close()

    def test_sql_error_rolls_back_all_ddl(self):
        import psycopg

        module = _load_module()
        base_url = os.environ["TEST_POSTGRESQL_URL"]
        admin = psycopg.connect(base_url, autocommit=True)
        db_name = f"sz_apply_rollback_{uuid.uuid4().hex[:10]}"
        try:
            admin.execute(f'CREATE DATABASE "{db_name}"')
            db_url = _replace_database(base_url, db_name)
            conn = psycopg.connect(db_url, autocommit=True)
            try:
                with pytest.raises(Exception):
                    module._execute_migration_on_connection(
                        conn,
                        "BEGIN; CREATE TABLE rollback_probe (id int); "
                        "SELECT 1 / 0; COMMIT;",
                    )
            finally:
                conn.close()
            check = psycopg.connect(db_url, autocommit=True)
            try:
                row = check.execute(
                    "SELECT to_regclass('public.rollback_probe')"
                ).fetchone()
                assert row[0] is None
            finally:
                check.close()
        finally:
            try:
                admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
            finally:
                admin.close()

    def test_duplicate_shortlist_fails_closed_and_preserves_rows(self):
        import psycopg

        module = _load_module()
        base_url = os.environ["TEST_POSTGRESQL_URL"]
        admin = psycopg.connect(base_url, autocommit=True)
        db_name = f"sz_apply_dup_{uuid.uuid4().hex[:10]}"
        try:
            admin.execute(f'CREATE DATABASE "{db_name}"')
            db_url = _replace_database(base_url, db_name)
            _create_minimal_postgres_schema(db_url, duplicates=True)
            sql_text, _ = module._load_verified_migration_sql()
            conn = psycopg.connect(db_url, autocommit=True)
            try:
                with pytest.raises(Exception) as excinfo:
                    module._execute_migration_on_connection(conn, sql_text)
                assert "D-012 MIGRATION BLOCKED" in str(excinfo.value)
            finally:
                conn.close()
            check = psycopg.connect(db_url, autocommit=True)
            try:
                tables = {
                    row[0]
                    for row in check.execute(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public'"
                    ).fetchall()
                }
                assert not (set(module.FEATURE_TABLES) & tables)
                count = check.execute(
                    "SELECT COUNT(*) FROM saved_scholarships"
                ).fetchone()[0]
                assert count == 2
            finally:
                check.close()
        finally:
            try:
                admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
            finally:
                admin.close()
