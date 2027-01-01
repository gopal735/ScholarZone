#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only D-012 preflight inventory for saved_shortlist uniqueness.

Purpose
-------
Inventory duplicate (user_id, scholarship_id) rows in ``saved_scholarships``
BEFORE applying the D-012 uniqueness migration. This script is intentionally
READ-ONLY:

* NO DELETE, UPDATE, INSERT, MERGE, ALTER, DROP, CREATE INDEX, or VACUUM.
* Opens a SQLAlchemy transaction and always rolls it back.
* Prints no credential, DSN, hostname, port, or database name.

The D-012 migration (20261221_saved_shortlist_unique_active_d012*.sql) enforces:

    UNIQUE (user_id, scholarship_id) WHERE scholarship_id IS NOT NULL
    name: uq_saved_scholarships_user_scholarship_active

and it FAILS/ABORTS if non-NULL duplicates exist. This script tells an operator
what the migration would block on, without changing data.

Usage
-----
    SCHOLARZONE_DATABASE_URL=... python backend/scripts/d012_saved_shortlist_preflight.py
    SCHOLARZONE_DATABASE_URL=... python backend/scripts/d012_saved_shortlist_preflight.py --database-url <url>
    SCHOLARZONE_DATABASE_URL=... python backend/scripts/d012_saved_shortlist_preflight.py --json

Exit codes
----------
    0 = no blocking non-NULL duplicates found (migration preflight is clear)
    1 = blocking non-NULL duplicates found (migration will refuse to apply)
    2 = configuration / connection / query error (audit inconclusive)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _redacted_db_label(database_url: str) -> str:
    """Return a non-secret label for operator output."""
    lowered = database_url.lower()
    if lowered.startswith("sqlite"):
        return "sqlite"
    if lowered.startswith("postgresql") or lowered.startswith("postgres"):
        return "postgresql"
    return "configured-database"


def _resolve_database_url(cli_value: str | None) -> str:
    url = (cli_value or os.environ.get("SCHOLARZONE_DATABASE_URL") or "").strip()
    if not url:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set (or pass --database-url).", file=sys.stderr)
        raise SystemExit(2)
    # Keep parity with other backend scripts: SQLAlchemy psycopg v3 driver name.
    if url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _scalar(conn, sql: str, params: dict[str, Any] | None = None) -> int:
    from sqlalchemy import text

    row = conn.execute(text(sql), params or {}).fetchone()
    if row is None or row[0] is None:
        return 0
    return int(row[0])


def _rows(conn, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    from sqlalchemy import text

    result = conn.execute(text(sql), params or {})
    return [dict(row._mapping) for row in result.fetchall()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only D-012 preflight inventory for saved_scholarships duplicates."
    )
    parser.add_argument(
        "--database-url",
        help="Database URL (overrides SCHOLARZONE_DATABASE_URL env). Never printed.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Max duplicate groups to list (default: 50).",
    )
    args = parser.parse_args(argv)

    database_url = _resolve_database_url(args.database_url)
    db_label = _redacted_db_label(database_url)

    try:
        from sqlalchemy import inspect, text
        from sqlalchemy.orm import sessionmaker

        from app.database import get_engine
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to import backend dependencies: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    try:
        from app.database import _enforce_test_isolation, engine_for

        _enforce_test_isolation(database_url)
        engine = engine_for(database_url)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to create database engine: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    session = sessionmaker(bind=engine)()
    report: dict[str, Any] = {
        "check": "d012_saved_shortlist_preflight",
        "report_schema_version": "1.0",
        "read_only": True,
        "database": db_label,
        "target_index": "uq_saved_scholarships_user_scholarship_active",
        "target_predicate": "WHERE scholarship_id IS NOT NULL",
    }

    try:
        inspector = inspect(engine)
        if not inspector.has_table("saved_scholarships"):
            print("ERROR: table 'saved_scholarships' does not exist.", file=sys.stderr)
            session.rollback()
            return 2

        # Counts are read-only.
        total_rows = _scalar(session, "SELECT COUNT(*) FROM saved_scholarships")
        non_null_rows = _scalar(
            session,
            "SELECT COUNT(*) FROM saved_scholarships WHERE scholarship_id IS NOT NULL",
        )
        null_rows = _scalar(
            session,
            "SELECT COUNT(*) FROM saved_scholarships WHERE scholarship_id IS NULL",
        )
        distinct_users = _scalar(
            session,
            "SELECT COUNT(DISTINCT user_id) FROM saved_scholarships",
        )

        # Blocking duplicates: non-NULL (user_id, scholarship_id) groups.
        blocking_groups = _rows(
            session,
            """
            SELECT user_id, scholarship_id, COUNT(*) AS row_count
            FROM saved_scholarships
            WHERE scholarship_id IS NOT NULL
            GROUP BY user_id, scholarship_id
            HAVING COUNT(*) > 1
            ORDER BY COUNT(*) DESC, user_id ASC, scholarship_id ASC
            LIMIT :limit
            """,
            {"limit": max(1, int(args.limit))},
        )
        blocking_group_count = _scalar(
            session,
            """
            SELECT COUNT(*) FROM (
                SELECT user_id, scholarship_id
                FROM saved_scholarships
                WHERE scholarship_id IS NOT NULL
                GROUP BY user_id, scholarship_id
                HAVING COUNT(*) > 1
            ) dupes
            """,
        )
        blocking_excess_rows = _scalar(
            session,
            """
            SELECT COALESCE(SUM(cnt - 1), 0) FROM (
                SELECT COUNT(*) AS cnt
                FROM saved_scholarships
                WHERE scholarship_id IS NOT NULL
                GROUP BY user_id, scholarship_id
                HAVING COUNT(*) > 1
            ) dupes
            """,
        )

        # Informational only: detached NULL-history rows are preserved by D-012.
        null_history_users = _rows(
            session,
            """
            SELECT user_id, COUNT(*) AS row_count
            FROM saved_scholarships
            WHERE scholarship_id IS NULL
            GROUP BY user_id
            HAVING COUNT(*) > 1
            ORDER BY COUNT(*) DESC, user_id ASC
            LIMIT :limit
            """,
            {"limit": max(1, int(args.limit))},
        )
        null_history_group_count = _scalar(
            session,
            """
            SELECT COUNT(*) FROM (
                SELECT user_id
                FROM saved_scholarships
                WHERE scholarship_id IS NULL
                GROUP BY user_id
                HAVING COUNT(*) > 1
            ) d
            """,
        )

        # Index presence (best-effort, read-only).
        index_present = False
        index_unique = None
        index_partial = None
        index_def = None
        try:
            dialect = engine.dialect.name
            if dialect == "postgresql":
                idx_rows = _rows(
                    session,
                    """
                    SELECT i.indisunique AS is_unique,
                           (i.indpred IS NOT NULL) AS is_partial,
                           pg_get_indexdef(i.indexrelid) AS definition
                    FROM pg_class t
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN pg_index i ON i.indrelid = t.oid
                    JOIN pg_class ic ON ic.oid = i.indexrelid
                    WHERE n.nspname = current_schema()
                      AND t.relname = 'saved_scholarships'
                      AND ic.relname = 'uq_saved_scholarships_user_scholarship_active'
                    LIMIT 1
                    """,
                )
                if idx_rows:
                    index_present = True
                    index_unique = bool(idx_rows[0]["is_unique"])
                    index_partial = bool(idx_rows[0]["is_partial"])
                    index_def = str(idx_rows[0]["definition"])
            elif dialect == "sqlite":
                idx_rows = _rows(
                    session,
                    """
                    SELECT name, sql
                    FROM sqlite_master
                    WHERE type = 'index' AND name = 'uq_saved_scholarships_user_scholarship_active'
                    LIMIT 1
                    """,
                )
                if idx_rows:
                    index_present = True
                    sql = (idx_rows[0].get("sql") or "")
                    index_unique = sql.upper().lstrip().startswith("CREATE UNIQUE INDEX")
                    index_partial = "WHERE" in sql.upper() and "SCHOLARSHIP_ID IS NOT NULL" in sql.upper()
                    index_def = sql
            else:
                index_def = f"index inspection not implemented for dialect={dialect}"
        except Exception as exc:  # noqa: BLE001
            index_def = f"index inspection failed: {type(exc).__name__}"

        report.update(
            {
                "totals": {
                    "saved_scholarships_rows": total_rows,
                    "rows_with_scholarship_id": non_null_rows,
                    "rows_without_scholarship_id_detached_history": null_rows,
                    "distinct_users": distinct_users,
                },
                "blocking_non_null_duplicates": {
                    "group_count": blocking_group_count,
                    "excess_rows": blocking_excess_rows,
                    "groups": blocking_groups,
                    "groups_truncated": blocking_group_count > len(blocking_groups),
                },
                "detached_null_history_info_only": {
                    "group_count": null_history_group_count,
                    "groups": null_history_users,
                    "groups_truncated": null_history_group_count > len(null_history_users),
                    "note": "NULL scholarship_id rows are detached history and are preserved by the D-012 partial unique index.",
                },
                "index": {
                    "name": "uq_saved_scholarships_user_scholarship_active",
                    "present": index_present,
                    "unique": index_unique,
                    "partial": index_partial,
                    "definition": index_def,
                },
                "migration_blocked": blocking_group_count > 0,
                "evaluation": {
                    "status": "BLOCKED" if blocking_group_count > 0 else "CLEAR",
                    "exit_code": 1 if blocking_group_count > 0 else 0,
                    "migration_ready": blocking_group_count == 0,
                    "blocking_group_count": blocking_group_count,
                    "blocking_excess_rows": blocking_excess_rows,
                    "detached_history_rows": null_rows,
                    "active_index_ready": bool(
                        index_present and index_unique is True and index_partial is True
                    ),
                },
            }
        )

        # READ-ONLY GUARANTEE: always roll back.
        session.rollback()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        print(f"ERROR: D-012 preflight failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        session.close()
        engine.dispose()

    if args.json_output:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("=== D-012 SAVED_SHORTLIST PREFLIGHT (read-only) ===")
        print(f"database: {report['database']}")
        print(f"target_index: {report['target_index']}")
        print(f"target_predicate: {report['target_predicate']}")
        print()
        totals = report["totals"]
        print("totals:")
        print(f"  saved_scholarships_rows: {totals['saved_scholarships_rows']}")
        print(f"  rows_with_scholarship_id: {totals['rows_with_scholarship_id']}")
        print(f"  rows_without_scholarship_id_detached_history: {totals['rows_without_scholarship_id_detached_history']}")
        print(f"  distinct_users: {totals['distinct_users']}")
        print()
        blk = report["blocking_non_null_duplicates"]
        print("blocking_non_null_duplicates (migration will FAIL if > 0):")
        print(f"  group_count: {blk['group_count']}")
        print(f"  excess_rows: {blk['excess_rows']}")
        if blk["groups"]:
            for g in blk["groups"]:
                print(
                    "  - "
                    f"user_id={g['user_id']} scholarship_id={g['scholarship_id']} row_count={g['row_count']}"
                )
            if blk["groups_truncated"]:
                print("  - ... truncated ...")
        else:
            print("  (none)")
        print()
        nulls = report["detached_null_history_info_only"]
        print("detached_null_history_info_only (NOT blocking, preserved):")
        print(f"  group_count: {nulls['group_count']}")
        if nulls["groups"]:
            for g in nulls["groups"]:
                print(f"  - user_id={g['user_id']} detached_null_row_count={g['row_count']}")
            if nulls["groups_truncated"]:
                print("  - ... truncated ...")
        else:
            print("  (none)")
        print()
        idx = report["index"]
        print("index:")
        print(f"  present: {idx['present']}")
        print(f"  unique: {idx['unique']}")
        print(f"  partial: {idx['partial']}")
        if idx["definition"]:
            print(f"  definition: {idx['definition']}")
        print()
        print(f"evaluation_status: {report['evaluation']['status']}")
        print(f"migration_ready: {report['evaluation']['migration_ready']}")
        print()
        if report["migration_blocked"]:
            print("RESULT: BLOCKED - resolve non-NULL duplicates before applying D-012 migration. NO auto-deletion performed.")
        else:
            print("RESULT: CLEAR - no blocking non-NULL duplicates detected (D-012 preflight passes).")

    return 1 if report["migration_blocked"] else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
