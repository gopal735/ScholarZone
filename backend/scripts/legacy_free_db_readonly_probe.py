#!/usr/bin/env python3
"""Read-only reachability and identity probe for the historic free database.

Run by ``.github/workflows/legacy-free-db-readonly-probe.yml``. It reads the
repository-level ``SCHOLARZONE_DATABASE_URL`` secret, opens one read-only
transaction with a statement timeout, and reports only non-secret identity and
row-count facts.

Never printed: the DSN, username, password, or query parameters. Only the
sanitized host, port, database name, PostgreSQL version, Neon project/branch
settings when present, public table/row counts, and migration-history counts
are printed.
"""

from __future__ import annotations

import os
import re
import sys
from urllib.parse import unquote, urlsplit


STATEMENT_TIMEOUT_MS = 20000
CONNECT_TIMEOUT_SECONDS = 15
MIGRATION_TABLES = (
    "alembic_version",
    "schema_migrations",
    "_prisma_migrations",
    "migrations",
)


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


def _sanitized_error(exc: BaseException, secrets: list[str]) -> str:
    diag = getattr(exc, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag is not None else None
    sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
    detail = primary or str(exc)
    prefix = type(exc).__name__
    if sqlstate:
        prefix += f" (SQLSTATE {sqlstate})"
    return f"{prefix}: {_redact(detail, secrets)}"


def _optional_query(cur, sql: str):
    try:
        cur.execute("SAVEPOINT probe_optional")
        cur.execute(sql)
        row = cur.fetchone()
        cur.execute("RELEASE SAVEPOINT probe_optional")
        return row
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT probe_optional")
        cur.execute("RELEASE SAVEPOINT probe_optional")
        return None


def _table_count(cur, table_name: str):
    identifier = 'public."' + table_name.replace('"', '""') + '"'
    try:
        cur.execute("SAVEPOINT probe_count")
        cur.execute(f"SELECT COUNT(*) FROM {identifier}")
        count = int(cur.fetchone()[0])
        cur.execute("RELEASE SAVEPOINT probe_count")
        return count
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT probe_count")
        cur.execute("RELEASE SAVEPOINT probe_count")
        return None


def main() -> int:
    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    if not raw_dsn:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set", file=sys.stderr)
        return 1

    dsn = raw_dsn
    if dsn.startswith("postgresql+psycopg://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg://") :]

    parsed = urlsplit(dsn)
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    secrets = [
        raw_dsn,
        dsn,
        parsed.username or "",
        parsed.password or "",
        username,
        password,
    ]
    host = parsed.hostname or "(not specified)"
    port = parsed.port or 5432
    database = unquote(parsed.path.lstrip("/")) or "(not specified)"

    print("=== LEGACY FREE DB READONLY PROBE ===")
    print(f"host: {host}")
    print(f"port: {port}")
    print(f"database: {database}")

    try:
        import psycopg

        conn = psycopg.connect(
            dsn,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            application_name="legacy_free_db_readonly_probe",
        )
    except Exception as exc:  # noqa: BLE001 - reason is sanitized below
        print(
            f"CONNECTION_ERROR: {_sanitized_error(exc, secrets)}",
            file=sys.stderr,
        )
        return 1

    try:
        conn.read_only = True
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute(
                f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'"
            )

            cur.execute("SELECT version()")
            version_row = cur.fetchone()
            version = version_row[0] if version_row else "unavailable"
            print(f"postgresql_version: {version}")

            neon_row = _optional_query(
                cur,
                "SELECT current_setting('neon.project_id', true), "
                "current_setting('neon.branch_id', true), "
                "current_setting('neon.branch_name', true)",
            )
            if neon_row:
                project_id, branch_id, branch_name = neon_row
            else:
                project_id = branch_id = branch_name = None
            print(f"neon_project_id: {project_id or 'unavailable'}")
            print(f"neon_branch_id: {branch_id or 'unavailable'}")
            print(f"neon_branch_name: {branch_name or 'unavailable'}")

            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' "
                "AND table_type = 'BASE TABLE' "
                "ORDER BY table_name"
            )
            tables = [row[0] for row in cur.fetchall()]
            print(f"public_table_count: {len(tables)}")

            counts: dict[str, int | None] = {}
            for table in tables:
                counts[table] = _table_count(cur, table)
                print(
                    f"table_row_count: {table} = "
                    f"{counts[table] if counts[table] is not None else 'unavailable'}"
                )

            known = [value for value in counts.values() if value is not None]
            print(f"public_tables_counted: {len(known)}/{len(tables)}")
            print(f"public_rows_total_known: {sum(known)}")

            discovered = [name for name in MIGRATION_TABLES if name in counts]
            if discovered:
                for name in discovered:
                    value = counts[name]
                    print(
                        f"migration_history_count: {name} = "
                        f"{value if value is not None else 'unavailable'}"
                    )
            else:
                print(
                    "migration_history_count: not discoverable "
                    "(no known migration-history table in public schema)"
                )

        conn.rollback()
    except Exception as exc:  # noqa: BLE001 - reason is sanitized below
        print(
            f"QUERY_ERROR: {_sanitized_error(exc, secrets)}",
            file=sys.stderr,
        )
        return 1
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()

    print("readonly_transaction: rolled back; no writes performed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
