#!/usr/bin/env python3
"""Idempotently bootstrap the deleted_closed_scholarships and scholarship_evidence tables.

The default mode is a read-only dry run. Live apply requires
``SCHOLARZONE_ENVIRONMENT=production`` and an explicit ``--confirm-production``.
Only the ``deleted_closed_scholarships`` and ``scholarship_evidence`` tables
(and their indexes) are created, using SQLAlchemy against the ORM model
definitions. No other table is altered.

On PostgreSQL, the script also grants SELECT, INSERT, UPDATE and DELETE on both
tables, plus USAGE on their serial sequences, to ``scholarzone_runtime`` when
that role exists. Report output contains only counts and status fields; no
connection details are written.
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
from app.models import DeletedClosedScholarship, ScholarshipEvidence  # noqa: E402

TARGET_TABLES = ("deleted_closed_scholarships", "scholarship_evidence")
RUNTIME_ROLE = "scholarzone_runtime"
RUNTIME_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")
RUNTIME_SEQUENCE_PRIVILEGES = ("USAGE",)
DEFAULT_REPORT = "closed_deletion_schema_bootstrap_report.json"
SCHEMA_VERSION = 2


class BootstrapError(RuntimeError):
    """Raised when the bootstrap cannot prove the target tables exist."""


def _environment() -> str:
    return os.getenv("SCHOLARZONE_ENVIRONMENT", "").strip().lower()


def _base_report(dry_run: bool, environment: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "closed_deletion_schema_bootstrap",
        "target_tables": list(TARGET_TABLES),
        "mode": "dry-run" if dry_run else "apply",
        "environment": environment,
        "dialect": "unknown",
        "tables": {
            table: {
                "present_before": False,
                "created": False,
                "present_after": False,
            }
            for table in TARGET_TABLES
        },
        "all_tables_present_after": False,
        "runtime_role": RUNTIME_ROLE,
        "runtime_role_present": False,
        "grants_applied": False,
        "privileges": list(RUNTIME_PRIVILEGES),
        "sequence_privileges": list(RUNTIME_SEQUENCE_PRIVILEGES),
        "status": "refused",
    }


def _table_exists(connection, table: str) -> bool:
    return inspect(connection).has_table(table)


def _all_tables_present(report: dict) -> bool:
    return all(report["tables"][table]["present_after"] for table in TARGET_TABLES)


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
    sequence_privileges = ", ".join(RUNTIME_SEQUENCE_PRIVILEGES)
    for table in TARGET_TABLES:
        connection.execute(
            text(f"GRANT {privileges} ON TABLE {table} TO {RUNTIME_ROLE}")
        )
        sequence = connection.execute(
            text("SELECT pg_get_serial_sequence(:table, 'id')"),
            {"table": table},
        ).scalar()
        if sequence:
            connection.execute(
                text(
                    f"GRANT {sequence_privileges} ON SEQUENCE "
                    f"{sequence} TO {RUNTIME_ROLE}"
                )
            )
    return True


def bootstrap_closed_deletion_schema(engine, *, dry_run: bool = True) -> dict:
    report = _base_report(dry_run, _environment())
    report["dialect"] = engine.dialect.name

    if dry_run:
        with engine.connect() as connection:
            report["runtime_role_present"] = _runtime_role_exists(connection)
            for table in TARGET_TABLES:
                table_exists = _table_exists(connection, table)
                report["tables"][table]["present_before"] = table_exists
                report["tables"][table]["present_after"] = table_exists
            report["all_tables_present_after"] = _all_tables_present(report)
            report["grants_would_apply"] = bool(
                report["runtime_role_present"] and engine.dialect.name == "postgresql"
            )
        report["status"] = "ok"
        return report

    with engine.begin() as connection:
        for table in TARGET_TABLES:
            report["tables"][table]["present_before"] = _table_exists(connection, table)
        report["runtime_role_present"] = _runtime_role_exists(connection)
        DeletedClosedScholarship.__table__.create(bind=connection, checkfirst=True)
        ScholarshipEvidence.__table__.create(bind=connection, checkfirst=True)
        for table in TARGET_TABLES:
            table_present_after = _table_exists(connection, table)
            report["tables"][table]["present_after"] = table_present_after
            if not table_present_after:
                raise BootstrapError(f"{table} was not created")
            report["tables"][table]["created"] = not report["tables"][table][
                "present_before"
            ]
        report["all_tables_present_after"] = _all_tables_present(report)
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
        help="Create the tombstone and evidence tables and apply role grants.",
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
    table_summary = " ".join(
        f"{table}_created={report['tables'][table]['created']}"
        for table in TARGET_TABLES
    )
    print(
        "CLOSED DELETION SCHEMA BOOTSTRAP "
        f"mode={report['mode']} status={report['status']} "
        f"{table_summary} "
        f"grants_applied={report['grants_applied']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
