#!/usr/bin/env python3
"""Read-only identity probe for the ScholarZone production database.

Run through ``vercel env run -e production -- python
backend/scripts/probe_production_db.py`` or any environment that provides
``SCHOLARZONE_DATABASE_URL``.

The probe reads only ``SCHOLARZONE_DATABASE_URL``, opens a single read-only
transaction with a short statement timeout, and prints sanitized identity and
count facts. It fails closed before connecting when the DSN does not target
the exact verified Production Neon fingerprint (pooler or direct endpoint with
database ``neondb``), an unverified Neon project, a loopback/private/unexpected
host, or a non-PostgreSQL URL.

Never printed: the DSN, username, password, or query parameters. Only the
sanitized host, port, database name, server version, Neon project setting,
server-reported address, SSL status, and public table/row counts are printed.
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
from urllib.parse import unquote, urlsplit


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


def _normalize_dsn(raw_dsn: str) -> str:
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://"):
        if raw_dsn.startswith(prefix):
            return "postgresql://" + raw_dsn[len(prefix) :]
    return raw_dsn


def _disallowed_host_reason(host: str, database: str | None = None) -> str | None:
    lowered = host.strip().rstrip(".").lower()
    if not lowered:
        return "missing-host"
    if lowered == "localhost" or lowered.endswith((".localhost", ".local")):
        return "loopback-host"
    try:
        address = ipaddress.ip_address(lowered)
    except ValueError:
        address = None
    if address is not None and (
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_unspecified
        or address.is_reserved
        or address.is_multicast
    ):
        return "loopback-or-private-ip"
    if "." not in lowered:
        return "unexpected-host"
    if lowered == "neon.tech" or lowered.endswith(".neon.tech"):
        if lowered not in VERIFIED_PRODUCTION_NEON_HOSTS:
            return "unverified-neon-host"
        if database != VERIFIED_PRODUCTION_DATABASE:
            return "unverified-neon-database"
    return None


def _disallowed_address_reason(address: str | None) -> str | None:
    if not address:
        return None
    try:
        parsed = ipaddress.ip_address(address.strip())
    except ValueError:
        return "unparseable-server-address"
    if (
        parsed.is_loopback
        or parsed.is_private
        or parsed.is_link_local
        or parsed.is_unspecified
        or parsed.is_reserved
    ):
        return "server-reported-loopback-or-private-address"
    return None


def _optional_row(cur, sql: str):
    try:
        cur.execute("SAVEPOINT probe_optional")
        cur.execute(sql)
        row = cur.fetchone()
        cur.execute("RELEASE SAVEPOINT probe_optional")
        return row
    except Exception:
        try:
            cur.execute("ROLLBACK TO SAVEPOINT probe_optional")
            cur.execute("RELEASE SAVEPOINT probe_optional")
        except Exception:
            pass
        return None


def main() -> int:
    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    if not raw_dsn:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set", file=sys.stderr)
        print("connection: failed")
        return 1

    dsn = _normalize_dsn(raw_dsn)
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
    scheme = (parsed.scheme or "").lower()

    print("=== PRODUCTION DB READONLY PROBE ===")
    print(f"connection_host: {host}")
    print(f"connection_port: {port}")
    print(f"connection_database: {database}")

    if scheme not in ALLOWED_SCHEMES:
        print(f"FAIL_CLOSED: unsupported scheme '{scheme or '(missing)'}'")
        print("connection: failed")
        return 2

    host_reason = _disallowed_host_reason(host, database)
    if host_reason:
        print(f"FAIL_CLOSED: refusing {host_reason}")
        print("connection: failed")
        return 2

    try:
        import psycopg

        conn = psycopg.connect(
            dsn,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            application_name="probe_production_db",
        )
    except Exception as exc:  # noqa: BLE001 - reason is sanitized below
        print(
            f"CONNECTION_ERROR: {_sanitized_error(exc, secrets)}",
            file=sys.stderr,
        )
        print("connection: failed")
        return 1

    print("connection: success")
    try:
        conn.read_only = True
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'")

            cur.execute("SELECT version()")
            version_row = cur.fetchone()
            version = version_row[0] if version_row else "unavailable"
            print(f"postgresql_version: {version}")

            neon_row = _optional_row(
                cur,
                "SELECT current_setting('neon.project_id', true)",
            )
            neon_project = neon_row[0] if neon_row else None
            print(f"neon_project_id: {neon_project or 'unavailable'}")

            address_row = _optional_row(
                cur,
                "SELECT inet_server_addr()::text, inet_server_port()",
            )
            server_address, server_port = (
                (address_row[0], address_row[1]) if address_row else (None, None)
            )
            print(
                f"server_reported_addr: "
                f"{server_address if server_address else 'unavailable'}:"
                f"{server_port if server_port else 'unavailable'}"
            )

            ssl_row = _optional_row(
                cur,
                "SELECT ssl, version, cipher FROM pg_stat_ssl "
                "WHERE pid = pg_backend_pid()",
            )
            if ssl_row:
                ssl_enabled, ssl_version, ssl_cipher = ssl_row
                print(f"ssl: {bool(ssl_enabled)}")
                print(f"ssl_version: {ssl_version or 'unavailable'}")
                print(f"ssl_cipher: {ssl_cipher or 'unavailable'}")
            else:
                ssl_enabled = None
                ssl_version = ssl_cipher = None
                print("ssl: unavailable")
                print("ssl_version: unavailable")
                print("ssl_cipher: unavailable")

            tables_row = _optional_row(
                cur,
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'",
            )
            public_table_count = int(tables_row[0]) if tables_row else None
            print(
                f"public_table_count: "
                f"{public_table_count if public_table_count is not None else 'unavailable'}"
            )

            scholarships_row = _optional_row(
                cur,
                "SELECT COUNT(*) FROM public.scholarships",
            )
            scholarships_count = int(scholarships_row[0]) if scholarships_row else None
            print(
                f"scholarships_row_count: "
                f"{scholarships_count if scholarships_count is not None else 'unavailable'}"
            )

            provider = (
                "neon"
                if (neon_project or host.lower().endswith(".neon.tech"))
                else "postgresql-generic"
            )
            print(f"provider_classification: {provider}")

        conn.rollback()
    except Exception as exc:  # noqa: BLE001 - reason is sanitized below
        print(
            f"QUERY_ERROR: {_sanitized_error(exc, secrets)}",
            file=sys.stderr,
        )
        print("probe_result: failed")
        return 1
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()

    print("readonly_transaction: rolled back; no writes performed")

    if neon_project and neon_project != VERIFIED_PRODUCTION_NEON_PROJECT:
        print("FAIL_CLOSED: connected to unverified Neon project")
        print("probe_result: failed")
        return 2

    address_reason = _disallowed_address_reason(server_address)
    if address_reason:
        print(f"FAIL_CLOSED: {address_reason}")
        print("probe_result: failed")
        return 2

    if ssl_enabled is False:
        print("FAIL_CLOSED: server connection is not SSL")
        print("probe_result: failed")
        return 2

    print("probe_result: success")
    return 0


if __name__ == "__main__":
    sys.exit(main())
