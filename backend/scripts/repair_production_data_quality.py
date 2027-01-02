#!/usr/bin/env python
"""Deterministic Production data-quality repair CLI.

Dry-run by default. Writes require both ``--apply`` and ``--confirm-production``.
The database URL is read only from the ``SCHOLARZONE_DATABASE_URL`` environment
variable and is never printed. All planned row updates are applied in a single
transaction; any failure rolls the whole transaction back.

Usage:
    python -m scripts.repair_production_data_quality --report report.json
    python -m scripts.repair_production_data_quality \
        --apply --confirm-production --report report.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import engine_for  # noqa: E402
from app.models import Scholarship  # noqa: E402
from app.services import data_quality_repair as repair_service  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist repairs. Without this flag the command is a dry run.",
    )
    parser.add_argument(
        "--confirm-production",
        action="store_true",
        help="Required together with --apply to authorize Production writes.",
    )
    parser.add_argument(
        "--report",
        default="data_quality_repair_report.json",
        help="Path for the sanitized JSON report.",
    )
    return parser


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")


def _error_report_path(args: argparse.Namespace, mode: str, error_type: str) -> None:
    try:
        _write_report(
            Path(args.report),
            repair_service.build_error_report(mode=mode, error_type=error_type),
        )
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    mode = "apply" if args.apply else "dry-run"

    if args.apply and not args.confirm_production:
        print(
            "ERROR: --apply requires --confirm-production",
            file=sys.stderr,
        )
        _error_report_path(args, mode, "missing_confirmation")
        return EXIT_USAGE

    database_url = (os.environ.get("SCHOLARZONE_DATABASE_URL") or "").strip()
    if not database_url:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set", file=sys.stderr)
        _error_report_path(args, mode, "missing_database_url")
        return EXIT_USAGE

    engine = engine_for(database_url)
    session = Session(engine)
    report: dict | None = None
    try:
        rows = list(
            session.scalars(select(Scholarship).order_by(Scholarship.id)).all()
        )
        rows_by_id = {row.id: row for row in rows}
        reference_date = datetime.now(timezone.utc).date()
        plans = repair_service.plan_repairs(rows, reference_date=reference_date)

        if args.apply:
            for plan in plans:
                row = rows_by_id.get(plan.scholarship_id)
                if row is None:
                    raise LookupError("planned row is missing from the session")
                repair_service.apply_plan(row, plan)
            session.commit()
            report = repair_service.build_report(
                plans, mode=mode, applied=True, committed=True
            )
        else:
            session.rollback()
            report = repair_service.build_report(
                plans, mode=mode, applied=False, committed=False
            )
    except Exception as exc:  # noqa: BLE001
        try:
            session.rollback()
        except Exception:  # noqa: BLE001
            pass
        error_report = repair_service.build_error_report(
            mode=mode, error_type=type(exc).__name__
        )
        try:
            _write_report(Path(args.report), error_report)
        except OSError:
            pass
        print(f"ERROR: repair failed ({type(exc).__name__})", file=sys.stderr)
        return EXIT_ERROR
    finally:
        session.close()
        engine.dispose()

    try:
        _write_report(Path(args.report), report)
    except OSError as exc:
        print(f"ERROR: could not write report ({type(exc).__name__})", file=sys.stderr)
        return EXIT_ERROR

    print(
        "DATA QUALITY REPAIR "
        f"mode={report['mode']} applied={report['applied']} "
        f"changed_rows={report['changed_rows']}"
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
