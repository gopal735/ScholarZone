#!/usr/bin/env python3
"""Temporary Production schema admin bridge for ScholarZone.

Executed through the existing ``db-state-check`` workflow bridge so it can reuse
the repository-level ``SCHOLARZONE_DATABASE_URL`` secret without creating any
new secrets. Three modes are supported:

* ``--mode inspect``: read-only identity/role/SSL/privilege inventory.
* ``--mode dry-run``: runs ``migrate_schema.py --dry-run --report`` in a child
  process whose environment carries the verified Production identity gates.
* ``--mode apply``: owner-authorized single-transaction apply of the exact
  fingerprint-verified ``20261229_schema_reconciliation_production.sql`` file
  after a read-only baseline preflight, followed by post-migration verification.

All modes fail closed before connecting unless the DSN targets the exact
verified Production Neon endpoint pair with database ``neondb``; after
connecting they also fail closed when the ``neon.project_id`` server setting
does not match the verified Production project. Apply mode additionally
requires the exact migration file SHA-256 and expected baseline metrics. The
DSN, username, and password are never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

BACKEND_DIR = Path(__file__).resolve().parent.parent
MIGRATE_SCHEMA = BACKEND_DIR / "migrate_schema.py"
MIGRATION_SQL = (
    BACKEND_DIR
    / "migrations"
    / "20261229_schema_reconciliation_production.sql"
)
POST_MIGRATION_VERIFY = BACKEND_DIR / "scripts" / "post_migration_verify.py"

STATEMENT_TIMEOUT_MS = 5000
CONNECT_TIMEOUT_SECONDS = 10

VERIFIED_PRODUCTION_NEON_PROJECT = "noisy-voice-39538737"
VERIFIED_PRODUCTION_DATABASE = "neondb"
VERIFIED_PRODUCTION_NEON_HOSTS = frozenset(
    {
        "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech",
        "ep-broad-block-ayrx86zn.c-5.us-east-2.aws.neon.tech",
    }
)
ALLOWED_SCHEMES = frozenset({"postgres", "postgresql"})
SUPPORTED_MODES = ("inspect", "dry-run", "apply")

MIGRATION_SQL_SHA256 = (
    "dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d"
)
EXPECTED_PRE_TABLE_COUNT = 31
EXPECTED_POST_TABLE_COUNT = 37
EXPECTED_PRE_TOTAL_ROWS = 5127
EXPECTED_SCHOLARSHIPS_ROWS = 339

REQUIRED_PRE_TABLES = (
    "users",
    "scholarships",
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
    "professor_profiles",
)
FEATURE_TABLES = (
    "study_plans",
    "study_plan_tasks",
    "mentor_conversations",
    "mentor_messages",
    "official_contacts",
    "scholarship_supervisor_applicability",
)
SCHOLARSHIP_REQUIRED_COLUMNS = (
    "legacy_id",
    "departments",
    "eligible_fields",
    "eligible_programmes",
    "academic_provenance",
    "funding_details",
)
BASELINE_VERIFY_TABLES = (
    "scholarships",
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
)
OBSOLETE_SAVED_INDEX = "uq_saved_scholarships_user_scholarship"
ACTIVE_SAVED_INDEX = "uq_saved_scholarships_user_scholarship_active"
LEGACY_ID_INDEX = "uq_scholarships_legacy_id"


class FingerprintError(RuntimeError):
    """The connection target does not match the verified Production fingerprint."""


class MigrationArtifactError(RuntimeError):
    """The exact reviewed migration SQL artifact could not be verified."""


class ApplyIdentityError(RuntimeError):
    """The live apply connection does not match the verified Production identity."""


def _normalize_dsn(raw_dsn: str) -> str:
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://"):
        if raw_dsn.startswith(prefix):
            return "postgresql://" + raw_dsn[len(prefix) :]
    return raw_dsn


def _disallowed_fingerprint_reason(host: str, database: str, scheme: str) -> str | None:
    if scheme.lower() not in ALLOWED_SCHEMES:
        return "unsupported-scheme"
    normalized_host = host.strip().rstrip(".").lower()
    if not normalized_host:
        return "missing-host"
    if normalized_host not in VERIFIED_PRODUCTION_NEON_HOSTS:
        if normalized_host == "neon.tech" or normalized_host.endswith(".neon.tech"):
            return "unverified-neon-host"
        return "unexpected-host"
    if database != VERIFIED_PRODUCTION_DATABASE:
        return "unverified-neon-database"
    return None


def parse_fingerprint(raw_dsn: str) -> tuple[str, str, int]:
    """Return (host, database, port) after validating the Production fingerprint.

    Raises FingerprintError with a sanitized reason when the DSN is missing,
    malformed, or targets anything other than the verified Production endpoint.
    """
    if not raw_dsn or not raw_dsn.strip():
        raise FingerprintError("SCHOLARZONE_DATABASE_URL is not set")
    dsn = _normalize_dsn(raw_dsn.strip())
    try:
        parsed = urlsplit(dsn)
    except ValueError:
        raise FingerprintError("invalid-database-url") from None
    host = parsed.hostname or ""
    database = unquote(parsed.path.lstrip("/"))
    scheme = (parsed.scheme or "").lower()
    reason = _disallowed_fingerprint_reason(host, database, scheme)
    if reason:
        raise FingerprintError(reason)
    return host.rstrip(".").lower(), database, parsed.port or 5432


def _redact(value: object, secrets: list[str]) -> str:
    text = "" if value is None else str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    text = re.sub(
        r"(?i)postgres(?:ql)?(?:\+[a-z0-9_]+)?://\S+",
        "***",
        text,
    )
    return " ".join(text.split())


def _redact_preserving_layout(value: object, secrets: list[str]) -> str:
    text = "" if value is None else str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return re.sub(
        r"(?i)postgres(?:ql)?(?:\+[a-z0-9_]+)?://\S+",
        "***",
        text,
    )


def _sanitized_error(exc: BaseException, secrets: list[str]) -> str:
    diag = getattr(exc, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag is not None else None
    sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
    detail = primary or str(exc)
    prefix = type(exc).__name__
    if sqlstate:
        prefix += f" (SQLSTATE {sqlstate})"
    return f"{prefix}: {_redact(detail, secrets)}"


def _secrets_from_dsn(raw_dsn: str) -> list[str]:
    dsn = _normalize_dsn(raw_dsn.strip())
    parsed = urlsplit(dsn)
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    return [
        raw_dsn,
        raw_dsn.strip(),
        dsn,
        parsed.username or "",
        parsed.password or "",
        username,
        password,
    ]


def _secret_values(raw_dsn: str) -> list[str]:
    return [value for value in _secrets_from_dsn(raw_dsn) if value]


def _optional_row(cur, sql: str):
    try:
        cur.execute("SAVEPOINT admin_optional")
        cur.execute(sql)
        row = cur.fetchone()
        cur.execute("RELEASE SAVEPOINT admin_optional")
        return row
    except Exception:
        try:
            cur.execute("ROLLBACK TO SAVEPOINT admin_optional")
            cur.execute("RELEASE SAVEPOINT admin_optional")
        except Exception:
            pass
        return None


def build_dry_run_env(base_env: dict[str, str], host: str) -> dict[str, str]:
    """Return a child environment with explicit Production identity gates."""
    child_env = dict(base_env)
    child_env["SCHOLARZONE_EXPECTED_DB_IDENTIFIER"] = VERIFIED_PRODUCTION_DATABASE
    child_env["SCHOLARZONE_EXPECTED_DB_HOST"] = host
    child_env["SCHOLARZONE_ENVIRONMENT"] = "production"
    return child_env


def _connect(raw_dsn: str, *, autocommit: bool = False):
    import psycopg

    return psycopg.connect(
        _normalize_dsn(raw_dsn.strip()),
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        application_name="production_schema_admin",
        autocommit=autocommit,
    )


def _collect_identity(conn) -> dict[str, object]:
    facts: dict[str, object] = {}
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'")

        cur.execute(
            "SELECT current_database(), current_user, session_user, version()"
        )
        row = cur.fetchone()
        facts["database"] = row[0]
        facts["current_user"] = row[1]
        facts["session_user"] = row[2]
        facts["server_version"] = row[3]

        neon_row = _optional_row(cur, "SELECT current_setting('neon.project_id', true)")
        neon_project = neon_row[0] if neon_row else None
        facts["neon_project_id"] = neon_project or "unavailable"

        ssl_row = _optional_row(
            cur,
            "SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()",
        )
        if ssl_row:
            facts["ssl"] = bool(ssl_row[0])
            facts["ssl_version"] = ssl_row[1] or "unavailable"
            facts["ssl_cipher"] = ssl_row[2] or "unavailable"
        else:
            facts["ssl"] = None
            facts["ssl_version"] = "unavailable"
            facts["ssl_cipher"] = "unavailable"

        role_row = _optional_row(
            cur,
            "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, "
            "rolcanlogin, rolbypassrls FROM pg_roles WHERE rolname = current_user",
        )
        if role_row:
            facts["role_attributes"] = {
                "superuser": bool(role_row[0]),
                "inherit": bool(role_row[1]),
                "createrole": bool(role_row[2]),
                "createdb": bool(role_row[3]),
                "canlogin": bool(role_row[4]),
                "bypassrls": bool(role_row[5]),
            }
        else:
            facts["role_attributes"] = None

        superuser_row = _optional_row(cur, "SELECT current_setting('is_superuser', true)")
        facts["is_superuser_setting"] = (
            superuser_row[0] if superuser_row and superuser_row[0] else "unavailable"
        )

        admin_row = _optional_row(
            cur,
            "SELECT pg_has_role(current_user, 'neon_superuser', 'MEMBER')",
        )
        facts["neon_superuser_member"] = bool(admin_row[0]) if admin_row else "unavailable"

        privilege_row = _optional_row(
            cur,
            "SELECT "
            "has_database_privilege(current_user, current_database(), 'CREATE'), "
            "has_database_privilege(current_user, current_database(), 'CONNECT'), "
            "has_schema_privilege(current_user, 'public', 'CREATE'), "
            "has_schema_privilege(current_user, 'public', 'USAGE')",
        )
        if privilege_row:
            facts["database_privileges"] = {
                "create": bool(privilege_row[0]),
                "connect": bool(privilege_row[1]),
                "public_schema_create": bool(privilege_row[2]),
                "public_schema_usage": bool(privilege_row[3]),
            }
        else:
            facts["database_privileges"] = None

        table_privilege_row = _optional_row(
            cur,
            "SELECT "
            "has_table_privilege(current_user, 'public.scholarships', 'SELECT'), "
            "has_table_privilege(current_user, 'public.scholarships', 'INSERT'), "
            "has_table_privilege(current_user, 'public.scholarships', 'UPDATE'), "
            "has_table_privilege(current_user, 'public.scholarships', 'DELETE')",
        )
        if table_privilege_row:
            facts["scholarships_privileges"] = {
                "select": bool(table_privilege_row[0]),
                "insert": bool(table_privilege_row[1]),
                "update": bool(table_privilege_row[2]),
                "delete": bool(table_privilege_row[3]),
            }
        else:
            facts["scholarships_privileges"] = None

    return facts


def _verify_identity_after_connect(
    conn,
    secrets: list[str] | None = None,
    *,
    require_neon_project: bool = False,
) -> int:
    """Run the shared read-only identity collection and fail-closed checks.

    Returns process exit code: 0 when identity is acceptable, 2 when fail-closed.
    """
    secrets = secrets or []
    try:
        conn.read_only = True
        conn.autocommit = False
        facts = _collect_identity(conn)
        conn.rollback()
    except Exception as exc:  # noqa: BLE001 - sanitized below
        print(f"QUERY_ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
        return 1

    print(f"database: {facts['database']}")
    print(f"current_user: {facts['current_user']}")
    print(f"session_user: {facts['session_user']}")
    print(f"server_version: {facts['server_version']}")
    print(f"neon_project_id: {facts['neon_project_id']}")
    print(f"ssl: {facts['ssl']}")
    print(f"ssl_version: {facts['ssl_version']}")
    print(f"ssl_cipher: {facts['ssl_cipher']}")
    role_attributes = facts.get("role_attributes")
    if role_attributes:
        print(
            "role_attributes: "
            + ", ".join(f"{key}={value}" for key, value in role_attributes.items())
        )
    else:
        print("role_attributes: unavailable")
    print(f"is_superuser_setting: {facts['is_superuser_setting']}")
    print(f"neon_superuser_member: {facts['neon_superuser_member']}")
    privileges = facts.get("database_privileges")
    if privileges:
        print(
            "database_privileges: "
            + ", ".join(f"{key}={value}" for key, value in privileges.items())
        )
    else:
        print("database_privileges: unavailable")
    table_privileges = facts.get("scholarships_privileges")
    if table_privileges:
        print(
            "scholarships_privileges: "
            + ", ".join(f"{key}={value}" for key, value in table_privileges.items())
        )
    else:
        print("scholarships_privileges: unavailable")

    neon_project = facts.get("neon_project_id")
    if require_neon_project:
        if neon_project != VERIFIED_PRODUCTION_NEON_PROJECT:
            print(
                "FAIL_CLOSED: Neon project id is missing or does not match verified Production project"
            )
            return 2
    elif neon_project and neon_project != "unavailable":
        if neon_project != VERIFIED_PRODUCTION_NEON_PROJECT:
            print("FAIL_CLOSED: connected Neon project does not match verified Production project")
            return 2
    # SSL state is reported for evidence only: with the Neon pooler, TLS is
    # terminated at the pooler and pg_stat_ssl reflects the pooler->compute leg.
    return 0


def _verify_apply_connection(
    conn,
    *,
    expected_database: str = VERIFIED_PRODUCTION_DATABASE,
    expected_neon_project: str = VERIFIED_PRODUCTION_NEON_PROJECT,
) -> None:
    """Fail-closed identity check for the autocommit apply connection."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT current_database(), current_setting('neon.project_id', true)"
        )
        row = cur.fetchone()
    database = row[0] if row else None
    neon_project = row[1] if row else None
    if database != expected_database:
        raise ApplyIdentityError("current-database-mismatch")
    if neon_project != expected_neon_project:
        raise ApplyIdentityError("neon-project-mismatch")


def inspect_mode(raw_dsn: str, host: str, database: str, port: int) -> int:
    secrets = _secret_values(raw_dsn)
    print("=== PRODUCTION SCHEMA INSPECT (READ-ONLY) ===")
    print(f"connection_host: {host}")
    print(f"connection_port: {port}")
    print(f"connection_database: {database}")
    print("fingerprint_guard: passed")

    try:
        conn = _connect(raw_dsn)
    except Exception as exc:  # noqa: BLE001 - sanitized below
        print(f"CONNECTION_ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
        print("inspect_result: failed")
        return 1

    print("connection: success")
    try:
        result = _verify_identity_after_connect(conn, secrets)
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()

    if result != 0:
        print("inspect_result: failed")
        return result
    print("inspected: read-only transaction rolled back; no writes performed")
    print("inspect_result: success")
    return 0


def dry_run_mode(raw_dsn: str, host: str, database: str, port: int) -> int:
    secrets = _secret_values(raw_dsn)
    print("=== PRODUCTION SCHEMA DRY-RUN (READ-ONLY) ===")
    print(f"connection_host: {host}")
    print(f"connection_port: {port}")
    print(f"connection_database: {database}")
    print("fingerprint_guard: passed")

    try:
        conn = _connect(raw_dsn)
    except Exception as exc:  # noqa: BLE001 - sanitized below
        print(f"CONNECTION_ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
        print("dry_run_result: failed")
        return 1
    try:
        verify_result = _verify_identity_after_connect(conn, secrets)
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()
    if verify_result != 0:
        print("dry_run_result: failed")
        return verify_result

    child_env = build_dry_run_env(os.environ, host)
    print(
        "child_env_gates: "
        f"SCHOLARZONE_EXPECTED_DB_IDENTIFIER={child_env['SCHOLARZONE_EXPECTED_DB_IDENTIFIER']}, "
        f"SCHOLARZONE_EXPECTED_DB_HOST={child_env['SCHOLARZONE_EXPECTED_DB_HOST']}, "
        f"SCHOLARZONE_ENVIRONMENT={child_env['SCHOLARZONE_ENVIRONMENT']}"
    )
    print("running: migrate_schema.py --dry-run --report")
    completed = subprocess.run(
        [sys.executable, str(MIGRATE_SCHEMA), "--dry-run", "--report"],
        cwd=str(BACKEND_DIR),
        env=child_env,
        capture_output=True,
        text=True,
    )
    sanitized_stdout = _redact_preserving_layout(completed.stdout, secrets)
    sanitized_stderr = _redact_preserving_layout(completed.stderr, secrets)
    if completed.stdout.strip():
        print("--- migrate_schema.py stdout (sanitized) ---")
        print(sanitized_stdout)
    if completed.stderr.strip():
        print("--- migrate_schema.py stderr (sanitized) ---", file=sys.stderr)
        print(sanitized_stderr, file=sys.stderr)

    print(f"child_exit_code: {completed.returncode}")
    if completed.returncode == 0:
        print("dry_run_result: success")
    else:
        print("dry_run_result: failed")
    return completed.returncode


def _load_verified_migration_sql() -> tuple[str, str]:
    try:
        data = MIGRATION_SQL.read_bytes()
    except OSError:
        raise MigrationArtifactError("migration-sql-missing") from None
    sha256 = hashlib.sha256(data).hexdigest()
    if sha256 != MIGRATION_SQL_SHA256:
        raise MigrationArtifactError("migration-sql-sha256-mismatch")
    try:
        return data.decode("utf-8"), sha256
    except UnicodeDecodeError:
        raise MigrationArtifactError("migration-sql-invalid-encoding") from None


def _collect_schema_state(conn) -> dict[str, object]:
    from psycopg import sql as psycopg_sql

    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '15000ms'")
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
            "ORDER BY table_name"
        )
        tables = [row[0] for row in cur.fetchall()]
        counts: dict[str, int] = {}
        for table in tables:
            cur.execute(
                psycopg_sql.SQL("SELECT COUNT(*) FROM {}.{}").format(
                    psycopg_sql.Identifier("public"),
                    psycopg_sql.Identifier(table),
                )
            )
            counts[table] = int(cur.fetchone()[0])

        cur.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name IN "
            "('scholarships', 'professor_profiles', 'saved_scholarships')"
        )
        columns: dict[str, set[str]] = {
            "scholarships": set(),
            "professor_profiles": set(),
            "saved_scholarships": set(),
        }
        for table_name, column_name in cur.fetchall():
            columns.setdefault(table_name, set()).add(column_name)

        cur.execute(
            "SELECT tablename, indexname FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename IN "
            "('scholarships', 'saved_scholarships')"
        )
        indexes: dict[str, set[str]] = {"scholarships": set(), "saved_scholarships": set()}
        for table_name, index_name in cur.fetchall():
            indexes.setdefault(table_name, set()).add(index_name)

    table_set = set(tables)
    scholarship_columns = columns["scholarships"]
    missing_columns = [
        column
        for column in SCHOLARSHIP_REQUIRED_COLUMNS
        if column not in scholarship_columns
    ]
    feature_tables_present = [table for table in FEATURE_TABLES if table in table_set]
    required_missing = [table for table in REQUIRED_PRE_TABLES if table not in table_set]
    key_objects = {
        "required_tables_present": {
            table: table in table_set for table in REQUIRED_PRE_TABLES
        },
        "required_tables_missing": required_missing,
        "feature_tables_present": feature_tables_present,
        "scholarship_columns_present": [
            column
            for column in SCHOLARSHIP_REQUIRED_COLUMNS
            if column in scholarship_columns
        ],
        "scholarship_columns_missing": missing_columns,
        "professor_entity_type_present": (
            "entity_type" in columns["professor_profiles"]
        ),
        "scholarship_title_snapshot_present": (
            "scholarship_title_snapshot" in columns["saved_scholarships"]
        ),
        "legacy_id_unique_index_present": (
            LEGACY_ID_INDEX in indexes["scholarships"]
        ),
        "active_saved_shortlist_unique_index_present": (
            ACTIVE_SAVED_INDEX in indexes["saved_scholarships"]
        ),
        "obsolete_saved_shortlist_unique_index_present": (
            OBSOLETE_SAVED_INDEX in indexes["saved_scholarships"]
        ),
    }
    return {
        "tables": tables,
        "counts": counts,
        "table_count": len(tables),
        "total_rows": sum(counts.values()),
        "scholarships_rows": counts.get("scholarships", 0),
        "key_objects": key_objects,
    }


def _print_schema_state(label: str, state: dict[str, object]) -> None:
    print(f"{label}_table_count: {state['table_count']}")
    print(f"{label}_total_rows: {state['total_rows']}")
    print(f"{label}_scholarships_rows: {state['scholarships_rows']}")
    print(
        f"{label}_baseline_row_counts: "
        + json.dumps(state["counts"], sort_keys=True)
    )
    print(
        f"{label}_key_objects: "
        + json.dumps(state["key_objects"], sort_keys=True)
    )


def _preflight_problems(state: dict[str, object]) -> list[str]:
    problems: list[str] = []
    if state["table_count"] != EXPECTED_PRE_TABLE_COUNT:
        problems.append(
            f"table-count={state['table_count']} expected={EXPECTED_PRE_TABLE_COUNT}"
        )
    if state["total_rows"] != EXPECTED_PRE_TOTAL_ROWS:
        problems.append(
            f"total-rows={state['total_rows']} expected={EXPECTED_PRE_TOTAL_ROWS}"
        )
    if state["scholarships_rows"] != EXPECTED_SCHOLARSHIPS_ROWS:
        problems.append(
            "scholarships-rows="
            f"{state['scholarships_rows']} expected={EXPECTED_SCHOLARSHIPS_ROWS}"
        )
    key_objects = state["key_objects"]
    for table in key_objects["required_tables_missing"]:
        problems.append(f"required-table-missing={table}")
    for table in key_objects["feature_tables_present"]:
        problems.append(f"feature-table-already-present={table}")
    return problems


def _post_apply_problems(
    pre_state: dict[str, object], post_state: dict[str, object]
) -> list[str]:
    problems: list[str] = []
    if post_state["table_count"] != EXPECTED_POST_TABLE_COUNT:
        problems.append(
            f"table-count={post_state['table_count']} expected={EXPECTED_POST_TABLE_COUNT}"
        )
    if post_state["total_rows"] != pre_state["total_rows"]:
        problems.append(
            f"total-rows={post_state['total_rows']} baseline={pre_state['total_rows']}"
        )
    if post_state["scholarships_rows"] != pre_state["scholarships_rows"]:
        problems.append(
            "scholarships-rows="
            f"{post_state['scholarships_rows']} baseline={pre_state['scholarships_rows']}"
        )
    pre_counts = pre_state["counts"]
    post_counts = post_state["counts"]
    for table, baseline_count in sorted(pre_counts.items()):
        current_count = post_counts.get(table)
        if current_count is None:
            problems.append(f"pre-existing-table-missing={table}")
        elif current_count != baseline_count:
            problems.append(
                f"row-count-changed={table}:{baseline_count}->{current_count}"
            )
    for table in FEATURE_TABLES:
        if table not in post_counts:
            problems.append(f"feature-table-missing={table}")
        elif post_counts[table] != 0:
            problems.append(f"feature-table-non-empty={table}:{post_counts[table]}")
    key_objects = post_state["key_objects"]
    for column in key_objects["scholarship_columns_missing"]:
        problems.append(f"scholarship-column-missing={column}")
    if not key_objects["professor_entity_type_present"]:
        problems.append("professor-entity-type-missing")
    if not key_objects["scholarship_title_snapshot_present"]:
        problems.append("scholarship-title-snapshot-missing")
    if not key_objects["legacy_id_unique_index_present"]:
        problems.append("legacy-id-unique-index-missing")
    if not key_objects["active_saved_shortlist_unique_index_present"]:
        problems.append("active-saved-shortlist-index-missing")
    if key_objects["obsolete_saved_shortlist_unique_index_present"]:
        problems.append("obsolete-saved-shortlist-index-present")
    return problems


def _execute_migration_on_connection(conn, sql_text: str) -> None:
    """Execute the exact SQL file using psycopg simple protocol/autocommit.

    The SQL file carries its own BEGIN/COMMIT, so the whole artifact runs in a
    single server-side transaction. Any error aborts and propagates.
    """
    try:
        with conn.cursor() as cur:
            cur.execute(sql_text)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise


def _execute_migration_sql(raw_dsn: str, sql_text: str) -> None:
    conn = _connect(raw_dsn, autocommit=True)
    try:
        _verify_apply_connection(conn)
        _execute_migration_on_connection(conn, sql_text)
    finally:
        conn.close()


def _read_schema_state(raw_dsn: str, secrets: list[str]) -> dict[str, object]:
    conn = _connect(raw_dsn)
    try:
        conn.read_only = True
        conn.autocommit = False
        state = _collect_schema_state(conn)
        conn.rollback()
        return state
    finally:
        conn.close()


def _write_baseline_file(pre_state: dict[str, object]) -> tuple[Path, dict[str, int]]:
    counts = pre_state["counts"]
    tables = {
        table: counts[table]
        for table in BASELINE_VERIFY_TABLES
        if table in counts
    }
    descriptor, raw_path = tempfile.mkstemp(
        prefix="scholarzone_pre_migration_baseline_", suffix=".json"
    )
    path = Path(raw_path)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump({"tables": tables}, handle, indent=2, sort_keys=True)
    return path, tables


def _run_post_migration_verify(
    raw_dsn: str,
    host: str,
    baseline_path: Path,
    secrets: list[str],
) -> int:
    child_env = build_dry_run_env(os.environ, host)
    print("running: post_migration_verify.py --baseline-json <temp-baseline>")
    completed = subprocess.run(
        [
            sys.executable,
            str(POST_MIGRATION_VERIFY),
            "--baseline-json",
            str(baseline_path),
        ],
        cwd=str(BACKEND_DIR),
        env=child_env,
        capture_output=True,
        text=True,
    )
    sanitized_stdout = _redact_preserving_layout(completed.stdout, secrets)
    sanitized_stderr = _redact_preserving_layout(completed.stderr, secrets)
    if completed.stdout.strip():
        print("--- post_migration_verify.py stdout (sanitized) ---")
        print(sanitized_stdout)
    if completed.stderr.strip():
        print("--- post_migration_verify.py stderr (sanitized) ---", file=sys.stderr)
        print(sanitized_stderr, file=sys.stderr)
    print(f"post_migration_verify_exit_code: {completed.returncode}")
    return completed.returncode


def apply_mode(
    raw_dsn: str,
    host: str,
    database: str,
    port: int,
) -> int:
    secrets = _secret_values(raw_dsn)
    print("=== PRODUCTION SCHEMA APPLY (OWNER-AUTHORIZED) ===")
    print(f"connection_host: {host}")
    print(f"connection_port: {port}")
    print(f"connection_database: {database}")
    print("fingerprint_guard: passed")

    try:
        sql_text, sql_sha256 = _load_verified_migration_sql()
    except MigrationArtifactError as exc:
        print(f"FAIL_CLOSED: {exc}", file=sys.stderr)
        print("apply_result: failed")
        return 2
    print(f"migration_sql: backend/migrations/{MIGRATION_SQL.name}")
    print(f"migration_sql_sha256: {sql_sha256}")

    baseline_path: Path | None = None
    try:
        print("--- PREFLIGHT (READ-ONLY) ---")
        try:
            conn = _connect(raw_dsn)
        except Exception as exc:  # noqa: BLE001 - sanitized below
            print(
                f"CONNECTION_ERROR: {_sanitized_error(exc, secrets)}",
                file=sys.stderr,
            )
            print("apply_result: failed")
            return 1
        try:
            verify_result = _verify_identity_after_connect(
                conn, secrets, require_neon_project=True
            )
            pre_state: dict[str, object] | None = None
            if verify_result == 0:
                try:
                    conn.read_only = True
                    pre_state = _collect_schema_state(conn)
                    conn.rollback()
                except Exception as exc:  # noqa: BLE001 - sanitized below
                    print(
                        f"QUERY_ERROR: {_sanitized_error(exc, secrets)}",
                        file=sys.stderr,
                    )
                    verify_result = 1
        finally:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()
        if verify_result != 0 or pre_state is None:
            print("apply_result: failed")
            return verify_result or 1

        _print_schema_state("before", pre_state)
        problems = _preflight_problems(pre_state)
        if problems:
            for problem in problems:
                print(f"FAIL_CLOSED: preflight {problem}")
            print("apply_result: failed")
            return 2

        baseline_path, baseline_tables = _write_baseline_file(pre_state)
        print(
            "baseline_row_counts_recorded: "
            + json.dumps(baseline_tables, sort_keys=True)
        )

        print("--- APPLY (SINGLE TRANSACTION) ---")
        try:
            _execute_migration_sql(raw_dsn, sql_text)
        except ApplyIdentityError as exc:
            print(f"FAIL_CLOSED: apply connection {exc}")
            print("apply_result: failed")
            return 2
        except Exception as exc:  # noqa: BLE001 - sanitized below
            print(f"APPLY_ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
            print("apply_result: failed")
            return 1
        print("migration_transaction: committed")

        print("--- POST-APPLY COUNTS (READ-ONLY) ---")
        post_problems: list[str] = []
        post_state: dict[str, object] | None = None
        try:
            post_state = _read_schema_state(raw_dsn, secrets)
        except Exception as exc:  # noqa: BLE001 - sanitized below
            print(
                f"POST_STATE_ERROR: {_sanitized_error(exc, secrets)}",
                file=sys.stderr,
            )
            post_problems.append("post-state-unavailable")
        if post_state is not None:
            _print_schema_state("after", post_state)
            post_problems = _post_apply_problems(pre_state, post_state)
        for problem in post_problems:
            print(f"FAIL_CLOSED: post-apply {problem}")

        print("--- POST-MIGRATION VERIFY ---")
        verify_rc = _run_post_migration_verify(
            raw_dsn, host, baseline_path, secrets
        )

        print("=== PRODUCTION SCHEMA APPLY SUMMARY ===")
        print(f"before_table_count: {pre_state['table_count']}")
        print(f"before_total_rows: {pre_state['total_rows']}")
        print(f"before_scholarships_rows: {pre_state['scholarships_rows']}")
        if post_state is not None:
            print(f"after_table_count: {post_state['table_count']}")
            print(f"after_total_rows: {post_state['total_rows']}")
            print(f"after_scholarships_rows: {post_state['scholarships_rows']}")
        else:
            print("after_table_count: unavailable")
            print("after_total_rows: unavailable")
            print("after_scholarships_rows: unavailable")
        print(f"post_migration_verify_exit_code: {verify_rc}")
        if verify_rc != 0 or post_problems:
            print("apply_result: failed")
            return verify_rc if verify_rc != 0 else 1
        print("apply_result: success")
        return 0
    finally:
        if baseline_path is not None:
            try:
                baseline_path.unlink()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Temporary Production schema admin bridge."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=SUPPORTED_MODES,
        help="inspect, dry-run, or owner-authorized apply",
    )
    args = parser.parse_args(argv)

    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    try:
        host, database, port = parse_fingerprint(raw_dsn)
    except FingerprintError as exc:
        print(f"FAIL_CLOSED: {exc}", file=sys.stderr)
        print("fingerprint_guard: failed")
        return 2

    if args.mode == "inspect":
        return inspect_mode(raw_dsn, host, database, port)
    if args.mode == "dry-run":
        return dry_run_mode(raw_dsn, host, database, port)
    return apply_mode(raw_dsn, host, database, port)


if __name__ == "__main__":
    sys.exit(main())
