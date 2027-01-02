#!/usr/bin/env python3
"""Idempotently bootstrap the deleted_closed_scholarships tombstone table.

The default mode is a read-only dry run. Live apply requires
``SCHOLARZONE_ENVIRONMENT=production`` and an explicit ``--confirm-production``.
Only the ``deleted_closed_scholarships`` table (and its indexes) is created,
using SQLAlchemy against the ORM model definition. No other table is altered.

On PostgreSQL, the script also grants SELECT, INSERT, UPDATE and DELETE on the
tombstone table to ``scholarzone_runtime`` when that role exists. Report output
contains only counts and status fields; no connection details are written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import inspect, text  # noqa: E402

from app.database import get_engine  # noqa: E402
from app.models import DeletedClosedScholarship  # noqa: E402

TARGET_TABLE = "deleted_closed_scholarships"
RUNTIME_ROLE = "scholarzone_runtime"
RUNTIME_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")
DEFAULT_REPORT = "closed_deletion_schema_bootstrap_report.json"
SCHEMA_VERSION = 1


class BootstrapError(RuntimeError):
    """Raised when the bootstrap cannot prove the target table exists."""


def _environment() -> str:
    return os.getenv("SCHOLARZONE_ENVIRONMENT", "").strip().lower()


def _base_report(dry_run: bool, environment: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "closed_deletion_schema_bootstrap",
        "target_table": TARGET_TABLE,
        "mode": "dry-run" if dry_run else "apply",
        "environment": environment,
        "dialect": "unknown",
        "table_present_before": False,
        "table_created": False,
        "table_present_after": False,
        "runtime_role": RUNTIME_ROLE,
        "runtime_role_present": False,
        "grants_applied": False,
        "privileges": list(RUNTIME_PRIVILEGES),
        "status": "refused",
    }


def _table_exists(connection) -> bool:
    return inspect(connection).has_table(TARGET_TABLE)


def _runtime_role_exists(connection) -> bool:
    if connection.dialect.name != "postgresql":
        return False
    return bool(
        connection.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role)"),
            {"role": RUNTIME_ROLE},
        ).scalar()
    )


def _apply_runtime_grants(connection) -> bool:
    if not _runtime_role_exists(connection):
        return False
    privileges = ", ".join(RUNTIME_PRIVILEGES)
    connection.execute(
        text(f"GRANT {privileges} ON TABLE {TARGET_TABLE} TO {RUNTIME_ROLE}")
    )
    return True


def bootstrap_closed_deletion_schema(engine, *, dry_run: bool = True) -> dict:
    report = _base_report(dry_run, _environment())
    report["dialect"] = engine.dialect.name

    if dry_run:
        with engine.connect() as connection:
            table_exists = _table_exists(connection)
            report["table_present_before"] = table_exists
            report["table_present_after"] = table_exists
            report["runtime_role_present"] = _runtime_role_exists(connection)
            report["grants_would_apply"] = bool(
                report["runtime_role_present"] and engine.dialect.name == "postgresql"
            )
        report["status"] = "ok"
        return report

    with engine.begin() as connection:
        report["table_present_before"] = _table_exists(connection)
        report["runtime_role_present"] = _runtime_role_exists(connection)
        DeletedClosedScholarship.__table__.create(bind=connection, checkfirst=True)
        report["table_present_after"] = _table_exists(connection)
        if not report["table_present_after"]:
            raise BootstrapError(f"{TARGET_TABLE} was not created")
        report["table_created"] = not report["table_present_before"]
        report["grants_applied"] = _apply_runtime_grants(connection)
        report["status"] = "ok"
    return report


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")


def _refuse(args, environment: str, reason: str, message: str) -> int:
    report = _base_report(False, environment)
    report["refusal_reason"] = reason
    try:
        _write_report(Path(args.report), report)
    except OSError:
        pass
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None, *, engine=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect the schema and report planned actions only (default).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Create the tombstone table and apply role grants.",
    )
    parser.add_argument(
        "--confirm-production",
        action="store_true",
        help="Required with --apply to confirm the production target.",
    )
    parser.add_argument(
        "--report",
        default=DEFAULT_REPORT,
        help="Path for the sanitized JSON report.",
    )
    args = parser.parse_args(argv)
    dry_run = not args.apply
    environment = _environment()

    if not dry_run:
        if environment != "production":
            return _refuse(
                args,
                environment,
                "environment_not_production",
                "live bootstrap requires SCHOLARZONE_ENVIRONMENT=production",
            )
        if not args.confirm_production:
            return _refuse(
                args,
                environment,
                "confirmation_required",
                "live bootstrap requires --confirm-production",
            )

    try:
        active_engine = engine if engine is not None else get_engine()
        report = bootstrap_closed_deletion_schema(active_engine, dry_run=dry_run)
    except Exception as exc:  # noqa: BLE001
        report = _base_report(dry_run, environment)
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        try:
            _write_report(Path(args.report), report)
        except OSError:
            pass
        print(f"ERROR: bootstrap failed ({type(exc).__name__})", file=sys.stderr)
        return 1

    report["environment"] = environment
    _write_report(Path(args.report), report)
    print(
        "CLOSED DELETION SCHEMA BOOTSTRAP "
        f"mode={report['mode']} status={report['status']} "
        f"table_created={report['table_created']} "
        f"grants_applied={report['grants_applied']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
