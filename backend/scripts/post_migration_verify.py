#!/usr/bin/env python3
"""Read-only post-migration verification for the 20261229 schema reconciliation.

Verifies the production schema contract after applying
``backend/migrations/20261229_schema_reconciliation_production.sql``:

* six ``scholarships`` columns exist
* canonical unique index ``uq_scholarships_legacy_id`` exists and is unique
* six feature tables exist
* ``professor_profiles.entity_type`` exists with canonical type,
  nullability, and default
* D-012 partial unique index exists, obsolete unique index is absent,
  ``scholarship_id`` is nullable on detached-history tables, and
  ``saved_scholarships.scholarship_title_snapshot`` exists
* duplicate active saved-shortlist groups = 0
* optional baseline row-count comparison from a JSON file

The tool always runs inside a read-only transaction and never prints database
URLs. It emits machine-readable JSON and exits non-zero on verification failure.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

REPORT_SCHEMA_VERSION = "1.0"

SCHOLARSHIP_COLUMNS: tuple[str, ...] = (
    "legacy_id",
    "departments",
    "eligible_fields",
    "eligible_programmes",
    "academic_provenance",
    "funding_details",
)
FEATURE_TABLES: tuple[str, ...] = (
    "study_plans",
    "study_plan_tasks",
    "mentor_conversations",
    "mentor_messages",
    "official_contacts",
    "scholarship_supervisor_applicability",
)
LEGACY_INDEX_NAME = "uq_scholarships_legacy_id"
D012_ACTIVE_INDEX_NAME = "uq_saved_scholarships_user_scholarship_active"
D012_OBSOLETE_INDEX_NAME = "uq_saved_scholarships_user_scholarship"
D012_SNAPSHOT_TABLE = "saved_scholarships"
D012_SNAPSHOT_COLUMN = "scholarship_title_snapshot"
D012_NULLABLE_TABLES: tuple[str, ...] = (
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
)
ROW_COUNT_TABLES: tuple[str, ...] = (
    "scholarships",
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
    *FEATURE_TABLES,
)

_DATABASE_URL_RE = re.compile(
    r"(?:postgres(?:ql)?(?:\+[A-Za-z0-9_]+)?://|sqlite(?:\+\w+)?://)[^\s\"']+",
    re.IGNORECASE,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _redacted_db_label(database_url: str) -> str:
    lowered = database_url.lower()
    if lowered.startswith("sqlite"):
        return "sqlite"
    if lowered.startswith("postgresql") or lowered.startswith("postgres"):
        return "postgresql"
    return "configured-database"


def _sanitize_error(message: Any) -> str:
    text = str(message)
    text = _DATABASE_URL_RE.sub("<redacted-database-url>", text)
    text = re.sub(r"(?i)(password\s*[=:]\s*)\S+", r"\1<redacted>", text)
    return text


def _resolve_database_url(cli_value: str | None) -> str:
    url = (cli_value or os.environ.get("SCHOLARZONE_DATABASE_URL") or "").strip()
    if not url:
        raise ValueError("SCHOLARZONE_DATABASE_URL is not set (or pass --database-url).")
    if url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _normalize_predicate(predicate: Any) -> str | None:
    if predicate is None:
        return None
    value = str(predicate).strip().rstrip(";").strip()
    if not value:
        return None
    changed = True
    while changed and value.startswith("(") and value.endswith(")"):
        changed = False
        depth = 0
        balanced = True
        for index, char in enumerate(value):
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0 and index != len(value) - 1:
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


def _sqlite_index_metadata(conn, table: str, name: str) -> dict[str, Any] | None:
    from sqlalchemy import text

    row = conn.execute(
        text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'index' AND name = :name AND tbl_name = :table"
        ),
        {"name": name, "table": table},
    ).fetchone()
    if row is None:
        return None
    sql = row[0] or ""
    info = conn.execute(text(f'PRAGMA index_info("{name}")')).fetchall()
    columns = [info_row[2] for info_row in info]
    normalized_sql = re.sub(r"\s+", " ", sql.strip())
    unique = normalized_sql.upper().startswith("CREATE UNIQUE INDEX")
    match = re.search(r"\bWHERE\s+(.+)$", sql, flags=re.IGNORECASE | re.DOTALL)
    predicate = _normalize_predicate(match.group(1)) if match else None
    return {
        "name": name,
        "unique": unique,
        "columns": columns,
        "predicate": predicate,
        "partial": predicate is not None,
        "definition": sql,
    }


def _postgresql_index_metadata(conn, table: str, name: str) -> dict[str, Any] | None:
    from sqlalchemy import text

    row = conn.execute(
        text(
            """
            SELECT i.indisunique,
                   i.indisvalid,
                   i.indisready,
                   (i.indpred IS NOT NULL) AS is_partial,
                   pg_get_expr(i.indpred, i.indrelid) AS predicate,
                   pg_get_indexdef(i.indexrelid) AS definition
            FROM pg_class t
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN pg_index i ON i.indrelid = t.oid
            JOIN pg_class ic ON ic.oid = i.indexrelid
            WHERE n.nspname = current_schema()
              AND t.relname = :table
              AND ic.relname = :name
            LIMIT 1
            """
        ),
        {"table": table, "name": name},
    ).fetchone()
    if row is None:
        return None
    column_rows = conn.execute(
        text(
            """
            SELECT a.attname
            FROM pg_class t
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN pg_index i ON i.indrelid = t.oid
            JOIN pg_class ic ON ic.oid = i.indexrelid
            JOIN unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord) ON TRUE
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
            WHERE n.nspname = current_schema()
              AND t.relname = :table
              AND ic.relname = :name
              AND k.ord <= i.indnkeyatts
            ORDER BY k.ord
            """
        ),
        {"table": table, "name": name},
    ).fetchall()
    predicate = _normalize_predicate(row[4]) if row[4] is not None else None
    return {
        "name": name,
        "unique": bool(row[0]),
        "valid": bool(row[1]),
        "ready": bool(row[2]),
        "partial": bool(row[3]),
        "predicate": predicate,
        "columns": [column_row[0] for column_row in column_rows],
        "definition": row[5],
    }


def _index_metadata(conn, table: str, name: str) -> dict[str, Any] | None:
    dialect = conn.engine.dialect.name
    if dialect == "sqlite":
        return _sqlite_index_metadata(conn, table, name)
    if dialect == "postgresql":
        return _postgresql_index_metadata(conn, table, name)
    raise RuntimeError(f"index inspection not supported for dialect={dialect}")


def _named_uniqueness_objects(conn, table: str) -> tuple[set[str], set[str]]:
    from sqlalchemy import inspect

    inspector = inspect(conn)
    index_names: set[str] = set()
    constraint_names: set[str] = set()
    try:
        index_names = {index.get("name") for index in inspector.get_indexes(table)}
    except Exception:
        index_names = set()
    try:
        constraint_names = {
            constraint.get("name")
            for constraint in inspector.get_unique_constraints(table)
        }
    except Exception:
        constraint_names = set()
    index_names.discard(None)
    constraint_names.discard(None)
    return index_names, constraint_names


def _table_columns(conn, table: str) -> dict[str, dict[str, Any]]:
    from sqlalchemy import inspect

    return {column["name"]: column for column in inspect(conn).get_columns(table)}


def _count_rows(conn, table: str) -> int:
    from sqlalchemy import text

    return int(conn.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())


def collect_row_counts(conn) -> dict[str, int]:
    from sqlalchemy import inspect

    existing = set(inspect(conn).get_table_names())
    counts: dict[str, int] = {}
    for table in ROW_COUNT_TABLES:
        if table in existing:
            counts[table] = _count_rows(conn, table)
    return counts


def _check_scholarship_columns(conn, existing_tables: set[str]) -> dict[str, Any]:
    present: list[str] = []
    missing: list[str] = list(SCHOLARSHIP_COLUMNS)
    if "scholarships" in existing_tables:
        columns = _table_columns(conn, "scholarships")
        present = [name for name in SCHOLARSHIP_COLUMNS if name in columns]
        missing = [name for name in SCHOLARSHIP_COLUMNS if name not in columns]
    return {
        "ok": "scholarships" in existing_tables and not missing,
        "table_exists": "scholarships" in existing_tables,
        "required": list(SCHOLARSHIP_COLUMNS),
        "present": present,
        "missing": missing,
    }


def _check_legacy_index(conn, existing_tables: set[str]) -> dict[str, Any]:
    if "scholarships" not in existing_tables:
        return {
            "ok": False,
            "name": LEGACY_INDEX_NAME,
            "exists": False,
            "reason": "scholarships_table_missing",
        }
    metadata = _index_metadata(conn, "scholarships", LEGACY_INDEX_NAME)
    if metadata is None:
        return {
            "ok": False,
            "name": LEGACY_INDEX_NAME,
            "exists": False,
            "reason": "index_missing",
        }
    columns_ok = list(metadata.get("columns") or []) == ["legacy_id"]
    unique_ok = bool(metadata.get("unique"))
    not_partial = metadata.get("partial") is False and metadata.get("predicate") is None
    valid_ok = metadata.get("valid", True) is not False
    ready_ok = metadata.get("ready", True) is not False
    return {
        "ok": unique_ok and columns_ok and not_partial and valid_ok and ready_ok,
        "name": LEGACY_INDEX_NAME,
        "exists": True,
        "unique": unique_ok,
        "columns": metadata.get("columns"),
        "partial": bool(metadata.get("partial")),
        "predicate": metadata.get("predicate"),
        "columns_ok": columns_ok,
        "not_partial": not_partial,
        "valid_ok": valid_ok,
        "ready_ok": ready_ok,
    }


def _check_feature_tables(existing_tables: set[str]) -> dict[str, Any]:
    missing = [table for table in FEATURE_TABLES if table not in existing_tables]
    return {
        "ok": not missing,
        "required": list(FEATURE_TABLES),
        "present": [table for table in FEATURE_TABLES if table in existing_tables],
        "missing": missing,
    }


def _check_professor_entity_type(conn, existing_tables: set[str]) -> dict[str, Any]:
    from migrate_schema import (
        PROFESSOR_ENTITY_TYPE_COLUMN,
        PROFESSOR_ENTITY_TYPE_DEFAULT,
        PROFESSOR_ENTITY_TYPE_TYPE,
        defaults_match,
        types_match,
    )

    expected = {
        "type": PROFESSOR_ENTITY_TYPE_TYPE,
        "nullable": False,
        "default": PROFESSOR_ENTITY_TYPE_DEFAULT,
    }
    table = "professor_profiles"
    if table not in existing_tables:
        return {
            "ok": False,
            "table": table,
            "column": PROFESSOR_ENTITY_TYPE_COLUMN,
            "table_exists": False,
            "exists": False,
            "reason": "table_missing",
            "expected": expected,
        }
    column = _table_columns(conn, table).get(PROFESSOR_ENTITY_TYPE_COLUMN)
    if column is None:
        return {
            "ok": False,
            "table": table,
            "column": PROFESSOR_ENTITY_TYPE_COLUMN,
            "table_exists": True,
            "exists": False,
            "reason": "column_missing",
            "expected": expected,
        }
    dialect = conn.engine.dialect.name
    actual_type = column.get("type", "")
    type_ok = types_match(dialect, PROFESSOR_ENTITY_TYPE_TYPE, actual_type)
    nullable_ok = column.get("nullable", True) is False
    default_ok = defaults_match(
        PROFESSOR_ENTITY_TYPE_DEFAULT, column.get("default")
    )
    checks = {
        "exists": True,
        "type": type_ok,
        "nullable": nullable_ok,
        "default": default_ok,
    }
    ok = all(checks.values())
    result: dict[str, Any] = {
        "ok": ok,
        "table": table,
        "column": PROFESSOR_ENTITY_TYPE_COLUMN,
        "table_exists": True,
        "exists": True,
        "expected": expected,
        "actual": {
            "type": str(actual_type),
            "nullable": column.get("nullable"),
            "default": column.get("default"),
        },
        "checks": checks,
    }
    if not ok:
        result["reason"] = "shape_mismatch"
    return result


def _check_d012(conn, existing_tables: set[str]) -> dict[str, Any]:
    table_exists = "saved_scholarships" in existing_tables
    active_index: dict[str, Any] = {
        "ok": False,
        "name": D012_ACTIVE_INDEX_NAME,
        "exists": False,
    }
    obsolete: dict[str, Any] = {
        "ok": False,
        "name": D012_OBSOLETE_INDEX_NAME,
        "present": None,
    }
    nullable: dict[str, Any] = {"ok": False, "tables": {}}
    snapshot: dict[str, Any] = {
        "ok": False,
        "table": D012_SNAPSHOT_TABLE,
        "column": D012_SNAPSHOT_COLUMN,
        "exists": False,
    }
    duplicates: dict[str, Any] = {"ok": False, "group_count": None}

    if table_exists:
        metadata = _index_metadata(conn, "saved_scholarships", D012_ACTIVE_INDEX_NAME)
        if metadata is not None:
            columns_ok = list(metadata.get("columns") or []) == [
                "user_id",
                "scholarship_id",
            ]
            unique_ok = bool(metadata.get("unique"))
            partial_ok = bool(metadata.get("partial")) and (
                (metadata.get("predicate") or "").lower()
                == "scholarship_id is not null"
            )
            valid_ok = metadata.get("valid", True) is not False
            ready_ok = metadata.get("ready", True) is not False
            active_index = {
                "ok": unique_ok and columns_ok and partial_ok and valid_ok and ready_ok,
                "name": D012_ACTIVE_INDEX_NAME,
                "exists": True,
                "unique": unique_ok,
                "columns": metadata.get("columns"),
                "partial": bool(metadata.get("partial")),
                "predicate": metadata.get("predicate"),
                "columns_ok": columns_ok,
                "partial_ok": partial_ok,
                "valid_ok": valid_ok,
                "ready_ok": ready_ok,
            }
        else:
            active_index["reason"] = "index_missing"

        index_names, constraint_names = _named_uniqueness_objects(
            conn, "saved_scholarships"
        )
        obsolete_present = (
            D012_OBSOLETE_INDEX_NAME in index_names
            or D012_OBSOLETE_INDEX_NAME in constraint_names
        )
        obsolete = {
            "ok": not obsolete_present,
            "name": D012_OBSOLETE_INDEX_NAME,
            "present": obsolete_present,
            "index_names_matched": sorted(
                name for name in index_names if name == D012_OBSOLETE_INDEX_NAME
            ),
            "constraint_names_matched": sorted(
                name
                for name in constraint_names
                if name == D012_OBSOLETE_INDEX_NAME
            ),
        }

        nullable_tables: dict[str, Any] = {}
        nullable_ok = True
        for table in D012_NULLABLE_TABLES:
            if table not in existing_tables:
                nullable_tables[table] = {"ok": False, "status": "TABLE_MISSING"}
                nullable_ok = False
                continue
            column = _table_columns(conn, table).get("scholarship_id")
            if column is None:
                nullable_tables[table] = {"ok": False, "status": "COLUMN_MISSING"}
                nullable_ok = False
            elif column.get("nullable", True) is False:
                nullable_tables[table] = {"ok": False, "status": "NOT_NULL"}
                nullable_ok = False
            else:
                nullable_tables[table] = {"ok": True, "status": "OK"}
        nullable = {"ok": nullable_ok, "tables": nullable_tables}

        columns = _table_columns(conn, "saved_scholarships")
        snapshot_column = columns.get(D012_SNAPSHOT_COLUMN)
        snapshot = {
            "ok": snapshot_column is not None,
            "table": D012_SNAPSHOT_TABLE,
            "column": D012_SNAPSHOT_COLUMN,
            "exists": snapshot_column is not None,
            "nullable": snapshot_column.get("nullable") if snapshot_column else None,
        }

        from sqlalchemy import text

        duplicate_groups = int(
            conn.execute(
                text(
                    "SELECT COUNT(*) FROM ("
                    "SELECT user_id, scholarship_id FROM saved_scholarships "
                    "WHERE scholarship_id IS NOT NULL "
                    "GROUP BY user_id, scholarship_id HAVING COUNT(*) > 1"
                    ") duplicate_groups"
                )
            ).scalar_one()
        )
        duplicates = {
            "ok": duplicate_groups == 0,
            "group_count": duplicate_groups,
        }
    else:
        active_index["reason"] = "table_missing"
        obsolete["reason"] = "table_missing"
        nullable["reason"] = "table_missing"
        snapshot["reason"] = "table_missing"
        duplicates["reason"] = "table_missing"

    return {
        "ok": (
            active_index["ok"]
            and obsolete["ok"]
            and nullable["ok"]
            and snapshot["ok"]
            and duplicates["ok"]
        ),
        "table_exists": table_exists,
        "active_index": active_index,
        "obsolete_index_absent": obsolete,
        "nullable_scholarship_id": nullable,
        "scholarship_title_snapshot": snapshot,
        "duplicate_active_groups": duplicates,
    }


def _check_row_counts(
    conn,
    baseline_tables: dict[str, int] | None,
) -> dict[str, Any]:
    current = collect_row_counts(conn)
    if baseline_tables is None:
        return {
            "ok": True,
            "baseline_provided": False,
            "current": current,
            "comparisons": [],
        }
    comparisons = []
    all_ok = True
    for table, expected in sorted(baseline_tables.items()):
        actual = current.get(table)
        if actual is None:
            all_ok = False
            comparisons.append(
                {
                    "table": table,
                    "ok": False,
                    "baseline_count": expected,
                    "current_count": None,
                    "reason": "table_missing",
                }
            )
        elif int(actual) != int(expected):
            all_ok = False
            comparisons.append(
                {
                    "table": table,
                    "ok": False,
                    "baseline_count": int(expected),
                    "current_count": int(actual),
                    "reason": "row_count_changed",
                }
            )
        else:
            comparisons.append(
                {
                    "table": table,
                    "ok": True,
                    "baseline_count": int(expected),
                    "current_count": int(actual),
                }
            )
    extra_tables = sorted(set(current) - set(baseline_tables))
    return {
        "ok": all_ok,
        "baseline_provided": True,
        "current": current,
        "comparisons": comparisons,
        "new_tables": extra_tables,
    }


def _run_checks(conn, baseline_tables: dict[str, int] | None = None) -> dict[str, Any]:
    from sqlalchemy import inspect

    existing_tables = set(inspect(conn).get_table_names())
    checks = {
        "scholarship_columns": _check_scholarship_columns(conn, existing_tables),
        "legacy_id_unique_index": _check_legacy_index(conn, existing_tables),
        "feature_tables": _check_feature_tables(existing_tables),
        "professor_entity_type": _check_professor_entity_type(conn, existing_tables),
        "d012": _check_d012(conn, existing_tables),
        "row_counts": _check_row_counts(conn, baseline_tables),
    }
    failures = [name for name, check in checks.items() if not check.get("ok", False)]
    return {
        "ok": not failures,
        "failures": failures,
        "checks": checks,
    }


def verify_engine(engine, baseline_tables: dict[str, int] | None = None) -> dict[str, Any]:
    dialect = engine.dialect.name
    report: dict[str, Any] = {
        "check": "post_migration_verify",
        "schema_version": REPORT_SCHEMA_VERSION,
        "read_only": True,
        "database": "sqlite" if dialect == "sqlite" else dialect,
        "timestamp": _now_iso(),
    }
    from sqlalchemy import text

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            if dialect == "sqlite":
                conn.execute(text("PRAGMA query_only = ON"))
            elif dialect == "postgresql":
                conn.execute(text("SET TRANSACTION READ ONLY"))
            result = _run_checks(conn, baseline_tables)
        finally:
            if dialect == "sqlite":
                try:
                    conn.execute(text("PRAGMA query_only = OFF"))
                except Exception:
                    pass
            trans.rollback()
    report.update(result)
    return report


def _load_baseline(path: Path) -> dict[str, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("tables"), dict):
        raw_tables = payload["tables"]
    elif isinstance(payload, dict) and all(
        isinstance(value, int) for value in payload.values()
    ):
        raw_tables = payload
    else:
        raise ValueError(
            "baseline JSON must be an object with a 'tables' mapping of table->count"
        )
    return {str(table): int(count) for table, count in raw_tables.items()}


def _write_baseline(conn, path: Path) -> dict[str, Any]:
    counts = collect_row_counts(conn)
    payload = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "captured_at": _now_iso(),
        "tables": counts,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only post-migration verification for schema reconciliation."
    )
    parser.add_argument(
        "--database-url",
        help="Database URL (overrides SCHOLARZONE_DATABASE_URL env). Never printed.",
    )
    parser.add_argument(
        "--baseline-json",
        type=Path,
        help="Optional pre-migration row-count baseline JSON for before/after comparison.",
    )
    parser.add_argument(
        "--write-baseline",
        type=Path,
        help="Capture current row counts to a baseline JSON file (read-only database access).",
    )
    args = parser.parse_args(argv)

    database_url = ""
    try:
        database_url = _resolve_database_url(args.database_url)
        db_label = _redacted_db_label(database_url)
        baseline_tables = (
            _load_baseline(args.baseline_json) if args.baseline_json else None
        )

        from sqlalchemy import text

        from app.database import _enforce_test_isolation, engine_for

        _enforce_test_isolation(database_url)
        engine = engine_for(database_url)
        try:
            if args.write_baseline:
                with engine.connect() as conn:
                    trans = conn.begin()
                    try:
                        dialect = conn.engine.dialect.name
                        if dialect == "sqlite":
                            conn.execute(text("PRAGMA query_only = ON"))
                        elif dialect == "postgresql":
                            conn.execute(text("SET TRANSACTION READ ONLY"))
                        payload = _write_baseline(conn, args.write_baseline)
                    finally:
                        trans.rollback()
                report = {
                    "check": "post_migration_verify",
                    "schema_version": REPORT_SCHEMA_VERSION,
                    "read_only": True,
                    "mode": "write-baseline",
                    "database": db_label,
                    "timestamp": _now_iso(),
                    "ok": True,
                    "failures": [],
                    "baseline_path": str(args.write_baseline),
                    "tables": payload["tables"],
                }
            else:
                report = verify_engine(engine, baseline_tables)
                report["database"] = db_label
        finally:
            engine.dispose()
    except Exception as exc:
        failure_report = {
            "check": "post_migration_verify",
            "schema_version": REPORT_SCHEMA_VERSION,
            "read_only": True,
            "database": _redacted_db_label(database_url) if database_url else "unconfigured",
            "timestamp": _now_iso(),
            "ok": False,
            "failures": ["configuration_or_execution_error"],
            "error": _sanitize_error(f"{type(exc).__name__}: {exc}"),
        }
        print(json.dumps(failure_report, indent=2, sort_keys=True))
        return 2

    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
