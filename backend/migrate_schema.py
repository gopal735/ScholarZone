#!/usr/bin/env python3
"""
Production schema migration script for ScholarZone supervisor tables.

This script applies the canonical DDL from app.supervisor_ddl to create
only the missing supervisor tables and indexes. It is additive, idempotent,
and never drops or recreates existing tables.

Usage:
    python migrate_schema.py --dry-run      # Show what would be done
    python migrate_schema.py --apply        # Actually apply changes (requires SCHOLARZONE_EXPECTED_DB_IDENTIFIER)
    python migrate_schema.py --validate-only # Validate existing schema only
    python migrate_schema.py --report       # Generate JSON report
"""

import argparse
import ipaddress
import json
import os
import re
import socket
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.pool import NullPool

# Add backend to path
BACKEND_DIR = Path(__file__).parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.supervisor_ddl import (
    REQUIRED_NEW_TABLES,
    create_table_statements,
    index_statements,
    NEW_TABLE_DDL,
    NEW_TABLE_INDEXES,
)


# ============================================================
# FK Parser - Fixed to correctly parse inline REFERENCES
# ============================================================

def parse_ddl_columns(ddl: str) -> dict[str, dict]:
    """Parse column definitions from a CREATE TABLE DDL string.

    Returns dict: column_name -> {type, nullable, default, primary_key, unique, references}
    """
    columns = {}

    # The DDL from supervisor_ddl contains just the column definitions (without CREATE TABLE wrapper)
    # Split by comma at depth 0 to get individual column/constraint definitions
    parts = []
    depth = 0
    current = ""
    for char in ddl:
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
        if char == ',' and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())

    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Skip table-level constraints (CONSTRAINT, PRIMARY KEY, UNIQUE, FOREIGN KEY, CHECK, INDEX)
        if part.upper().startswith(('CONSTRAINT', 'PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY', 'CHECK', 'INDEX')):
            continue

        # Parse column definition: name type [constraints...]
        tokens = part.split()
        if len(tokens) < 2:
            continue
        col_name = tokens[0]
        col_type = tokens[1]

        # Check constraints
        nullable = True
        default = None
        primary_key = False
        unique = False
        references = None  # Will store {table, column, on_delete} if FK

        part_upper = part.upper()
        if 'NOT NULL' in part_upper:
            nullable = False
        if 'PRIMARY KEY' in part_upper:
            primary_key = True
            nullable = False
        if 'UNIQUE' in part_upper and not part_upper.startswith('UNIQUE'):
            unique = True
        # Check for DEFAULT
        default_match = re.search(r'DEFAULT\s+([^,\s]+)', part, re.IGNORECASE)
        if default_match:
            default = default_match.group(1)

        # Check for inline REFERENCES - capture local column, referenced table/column, ON DELETE
        ref_match = re.search(r'REFERENCES\s+(\w+)\s*\((\w+)\)\s*(ON DELETE\s+(?:RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION))?', part, re.IGNORECASE)
        if ref_match:
            ref_table = ref_match.group(1)
            ref_column = ref_match.group(2)
            on_delete = ref_match.group(3).upper() if ref_match.group(3) else "NO ACTION"
            references = {
                "referred_table": ref_table,
                "referred_columns": [ref_column],
                "on_delete": on_delete,
                "constrained_columns": [col_name],  # Local column that has this REFERENCES
            }

        columns[col_name] = {
            "type": col_type,
            "nullable": nullable,
            "default": default,
            "primary_key": primary_key,
            "unique": unique,
            "references": references,
        }

    return columns


def parse_composite_constraints(ddl: str) -> list[dict]:
    """Parse composite UNIQUE and PRIMARY KEY constraints from DDL."""
    constraints = []
    # Find CONSTRAINT definitions
    constraint_pattern = re.compile(
        r'CONSTRAINT\s+(\w+)\s+(UNIQUE|PRIMARY KEY)\s*\(([^)]+)\)',
        re.IGNORECASE
    )
    for match in constraint_pattern.finditer(ddl):
        name = match.group(1)
        ctype = match.group(2).upper()
        cols = [c.strip() for c in match.group(3).split(',')]
        constraints.append({
            "name": name,
            "type": ctype,
            "columns": cols,
        })
    return constraints


def parse_foreign_keys(ddl: str) -> list[dict]:
    """Parse FOREIGN KEY constraints from DDL - both inline and table-level."""
    fks = []
    columns = parse_ddl_columns(ddl)

    # Extract FKs from column definitions (inline REFERENCES)
    for col_name, col_info in columns.items():
        if col_info.get("references"):
            ref = col_info["references"]
            fks.append({
                "constrained_columns": [col_name],
                "referred_table": ref["referred_table"],
                "referred_columns": ref["referred_columns"],
                "on_delete": ref["on_delete"],
                "name": None,  # Inline FKs don't have explicit names
            })

    # Also check for table-level FOREIGN KEY (though supervisor_ddl uses inline)
    fk_pattern = re.compile(
        r'FOREIGN KEY\s*\(([^)]+)\)\s*REFERENCES\s+(\w+)\s*\(([^)]+)\)\s*(ON DELETE\s+(?:RESTRICT|CASCADE|SET NULL|SET DEFAULT|NO ACTION))?',
        re.IGNORECASE
    )
    for match in fk_pattern.finditer(ddl):
        cols = [c.strip() for c in match.group(1).split(',')]
        ref_table = match.group(2)
        ref_cols = [c.strip() for c in match.group(3).split(',')]
        on_delete = normalize_on_delete(match.group(4)) if match.group(4) else "NO ACTION"
        # Avoid duplicates from inline parsing
        existing = False
        for fk in fks:
            if (fk["constrained_columns"] == cols and
                fk["referred_table"] == ref_table and
                fk["referred_columns"] == ref_cols):
                existing = True
                break
        if not existing:
            fks.append({
                "constrained_columns": cols,
                "referred_table": ref_table,
                "referred_columns": ref_cols,
                "on_delete": on_delete,
                "name": None,
            })

    return fks


def _normalize_index_predicate(predicate: str | None) -> str | None:
    if predicate is None:
        return None
    value = str(predicate).strip().rstrip(";")
    if not value:
        return None
    # Strip balanced outer parentheses commonly added by reflection/catalog renderers.
    changed = True
    while changed and value.startswith("(") and value.endswith(")"):
        changed = False
        depth = 0
        balanced = True
        for i, ch in enumerate(value):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(value) - 1:
                    balanced = False
                    break
                if depth < 0:
                    balanced = False
                    break
        if balanced and depth == 0:
            inner = value[1:-1].strip()
            if inner:
                value = inner
                changed = True
    value = re.sub(r"\s+", " ", value).strip()
    return value or None


def _parse_index_definition(idx_def: str) -> dict[str, Any] | None:
    """Parse an index definition from NEW_TABLE_INDEXES.

    Supports forms such as:
      ix_name ON table (col1, col2)
      UNIQUE ix_name ON table (col1) WHERE predicate
      CREATE [UNIQUE] INDEX [IF NOT EXISTS] ix_name ON table (col1) [WHERE ...]
    """
    if not idx_def:
        return None
    raw = str(idx_def).strip().rstrip(";")
    raw = re.sub(
        r"^CREATE\s+(?:(UNIQUE)\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?",
        lambda m: ("UNIQUE " if m.group(1) else ""),
        raw,
        flags=re.IGNORECASE,
    ).strip()

    unique = False
    if raw.upper().startswith("UNIQUE "):
        unique = True
        raw = raw[7:].strip()

    match = re.match(
        r'(?P<name>"?\w+"?)\s+ON\s+(?P<table>"?\w+"?(?:\."?\w+"?)?)\s*\((?P<cols>.+?)\)(?:\s+WHERE\s+(?P<predicate>.+))?$',
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        match = re.match(
            r'(?P<name>"?\w+"?)\s*\((?P<cols>.+?)\)(?:\s+WHERE\s+(?P<predicate>.+))?$',
            raw,
            flags=re.IGNORECASE | re.DOTALL,
        )
    if not match:
        return None

    cols = [c.strip().strip('"') for c in re.split(r",\s*(?![^()]*\))", match.group("cols")) if c.strip()]
    predicate = _normalize_index_predicate(match.groupdict().get("predicate"))
    return {
        "name": match.group("name").strip().strip('"'),
        "columns": cols,
        "unique": unique,
        "predicate": predicate,
    }


def get_expected_schema(dialect: str) -> dict[str, dict]:
    """Get the expected schema for a dialect from canonical DDL."""
    expected = {}
    for table_name in REQUIRED_NEW_TABLES:
        if table_name not in NEW_TABLE_DDL:
            continue
        ddl = NEW_TABLE_DDL[table_name][dialect]
        indexes = []
        for idx_def in NEW_TABLE_INDEXES.get(table_name, []):
            parsed = _parse_index_definition(idx_def)
            if parsed:
                indexes.append(parsed)
        expected[table_name] = {
            "ddl": ddl,
            "columns": parse_ddl_columns(ddl),
            "composite_constraints": parse_composite_constraints(ddl),
            "foreign_keys": parse_foreign_keys(ddl),
            "indexes": indexes,
        }
    return expected


# ============================================================
# Database Engine & Identity Verification
# ============================================================

def _enforce_migration_ssl_policy(database_url: str, is_test: bool) -> str:
    """Mirror app.database._enforce_ssl_policy for migration connections."""
    if not database_url.startswith("postgresql"):
        return database_url
    lower = database_url.lower()
    if lower.count("sslmode=") > 1:
        raise RuntimeError("SAFETY VIOLATION: multiple sslmode parameters in database URL.")
    if is_test:
        if "sslmode=" not in lower:
            database_url += ("&" if "?" in database_url else "?") + "sslmode=require"
        return database_url

    if "sslmode=" not in lower:
        return database_url + ("&" if "?" in database_url else "?") + "sslmode=verify-full"

    match = re.search(r"sslmode=([^&]+)", lower)
    mode = (match.group(1) if match else "").strip()
    if mode in ("require", "disable", "prefer", "allow"):
        database_url = re.sub(
            r"(?i)([?&]sslmode=)[^&]*",
            r"\1verify-full",
            database_url,
            count=1,
        )
    elif mode not in ("verify-full", "verify-ca"):
        raise RuntimeError(
            "SAFETY VIOLATION: unsupported production database sslmode: " + mode
        )
    return database_url


def _migration_root_cert(database_url: str, is_test: bool) -> str | None:
    """Use certifi CA bundle for production PostgreSQL when unset."""
    if not database_url.startswith("postgresql"):
        return None
    if is_test:
        return None
    lower = database_url.lower()
    if lower.count("sslrootcert=") > 1:
        raise RuntimeError("SAFETY VIOLATION: multiple sslrootcert parameters in database URL.")
    if "sslrootcert=" in lower:
        return None
    import certifi

    return certifi.where()


def _uses_shared_transaction_pooler(database_url: str) -> bool:
    try:
        url = make_url(database_url)
    except Exception:
        return False
    return url.get_backend_name() == "postgresql" and url.port == 6543


def _positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise RuntimeError(f"Invalid {name}={raw!r}: must be a positive integer.") from None
    if value <= 0:
        raise RuntimeError(f"Invalid {name}={raw!r}: must be a positive integer.")
    return value


def get_production_engine() -> Engine:
    """Create engine for production database."""
    database_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    if not database_url:
        raise RuntimeError("SCHOLARZONE_DATABASE_URL environment variable not set")

    # For production use, require expected database identity
    # Check if we're in a test environment
    is_test = os.environ.get("SCHOLARZONE_ENVIRONMENT", "").lower() == "test"
    if not is_test:
        expected_db_id = os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER")
        if not expected_db_id:
            raise RuntimeError(
                "SCHOLARZONE_EXPECTED_DB_IDENTIFIER environment variable must be set for production use. "
                "This is a safety gate to prevent accidental migration to the wrong database. "
                "Set this secret in the GitHub Actions environment (production) to the exact database identifier "
                "(e.g., the Neon database name). Contact the repository owner to configure this secret."
            )
        expected_host = os.environ.get("SCHOLARZONE_EXPECTED_DB_HOST")
        if not expected_host:
            raise RuntimeError(
                "SCHOLARZONE_EXPECTED_DB_HOST environment variable must be set for production use. "
                "This is a safety gate to prevent accidental migration to the wrong database. "
                "Set this secret in the GitHub Actions environment (production) to the expected database host."
            )

    # Rewrite postgresql:// to postgresql+psycopg:// for SQLAlchemy 2.0
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]

    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    if database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = 10
        database_url = _enforce_migration_ssl_policy(database_url, is_test)
        root_cert = _migration_root_cert(database_url, is_test)
        if root_cert:
            connect_args["sslrootcert"] = root_cert
        if _uses_shared_transaction_pooler(database_url):
            engine_kwargs["poolclass"] = NullPool
            connect_args["prepare_threshold"] = None
        else:
            engine_kwargs["pool_size"] = _positive_int_env("SCHOLARZONE_DB_POOL_SIZE", 2)
            engine_kwargs["max_overflow"] = _positive_int_env("SCHOLARZONE_DB_MAX_OVERFLOW", 1)
            engine_kwargs["pool_recycle"] = _positive_int_env("SCHOLARZONE_DB_POOL_RECYCLE", 300)
            engine_kwargs["pool_timeout"] = 10
    engine_kwargs["connect_args"] = connect_args
    return create_engine(database_url, **engine_kwargs)


def _normalize_host(value: Any) -> str | None:
    if value is None:
        return None
    host = str(value).strip().lower()
    if not host:
        return None
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    host = host.rstrip(".")
    return host or None


def _is_loopback_host(value: Any) -> bool:
    host = _normalize_host(value)
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _resolve_expected_host(expected_host: str) -> set[str]:
    normalized_expected = _normalize_host(expected_host)
    if not normalized_expected:
        raise RuntimeError(f"Database host could not be resolved: {expected_host!r}")
    resolved_addresses: set[str] = set()
    try:
        resolved_addresses.add(str(ipaddress.ip_address(normalized_expected)))
    except ValueError:
        try:
            resolved = socket.getaddrinfo(normalized_expected, None)
        except (socket.gaierror, OSError) as exc:
            raise RuntimeError(
                f"Database host could not be resolved: {expected_host!r}: {exc}"
            ) from exc
        for entry in resolved:
            sockaddr = entry[4]
            if isinstance(sockaddr, tuple) and sockaddr:
                normalized = _normalize_host(sockaddr[0])
                if normalized:
                    resolved_addresses.add(normalized)
    if not resolved_addresses:
        raise RuntimeError(f"Database host could not be resolved: {expected_host!r}")
    return resolved_addresses


def evaluate_host_identity(
    expected_host: str,
    server_reported_host: Any,
    connected_host: Any,
    resolved_addresses: set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate expected database host against server-reported and connection hosts.

    A direct match requires the server-reported address to be one of the expected
    host's resolved addresses. A pooler/proxy may report a loopback address from
    inet_server_addr(); that is accepted only when the connection URL host exactly
    matches the expected host. All other mismatches fail closed.
    """
    normalized_expected = _normalize_host(expected_host)
    if not normalized_expected:
        raise RuntimeError(f"Database host could not be resolved: {expected_host!r}")
    if resolved_addresses is None:
        addresses = _resolve_expected_host(normalized_expected)
    else:
        addresses = set()
        for address in resolved_addresses:
            normalized = _normalize_host(address)
            if normalized:
                addresses.add(normalized)
    if not addresses:
        raise RuntimeError(f"Database host could not be resolved: {expected_host!r}")

    normalized_server = _normalize_host(server_reported_host)
    normalized_connected = _normalize_host(connected_host)
    result = {
        "host_match": False,
        "host_match_method": "none",
        "expected_host": normalized_expected,
        "connected_host": normalized_connected,
        "server_reported_host": normalized_server,
        "resolved_expected_host": sorted(addresses),
        "warning": None,
    }
    if normalized_server and normalized_server in addresses:
        result["host_match"] = True
        result["host_match_method"] = "resolved_address"
        return result
    if _is_loopback_host(normalized_server) and normalized_connected == normalized_expected:
        result["host_match"] = True
        result["host_match_method"] = "pooler_proxy_connection_host"
        result["warning"] = (
            "Server-reported address is loopback; accepted via connection host "
            "exact match (pooler/proxy fallback)."
        )
    return result


def verify_database_identity(conn: Connection) -> dict[str, Any]:
    """Verify production database identity using trusted metadata.

    Returns identity dict with 'verified' bool and 'details'.
    Raises RuntimeError if identity check fails and SCHOLARZONE_EXPECTED_DB_IDENTIFIER is set.
    """
    dialect = conn.engine.dialect.name
    db_identity = {"verified": False, "details": {}}

    if dialect == "postgresql":
        try:
            # Check the database name
            result = conn.execute(text("SELECT current_database()")).scalar()
            db_identity["details"]["database_name"] = result

            # Check the host/endpoint
            host_result = conn.execute(text("SELECT inet_server_addr()")).scalar()
            connected_host = getattr(getattr(conn.engine, "url", None), "host", None)
            db_identity["details"]["host"] = str(host_result) if host_result else "unknown"
            db_identity["details"]["server_reported_host"] = str(host_result) if host_result else "unknown"
            db_identity["details"]["connected_host"] = str(connected_host) if connected_host else "unknown"

            # Require explicit environment variable for production DB identity
            expected_db_id = os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER")
            expected_host = os.environ.get("SCHOLARZONE_EXPECTED_DB_HOST")

            if expected_db_id:
                if expected_db_id == result:
                    db_identity["details"]["database_name_match"] = True
                else:
                    db_identity["details"]["database_name_match"] = False
                    raise RuntimeError(
                        f"Database identity mismatch. Expected identifier '{expected_db_id}' "
                        f"not found in database name '{result}'. "
                        f"Set SCHOLARZONE_EXPECTED_DB_IDENTIFIER to the exact expected database name."
                    )
            else:
                db_identity["details"]["warning"] = "SCHOLARZONE_EXPECTED_DB_IDENTIFIER not set; database name not verified"

            if expected_host:
                # SCHOLARZONE_EXPECTED_DB_HOST may be a hostname or IP. Resolve all
                # addresses for a hostname (IPv4 and IPv6) instead of assuming a
                # single DNS A record. Neon and other managed PostgreSQL endpoints
                # can expose multiple addresses or route through proxies, so the
                # server-reported address only has to match one resolved address.
                host_identity = evaluate_host_identity(expected_host, host_result, connected_host)
                db_identity["details"]["resolved_expected_host"] = host_identity["resolved_expected_host"]
                db_identity["details"]["host_match_method"] = host_identity["host_match_method"]
                if host_identity["host_match"]:
                    db_identity["details"]["host_match"] = True
                    if host_identity.get("warning"):
                        db_identity["details"]["warning"] = (
                            db_identity["details"].get("warning", "") + " " + host_identity["warning"]
                        ).strip()
                else:
                    db_identity["details"]["host_match"] = False
                    raise RuntimeError(
                        f"Database host mismatch. Expected '{expected_host}' (resolved to {host_identity['resolved_expected_host']}), "
                        f"got server-reported '{host_result}' with connection host '{db_identity['details']['connected_host']}'. "
                        f"Set SCHOLARZONE_EXPECTED_DB_HOST to the expected database host or IP."
                    )
            else:
                db_identity["details"]["warning"] = (db_identity["details"].get("warning", "") +
                    " SCHOLARZONE_EXPECTED_DB_HOST not set; host not verified").strip()

            # Overall verification: both database name and host must match if provided
            name_ok = db_identity["details"].get("database_name_match", False)
            host_ok = db_identity["details"].get("host_match", False) if os.environ.get("SCHOLARZONE_EXPECTED_DB_HOST") else True
            db_identity["verified"] = name_ok and host_ok

            if not db_identity["verified"] and (os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER") or os.environ.get("SCHOLARZONE_EXPECTED_DB_HOST")):
                raise RuntimeError("Database identity verification failed.")

        except Exception as e:
            if "identity mismatch" in str(e).lower() or "mismatch" in str(e).lower() or "verification failed" in str(e).lower():
                raise
            db_identity["details"]["error"] = str(e)
    elif dialect == "sqlite":
        # For SQLite, verify the database file name matches expected identifier
        try:
            # Get the database file path from PRAGMA database_list
            result = conn.execute(text("PRAGMA database_list")).fetchall()
            if result:
                db_file_path = result[0][2]  # Third column is the file path
                # Extract just the filename without path
                db_filename = os.path.basename(db_file_path)
                # Remove .db extension if present
                db_name = db_filename
                if db_name.endswith('.db'):
                    db_name = db_name[:-3]
                db_identity["details"]["database_name"] = db_name
                db_identity["details"]["database_file_path"] = db_file_path

                # Require explicit environment variable for production DB identity
                expected_db_id = os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER")
                if expected_db_id:
                    # Match against filename (without path) or full path
                    if expected_db_id == db_filename or expected_db_id == db_file_path or expected_db_id == os.path.splitext(db_filename)[0]:
                        db_identity["verified"] = True
                        db_identity["details"]["matched_identifier"] = expected_db_id
                    else:
                        raise RuntimeError(
                            f"Database identity mismatch. Expected identifier '{expected_db_id}' "
                            f"not found in database name '{db_filename}' or file path '{db_file_path}'. "
                            f"Set SCHOLARZONE_EXPECTED_DB_IDENTIFIER to the expected database filename or path."
                        )
                else:
                    db_identity["details"]["warning"] = "SCHOLARZONE_EXPECTED_DB_IDENTIFIER not set; identity not verified"
        except Exception as e:
            if "identity mismatch" in str(e):
                raise
            db_identity["details"]["error"] = str(e)
    else:
        db_identity["details"]["note"] = f"Identity verification not applicable for {dialect}"

    return db_identity


def verify_production_database(engine: Engine) -> dict[str, Any]:
    """Verify this is the expected production database using trusted metadata."""
    inspector = inspect(engine)
    dialect = engine.dialect.name

    # Check for core tables that must exist
    required_core_tables = {"scholarships", "users"}
    existing_tables = set(inspector.get_table_names())
    missing_core = required_core_tables - existing_tables

    if missing_core:
        raise RuntimeError(
            f"Database missing required core tables: {missing_core}. "
            f"This does not appear to be the expected production database."
        )

    # Check for a known scholarship record to verify data
    with engine.connect() as conn:
        try:
            scholarship_count = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()
        except Exception as e:
            raise RuntimeError(f"Cannot query scholarships table: {e}")

        # Verify identity
        db_identity = verify_database_identity(conn)

        # Fail closed if identity cannot be positively verified when expected identifier is configured
        expected_db_id = os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER")
        if expected_db_id and not db_identity.get("verified", False):
            error_detail = db_identity.get("details", {}).get("error", "identity not verified")
            raise RuntimeError(
                f"Database identity verification failed for {dialect}: {error_detail}. "
                f"Expected identifier: '{expected_db_id}'. "
                f"Cannot proceed with migration against an unverified database."
            )

    return {
        "core_tables_present": sorted(required_core_tables),
        "scholarship_count": scholarship_count,
        "dialect": dialect,
        "identity": db_identity,
    }


def verify_backup_pitr_status(conn: Connection) -> dict[str, Any]:
    """Verify backup/PITR status for the production database.

    This is a placeholder function that documents what needs to be verified.
    Actual verification requires Neon API access or manual confirmation.

    For production use, this should be called with verified credentials from the
    workflow, which should have already performed the backup/PITR verification
    via Neon API or manual attestation.

    Returns a dict with verification status and evidence reference.
    """
    backup_info = {
        "verified": False,
        "details": {
            "note": "Backup/PITR verification requires Neon API access or manual attestation. "
                   "This script cannot automatically verify backup status. "
                   "The workflow must set SCHOLARZONE_BACKUP_VERIFIED=true after verification.",
            "neon_api_check": "not_implemented_in_script",
            "requires_manual_attestation": True,
        }
    }

    # A configured boolean alone is not a sufficient gate. Require a recent,
    # non-future restore test date and a traceable evidence reference before
    # any DDL. This remains an operator attestation: automatic verification
    # requires provider API access that this script does not have.
    backup_verified = os.environ.get("SCHOLARZONE_BACKUP_VERIFIED", "").strip().lower() == "true"
    restore_test_date = os.environ.get("SCHOLARZONE_RESTORE_TEST_DATE", "").strip()
    evidence_ref = os.environ.get("SCHOLARZONE_BACKUP_EVIDENCE_REF", "").strip()
    date_error = None
    try:
        restore_date = datetime.strptime(restore_test_date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        restore_date = None
        date_error = "SCHOLARZONE_RESTORE_TEST_DATE must be a valid ISO date (YYYY-MM-DD)"

    today = datetime.now(timezone.utc).date()
    if restore_date and restore_date > today:
        date_error = "SCHOLARZONE_RESTORE_TEST_DATE cannot be in the future"
    elif restore_date and (today - restore_date).days > 30:
        date_error = "restore test evidence is older than 30 days"

    verified = backup_verified and restore_date is not None and bool(evidence_ref) and date_error is None
    backup_info["details"].update({
        "manual_attestation": True,
        "verification_method": "operator_attestation",
        "date_error": date_error,
        "backup_verified": backup_verified,
        "restore_test_date": restore_test_date,
        "evidence_ref": evidence_ref,
    })
    if verified:
        backup_info["verified"] = True
        backup_info["details"]["note"] = "Backup/PITR prerequisites passed via operator attestation."
    else:
        backup_info["details"]["note"] = date_error or (
            "SCHOLARZONE_BACKUP_VERIFIED must be true and backup evidence reference must be supplied"
        )

    return backup_info


def check_existing_supervisor_tables(engine: Engine) -> dict[str, Any]:
    """Check which supervisor tables already exist."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    supervisor_tables = {}
    for table_name in REQUIRED_NEW_TABLES:
        exists = table_name in existing_tables
        if exists:
            column_info = inspector.get_columns(table_name)
            indexes = inspector.get_indexes(table_name)
            foreign_keys = inspector.get_foreign_keys(table_name)
            supervisor_tables[table_name] = {
                "exists": True,
                "column_count": len(column_info),
                "columns": [c["name"] for c in column_info],
                "index_count": len(indexes),
                "indexes": [i["name"] for i in indexes],
                "foreign_key_count": len(foreign_keys),
                "foreign_keys": [fk["constrained_columns"] for fk in foreign_keys],
            }
        else:
            supervisor_tables[table_name] = {"exists": False}

    return {
        "total_required": len(REQUIRED_NEW_TABLES),
        "existing_count": sum(1 for t in supervisor_tables.values() if t["exists"]),
        "missing_count": sum(1 for t in supervisor_tables.values() if not t["exists"]),
        "tables": supervisor_tables,
    }


def generate_create_statements(dialect: str, missing_tables: list[str]) -> list[str]:
    """Generate CREATE TABLE statements for missing tables."""
    statements = []
    for table_name in missing_tables:
        if table_name not in NEW_TABLE_DDL:
            continue
        ddl = NEW_TABLE_DDL[table_name][dialect]
        statements.append(f"CREATE TABLE IF NOT EXISTS {table_name} ({ddl})")
    return statements


def generate_index_statements(engine: Engine, missing_tables: list[str], existing_tables_info: dict = None) -> list[str]:
    """Generate CREATE INDEX statements for missing tables AND existing tables with missing indexes.

    Args:
        engine: Database engine for inspecting existing indexes
        missing_tables: List of table names that don't exist yet
        existing_tables_info: Optional dict from check_existing_supervisor_tables with index info

    Returns:
        List of CREATE INDEX IF NOT EXISTS statements
    """
    statements = []
    inspector = inspect(engine)

    # First, generate indexes for completely missing tables
    for table_name in missing_tables:
        for idx in index_statements():
            if f" ON {table_name} " in idx:
                statements.append(idx)

    # Then, check existing tables for missing required indexes
    if existing_tables_info:
        for table_name, info in existing_tables_info.get("tables", {}).items():
            if not info.get("exists", False):
                continue

            # Get actual indexes for this table
            existing_indexes = {i["name"]: i for i in inspector.get_indexes(table_name)}

            # Check each required index for this table
            for idx in index_statements():
                if f" ON {table_name} " not in idx:
                    continue

                idx_name = idx.split("IF NOT EXISTS ")[1].split(" ON ")[0]
                if idx_name not in existing_indexes:
                    statements.append(idx)
                    print(f"[REPAIR] Missing index {idx_name} on {table_name} will be created")

    return statements



def _index_has_predicate(index_info: dict) -> bool:
    """Return True when an index is partial/restricted."""
    if index_info.get("predicate") is not None:
        return True
    options = index_info.get("dialect_options") or {}
    for key, value in options.items():
        if value is not None and ("where" in key or "predicate" in key):
            return True
    return False


# ============================================================
# Full-schema reconciliation: scholarships columns, image_reviews
# ============================================================

SCHOLARSHIP_ADDITIONS: dict[str, str] = {
    "legacy_id": "INTEGER",
    "image_url": "VARCHAR(2048)",
    "image_source_url": "VARCHAR(2048)",
    "image_source_type": "VARCHAR(32)",
    "image_kind": "VARCHAR(32)",
    "image_verified_at": "TIMESTAMPTZ",
    "image_alt_text": "VARCHAR(512)",
    "image_evaluation_status": "VARCHAR(32)",
    "image_evaluated_at": "TIMESTAMPTZ",
    "is_archived": "BOOLEAN NOT NULL DEFAULT FALSE",
    "archived_at": "TIMESTAMPTZ",
    "archived_reason": "VARCHAR(120)",
    "funding_amount": "NUMERIC(12, 2)",
    "funding_currency": "VARCHAR(8)",
    "funding_period": "VARCHAR(64)",
    "tuition_coverage": "BOOLEAN",
    "living_cost_coverage": "BOOLEAN",
    "travel_coverage": "BOOLEAN",
    "fully_funded": "BOOLEAN",
    "funding_details": "JSON",
    "official_details": "JSON",
    "applicant_utility": "JSON",
    "programme_verification": "JSON",
    "auto_delete_candidate_since": "TIMESTAMPTZ",
    "deletion_protected": "BOOLEAN NOT NULL DEFAULT FALSE",
    "departments": "JSON",
    "eligible_fields": "JSON",
    "eligible_programmes": "JSON",
    "academic_provenance": "JSON",
}

SCHOLARSHIP_UNIQUE_INDEXES: list[str] = [
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id ON scholarships (legacy_id)",
]


IMAGE_REVIEWS_DDL: dict[str, str] = {
    "postgresql": """
        id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
        scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
        image_url VARCHAR(2048) NOT NULL,
        image_kind VARCHAR(32) NOT NULL,
        source_page VARCHAR(2048),
        source_type VARCHAR(32),
        relevance_evidence TEXT,
        licensing_status VARCHAR(32),
        licensing_evidence TEXT,
        confidence VARCHAR(32) NOT NULL,
        reason_for_review VARCHAR(255),
        decision VARCHAR(16) NOT NULL DEFAULT 'pending',
        reviewed_by VARCHAR(120),
        reviewed_at TIMESTAMPTZ,
        reviewer_note TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    """,
    "sqlite": """
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
        image_url VARCHAR(2048) NOT NULL,
        image_kind VARCHAR(32) NOT NULL,
        source_page VARCHAR(2048),
        source_type VARCHAR(32),
        relevance_evidence TEXT,
        licensing_status VARCHAR(32),
        licensing_evidence TEXT,
        confidence VARCHAR(32) NOT NULL,
        reason_for_review VARCHAR(255),
        decision VARCHAR(16) NOT NULL DEFAULT 'pending',
        reviewed_by VARCHAR(120),
        reviewed_at DATETIME,
        reviewer_note TEXT,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    """,
}

IMAGE_REVIEWS_INDEXES: list[str] = [
    "ix_image_reviews_scholarship_decision ON image_reviews (scholarship_id, decision)",
    "ix_image_reviews_created_at ON image_reviews (created_at)",
]

ADDITIONAL_INDEXES: list[str] = [
    "CREATE INDEX IF NOT EXISTS ix_scholarships_is_archived ON scholarships (is_archived)",
    "CREATE INDEX IF NOT EXISTS ix_maintenance_runs_slot_id ON maintenance_runs (slot_id)",
]

IMAGE_REVIEWS_COLUMNS: dict[str, str] = {
    "id": "INTEGER PRIMARY KEY",
    "scholarship_id": "INTEGER NOT NULL",
    "image_url": "VARCHAR(2048) NOT NULL",
    "image_kind": "VARCHAR(32) NOT NULL",
    "source_page": "VARCHAR(2048)",
    "source_type": "VARCHAR(32)",
    "relevance_evidence": "TEXT",
    "licensing_status": "VARCHAR(32)",
    "licensing_evidence": "TEXT",
    "confidence": "VARCHAR(32) NOT NULL",
    "reason_for_review": "VARCHAR(255)",
    "decision": "VARCHAR(16) NOT NULL DEFAULT 'pending'",
    "reviewed_by": "VARCHAR(120)",
    "reviewed_at": "TIMESTAMPTZ",
    "reviewer_note": "TEXT",
    "created_at": "TIMESTAMPTZ NOT NULL DEFAULT NOW()",
}


def check_existing_scholarship_columns(engine: Engine) -> dict[str, bool]:
    """Return presence of each scholarship additional column."""
    inspector = inspect(engine)
    columns = {c["name"] for c in inspector.get_columns("scholarships")}
    return {name: name in columns for name in SCHOLARSHIP_ADDITIONS}


def generate_scholarship_column_statements(missing_columns: list[str], dialect: str = "postgresql") -> list[str]:
    """Generate ALTER TABLE statements for missing scholarship columns.

    PostgreSQL supports ``ADD COLUMN IF NOT EXISTS``. SQLite does not, so callers
    must recheck column existence inside the write transaction before executing
    the plain ``ADD COLUMN`` statement.
    """
    is_sqlite = str(dialect).lower() == "sqlite"
    statements = []
    for name in missing_columns:
        column_sql = f"{name} {SCHOLARSHIP_ADDITIONS[name]}"
        if is_sqlite:
            statements.append(f"ALTER TABLE scholarships ADD COLUMN {column_sql}")
        else:
            statements.append(f"ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS {column_sql}")
    return statements


# Existing-table nullable relaxations (data-preserving). Runtime parity:
# app.database._upgrade_application_outreach_nullable / SQLite table-rebuild path.
# Allowlisted only; never SET NOT NULL.
NULLABLE_RELAXATIONS: list[tuple[str, str]] = [
    ("application_records", "scholarship_id"),
    ("professor_outreach_records", "scholarship_id"),
    ("saved_scholarships", "scholarship_id"),
]


def check_nullable_relaxation_mismatches(engine: Engine) -> list[dict[str, Any]]:
    """Return allowlisted NOT NULL columns that canonical schema expects to be nullable."""
    inspector = inspect(engine)
    mismatches: list[dict[str, Any]] = []
    for table_name, column_name in NULLABLE_RELAXATIONS:
        if not inspector.has_table(table_name):
            continue
        columns = {column["name"]: column for column in inspector.get_columns(table_name)}
        actual = columns.get(column_name)
        if actual is None:
            continue
        if actual.get("nullable", True) is False:
            mismatches.append(
                {
                    "table": table_name,
                    "column": column_name,
                    "actual_nullable": False,
                    "expected_nullable": True,
                }
            )
    return mismatches


def generate_nullable_relaxation_statements(
    mismatches: list[dict[str, Any]], dialect: str
) -> list[str]:
    """Generate safe nullable-relaxation statements.

    PostgreSQL: idempotent ALTER COLUMN DROP NOT NULL (data-preserving).
    SQLite: no auto-remediation here (table rebuild is handled by database.py startup;
    migrate_schema apply is PG-gated in production).
    """
    if str(dialect).lower() != "postgresql":
        return []
    statements: list[str] = []
    for mismatch in mismatches:
        statements.append(
            f"ALTER TABLE {mismatch['table']} ALTER COLUMN {mismatch['column']} DROP NOT NULL"
        )
    return statements


# ============================================================
# professor_profiles.entity_type reconciliation
# ============================================================

PROFESSOR_PROFILES_TABLE = "professor_profiles"
PROFESSOR_ENTITY_TYPE_COLUMN = "entity_type"
PROFESSOR_ENTITY_TYPE_TYPE = "VARCHAR(32)"
PROFESSOR_ENTITY_TYPE_DEFAULT = "'REAL_PERSON_FACULTY'"
PROFESSOR_ENTITY_TYPE_DEFINITION = (
    f"{PROFESSOR_ENTITY_TYPE_COLUMN} {PROFESSOR_ENTITY_TYPE_TYPE} NOT NULL "
    f"DEFAULT {PROFESSOR_ENTITY_TYPE_DEFAULT}"
)


def check_professor_entity_type(target: Any) -> dict[str, Any]:
    """Return presence/shape metadata for professor_profiles.entity_type.

    Accepts an Engine or Connection. The column is additive and must never
    rewrite or delete existing rows.
    """
    conn, close = _resolve_connection(target)
    try:
        inspector = inspect(conn)
        if not inspector.has_table(PROFESSOR_PROFILES_TABLE):
            return {
                "table_exists": False,
                "column_exists": False,
                "column": None,
            }
        columns = {
            column["name"]: column
            for column in inspector.get_columns(PROFESSOR_PROFILES_TABLE)
        }
        return {
            "table_exists": True,
            "column_exists": PROFESSOR_ENTITY_TYPE_COLUMN in columns,
            "column": columns.get(PROFESSOR_ENTITY_TYPE_COLUMN),
        }
    finally:
        if close:
            conn.close()


def generate_professor_entity_type_statements(
    dialect: str,
    table_exists: bool,
    column_exists: bool,
) -> list[str]:
    """Generate the additive ALTER for professor_profiles.entity_type."""
    if not table_exists or column_exists:
        return []
    is_sqlite = str(dialect).lower() == "sqlite"
    if is_sqlite:
        return [
            f"ALTER TABLE {PROFESSOR_PROFILES_TABLE} ADD COLUMN "
            f"{PROFESSOR_ENTITY_TYPE_DEFINITION}"
        ]
    return [
        f"ALTER TABLE {PROFESSOR_PROFILES_TABLE} ADD COLUMN IF NOT EXISTS "
        f"{PROFESSOR_ENTITY_TYPE_DEFINITION}"
    ]


def plan_professor_entity_type_statements(target: Any, dialect: str) -> list[str]:
    """Inspect target and plan professor_profiles.entity_type reconciliation."""
    info = check_professor_entity_type(target)
    return generate_professor_entity_type_statements(
        dialect,
        table_exists=bool(info.get("table_exists")),
        column_exists=bool(info.get("column_exists")),
    )


# ============================================================
# D-012 saved shortlist reconciliation
# ============================================================

SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_COLUMN = "scholarship_title_snapshot"
SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_TYPE = "VARCHAR(500)"
D012_ACTIVE_INDEX_NAME = "uq_saved_scholarships_user_scholarship_active"
D012_OBSOLETE_INDEX_NAME = "uq_saved_scholarships_user_scholarship"
D012_ACTIVE_INDEX_SQL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_scholarships_user_scholarship_active "
    "ON saved_scholarships (user_id, scholarship_id) "
    "WHERE scholarship_id IS NOT NULL"
)
D012_NULLABLE_TABLES: tuple[str, ...] = (
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
)


def _resolve_connection(target: Any) -> tuple[Connection, bool]:
    """Return (connection, should_close) for an Engine or Connection."""
    if isinstance(target, Connection):
        return target, False
    return target.connect(), True


def detect_duplicate_active_saved_scholarships(target: Any) -> list[dict[str, Any]]:
    """Return non-NULL duplicate active saved_scholarships groups.

    Read-only: never deletes/merges rows. Accepts an Engine or a Connection.
    """
    conn, close = _resolve_connection(target)
    try:
        inspector = inspect(conn)
        if not inspector.has_table("saved_scholarships"):
            return []
        rows = conn.execute(
            text(
                "SELECT user_id, scholarship_id, COUNT(*) AS duplicate_count "
                "FROM saved_scholarships WHERE scholarship_id IS NOT NULL "
                "GROUP BY user_id, scholarship_id HAVING COUNT(*) > 1 "
                "ORDER BY duplicate_count DESC, user_id ASC, scholarship_id ASC"
            )
        ).fetchall()
        return [
            {
                "user_id": row[0],
                "scholarship_id": row[1],
                "count": int(row[2]),
            }
            for row in rows
        ]
    finally:
        if close:
            conn.close()


def check_saved_scholarship_snapshot_column(target: Any) -> bool:
    """Return True when saved_scholarships.scholarship_title_snapshot exists."""
    conn, close = _resolve_connection(target)
    try:
        inspector = inspect(conn)
        if not inspector.has_table("saved_scholarships"):
            return False
        return any(
            column["name"] == SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_COLUMN
            for column in inspector.get_columns("saved_scholarships")
        )
    finally:
        if close:
            conn.close()


def check_d012_obsolete_uniqueness(target: Any) -> bool:
    """Return True when the obsolete full (user_id, scholarship_id) index/constraint exists."""
    conn, close = _resolve_connection(target)
    try:
        inspector = inspect(conn)
        if not inspector.has_table("saved_scholarships"):
            return False
        index_names = {
            index.get("name") for index in inspector.get_indexes("saved_scholarships")
        }
        if D012_OBSOLETE_INDEX_NAME in index_names:
            return True
        try:
            constraint_names = {
                constraint.get("name")
                for constraint in inspector.get_unique_constraints("saved_scholarships")
            }
        except Exception:
            constraint_names = set()
        return D012_OBSOLETE_INDEX_NAME in constraint_names
    finally:
        if close:
            conn.close()


def get_d012_active_index(target: Any) -> dict[str, Any] | None:
    """Return the active D-012 partial index metadata when present."""
    conn, close = _resolve_connection(target)
    try:
        inspector = inspect(conn)
        if not inspector.has_table("saved_scholarships"):
            return None
        for index in get_all_indexes_with_pragma(conn, "saved_scholarships"):
            if index.get("name") == D012_ACTIVE_INDEX_NAME:
                return index
        return None
    finally:
        if close:
            conn.close()


def d012_active_index_is_expected(index: dict[str, Any] | None) -> bool:
    """Validate the D-012 active index shape: unique, exact columns, partial."""
    if not index:
        return False
    if not bool(index.get("unique")):
        return False
    if list(index.get("column_names") or []) != ["user_id", "scholarship_id"]:
        return False
    predicate = _normalize_index_predicate(index.get("predicate"))
    predicate_known = bool(index.get("predicate_known", True))
    return predicate_known and predicate == "scholarship_id IS NOT NULL"


def generate_d012_pre_statements(
    dialect: str,
    snapshot_present: bool,
    obsolete_present: bool,
) -> list[str]:
    """Generate additive snapshot-column and obsolete-index cleanup statements."""
    statements: list[str] = []
    is_sqlite = str(dialect).lower() == "sqlite"
    if not snapshot_present:
        if is_sqlite:
            statements.append(
                "ALTER TABLE saved_scholarships ADD COLUMN "
                f"{SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_COLUMN} {SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_TYPE}"
            )
        else:
            statements.append(
                "ALTER TABLE saved_scholarships ADD COLUMN IF NOT EXISTS "
                f"{SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_COLUMN} {SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_TYPE}"
            )
    if obsolete_present:
        if is_sqlite:
            statements.append("DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship")
        else:
            # Constraint form first (drops its backing index), then standalone index.
            statements.append(
                "ALTER TABLE saved_scholarships "
                "DROP CONSTRAINT IF EXISTS uq_saved_scholarships_user_scholarship"
            )
            statements.append("DROP INDEX IF EXISTS uq_saved_scholarships_user_scholarship")
    return statements


def generate_d012_index_statements(active_index_present: bool) -> list[str]:
    return [] if active_index_present else [D012_ACTIVE_INDEX_SQL]


def detect_duplicate_legacy_ids(target: Any) -> list[dict[str, Any]]:
    """Return non-null legacy_id values that occur more than once.

    The check is read-only and never modifies scholarship records. It accepts
    either an Engine or a Connection.

    If the scholarships table or the legacy_id column does not exist (pre-migration
    state), duplicate detection is not applicable and an empty list is returned.
    This is a deterministic schema-inspection result, not an error suppression.
    """
    if isinstance(target, Connection):
        conn = target
        close = False
    else:
        conn = target.connect()
        close = True
    try:
        if not conn.engine.dialect.has_table(conn, "scholarships"):
            return []
        # Check if legacy_id column exists before querying it. On pre-migration
        # databases the column may not exist yet; querying it would raise
        # "column does not exist" which is expected and not an error.
        inspector = inspect(conn)
        columns = [col["name"] for col in inspector.get_columns("scholarships")]
        if "legacy_id" not in columns:
            return []
        rows = conn.execute(text(
            "SELECT legacy_id, COUNT(*) AS duplicate_count "
            "FROM scholarships WHERE legacy_id IS NOT NULL "
            "GROUP BY legacy_id HAVING COUNT(*) > 1 "
            "ORDER BY legacy_id"
        )).fetchall()
        return [{"legacy_id": row[0], "count": int(row[1])} for row in rows]
    finally:
        if close:
            conn.close()


# Backwards/alternate names used by tests and operators.
check_duplicate_legacy_ids = detect_duplicate_legacy_ids
find_duplicate_legacy_ids = detect_duplicate_legacy_ids
get_duplicate_legacy_ids = detect_duplicate_legacy_ids
def check_existing_image_reviews(engine: Engine) -> dict[str, Any]:
    """Inspect image_reviews table existence and indexes."""
    inspector = inspect(engine)
    exists = inspector.has_table("image_reviews")
    indexes = set()
    if exists:
        indexes = {i["name"] for i in inspector.get_indexes("image_reviews")}
    return {"exists": exists, "indexes": indexes}


def generate_image_reviews_statements(dialect: str, exists: bool, existing_indexes: set[str]) -> tuple[list[str], list[str]]:
    """Generate image_reviews create/index statements."""
    create_stmts = []
    index_stmts = []
    if not exists:
        ddl = IMAGE_REVIEWS_DDL[dialect]
        create_stmts.append(f"CREATE TABLE IF NOT EXISTS image_reviews ({ddl})")
    for idx in IMAGE_REVIEWS_INDEXES:
        idx_name = idx.split(" ON ")[0]
        if idx_name not in existing_indexes:
            index_stmts.append(f"CREATE INDEX IF NOT EXISTS {idx}")
    return create_stmts, index_stmts


# ============================================================
# Dry Run
# ============================================================
# ============================================================
# Dry Run
# ============================================================

def dry_run(engine: Engine) -> dict[str, Any]:
    """Perform a dry run of the migration."""
    dialect = "postgresql" if engine.dialect.name == "postgresql" else "sqlite"

    # Verify production database
    db_info = verify_production_database(engine)

    # Check existing tables
    table_info = check_existing_supervisor_tables(engine)
    missing_tables = [t for t, info in table_info["tables"].items() if not info["exists"]]

    # Generate statements
    create_stmts = generate_create_statements(dialect, missing_tables)
    index_stmts = generate_index_statements(engine, missing_tables, table_info)

    # Scholarship column reconciliation
    scholarship_columns = check_existing_scholarship_columns(engine)
    missing_scholarship_columns = [name for name, present in scholarship_columns.items() if not present]
    scholarship_column_stmts = generate_scholarship_column_statements(missing_scholarship_columns, dialect)

    # Scholarship unique indexes (legacy_id)
    scholarship_unique_index_stmts = []
    inspector = inspect(engine)
    existing_scholarship_indexes = {i["name"] for i in inspector.get_indexes("scholarships")} if inspector.has_table("scholarships") else set()
    for stmt in SCHOLARSHIP_UNIQUE_INDEXES:
        idx_name = stmt.split("IF NOT EXISTS ")[1].split(" ON ")[0]
        if idx_name not in existing_scholarship_indexes:
            scholarship_unique_index_stmts.append(stmt)

    # image_reviews reconciliation
    image_reviews_info = check_existing_image_reviews(engine)
    image_reviews_create_stmts, image_reviews_index_stmts = generate_image_reviews_statements(
        dialect, image_reviews_info["exists"], image_reviews_info["indexes"]
    )

    # Additional required indexes (scholarships, maintenance_runs)
    inspector = inspect(engine)
    additional_index_stmts = []
    for stmt in ADDITIONAL_INDEXES:
        idx_name = stmt.split("IF NOT EXISTS ")[1].split(" ON ")[0]
        table_name = stmt.split(" ON ")[1].split(" (")[0]
        if not inspector.has_table(table_name):
            continue
        existing_indexes = {i["name"] for i in inspector.get_indexes(table_name)}
        if idx_name not in existing_indexes:
            additional_index_stmts.append(stmt)

    nullable_relaxation_mismatches = check_nullable_relaxation_mismatches(engine)
    nullable_relaxation_statements = generate_nullable_relaxation_statements(
        nullable_relaxation_mismatches, dialect
    )

    professor_entity_type_info = check_professor_entity_type(engine)
    professor_entity_type_statements = generate_professor_entity_type_statements(
        dialect,
        table_exists=bool(professor_entity_type_info.get("table_exists")),
        column_exists=bool(professor_entity_type_info.get("column_exists")),
    )

    # D-012 saved shortlist reconciliation (snapshot column, obsolete cleanup,
    # partial unique index). Only planned when the table exists.
    inspector = inspect(engine)
    has_saved_scholarships = inspector.has_table("saved_scholarships")
    d012_snapshot_present = (
        check_saved_scholarship_snapshot_column(engine) if has_saved_scholarships else False
    )
    d012_obsolete_present = (
        check_d012_obsolete_uniqueness(engine) if has_saved_scholarships else False
    )
    d012_active_index = (
        get_d012_active_index(engine) if has_saved_scholarships else None
    )
    d012_active_index_present = d012_active_index is not None
    d012_active_index_ok = d012_active_index_is_expected(d012_active_index)
    d012_pre_statements = (
        generate_d012_pre_statements(
            dialect, d012_snapshot_present, d012_obsolete_present
        )
        if has_saved_scholarships
        else []
    )
    d012_index_statements = (
        generate_d012_index_statements(d012_active_index_present)
        if has_saved_scholarships
        else []
    )
    d012_duplicate_active_rows = (
        detect_duplicate_active_saved_scholarships(engine)
        if has_saved_scholarships
        else []
    )

    # Read-only validation result, so operators can review incorrect existing
    # objects before apply.
    validation = validate_schema(engine)

    return {
        "mode": "dry-run",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "database": db_info,
        "validation": validation,
        "supervisor_tables": table_info,
        "missing_tables": missing_tables,
        "create_statements": create_stmts,
        "index_statements": index_stmts,
        "scholarship_columns": scholarship_columns,
        "missing_scholarship_columns": missing_scholarship_columns,
        "scholarship_column_statements": scholarship_column_stmts,
        "scholarship_unique_index_statements": scholarship_unique_index_stmts,
        "duplicate_legacy_ids": detect_duplicate_legacy_ids(engine),
        "image_reviews": image_reviews_info,
        "missing_image_reviews_indexes": [idx.split(" ON ")[0] for idx in IMAGE_REVIEWS_INDEXES if idx.split(" ON ")[0] not in image_reviews_info["indexes"]],
        "image_reviews_create_statements": image_reviews_create_stmts,
        "image_reviews_index_statements": image_reviews_index_stmts,
        "additional_index_statements": additional_index_stmts,
        "nullable_relaxation_mismatches": nullable_relaxation_mismatches,
        "nullable_relaxation_statements": nullable_relaxation_statements,
        "professor_profiles_entity_type": {
            "table_exists": professor_entity_type_info.get("table_exists", False),
            "column_exists": professor_entity_type_info.get("column_exists", False),
        },
        "professor_entity_type_statements": professor_entity_type_statements,
        "d012_saved_scholarships": {
            "table_exists": has_saved_scholarships,
            "scholarship_title_snapshot_present": d012_snapshot_present,
            "obsolete_unique_present": d012_obsolete_present,
            "active_index_present": d012_active_index_present,
            "active_index_valid": d012_active_index_ok,
            "duplicate_active_rows": d012_duplicate_active_rows,
        },
        "d012_statement_count": len(d012_pre_statements) + len(d012_index_statements),
        "d012_statements": d012_pre_statements + d012_index_statements,
        "total_statements": len(create_stmts) + len(index_stmts) + len(scholarship_column_stmts) + len(scholarship_unique_index_stmts) + len(image_reviews_create_stmts) + len(image_reviews_index_stmts) + len(additional_index_stmts) + len(nullable_relaxation_statements) + len(professor_entity_type_statements) + len(d012_pre_statements) + len(d012_index_statements),
    }


# ============================================================
# Index Helpers for Validation (SQLite auto-generated indexes)
# ============================================================



def apply_migration(engine: Engine, report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Apply the migration with full transactional validation.

    The reviewed dry-run report is intentionally not trusted as an execution plan.
    After acquiring the migration lock, the schema is re-inspected and a fresh
    plan is computed from the current database state. Only objects that are still
    missing are applied, and validation runs in the same transaction.
    """
    dialect = "postgresql" if engine.dialect.name == "postgresql" else "sqlite"
    is_sqlite = dialect == "sqlite"

    # PRE-APPLY SAFETY GATE: Verify production database identity immediately before mutation.
    db_info = verify_production_database(engine)

    # PRE-APPLY SAFETY GATE: Verify backup/PITR status before any DDL
    with engine.connect() as conn:
        backup_status = verify_backup_pitr_status(conn)
        if not backup_status["verified"]:
            error_msg = "BACKUP/PITR VERIFICATION FAILED: " + json.dumps(backup_status, indent=2, default=str)
            print(f"[ERROR] {error_msg}", file=sys.stderr)
            raise RuntimeError(f"Backup/PITR gate failed: {error_msg}")
        print(f"[INFO] Backup/PITR verification passed: {backup_status['details'].get('evidence_ref', 'unknown')}")

    applied = {
        "tables_created": [],
        "indexes_created": [],
        "columns_added": [],
        "nullable_relaxed": [],
        "professor_entity_type_statements": [],
        "d012_statements": [],
        "errors": [],
    }
    validation = None

    def recompute_plan() -> tuple[
        list[str], list[str], list[str], list[str], list[str],
        list[str], list[str], list[str], list[str], list[str], list[str],
    ]:
        table_info = check_existing_supervisor_tables(engine)
        missing_tables = [t for t, info in table_info["tables"].items() if not info["exists"]]
        create_stmts = generate_create_statements(dialect, missing_tables)
        index_stmts = generate_index_statements(engine, missing_tables, table_info)

        scholarship_columns = check_existing_scholarship_columns(engine)
        missing_scholarship_columns = [name for name, present in scholarship_columns.items() if not present]
        scholarship_column_stmts = generate_scholarship_column_statements(missing_scholarship_columns, dialect)

        inspector = inspect(engine)
        existing_scholarship_indexes = {i["name"] for i in inspector.get_indexes("scholarships")} if inspector.has_table("scholarships") else set()
        scholarship_unique_index_stmts = [
            stmt for stmt in SCHOLARSHIP_UNIQUE_INDEXES
            if stmt.split("IF NOT EXISTS ")[1].split(" ON ")[0] not in existing_scholarship_indexes
        ]

        ir_info = check_existing_image_reviews(engine)
        image_reviews_create_stmts, image_reviews_index_stmts = generate_image_reviews_statements(
            dialect, ir_info["exists"], ir_info["indexes"]
        )

        inspector = inspect(engine)
        additional_index_stmts = []
        for stmt in ADDITIONAL_INDEXES:
            idx_name = stmt.split("IF NOT EXISTS ")[1].split(" ON ")[0]
            table_name = stmt.split(" ON ")[1].split(" (")[0]
            if not inspector.has_table(table_name):
                continue
            existing_indexes = {i["name"] for i in inspector.get_indexes(table_name)}
            if idx_name not in existing_indexes:
                additional_index_stmts.append(stmt)

        nullable_relaxation_mismatches = check_nullable_relaxation_mismatches(engine)
        nullable_relaxation_stmts = generate_nullable_relaxation_statements(
            nullable_relaxation_mismatches, dialect
        )

        professor_entity_type_info = check_professor_entity_type(engine)
        professor_entity_type_stmts = generate_professor_entity_type_statements(
            dialect,
            table_exists=bool(professor_entity_type_info.get("table_exists")),
            column_exists=bool(professor_entity_type_info.get("column_exists")),
        )

        inspector = inspect(engine)
        if inspector.has_table("saved_scholarships"):
            d012_pre_stmts = generate_d012_pre_statements(
                dialect,
                check_saved_scholarship_snapshot_column(engine),
                check_d012_obsolete_uniqueness(engine),
            )
            d012_index_stmts = generate_d012_index_statements(
                get_d012_active_index(engine) is not None
            )
        else:
            d012_pre_stmts = []
            d012_index_stmts = []

        return (
            create_stmts,
            index_stmts,
            scholarship_column_stmts,
            scholarship_unique_index_stmts,
            image_reviews_create_stmts,
            image_reviews_index_stmts,
            additional_index_stmts,
            nullable_relaxation_stmts,
            professor_entity_type_stmts,
            d012_pre_stmts,
            d012_index_stmts,
        )

    if is_sqlite:
        conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            conn.execute(text("BEGIN IMMEDIATE"))
            try:
                (
                    create_stmts,
                    index_stmts,
                    scholarship_column_stmts,
                    scholarship_unique_index_stmts,
                    image_reviews_create_stmts,
                    image_reviews_index_stmts,
                    additional_index_stmts,
                    nullable_relaxation_stmts,
                    professor_entity_type_stmts,
                    d012_pre_stmts,
                    d012_index_stmts,
                ) = recompute_plan()

                for stmt in create_stmts:
                    conn.execute(text(stmt))
                    stmt_parts = stmt.split()
                    if len(stmt_parts) > 5 and stmt_parts[2].upper() == "IF" and stmt_parts[3].upper() == "NOT" and stmt_parts[4].upper() == "EXISTS":
                        table_name = stmt_parts[5]
                    else:
                        table_name = stmt_parts[2]
                    applied["tables_created"].append(table_name)
                    print(f"[APPLIED] CREATE TABLE {table_name}")

                for stmt in index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in scholarship_column_stmts:
                    conn.execute(text(stmt))
                    applied["columns_added"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                duplicates = detect_duplicate_legacy_ids(conn)
                if duplicates:
                    detail = "; ".join(f"{row['legacy_id']} ({row['count']} rows)" for row in duplicates)
                    raise RuntimeError(f"Duplicate non-null legacy_id values prevent unique index creation: {detail}")

                for stmt in scholarship_unique_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in d012_pre_stmts:
                    conn.execute(text(stmt))
                    applied["d012_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                d012_duplicates = detect_duplicate_active_saved_scholarships(conn)
                if d012_duplicates:
                    detail = "; ".join(
                        f"user_id={row['user_id']}, scholarship_id={row['scholarship_id']} ({row['count']} rows)"
                        for row in d012_duplicates[:5]
                    )
                    raise RuntimeError(
                        "D-012 migration blocked: duplicate active saved_scholarships rows exist; "
                        "No rows were deleted. Resolve duplicates manually before creating "
                        f"uq_saved_scholarships_user_scholarship_active. Sample duplicates: {detail}"
                    )

                for stmt in d012_index_stmts:
                    conn.execute(text(stmt))
                    applied["d012_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in image_reviews_create_stmts:
                    conn.execute(text(stmt))
                    applied["tables_created"].append("image_reviews")
                    print(f"[APPLIED] {stmt}")
                for stmt in image_reviews_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in additional_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in nullable_relaxation_stmts:
                    conn.execute(text(stmt))
                    applied["nullable_relaxed"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in professor_entity_type_stmts:
                    conn.execute(text(stmt))
                    applied["columns_added"].append(stmt)
                    applied["professor_entity_type_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                validation = validate_schema_with_connection(conn)
                if not validation.get("valid", False):
                    error_msg = "SCHEMA VALIDATION FAILED: " + json.dumps(
                        {k: v for k, v in validation.items() if k != "table_details"},
                        indent=2,
                    )
                    print(f"[ERROR] {error_msg}", file=sys.stderr)
                    raise RuntimeError(error_msg)

                conn.execute(text("COMMIT"))
            except Exception:
                try:
                    conn.execute(text("ROLLBACK"))
                except Exception:
                    pass
                raise
        finally:
            conn.close()
    else:
            conn = engine.connect()
            trans = conn.begin()
            try:
                conn.execute(text("SELECT pg_advisory_xact_lock(991001)"))
                (
                    create_stmts,
                    index_stmts,
                    scholarship_column_stmts,
                    scholarship_unique_index_stmts,
                    image_reviews_create_stmts,
                    image_reviews_index_stmts,
                    additional_index_stmts,
                    nullable_relaxation_stmts,
                    professor_entity_type_stmts,
                    d012_pre_stmts,
                    d012_index_stmts,
                ) = recompute_plan()

                for stmt in create_stmts:
                    conn.execute(text(stmt))
                    stmt_parts = stmt.split()
                    if len(stmt_parts) > 5 and stmt_parts[2].upper() == "IF" and stmt_parts[3].upper() == "NOT" and stmt_parts[4].upper() == "EXISTS":
                        table_name = stmt_parts[5]
                    else:
                        table_name = stmt_parts[2]
                    applied["tables_created"].append(table_name)
                    print(f"[APPLIED] CREATE TABLE {table_name}")

                for stmt in index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in scholarship_column_stmts:
                    conn.execute(text(stmt))
                    applied["columns_added"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                duplicates = detect_duplicate_legacy_ids(conn)
                if duplicates:
                    detail = "; ".join(f"{row['legacy_id']} ({row['count']} rows)" for row in duplicates)
                    raise RuntimeError(f"Duplicate non-null legacy_id values prevent unique index creation: {detail}")

                for stmt in scholarship_unique_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in d012_pre_stmts:
                    conn.execute(text(stmt))
                    applied["d012_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                d012_duplicates = detect_duplicate_active_saved_scholarships(conn)
                if d012_duplicates:
                    detail = "; ".join(
                        f"user_id={row['user_id']}, scholarship_id={row['scholarship_id']} ({row['count']} rows)"
                        for row in d012_duplicates[:5]
                    )
                    raise RuntimeError(
                        "D-012 migration blocked: duplicate active saved_scholarships rows exist; "
                        "No rows were deleted. Resolve duplicates manually before creating "
                        f"uq_saved_scholarships_user_scholarship_active. Sample duplicates: {detail}"
                    )

                for stmt in d012_index_stmts:
                    conn.execute(text(stmt))
                    applied["d012_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in image_reviews_create_stmts:
                    conn.execute(text(stmt))
                    applied["tables_created"].append("image_reviews")
                    print(f"[APPLIED] {stmt}")
                for stmt in image_reviews_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in additional_index_stmts:
                    conn.execute(text(stmt))
                    applied["indexes_created"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in nullable_relaxation_stmts:
                    conn.execute(text(stmt))
                    applied["nullable_relaxed"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                for stmt in professor_entity_type_stmts:
                    conn.execute(text(stmt))
                    applied["columns_added"].append(stmt)
                    applied["professor_entity_type_statements"].append(stmt)
                    print(f"[APPLIED] {stmt}")

                validation = validate_schema_with_connection(conn)
                if not validation.get("valid", False):
                    error_msg = "SCHEMA VALIDATION FAILED: " + json.dumps(
                        {k: v for k, v in validation.items() if k != "table_details"},
                        indent=2,
                    )
                    print(f"[ERROR] {error_msg}", file=sys.stderr)
                    raise RuntimeError(error_msg)

                trans.commit()
            except Exception:
                if trans.is_active:
                    trans.rollback()
                raise
            finally:
                conn.close()

    return {
        "mode": "apply",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "database": db_info,
        "applied": applied,
        "validation": validation,
    }


# ============================================================
# Schema Validation - Exact, Dialect-Aware
# ============================================================

def normalize_on_delete(on_delete: str) -> str:
    """Normalize ON DELETE action for comparison."""
    if not on_delete:
        return "NO ACTION"
    on_delete = on_delete.upper().strip()
    # Normalize variations
    if on_delete == "ON DELETE RESTRICT" or on_delete == "RESTRICT":
        return "RESTRICT"
    if on_delete == "ON DELETE CASCADE" or on_delete == "CASCADE":
        return "CASCADE"
    if on_delete == "ON DELETE SET NULL" or on_delete == "SET NULL":
        return "SET NULL"
    if on_delete == "ON DELETE NO ACTION" or on_delete == "NO ACTION":
        return "NO ACTION"
    if on_delete == "ON DELETE SET DEFAULT" or on_delete == "SET DEFAULT":
        return "SET DEFAULT"
    return on_delete


def normalize_type(dialect: str, type_str: Any) -> str:
    """Normalize type string for dialect-aware comparison.

    Preserves length specifications for relevant type dimensions:
    - VARCHAR length
    - NUMERIC precision/scale
    - timestamp timezone
    - dialect-specific equivalent types
    """
    if type_str is None:
        return ""

    text_value = str(type_str).upper().strip()

    # Handle common aliases first
    text_value = text_value.replace("TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ")
    text_value = text_value.replace("TIMESTAMP WITHOUT TIME ZONE", "TIMESTAMP")
    text_value = text_value.replace("CHARACTER VARYING", "VARCHAR")
    text_value = text_value.replace("CHAR VARYING", "VARCHAR")

    # SQLite uses NUMERIC for what PostgreSQL calls TIMESTAMPTZ (Unix timestamp)
    # and commonly reflects timestamps as DATETIME.
    if dialect == "sqlite":
        text_value = text_value.replace("TIMESTAMPTZ", "NUMERIC")
        text_value = text_value.replace("TIMESTAMP", "DATETIME")
        text_value = text_value.replace("NUMERIC", "DECIMAL")
    else:
        text_value = text_value.replace("NUMERIC", "DECIMAL")

    return re.sub(r"\s+", " ", text_value).strip()


def types_match(dialect: str, expected_type: str, actual_type: Any) -> bool:
    """Check if types match with dialect awareness."""
    norm_expected = normalize_type(dialect, expected_type)
    actual_text = str(actual_type)
    # SQLAlchemy renders both PostgreSQL TIMESTAMP variants as ``TIMESTAMP``
    # in str(); the timezone flag is the distinguishing schema detail.
    if (
        dialect == "postgresql"
        and actual_text.upper().startswith("TIMESTAMP")
        and getattr(actual_type, "timezone", False)
    ):
        actual_text = "TIMESTAMP WITH TIME ZONE"
    norm_actual = normalize_type(dialect, actual_text)
    return norm_expected == norm_actual


def defaults_match(expected: Any, actual: Any) -> bool:
    """Compare defaults while normalizing harmless PostgreSQL rendering."""
    if expected is None or actual is None:
        return expected is actual

    def canonical(value: Any) -> str:
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        rendered = re.sub(r"\s+", " ", str(value).strip())
        if rendered == "0":
            return "FALSE"
        if rendered == "1":
            return "TRUE"
        if rendered.lower() in {"true", "false"}:
            return rendered.upper()
        if re.fullmatch(r"now\(\)(?:::timestamp(?: with time zone)?)?", rendered, re.IGNORECASE):
            return "NOW()"
        if rendered.lower() == "current_timestamp":
            return "NOW()"
        literal = re.fullmatch(
            r"('(?:''|[^'])*')(?:\s*::\s*[a-z_][a-z_ ]*(?:\(\d+(?:,\s*\d+)?\))?)?",
            rendered,
            re.IGNORECASE,
        )
        if literal:
            return literal.group(1)
        return rendered

    return canonical(expected) == canonical(actual)





# ============================================================
# Index Helpers for Validation
# ============================================================

def _sqlite_index_sql(conn: Connection, index_name: str) -> str | None:
    row = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='index' AND name = :name"),
        {"name": index_name},
    ).fetchone()
    return row[0] if row and row[0] is not None else None


def _extract_sqlite_index_predicate(index_sql: str | None) -> str | None:
    if not index_sql:
        return None
    match = re.search(r"\bWHERE\s+(.+)$", str(index_sql), flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return _normalize_index_predicate(match.group(1))


def _postgresql_index_predicate_info(
    conn: Connection, schema: str | None, table_name: str, index_name: str
) -> tuple[str | None, bool]:
    """Return (predicate, predicate_known).

    predicate_known is False when PostgreSQL reports the index as partial but the
    predicate expression cannot be retrieved from authoritative catalog metadata.
    """
    schema = schema or "public"
    row = conn.execute(
        text(
            """
            SELECT pg_get_expr(i.indpred, i.indrelid) AS predicate, i.indpred IS NOT NULL AS is_partial
            FROM pg_index i
            JOIN pg_class idx ON idx.oid = i.indexrelid
            JOIN pg_class tbl ON tbl.oid = i.indrelid
            JOIN pg_namespace ns ON ns.oid = tbl.relnamespace
            WHERE ns.nspname = :schema AND tbl.relname = :table_name AND idx.relname = :index_name
            """
        ),
        {"schema": schema, "table_name": table_name, "index_name": index_name},
    ).fetchone()
    if not row:
        # If not found in catalog, treat as unrestricted/known absent predicate.
        return None, True
    is_partial = bool(row[1])
    predicate = _normalize_index_predicate(row[0]) if row[0] is not None else None
    if is_partial and predicate is None:
        return None, False
    return predicate, True


def get_all_indexes_with_pragma(conn: Connection, table_name: str) -> list[dict]:
    """Get all indexes with normalized columns, uniqueness, predicate, and predicate_known.

    Uses the provided connection so validation can observe uncommitted DDL within
    the same transaction. Does not treat missing predicate metadata as proof that
    an index is unrestricted when partiality is indicated but the predicate cannot
    be recovered.
    """
    dialect = conn.engine.dialect.name
    if dialect == "sqlite":
        result = conn.execute(text(f'PRAGMA index_list("{table_name}")'))
        indexes = []
        for row in result:
            # PRAGMA index_list: (seq, name, unique, origin, partial)
            idx_name = row[1]
            is_unique = bool(row[2])
            partial_flag = bool(row[4]) if len(row) > 4 else False
            col_result = conn.execute(text(f'PRAGMA index_info("{idx_name}")'))
            columns = [col_row[2] for col_row in col_result]
            predicate = None
            predicate_known = True
            if partial_flag:
                predicate = _extract_sqlite_index_predicate(_sqlite_index_sql(conn, idx_name))
                predicate_known = predicate is not None
            indexes.append({
                "name": idx_name,
                "unique": is_unique,
                "column_names": columns,
                "predicate": predicate,
                "predicate_known": predicate_known,
                "partial": partial_flag,
            })
        return indexes

    # PostgreSQL (and others via inspector + PG catalog fallback for predicate)
    inspector = inspect(conn)
    schema = getattr(inspector, "default_schema_name", None) or "public"
    indexes = []
    for i in inspector.get_indexes(table_name):
        name = i.get("name")
        dialect_options = i.get("dialect_options") or {}
        pg_opts = dialect_options.get("postgresql", {}) if isinstance(dialect_options, dict) else {}
        predicate = None
        predicate_known = True

        if "where" in pg_opts and pg_opts.get("where") is not None:
            predicate = _normalize_index_predicate(pg_opts.get("where"))
        elif i.get("predicate") is not None:
            predicate = _normalize_index_predicate(i.get("predicate"))
        else:
            predicate, predicate_known = _postgresql_index_predicate_info(conn, schema, table_name, name)

        indexes.append({
            "name": name,
            "unique": bool(i.get("unique", False)),
            "column_names": list(i.get("column_names") or []),
            "predicate": predicate,
            "predicate_known": predicate_known,
        })
    return indexes



def validate_schema_with_connection(conn: Connection) -> dict[str, Any]:
    """Validate schema against canonical DDL using the given transaction connection.

    This allows validation within the same transaction as DDL application.
    """
    # Use the connection directly for inspection to see uncommitted DDL
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())
    dialect = "postgresql" if conn.engine.dialect.name == "postgresql" else "sqlite"
    expected_schema = get_expected_schema(dialect)

    validation = {
        "valid": True,
        "missing_tables": [],
        "table_details": {},
        "column_validation": {},
        "index_validation": {},
        "foreign_key_validation": {},
        "constraint_validation": {},
        "composite_unique_validation": {},
    }

    for table_name in REQUIRED_NEW_TABLES:
        expected = expected_schema.get(table_name, {})

        if table_name not in existing_tables:
            validation["valid"] = False
            validation["missing_tables"].append(table_name)
            validation["table_details"][table_name] = {"exists": False}
            continue

        # Get actual schema using the SAME connection
        column_info = inspector.get_columns(table_name)
        actual_columns = {c["name"]: c for c in column_info}
        # Get ALL indexes including SQLite auto-generated unique constraint indexes
        actual_indexes = get_all_indexes_with_pragma(conn, table_name)
        actual_foreign_keys = inspector.get_foreign_keys(table_name)
        actual_pk = inspector.get_pk_constraint(table_name)

        expected_columns = expected.get("columns", {})
        expected_composite = expected.get("composite_constraints", [])
        expected_fks = expected.get("foreign_keys", [])
        expected_indexes = expected.get("indexes", [])

        table_ok = True

        # Column validation
        column_results = {}
        # Get primary key info once
        pk_info = inspector.get_pk_constraint(table_name).get("constrained_columns", [])
        for col_name, expected_col in expected_columns.items():
            actual_col = actual_columns.get(col_name)
            if not actual_col:
                column_results[col_name] = {"status": "MISSING", "expected": expected_col}
                table_ok = False
                continue

            # Exact type matching (dialect-aware)
            actual_type = actual_col.get("type", "")
            type_ok = types_match(dialect, expected_col["type"], actual_type)

            # Check nullable
            expected_nullable = expected_col["nullable"]
            actual_nullable = actual_col.get("nullable", True)
            nullable_ok = expected_nullable == actual_nullable

            # Check primary key
            expected_pk = expected_col["primary_key"]
            actual_pk_bool = col_name in pk_info
            pk_ok = expected_pk == actual_pk_bool

            # Primary key columns are implicitly NOT NULL
            if expected_pk:
                nullable_ok = True

            # Validate PostgreSQL GENERATED ALWAYS AS IDENTITY for canonical ID columns
            identity_ok = True
            identity_actual = actual_col.get("identity")
            if dialect == "postgresql" and expected_pk and col_name == "id":
                always = None
                if identity_actual is None or identity_actual is False:
                    identity_ok = False
                elif isinstance(identity_actual, str):
                    upper = identity_actual.upper()
                    identity_ok = upper == "ALWAYS"
                    if upper == "BY DEFAULT":
                        always = False
                elif isinstance(identity_actual, dict):
                    if "always" in identity_actual:
                        always = identity_actual.get("always")
                        identity_ok = bool(always) is True
                    elif "generated" in identity_actual:
                        gen = str(identity_actual.get("generated", "")).upper()
                        identity_ok = gen == "ALWAYS"
                        if gen == "BY DEFAULT":
                            always = False
                    else:
                        identity_ok = False
                else:
                    # SQLAlchemy 2.x may reflect an Identity object
                    if hasattr(identity_actual, "always"):
                        try:
                            always = getattr(identity_actual, "always")
                        except Exception:
                            always = None
                        identity_ok = bool(always) is True
                    elif hasattr(identity_actual, "get"):
                        try:
                            if "always" in identity_actual:
                                always = identity_actual.get("always")
                                identity_ok = bool(always) is True
                            elif "generated" in identity_actual:
                                gen = str(identity_actual.get("generated", "")).upper()
                                identity_ok = gen == "ALWAYS"
                                if gen == "BY DEFAULT":
                                    always = False
                            else:
                                identity_ok = False
                        except Exception:
                            identity_ok = False
                    else:
                        identity_ok = False
                # Reject missing identity, BY DEFAULT, or unrecognized metadata.
                if always is False:
                    identity_ok = False

            # Check unique (column-level)
            expected_unique = expected_col["unique"]
            actual_unique = actual_col.get("unique", False)
            unique_ok = expected_unique == actual_unique

            # Check default value
            expected_default = expected_col.get("default")
            actual_default = actual_col.get("default")
            default_ok = True

            # Default validation: both expected and actual must match exactly
            # If expected has a default, actual must have the same default
            # If expected has no default, actual must not have a default
            default_ok = defaults_match(expected_default, actual_default)

            actual_type_label = str(actual_type)
            if (
                dialect == "postgresql"
                and actual_type_label.upper().startswith("TIMESTAMP")
                and getattr(actual_type, "timezone", False)
            ):
                actual_type_label = "TIMESTAMP WITH TIME ZONE"

            col_ok = type_ok and nullable_ok and pk_ok and unique_ok and default_ok and identity_ok
            if not col_ok:
                table_ok = False

            column_results[col_name] = {
                "status": "OK" if col_ok else "MISMATCH",
                "expected": expected_col,
                "actual": {
                    "type": actual_type_label,
                    "nullable": actual_nullable,
                    "primary_key": actual_pk_bool,
                    "unique": actual_unique,
                    "default": actual_default,
                    "identity": actual_col.get("identity") if dialect == "postgresql" and expected_pk and col_name == "id" else None,
                },
                "checks": {
                    "type": type_ok,
                    "nullable": nullable_ok,
                    "primary_key": pk_ok,
                    "unique": unique_ok,
                    "default": default_ok,
                    "identity": identity_ok,
                },
            }

        # Check for unexpected extra columns
        extra_columns = set(actual_columns.keys()) - set(expected_columns.keys())
        for col_name in extra_columns:
            if col_name not in ("id", "created_at", "updated_at"):
                column_results[col_name] = {"status": "UNEXPECTED", "actual": actual_columns[col_name]}
                table_ok = False

        validation["column_validation"][table_name] = {
            "all_columns_ok": all(r.get("status") == "OK" for r in column_results.values()),
            "columns": column_results,
            "expected_count": len(expected_columns),
            "actual_count": len(actual_columns),
        }

        # Composite unique constraint validation
        composite_results = []
        for expected_comp in expected.get("composite_constraints", []):
            if expected_comp.get("type") != "UNIQUE":
                continue
            found = False
            rejected_partial = False
            expected_cols = list(expected_comp.get("columns") or [])
            # Search ALL matching unique indexes. We must continue searching after
            # rejecting a partial unique index, because a later unrestricted
            # matching unique index may satisfy the constraint.
            for idx in actual_indexes:
                if not bool(idx.get("unique")):
                    continue
                if list(idx.get("column_names") or []) != expected_cols:
                    continue
                predicate = _normalize_index_predicate(idx.get("predicate"))
                predicate_known = bool(idx.get("predicate_known", True))
                # An unrestricted UNIQUE constraint is required. Reject partial unique
                # indexes and reject indeterminate indexes where partiality cannot be
                # proven absent from authoritative metadata.
                if predicate is not None or not predicate_known:
                    # This matching unique index is partial or indeterminate; it cannot
                    # satisfy the unrestricted UNIQUE constraint. Continue searching.
                    rejected_partial = True
                    continue
                # Found a valid unrestricted unique index matching the constraint.
                found = True
                break
            if found:
                composite_results.append({
                    "name": expected_comp.get("name"),
                    "columns": expected_cols,
                    "found": True,
                })
            else:
                composite_results.append({
                    "name": expected_comp.get("name"),
                    "columns": expected_cols,
                    "found": False,
                    "reason": "partial_unique_index_rejected" if rejected_partial else "no_matching_index",
                })
                table_ok = False

        validation["composite_unique_validation"][table_name] = {
            "expected": expected.get("composite_constraints", []),
            "results": composite_results,
        }

        # Index validation - exact columns, order, uniqueness, and predicate.
        # Match by attributes, not just name.
        missing_indexes = []
        index_details = {}
        expected_indexes_list = expected.get("indexes", [])
        for expected_idx in expected_indexes_list:
            expected_cols = list(expected_idx.get("columns", []))
            expected_unique = bool(expected_idx.get("unique", False))
            expected_predicate = _normalize_index_predicate(expected_idx.get("predicate"))
            expected_name = expected_idx.get("name")

            found = False
            for actual_idx in actual_indexes:
                actual_cols = list(actual_idx.get("column_names") or [])
                actual_unique = bool(actual_idx.get("unique", False))
                actual_predicate = _normalize_index_predicate(actual_idx.get("predicate"))
                actual_predicate_known = bool(actual_idx.get("predicate_known", True))

                if actual_cols != expected_cols or actual_unique != expected_unique:
                    continue

                if expected_predicate is None:
                    # Unrestricted index required: reject partial or indeterminate indexes.
                    if actual_predicate is not None or not actual_predicate_known:
                        continue
                else:
                    # Partial index required: predicate must be known and match (normalized).
                    if not actual_predicate_known or actual_predicate != expected_predicate:
                        continue

                found = True
                index_details[expected_name] = {
                    "found": True,
                    "unique": actual_unique,
                    "columns": actual_cols,
                    "predicate": actual_predicate,
                }
                break

            if not found:
                missing_indexes.append(expected_name)
                table_ok = False
                index_details[expected_name] = {
                    "found": False,
                    "expected_columns": expected_cols,
                    "expected_unique": expected_unique,
                    "expected_predicate": expected_predicate,
                }

        validation["index_validation"][table_name] = {
            "expected_count": len(expected.get("indexes", [])),
            "actual_count": len(actual_indexes),
            "missing": missing_indexes,
            "details": index_details,
            "all_present": len(missing_indexes) == 0,
        }
        if missing_indexes:
            table_ok = False
        # Foreign key validation with exact constrained/referred columns and ON DELETE
        fk_results = []
        actual_foreign_keys = inspector.get_foreign_keys(table_name)
        dialect = "postgresql" if conn.engine.dialect.name == "postgresql" else "sqlite"

        for expected_fk in expected.get("foreign_keys", []):
            # Match by constrained columns AND referred table
            found = False
            for actual_fk in actual_foreign_keys:
                actual_cols = actual_fk.get("constrained_columns", [])
                expected_cols = expected_fk.get("constrained_columns", [])
                if (actual_cols == expected_cols and
                    actual_fk.get("referred_table") == expected_fk.get("referred_table")):
                    found = True
                    # SQLite's SQLAlchemy inspector often omits ON DELETE for inline
                    # foreign keys; recover the action from PRAGMA foreign_key_list
                    # so the canonical CASCADE / SET NULL / RESTRICT contract is
                    # still verifiable.
                    if dialect == "sqlite":
                        raw_on_delete = (actual_fk.get("options") or {}).get("ondelete")
                        if not raw_on_delete:
                            try:
                                pragma_rows = conn.execute(
                                    text(f'PRAGMA foreign_key_list("{table_name}")')
                                ).fetchall()
                                for prow in pragma_rows:
                                    # prow: (id, seq, table, from, to, on_update, on_delete, match)
                                    if (
                                        len(prow) >= 7
                                        and prow[2] == actual_fk.get("referred_table")
                                        and prow[3] in (actual_fk.get("constrained_columns") or [])
                                    ):
                                        raw_on_delete = prow[6]
                                        break
                            except Exception:
                                raw_on_delete = None
                        actual_on_delete = normalize_on_delete(raw_on_delete or "NO ACTION")
                    else:
                        actual_on_delete = normalize_on_delete(
                            actual_fk.get("options", {}).get("ondelete", "NO ACTION")
                        )
                    expected_on_delete = normalize_on_delete(expected_fk.get("on_delete", "NO ACTION"))

                    # For SQLite, RESTRICT in DDL maps to NO ACTION in actual (SQLite doesn't support ON DELETE RESTRICT)
                    if dialect == "sqlite" and expected_on_delete == "RESTRICT" and actual_on_delete == "NO ACTION":
                        on_delete_match = True
                    else:
                        on_delete_match = actual_on_delete == expected_on_delete

                    if not on_delete_match:
                        fk_results.append({
                            "constrained_columns": expected_cols,
                            "referred_table": expected_fk.get("referred_table"),
                            "status": "ON_DELETE_MISMATCH",
                            "expected_on_delete": expected_on_delete,
                            "actual_on_delete": actual_on_delete,
                        })
                        table_ok = False
                    else:
                        # Verify referred columns match
                        actual_ref_cols = actual_fk.get("referred_columns", [])
                        expected_ref_cols = expected_fk.get("referred_columns", [])
                        ref_cols_match = actual_ref_cols == expected_ref_cols
                        if not ref_cols_match:
                            fk_results.append({
                                "constrained_columns": expected_cols,
                                "referred_table": expected_fk.get("referred_table"),
                                "status": "REFERRED_COLUMNS_MISMATCH",
                                "expected_referred_columns": expected_ref_cols,
                                "actual_referred_columns": actual_ref_cols,
                            })
                            table_ok = False
                        else:
                            fk_results.append({
                                "constrained_columns": expected_cols,
                                "referred_table": expected_fk.get("referred_table"),
                                "status": "OK",
                                "on_delete": actual_on_delete,
                            })
                    break
            if not found:
                fk_results.append({
                    "constrained_columns": expected_fk.get("constrained_columns", []),
                    "referred_table": expected_fk.get("referred_table"),
                    "status": "MISSING",
                })
                table_ok = False

        validation["foreign_key_validation"][table_name] = {
            "expected_count": len(expected.get("foreign_keys", [])),
            "actual_count": len(actual_foreign_keys),
            "details": fk_results,
            "all_ok": all(fk.get("status") == "OK" for fk in fk_results),
        }

        # Constraint validation (column-level unique + PK)
        unique_cols = [c for c, r in column_results.items() if r.get("status") == "OK" and r.get("expected", {}).get("unique")]
        pk_cols = [c for c, r in column_results.items() if r.get("status") == "OK" and r.get("expected", {}).get("primary_key")]

        validation["constraint_validation"][table_name] = {
            "unique_columns": unique_cols,
            "primary_key_columns": pk_cols,
        }

        validation["table_details"][table_name] = {
            "exists": True,
            "column_count": len(actual_columns),
            "columns": list(actual_columns.keys()),
            "primary_key": inspector.get_pk_constraint(table_name).get("constrained_columns", []),
            "has_required_columns": table_ok,
        }

        if not table_ok:
            validation["valid"] = False

    # Scholarship additional columns validation
    scholarship_column_results = {}
    scholarship_columns_ok = True
    try:
        actual_scholarship_columns = {c["name"]: c for c in inspector.get_columns("scholarships")}
    except Exception:
        actual_scholarship_columns = {}
    for col_name, col_type in SCHOLARSHIP_ADDITIONS.items():
        actual = actual_scholarship_columns.get(col_name)
        if actual is None:
            scholarship_column_results[col_name] = {"status": "MISSING"}
            scholarship_columns_ok = False
            continue
        expected_type_match = re.match(r"^([A-Za-z_]+(?:\([^)]*\))?)", col_type.strip())
        expected_type = expected_type_match.group(1) if expected_type_match else col_type.split()[0]
        expected_nullable = "NOT NULL" not in col_type.upper() and "PRIMARY KEY" not in col_type.upper()
        expected_unique = "UNIQUE" in col_type.upper()
        default_match = re.search(r"DEFAULT\s+(.+)", col_type, re.IGNORECASE)
        expected_default = default_match.group(1).strip() if default_match else None

        actual_type_obj = actual.get("type", "")
        actual_type = str(actual_type_obj)
        if dialect == "postgresql":
            type_ok = types_match(dialect, expected_type, actual_type_obj)
        else:
            # SQLite reflects TIMESTAMPTZ columns as DATETIME in this schema.
            if expected_type == "TIMESTAMPTZ" and actual_type.upper() in {"DATETIME", "TIMESTAMP", "NUMERIC"}:
                type_ok = True
            else:
                type_ok = types_match(dialect, expected_type, actual_type_obj)
        nullable_ok = (expected_nullable == actual.get("nullable", True)) or ("PRIMARY KEY" in col_type.upper())

        actual_unique = bool(actual.get("unique", False))
        if expected_unique:
            if not actual_unique:
                try:
                    actual_unique = any(
                        idx.get("unique")
                        and idx.get("column_names") == [col_name]
                        and not _index_has_predicate(idx)
                        for idx in inspector.get_indexes("scholarships")
                    )
                except Exception:
                    actual_unique = False
            if not actual_unique:
                try:
                    actual_unique = any(
                        (uc.get("column_names") or []) == [col_name]
                        for uc in inspector.get_unique_constraints("scholarships")
                    )
                except Exception:
                    actual_unique = False
        else:
            # Do not accept an unexpected uniqueness constraint as a match.
            pass
        unique_ok = (expected_unique == actual_unique)

        default_ok = defaults_match(expected_default, actual.get("default"))
        col_ok = type_ok and nullable_ok and unique_ok and default_ok
        if not col_ok:
            scholarship_columns_ok = False
        scholarship_column_results[col_name] = {
            "status": "OK" if col_ok else "MISMATCH",
            "expected_type": col_type,
            "actual_type": str(actual.get("type", "")),
            "type_ok": type_ok,
            "nullable_ok": nullable_ok,
            "unique_ok": unique_ok,
            "default_ok": default_ok,
        }
    validation["scholarship_column_validation"] = {
        "all_ok": scholarship_columns_ok,
        "columns": scholarship_column_results,
        "expected_count": len(SCHOLARSHIP_ADDITIONS),
        "actual_count": len(actual_scholarship_columns),
    }
    if not scholarship_columns_ok:
        validation["valid"] = False

    # Canonical required unique index on scholarships.legacy_id. This is validated
    # as an index definition, not inferred from column-level UNIQUE metadata.
    legacy_id_index_name = "uq_scholarships_legacy_id"
    legacy_id_index_result = {"status": "MISSING", "required": True}
    legacy_id_duplicates = []
    legacy_id_index_ok = False
    if not inspector.has_table("scholarships"):
        legacy_id_index_result = {"status": "TABLE_MISSING", "required": True}
    else:
        legacy_id_duplicates = detect_duplicate_legacy_ids(conn)
        actual_legacy_indexes = get_all_indexes_with_pragma(conn, "scholarships")
        matching = [idx for idx in actual_legacy_indexes if idx.get("name") == legacy_id_index_name]
        if not matching:
            legacy_id_index_result = {
                "status": "MISSING",
                "required": True,
                "expected_name": legacy_id_index_name,
                "expected_unique": True,
                "expected_columns": ["legacy_id"],
                "expected_partial": False,
            }
        else:
            actual = matching[0]
            actual_cols = list(actual.get("column_names") or [])
            actual_unique = bool(actual.get("unique", False))
            actual_predicate = _normalize_index_predicate(actual.get("predicate"))
            actual_predicate_known = bool(actual.get("predicate_known", True))
            checks = {
                "exists": True,
                "unique": actual_unique,
                "columns_exact": actual_cols == ["legacy_id"],
                "not_partial": actual_predicate is None,
                "predicate_known": actual_predicate_known,
                "not_composite": len(actual_cols) == 1,
            }
            if all(checks.values()):
                legacy_id_index_result = {
                    "status": "OK",
                    "required": True,
                    "name": legacy_id_index_name,
                    "unique": actual_unique,
                    "columns": actual_cols,
                    "partial": False,
                }
                legacy_id_index_ok = True
            else:
                legacy_id_index_result = {
                    "status": "MISMATCH",
                    "required": True,
                    "expected_name": legacy_id_index_name,
                    "actual_name": actual.get("name"),
                    "checks": checks,
                    "actual_unique": actual_unique,
                    "actual_columns": actual_cols,
                    "actual_predicate": actual_predicate,
                    "actual_predicate_known": actual_predicate_known,
                }
    if legacy_id_duplicates:
        legacy_id_index_result = dict(legacy_id_index_result)
        legacy_id_index_result["duplicate_legacy_ids"] = legacy_id_duplicates
        legacy_id_index_ok = False
    if not legacy_id_index_ok:
        validation["valid"] = False

    validation["legacy_id_unique_index_validation"] = {
        "index_name": legacy_id_index_name,
        "required": True,
        "result": legacy_id_index_result,
        "all_ok": legacy_id_index_ok,
        "duplicate_legacy_ids": legacy_id_duplicates,
    }
    validation["scholarship_unique_index_validation"] = validation["legacy_id_unique_index_validation"]
    validation["unique_index_validation"] = validation["legacy_id_unique_index_validation"]

    # Additional indexes validation (scholarships, maintenance_runs).
    # Both parent tables are mandatory production tables. A missing parent table
    # or missing/incorrect index is a validation failure; never silently skip a
    # required object.
    additional_index_results = {}
    additional_indexes_ok = True
    for stmt in ADDITIONAL_INDEXES:
        idx_name = stmt.split("IF NOT EXISTS ")[1].split(" ON ")[0]
        table_name = stmt.split(" ON ")[1].split(" (")[0]
        expected_cols = [c.strip() for c in stmt.split("(")[1].rstrip(")").split(",")]
        if not inspector.has_table(table_name):
            additional_index_results[idx_name] = {
                "status": "TABLE_MISSING",
                "table": table_name,
                "required": True,
            }
            additional_indexes_ok = False
            continue
        actual_indexes = {i["name"]: i for i in inspector.get_indexes(table_name)}
        actual = actual_indexes.get(idx_name)
        if actual is None:
            additional_index_results[idx_name] = {"status": "MISSING", "required": True}
            additional_indexes_ok = False
            continue
        actual_cols = actual.get("column_names", [])
        actual_unique = bool(actual.get("unique", False))
        expected_unique = "UNIQUE" in stmt.upper()
        actual_partial = _index_has_predicate(actual)
        if actual_cols != expected_cols or actual_unique != expected_unique or actual_partial:
            additional_index_results[idx_name] = {
                "status": "MISMATCH",
                "expected_columns": expected_cols,
                "actual_columns": actual_cols,
                "expected_unique": expected_unique,
                "actual_unique": actual_unique,
                "actual_partial": actual_partial,
                "required": True,
            }
            additional_indexes_ok = False
        else:
            additional_index_results[idx_name] = {"status": "OK", "required": True}

    validation["additional_index_validation"] = {
        "expected_count": len(ADDITIONAL_INDEXES),
        "indexes": additional_index_results,
        "all_ok": additional_indexes_ok,
    }
    if not additional_indexes_ok:
        validation["valid"] = False

    # image_reviews validation: columns, PK, FK, indexes
    image_reviews_exists = inspector.has_table("image_reviews")
    image_reviews_ok = image_reviews_exists
    image_reviews_column_results = {}
    image_reviews_pk_ok = False
    image_reviews_fk_ok = False
    image_reviews_index_results = {}

    if image_reviews_exists:
        actual_ir_columns = {c["name"]: c for c in inspector.get_columns("image_reviews")}
        for col_name, col_type in IMAGE_REVIEWS_COLUMNS.items():
            actual = actual_ir_columns.get(col_name)
            if actual is None:
                image_reviews_column_results[col_name] = {"status": "MISSING"}
                image_reviews_ok = False
                continue
            expected_type_match = re.match(r"^([A-Za-z_]+(?:\([^)]*\))?)", col_type.strip())
            expected_type = expected_type_match.group(1) if expected_type_match else col_type.split()[0]
            expected_nullable = "NOT NULL" not in col_type.upper() and "PRIMARY KEY" not in col_type.upper()
            default_match = re.search(r"DEFAULT\s+(.+)", col_type, re.IGNORECASE)
            expected_default = default_match.group(1).strip() if default_match else None
            actual_type_obj = actual.get("type", "")
            actual_type = str(actual_type_obj)
            if dialect == "postgresql":
                type_ok = types_match(dialect, expected_type, actual_type_obj)
            elif expected_type == "TIMESTAMPTZ" and actual_type.upper() in {"DATETIME", "TIMESTAMP", "NUMERIC"}:
                type_ok = True
            else:
                type_ok = types_match(dialect, expected_type, actual_type_obj)
            nullable_ok = (expected_nullable == actual.get("nullable", True)) or ("PRIMARY KEY" in col_type.upper())
            default_ok = defaults_match(expected_default, actual.get("default"))
            col_ok = type_ok and nullable_ok and default_ok
            if not col_ok:
                image_reviews_ok = False
            image_reviews_column_results[col_name] = {
                "status": "OK" if col_ok else "MISMATCH",
                "type_ok": type_ok,
                "nullable_ok": nullable_ok,
                "default_ok": default_ok,
            }

        # PK
        pk = inspector.get_pk_constraint("image_reviews")
        pk_cols = pk.get("constrained_columns", []) if pk else []
        image_reviews_pk_ok = (pk_cols == ["id"])
        if not image_reviews_pk_ok:
            image_reviews_ok = False

        # FK
        actual_fks = inspector.get_foreign_keys("image_reviews")
        fk_ok = any(
            fk.get("constrained_columns") == ["scholarship_id"]
            and fk.get("referred_table") == "scholarships"
            and fk.get("referred_columns") == ["id"]
            and (fk.get("options", {}).get("ondelete") or "NO ACTION").upper().replace("_", " ") == "NO ACTION"
            for fk in actual_fks
        )
        image_reviews_fk_ok = fk_ok
        if not fk_ok:
            image_reviews_ok = False

        # Indexes
        actual_ir_indexes = {i["name"]: i for i in inspector.get_indexes("image_reviews")}
        for idx in IMAGE_REVIEWS_INDEXES:
            idx_name = idx.split(" ON ")[0]
            if idx_name not in actual_ir_indexes:
                image_reviews_ok = False
                image_reviews_index_results[idx_name] = {"status": "MISSING"}
                continue
            actual_idx = actual_ir_indexes[idx_name]
            expected_cols = idx.split("(")[1].rstrip(")").split(",")
            expected_cols = [c.strip() for c in expected_cols]
            actual_cols = actual_idx.get("column_names", [])
            actual_unique = bool(actual_idx.get("unique", False))
            actual_partial = _index_has_predicate(actual_idx)
            if actual_cols != expected_cols or actual_unique or actual_partial:
                image_reviews_ok = False
                image_reviews_index_results[idx_name] = {
                    "status": "MISMATCH",
                    "expected_columns": expected_cols,
                    "actual_columns": actual_cols,
                    "expected_unique": False,
                    "actual_unique": actual_unique,
                    "actual_partial": actual_partial,
                }
            else:
                image_reviews_index_results[idx_name] = {"status": "OK"}

    validation["image_reviews_validation"] = {
        "exists": image_reviews_exists,
        "columns": image_reviews_column_results,
        "primary_key_ok": image_reviews_pk_ok,
        "foreign_key_ok": image_reviews_fk_ok,
        "indexes": image_reviews_index_results,
        "all_ok": image_reviews_ok,
    }
    if not image_reviews_ok:
        validation["valid"] = False

    # professor_profiles.entity_type validation (supervisor discovery
    # discriminator). Missing table/column or a shape mismatch fails closed.
    expected_entity_type = {
        "type": PROFESSOR_ENTITY_TYPE_TYPE,
        "nullable": False,
        "default": PROFESSOR_ENTITY_TYPE_DEFAULT,
    }
    professor_entity_type_validation: dict[str, Any]
    if not inspector.has_table(PROFESSOR_PROFILES_TABLE):
        professor_entity_type_validation = {
            "table": PROFESSOR_PROFILES_TABLE,
            "column": PROFESSOR_ENTITY_TYPE_COLUMN,
            "table_exists": False,
            "present": False,
            "status": "TABLE_MISSING",
            "expected": expected_entity_type,
            "actual": None,
            "checks": {
                "present": False,
                "type": False,
                "nullable": False,
                "default": False,
            },
            "all_ok": False,
        }
        validation["valid"] = False
    else:
        professor_columns = {
            column["name"]: column
            for column in inspector.get_columns(PROFESSOR_PROFILES_TABLE)
        }
        actual_entity_type = professor_columns.get(PROFESSOR_ENTITY_TYPE_COLUMN)
        if actual_entity_type is None:
            professor_entity_type_validation = {
                "table": PROFESSOR_PROFILES_TABLE,
                "column": PROFESSOR_ENTITY_TYPE_COLUMN,
                "table_exists": True,
                "present": False,
                "status": "MISSING",
                "expected": expected_entity_type,
                "actual": None,
                "checks": {
                    "present": False,
                    "type": False,
                    "nullable": False,
                    "default": False,
                },
                "all_ok": False,
            }
            validation["valid"] = False
        else:
            actual_type = actual_entity_type.get("type", "")
            actual_type_label = str(actual_type)
            type_ok = types_match(
                dialect, PROFESSOR_ENTITY_TYPE_TYPE, actual_type
            )
            nullable_ok = actual_entity_type.get("nullable", True) is False
            default_ok = defaults_match(
                PROFESSOR_ENTITY_TYPE_DEFAULT,
                actual_entity_type.get("default"),
            )
            professor_entity_type_validation = {
                "table": PROFESSOR_PROFILES_TABLE,
                "column": PROFESSOR_ENTITY_TYPE_COLUMN,
                "table_exists": True,
                "present": True,
                "status": (
                    "OK"
                    if (type_ok and nullable_ok and default_ok)
                    else "MISMATCH"
                ),
                "expected": expected_entity_type,
                "actual": {
                    "type": actual_type_label,
                    "nullable": actual_entity_type.get("nullable"),
                    "default": actual_entity_type.get("default"),
                },
                "checks": {
                    "present": True,
                    "type": type_ok,
                    "nullable": nullable_ok,
                    "default": default_ok,
                },
                "all_ok": bool(type_ok and nullable_ok and default_ok),
            }
            if not professor_entity_type_validation["all_ok"]:
                validation["valid"] = False
    validation["professor_entity_type_validation"] = (
        professor_entity_type_validation
    )

    # D-012 saved shortlist reconciliation validation. When the table is not
    # present in this database (for example a minimal migration test fixture),
    # the check is reported as not applicable rather than failing validation.
    d012_validation: dict[str, Any] = {"applicable": False, "all_ok": True}
    if inspector.has_table("saved_scholarships"):
        d012_validation["applicable"] = True
        d012_columns = {c["name"]: c for c in inspector.get_columns("saved_scholarships")}
        snapshot_column = d012_columns.get(SAVED_SCHOLARSHIP_TITLE_SNAPSHOT_COLUMN)
        snapshot_ok = bool(snapshot_column) and snapshot_column.get("nullable", True) is True

        active_index = get_d012_active_index(conn)
        active_index_ok = d012_active_index_is_expected(active_index)
        obsolete_present = check_d012_obsolete_uniqueness(conn)
        duplicate_rows = detect_duplicate_active_saved_scholarships(conn)

        nullable_checks: dict[str, Any] = {}
        nullable_ok = True
        for table_name in D012_NULLABLE_TABLES:
            if not inspector.has_table(table_name):
                nullable_checks[table_name] = {"status": "TABLE_MISSING"}
                continue
            table_columns = {c["name"]: c for c in inspector.get_columns(table_name)}
            column = table_columns.get("scholarship_id")
            if column is None:
                nullable_checks[table_name] = {"status": "COLUMN_MISSING"}
                nullable_ok = False
            elif column.get("nullable", True) is False:
                nullable_checks[table_name] = {"status": "NOT_NULL"}
                nullable_ok = False
            else:
                nullable_checks[table_name] = {"status": "OK"}

        d012_ok = (
            snapshot_ok
            and active_index_ok
            and not obsolete_present
            and nullable_ok
            and not duplicate_rows
        )
        d012_validation = {
            "applicable": True,
            "scholarship_title_snapshot_present": snapshot_ok,
            "active_index_present": bool(active_index),
            "active_index_valid": active_index_ok,
            "obsolete_unique_present": obsolete_present,
            "nullable_scholarship_id": nullable_checks,
            "nullable_ok": nullable_ok,
            "duplicate_active_rows": duplicate_rows,
            "all_ok": d012_ok,
        }
        if not d012_ok:
            validation["valid"] = False
    validation["d012_validation"] = d012_validation

    return validation


def validate_schema(engine: Engine) -> dict[str, Any]:
    """Validate schema using a new connection (for --validate-only)."""
    with engine.connect() as conn:
        return validate_schema_with_connection(conn)


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="ScholarZone production schema migration")

    # Mutually exclusive migration modes
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--dry-run", action="store_true", help="Show what would be done without applying")
    mode_group.add_argument("--apply", action="store_true", help="Apply the migration (requires SCHOLARZONE_EXPECTED_DB_IDENTIFIER)")
    mode_group.add_argument("--validate-only", action="store_true", help="Only validate existing schema")

    # Report options (can combine with modes)
    parser.add_argument("--report", action="store_true", help="Output JSON report to stdout")
    parser.add_argument("--output", type=str, help="Write JSON report to file")

    args = parser.parse_args()

    # Production apply needs both halves of the database identity. Requiring
    # only the database name allowed the endpoint check in
    # verify_database_identity() to become optional.
    is_production = os.environ.get("SCHOLARZONE_ENVIRONMENT", "").lower() == "production"
    database_url = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip().lower()
    if args.apply and not os.environ.get("SCHOLARZONE_EXPECTED_DB_IDENTIFIER", "").strip():
        print("ERROR: --apply requires SCHOLARZONE_EXPECTED_DB_IDENTIFIER environment variable to be set", file=sys.stderr)
        print("This is a safety gate to prevent accidental migration to wrong database.", file=sys.stderr)
        sys.exit(1)
    # Production schema changes are supported only on PostgreSQL. Reject all
    # other URLs before opening a connection, including SQLite and unknown
    # dialects.
    if args.apply and is_production and not database_url.startswith(("postgresql://", "postgresql+")):
        print("ERROR: production --apply requires a PostgreSQL database URL", file=sys.stderr)
        sys.exit(1)
    if args.apply and is_production and not os.environ.get("SCHOLARZONE_EXPECTED_DB_HOST", "").strip():
        print("ERROR: production --apply requires SCHOLARZONE_EXPECTED_DB_HOST", file=sys.stderr)
        sys.exit(1)

    # All production modes require and verify database identity before proceeding.
    if is_production:
        for env_name in ("SCHOLARZONE_EXPECTED_DB_IDENTIFIER", "SCHOLARZONE_EXPECTED_DB_HOST"):
            if not os.environ.get(env_name, "").strip():
                print(f"ERROR: production mode requires {env_name} environment variable to be set", file=sys.stderr)
                print("This is a safety gate to prevent accidental migration to the wrong database.", file=sys.stderr)
                sys.exit(1)

    try:
        engine = get_production_engine()
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        if args.validate_only:
            # Verify identity before any schema inspection and retain the
            # non-secret verification result in the JSON report.
            db_info = verify_production_database(engine)
            validation = validate_schema(engine)
            report = {
                "mode": "validate-only",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "database": db_info,
                "validation": validation,
            }
        elif args.dry_run:
            # Verify identity before generating a migration plan.
            verify_production_database(engine)
            report = dry_run(engine)
        elif args.apply:
            # Verify identity before generating the plan and again immediately
            # before mutation (apply_migration re-verifies).
            verify_production_database(engine)
            dry_run_report = dry_run(engine)
            report = apply_migration(engine, dry_run_report)
        else:
            parser.print_help()
            sys.exit(1)

        # Output report
        if args.output:
            with open(args.output, "w") as f:
                json.dump(report, f, indent=2, default=str)
            print(f"Report written to {args.output}")
        if args.report:
            json.dump(report, sys.stdout, indent=2, default=str)
            print()

        # Exit with error code if validation fails
        if args.validate_only or args.apply:
            validation = report.get("validation", report.get("applied", {}).get("validation", {}))
            if not validation.get("valid", True):
                print("VALIDATION FAILED: Schema does not match canonical DDL", file=sys.stderr)
                sys.exit(1)

        if args.apply and report.get("applied", {}).get("errors"):
            print("APPLICATION ERRORS OCCURRED", file=sys.stderr)
            sys.exit(1)

    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()


