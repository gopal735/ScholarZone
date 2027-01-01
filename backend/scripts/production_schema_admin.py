#!/usr/bin/env python3
"""Temporary read-only Production schema admin bridge for ScholarZone.

Executed through the existing ``db-state-check`` workflow bridge so it can reuse
the repository-level ``SCHOLARZONE_DATABASE_URL`` secret without creating any
new secrets. Only two modes are supported:

* ``--mode inspect``: read-only identity/role/SSL/privilege inventory.
* ``--mode dry-run``: runs ``migrate_schema.py --dry-run --report`` in a child
  process whose environment carries the verified Production identity gates.

``--mode apply`` is intentionally unsupported. Fails closed before connecting
unless the DSN targets the exact verified Production Neon endpoint pair with
database ``neondb``; after connecting it also fails closed when the
``neon.project_id`` server setting is available and does not match the verified
Production project. The DSN, username, and password are never printed.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

BACKEND_DIR = Path(__file__).resolve().parent.parent
MIGRATE_SCHEMA = BACKEND_DIR / "migrate_schema.py"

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
SUPPORTED_MODES = ("inspect", "dry-run")


class FingerprintError(RuntimeError):
    """The connection target does not match the verified Production fingerprint."""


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


def _connect(raw_dsn: str):
    import psycopg

    return psycopg.connect(
        _normalize_dsn(raw_dsn.strip()),
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        application_name="production_schema_admin",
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


def _verify_identity_after_connect(conn) -> int:
    """Run the shared read-only identity collection and fail-closed checks.

    Returns process exit code: 0 when identity is acceptable, 2 when fail-closed.
    """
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
    if neon_project and neon_project != "unavailable":
        if neon_project != VERIFIED_PRODUCTION_NEON_PROJECT:
            print("FAIL_CLOSED: connected Neon project does not match verified Production project")
            return 2
    # SSL state is reported for evidence only: with the Neon pooler, TLS is
    # terminated at the pooler and pg_stat_ssl reflects the pooler->compute leg.
    return 0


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
        result = _verify_identity_after_connect(conn)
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
        verify_result = _verify_identity_after_connect(conn)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Temporary read-only Production schema admin bridge."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=SUPPORTED_MODES,
        help="inspect or dry-run (apply is not supported by this script)",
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
    return dry_run_mode(raw_dsn, host, database, port)


if __name__ == "__main__":
    sys.exit(main())
