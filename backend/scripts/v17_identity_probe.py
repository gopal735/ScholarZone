#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import sys

SCHOLARSHIP_COLUMNS = [
    "legacy_id",
    "departments",
    "eligible_fields",
    "eligible_programmes",
    "academic_provenance",
    "funding_details",
]
FEATURE_TABLES = [
    "study_plans",
    "study_plan_tasks",
    "mentor_conversations",
    "mentor_messages",
    "official_contacts",
    "scholarship_supervisor_applicability",
]
RELEASE_ROLES = [
    "scholarzone_readonly",
    "scholarzone_v17_ro",
    "scholarzone_v17_backup",
]
D012_INDEX_NAME = "uq_saved_scholarships_user_scholarship_active"
LEGACY_INDEX_NAME = "uq_scholarships_legacy_id"
NON_SYSTEM_SCHEMA_FILTER = (
    "nspname NOT IN ('pg_catalog', 'information_schema') "
    "AND nspname NOT LIKE 'pg_toast%' "
    "AND nspname NOT LIKE 'pg_temp%' "
    "AND nspname NOT LIKE 'pg_toast_temp%'"
)


def _normalise_dsn(raw: str) -> str:
    text = raw.strip()
    if text.startswith("postgresql+"):
        _, _, rest = text.partition("://")
        return "postgresql://" + rest
    if text.startswith("postgres://"):
        return "postgresql://" + text[len("postgres://") :]
    return text


def _safe_error(exc: BaseException, dsn: str) -> str:
    message = str(exc)
    if dsn:
        message = message.replace(dsn, "[redacted]")
    message = re.sub(
        r"postgres(?:ql)?(?:\+[a-z0-9_]+)?://[^\s'\"]+",
        "postgresql://[redacted]",
        message,
        flags=re.IGNORECASE,
    )
    message = re.sub(r"(?i)(password\s*=\s*)\S+", r"\1[redacted]", message)
    return f"{type(exc).__name__}: {message}"


class _Query:
    def __init__(self, conn):
        self._conn = conn

    def rows(self, sql, params=None):
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def one(self, sql, params=None):
        rows = self.rows(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=None):
        row = self.one(sql, params)
        return row[0] if row else None


def _connect(dsn: str):
    import psycopg2

    conn = psycopg2.connect(dsn)
    conn.set_session(readonly=True, autocommit=True)
    return conn


def _collect(conn) -> dict:
    q = _Query(conn)
    report = {}

    version_row = q.one(
        "SELECT current_setting('server_version_num')::int, current_user, "
        "current_database()"
    )
    report["server_version_num"] = int(version_row[0])
    report["current_user"] = version_row[1]
    report["current_database"] = version_row[2]
    report["host"] = conn.info.host
    report["port"] = int(conn.info.port) if conn.info.port is not None else None

    neon = {}
    for key, guc in (
        ("project_id", "neon.project_id"),
        ("branch_id", "neon.branch_id"),
        ("branch_name", "neon.branch_name"),
    ):
        try:
            neon[key] = q.scalar("SELECT current_setting(%s, true)", (guc,))
        except Exception as exc:
            neon[key] = {"error": type(exc).__name__}
    report["neon"] = neon

    pitr_rows = q.rows(
        "SELECT name, setting FROM pg_settings WHERE name LIKE 'neon.pitr%' ORDER BY name"
    )
    report["neon_pitr_settings"] = {
        name: setting
        for name, setting in pitr_rows
        if name.startswith("neon.pitr_")
    }

    role_row = q.one(
        "SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, "
        "rolcanlogin, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = current_user"
    )
    set_role_rows = q.rows(
        "SELECT rolname, pg_has_role(current_user, oid, 'MEMBER'), "
        "pg_has_role(current_user, oid, 'SET') "
        "FROM pg_roles WHERE rolname !~ '^pg_' AND rolname <> current_user "
        "ORDER BY rolname"
    )
    report["current_role"] = {
        "name": role_row[0],
        "attributes": {
            "superuser": bool(role_row[1]),
            "inherit": bool(role_row[2]),
            "createrole": bool(role_row[3]),
            "createdb": bool(role_row[4]),
            "can_login": bool(role_row[5]),
            "replication": bool(role_row[6]),
            "bypassrls": bool(role_row[7]),
            "can_create_roles": bool(role_row[3]),
        },
        "pg_has_role_set_role_exposure": {
            "non_system_role_count": len(set_role_rows),
            "member_of": [r[0] for r in set_role_rows if r[1]],
            "can_set_role_to": [r[0] for r in set_role_rows if r[2]],
        },
    }

    schema_rows = q.rows(
        "SELECT nspname, "
        "has_schema_privilege(current_user, nspname, 'USAGE'), "
        "has_schema_privilege(current_user, nspname, 'CREATE') "
        f"FROM pg_namespace WHERE {NON_SYSTEM_SCHEMA_FILTER} ORDER BY nspname"
    )
    report["non_system_schemas"] = [
        {"name": r[0], "usage": bool(r[1]), "create": bool(r[2])}
        for r in schema_rows
    ]

    table_rows = q.rows(
        "SELECT c.relname FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') "
        "ORDER BY c.relname"
    )
    table_names = [r[0] for r in table_rows]
    table_set = set(table_names)
    report["public_base_tables"] = {
        "count": len(table_names),
        "names": table_names,
    }

    scholarships_row_count = None
    if "scholarships" in table_set:
        try:
            scholarships_row_count = int(
                q.scalar("SELECT count(*) FROM public.scholarships")
            )
        except Exception:
            scholarships_row_count = None
    report["scholarships_row_count"] = scholarships_row_count

    def _columns(table: str) -> set[str]:
        try:
            rows = q.rows(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s",
                (table,),
            )
        except Exception:
            return set()
        return {r[0] for r in rows}

    def _index(index_name: str) -> dict:
        try:
            row = q.one(
                "SELECT schemaname, tablename, indexdef FROM pg_indexes "
                "WHERE indexname = %s "
                "ORDER BY CASE WHEN schemaname = 'public' THEN 0 ELSE 1 END, schemaname "
                "LIMIT 1",
                (index_name,),
            )
        except Exception as exc:
            return {"present": False, "error": type(exc).__name__}
        if not row:
            return {"present": False}
        definition = row[2] or ""
        upper = definition.upper()
        return {
            "present": True,
            "schema": row[0],
            "table": row[1],
            "is_unique": "UNIQUE INDEX" in upper,
            "is_partial": " WHERE " in upper,
            "definition": definition,
        }

    scholarship_cols = _columns("scholarships")
    professor_cols = _columns("professor_profiles")
    report["presence"] = {
        "scholarship_columns": {
            name: name in scholarship_cols for name in SCHOLARSHIP_COLUMNS
        },
        "feature_tables": {name: name in table_set for name in FEATURE_TABLES},
        "professor_profiles_entity_type": "entity_type" in professor_cols,
        "d012_partial_index": _index(D012_INDEX_NAME),
        "uq_scholarships_legacy_id": _index(LEGACY_INDEX_NAME),
    }

    release_roles = {}
    for role in RELEASE_ROLES:
        row = q.one(
            "SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, "
            "rolcanlogin, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = %s",
            (role,),
        )
        if row is None:
            release_roles[role] = {"exists": False}
            continue
        grants = q.rows(
            "SELECT nspname, "
            "has_schema_privilege(%s, nspname, 'USAGE'), "
            "has_schema_privilege(%s, nspname, 'CREATE') "
            f"FROM pg_namespace WHERE {NON_SYSTEM_SCHEMA_FILTER} ORDER BY nspname",
            (role, role),
        )
        release_roles[role] = {
            "exists": True,
            "attributes": {
                "superuser": bool(row[1]),
                "inherit": bool(row[2]),
                "createrole": bool(row[3]),
                "createdb": bool(row[4]),
                "can_login": bool(row[5]),
                "replication": bool(row[6]),
                "bypassrls": bool(row[7]),
            },
            "schema_grants": [
                {"name": g[0], "usage": bool(g[1]), "create": bool(g[2])}
                for g in grants
            ],
            "current_user_is_member": bool(
                q.scalar("SELECT pg_has_role(current_user, %s, 'MEMBER')", (role,))
            ),
            "current_user_can_set_role": bool(
                q.scalar("SELECT pg_has_role(current_user, %s, 'SET')", (role,))
            ),
        }
    report["release_roles"] = release_roles
    return report


def main() -> int:
    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    if not raw_dsn:
        print(
            json.dumps(
                {
                    "error": {
                        "type": "MissingConfiguration",
                        "message": "SCHOLARZONE_DATABASE_URL is not set",
                    }
                }
            )
        )
        return 1

    conn = None
    try:
        conn = _connect(_normalise_dsn(raw_dsn))
        report = _collect(conn)
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
        return 0
    except Exception as exc:
        import traceback

        frames = [
            f"{os.path.basename(frame.filename)}:{frame.lineno} in {frame.name}"
            for frame in traceback.extract_tb(exc.__traceback__)
        ]
        print(json.dumps({"error": _safe_error(exc, raw_dsn), "frames": frames}))
        return 1
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
