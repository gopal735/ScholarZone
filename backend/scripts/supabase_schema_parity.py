#!/usr/bin/env python3
"""Read-only schema parity tooling for a source/target PostgreSQL migration.

The tool connects to two PostgreSQL databases named by environment variables
(defaults: ``SCHOLARZONE_SOURCE_DATABASE_URL`` and
``SCHOLARZONE_TARGET_DATABASE_URL``), opens read-only transactions, captures
normalized catalog metadata, compares the catalogs, and emits deterministic
JSON plus a Markdown parity report. Row counts are captured as a separate,
clearly informational data snapshot and do not affect the parity exit code.

Exit codes:
  0  catalogs are in parity
  1  catalog differences were found
  2  configuration, connection, or query error (fail closed)

DSNs and passwords are never printed or emitted.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

REPORT_VERSION = "1.0"
DEFAULT_SOURCE_ENV = "SCHOLARZONE_SOURCE_DATABASE_URL"
DEFAULT_TARGET_ENV = "SCHOLARZONE_TARGET_DATABASE_URL"

EXIT_PARITY = 0
EXIT_DIFFERENCES = 1
EXIT_ERROR = 2

CATALOG_CATEGORIES: tuple[str, ...] = (
    "constraints",
    "default_privileges",
    "extensions",
    "functions",
    "grants",
    "indexes",
    "migration_history",
    "sequences",
    "tables",
    "triggers",
    "views",
)

_DATABASE_URL_RE = re.compile(
    r"(?:postgres(?:ql)?(?:\+[A-Za-z0-9_]+)?://|sqlite(?:\+\w+)?://)[^\s\"']+",
    re.IGNORECASE,
)
_PASSWORD_RE = re.compile(r"(?i)(password\s*[=:]\s*)[^\s'\"&]+")
_URL_USERINFO_RE = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^/@\s]+@")

_IDENTITY_MAP = {"a": "always", "d": "by_default", "": None, None: None}
_GENERATED_MAP = {"s": "stored", "": None, None: None}
_CONSTRAINT_TYPE_MAP = {
    "p": "primary_key",
    "u": "unique",
    "f": "foreign_key",
    "c": "check",
    "x": "exclusion",
}
_ACTION_MAP = {
    "a": "no_action",
    "r": "restrict",
    "c": "cascade",
    "n": "set_null",
    "d": "set_default",
    None: None,
}
_VOLATILITY_MAP = {"i": "immutable", "s": "stable", "v": "volatile"}
_ROUTINE_KIND_MAP = {
    "f": "function",
    "p": "procedure",
    "a": "aggregate",
    "w": "window",
}
_TRIGGER_ENABLED_MAP = {"O": "origin", "D": "disabled", "R": "replica", "A": "always"}
_DEFAULT_ACL_OBJECT_MAP = {
    "r": "table",
    "S": "sequence",
    "f": "function",
    "T": "type",
    "n": "schema",
}


class ParityError(RuntimeError):
    """A fail-closed configuration or execution error."""


def _normalize_whitespace(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return re.sub(r"\s+", " ", text)


def normalize_sql(value: Any) -> str | None:
    """Normalize a SQL/DDL expression for stable comparison."""
    text = _normalize_whitespace(value)
    if text is None:
        return None
    return text.rstrip(";").strip() or None


def normalize_expression(value: Any) -> str | None:
    """Normalize a predicate/default/check expression and strip outer parens."""
    text = normalize_sql(value)
    if text is None:
        return None
    changed = True
    while changed and text.startswith("(") and text.endswith(")"):
        changed = False
        depth = 0
        balanced = True
        for index, char in enumerate(text):
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    balanced = False
                    break
                if depth == 0 and index != len(text) - 1:
                    balanced = False
                    break
        if balanced and depth == 0:
            inner = text[1:-1].strip()
            if inner:
                text = inner
                changed = True
    return re.sub(r"\s+", " ", text).strip() or None


def normalize_type(value: Any) -> str | None:
    """Canonicalize PostgreSQL type spellings produced by format_type()."""
    text = normalize_sql(value)
    if text is None:
        return None
    lowered = text.lower()
    lowered = re.sub(r"\s*,\s*", ",", lowered)
    lowered = re.sub(r"\s*\(\s*", "(", lowered)
    lowered = re.sub(r"\s*\)", ")", lowered)
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = re.sub(r"^character varying(?=\(|$)", "varchar", lowered)
    lowered = re.sub(r"^character(?=\(|$)", "char", lowered)
    aliases = {
        "timestamp with time zone": "timestamptz",
        "timestamp without time zone": "timestamp",
        "time with time zone": "timetz",
        "time without time zone": "time",
    }
    return aliases.get(lowered, lowered)


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "t", "true", "yes", "y", "on"}
    return bool(value)


def _normalize_identity(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return _IDENTITY_MAP.get(text, text)


def _normalize_generated(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return _GENERATED_MAP.get(text, text)


def _normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item is not None]
    return [str(value)]


def _normalize_scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return [_normalize_scalar(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _normalize_scalar(item) for key, item in sorted(value.items())
        }
    return str(value)


def _normalize_record(record: dict[str, Any]) -> dict[str, Any]:
    return {
        str(key): _normalize_scalar(record[key]) for key in sorted(record)
    }


def _normalize_number(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def _grant_key(row: dict[str, Any]) -> str:
    scope = str(row.get("scope") or "relation")
    schema_name = str(row.get("schema_name") or "*")
    object_name = str(row.get("object_name") or "")
    grantee = str(row.get("grantee") or "PUBLIC")
    grantor = str(row.get("grantor") or "")
    privilege = str(row.get("privilege_type") or "").upper()
    if scope == "schema":
        return f"schema:{schema_name}:{grantee}:{privilege}:{grantor}"
    if scope == "function":
        arguments = normalize_expression(row.get("arguments")) or ""
        return (
            f"function:{schema_name}.{object_name}({arguments}):"
            f"{grantee}:{privilege}:{grantor}"
        )
    return (
        f"relation:{schema_name}.{object_name}:"
        f"{grantee}:{privilege}:{grantor}"
    )


def _normalize_grants(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grants: dict[str, Any] = {}
    for row in rows:
        key = _grant_key(row)
        value: dict[str, Any] = {"grantable": _as_bool(row.get("is_grantable"))}
        if str(row.get("scope") or "relation") == "relation":
            value["kind"] = str(row.get("object_kind") or "")
        grants[key] = value
    return dict(sorted(grants.items()))


def _normalize_default_privileges(rows: list[dict[str, Any]]) -> dict[str, Any]:
    defaults: dict[str, Any] = {}
    for row in rows:
        schema_name = str(row.get("schema_name") or "*")
        owner = str(row.get("owner") or "")
        raw_object_type = str(row.get("object_type") or "")
        object_type = _DEFAULT_ACL_OBJECT_MAP.get(raw_object_type, raw_object_type)
        grantee = str(row.get("grantee") or "PUBLIC")
        grantor = str(row.get("grantor") or "")
        privilege = str(row.get("privilege_type") or "").upper()
        key = (
            f"default:{schema_name}:{owner}:{object_type}:{grantee}:"
            f"{privilege}:{grantor}"
        )
        defaults[key] = {"grantable": _as_bool(row.get("is_grantable"))}
    return dict(sorted(defaults.items()))


def normalize_catalog(raw: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Convert flat catalog rows into deterministic, comparable structures."""
    tables: dict[str, dict[str, Any]] = {}
    for row in raw.get("tables", []):
        table_name = str(row["table_name"])
        tables[table_name] = {
            "relkind": str(row.get("relkind") or "r"),
            "columns": {},
        }

    for row in raw.get("columns", []):
        table_name = str(row["table_name"])
        table = tables.setdefault(
            table_name, {"relkind": "r", "columns": {}}
        )
        column_name = str(row["column_name"])
        table["columns"][column_name] = {
            "ordinal": _normalize_number(row.get("ordinal_position")),
            "type": normalize_type(row.get("data_type")),
            "nullable": (
                True
                if row.get("nullable") is None
                else _as_bool(row.get("nullable"))
            ),
            "default": normalize_expression(row.get("default_expression")),
            "identity": _normalize_identity(row.get("identity_kind")),
            "generated": _normalize_generated(row.get("generated_kind")),
        }
    for table in tables.values():
        table["columns"] = dict(sorted(table["columns"].items()))
    tables = dict(sorted(tables.items()))

    indexes: dict[str, Any] = {}
    for row in raw.get("indexes", []):
        table_name = str(row["table_name"])
        index_name = str(row["index_name"])
        indexes[f"{table_name}.{index_name}"] = {
            "table": table_name,
            "unique": _as_bool(row.get("indisunique")),
            "valid": _as_bool(row.get("indisvalid"), default=True),
            "ready": _as_bool(row.get("indisready"), default=True),
            "primary": _as_bool(row.get("indisprimary")),
            "exclusion": _as_bool(row.get("indisexclusion")),
            "definition": normalize_sql(row.get("definition")),
            "predicate": normalize_expression(row.get("predicate")),
            "columns": _normalize_list(row.get("columns")),
        }
    indexes = dict(sorted(indexes.items()))

    constraints: dict[str, Any] = {}
    for row in raw.get("constraints", []):
        table_name = str(row["table_name"])
        constraint_name = str(row["constraint_name"])
        raw_constraint_type = str(row.get("constraint_type") or "")
        referenced_table = row.get("referenced_table")
        if referenced_table:
            ref_schema = row.get("referenced_schema")
            referenced = (
                f"{ref_schema}.{referenced_table}"
                if ref_schema
                else str(referenced_table)
            )
        else:
            referenced = None
        constraints[f"{table_name}.{constraint_name}"] = {
            "table": table_name,
            "type": _CONSTRAINT_TYPE_MAP.get(raw_constraint_type, raw_constraint_type),
            "definition": normalize_sql(row.get("definition")),
            "columns": _normalize_list(row.get("columns")),
            "referenced_table": referenced,
            "referenced_columns": _normalize_list(row.get("referenced_columns")),
            "deferrable": _as_bool(row.get("condeferrable")),
            "deferred": _as_bool(row.get("condeferred")),
            "on_update": _ACTION_MAP.get(row.get("on_update"), row.get("on_update")),
            "on_delete": _ACTION_MAP.get(row.get("on_delete"), row.get("on_delete")),
        }
    constraints = dict(sorted(constraints.items()))

    sequences: dict[str, Any] = {}
    for row in raw.get("sequences", []):
        sequence_name = str(row["sequence_name"])
        sequences[sequence_name] = {
            "type": normalize_type(row.get("data_type")),
            "start": _normalize_number(row.get("start_value")),
            "increment": _normalize_number(row.get("increment_by")),
            "min": _normalize_number(row.get("min_value")),
            "max": _normalize_number(row.get("max_value")),
            "cache": _normalize_number(row.get("cache_size")),
            "cycle": _as_bool(row.get("cycle")),
            "owned_by": row.get("owned_by"),
        }
    sequences = dict(sorted(sequences.items()))

    views: dict[str, Any] = {}
    for row in raw.get("views", []):
        view_name = str(row["view_name"])
        relkind = str(row.get("relkind") or "v")
        views[view_name] = {
            "kind": "materialized_view" if relkind == "m" else "view",
            "definition": normalize_sql(row.get("definition")),
        }
    views = dict(sorted(views.items()))

    functions: dict[str, Any] = {}
    for row in raw.get("functions", []):
        function_name = str(row["function_name"])
        arguments = normalize_expression(row.get("identity_arguments")) or ""
        raw_kind = str(row.get("routine_kind") or "f")
        raw_volatility = str(row.get("volatility") or "")
        functions[f"{function_name}({arguments})"] = {
            "kind": _ROUTINE_KIND_MAP.get(raw_kind, raw_kind),
            "return_type": normalize_type(row.get("return_type")),
            "language": str(row.get("language") or ""),
            "volatility": _VOLATILITY_MAP.get(raw_volatility, raw_volatility),
            "security_definer": _as_bool(row.get("security_definer")),
            "definition": normalize_sql(row.get("definition")),
        }
    functions = dict(sorted(functions.items()))

    triggers: dict[str, Any] = {}
    for row in raw.get("triggers", []):
        table_name = str(row["table_name"])
        trigger_name = str(row["trigger_name"])
        enabled = str(row.get("enabled") or "")
        triggers[f"{table_name}.{trigger_name}"] = {
            "table": table_name,
            "definition": normalize_sql(row.get("definition")),
            "enabled": _TRIGGER_ENABLED_MAP.get(enabled, enabled),
        }
    triggers = dict(sorted(triggers.items()))

    extensions: dict[str, Any] = {}
    for row in raw.get("extensions", []):
        extension_name = str(row["extension_name"])
        extensions[extension_name] = {
            "schema": str(row.get("schema_name") or ""),
            "version": str(row.get("version") or ""),
        }
    extensions = dict(sorted(extensions.items()))

    migration_history: dict[str, Any] = {}
    for row in raw.get("migration_history", []):
        schema_name = str(row.get("schema_name") or "")
        table_name = str(row.get("table_name") or "")
        records = [
            _normalize_record(record)
            for record in (row.get("records") or [])
        ]
        records.sort(
            key=lambda item: json.dumps(
                item, sort_keys=True, ensure_ascii=True, separators=(",", ":")
            )
        )
        migration_history[f"{schema_name}.{table_name}"] = {
            "records": records
        }
    migration_history = dict(sorted(migration_history.items()))

    return {
        "tables": tables,
        "indexes": indexes,
        "constraints": constraints,
        "sequences": sequences,
        "views": views,
        "functions": functions,
        "triggers": triggers,
        "extensions": extensions,
        "migration_history": migration_history,
        "grants": _normalize_grants(raw.get("grants", [])),
        "default_privileges": _normalize_default_privileges(
            raw.get("default_privileges", [])
        ),
    }


def diff_catalogs(
    source: dict[str, Any], target: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return deterministic field-level differences between two catalogs."""
    differences: list[dict[str, Any]] = []

    def walk(path: str, left: Any, right: Any) -> None:
        if isinstance(left, dict) and isinstance(right, dict):
            for key in sorted(set(left) | set(right)):
                child_path = f"{path}.{key}" if path else str(key)
                if key not in right:
                    differences.append(
                        {
                            "path": child_path,
                            "change": "missing_in_target",
                            "source": left[key],
                            "target": None,
                        }
                    )
                elif key not in left:
                    differences.append(
                        {
                            "path": child_path,
                            "change": "missing_in_source",
                            "source": None,
                            "target": right[key],
                        }
                    )
                else:
                    walk(child_path, left[key], right[key])
            return
        if left != right:
            differences.append(
                {
                    "path": path,
                    "change": "changed",
                    "source": left,
                    "target": right,
                }
            )

    walk("", source, target)
    differences.sort(key=lambda item: (item["path"], item["change"]))
    return differences


def _row_count_differences(
    source_counts: dict[str, int] | None,
    target_counts: dict[str, int] | None,
) -> list[dict[str, Any]]:
    if source_counts is None or target_counts is None:
        return []
    differences: list[dict[str, Any]] = []
    for table in sorted(set(source_counts) | set(target_counts)):
        source_value = source_counts.get(table)
        target_value = target_counts.get(table)
        if source_value == target_value:
            continue
        differences.append(
            {
                "table": table,
                "source": source_value,
                "target": target_value,
            }
        )
    return differences


def build_report(
    source_raw: dict[str, list[dict[str, Any]]],
    target_raw: dict[str, list[dict[str, Any]]],
    *,
    schema: str = "public",
    source_row_counts: dict[str, int] | None = None,
    target_row_counts: dict[str, int] | None = None,
    row_counts_enabled: bool = True,
) -> dict[str, Any]:
    source_catalog = normalize_catalog(source_raw)
    target_catalog = normalize_catalog(target_raw)
    differences = diff_catalogs(source_catalog, target_catalog)
    by_category: dict[str, int] = {}
    for difference in differences:
        category = difference["path"].split(".", 1)[0]
        by_category[category] = by_category.get(category, 0) + 1
    row_count_diffs = _row_count_differences(
        source_row_counts, target_row_counts
    )
    return {
        "tool": "supabase_schema_parity",
        "report_version": REPORT_VERSION,
        "read_only": True,
        "schema": schema,
        "parity": not differences,
        "difference_count": len(differences),
        "differences_by_category": dict(sorted(by_category.items())),
        "differences": differences,
        "catalog": {
            "source": source_catalog,
            "target": target_catalog,
        },
        "data_snapshot": {
            "read_only": True,
            "affects_parity": False,
            "schema": schema,
            "enabled": row_counts_enabled,
            "source_row_counts": dict(sorted((source_row_counts or {}).items())),
            "target_row_counts": dict(sorted((target_row_counts or {}).items())),
            "row_count_differences": row_count_diffs,
        },
    }


def _json_preview(value: Any, limit: int = 240) -> str:
    rendered = json.dumps(value, sort_keys=True, ensure_ascii=True)
    if len(rendered) > limit:
        rendered = rendered[: limit - 3] + "..."
    return rendered


def _markdown_cell(value: Any) -> str:
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return text


def render_markdown(report: dict[str, Any]) -> str:
    parity = bool(report.get("parity"))
    status = "PASS" if parity else "FAIL"
    lines = [
        "# Supabase Schema Parity Report",
        "",
        f"- Tool: `{report.get('tool', 'supabase_schema_parity')}`",
        f"- Report version: `{report.get('report_version', REPORT_VERSION)}`",
        f"- Schema: `{report.get('schema', 'public')}`",
        "- Read-only: `true`",
        f"- Catalog parity: `{status}` (differences: `{report.get('difference_count', 0)}`)",
        "- Data snapshot: read-only and informational only; row counts do not affect parity.",
        "",
        "## Differences by category",
        "",
    ]
    by_category = report.get("differences_by_category") or {}
    if by_category:
        lines.append("| Category | Differences |")
        lines.append("|---|---:|")
        for category in sorted(by_category):
            lines.append(f"| `{_markdown_cell(category)}` | {by_category[category]} |")
    else:
        lines.append("No catalog differences detected.")

    lines.extend(["", "## Schema differences", ""])
    differences = report.get("differences") or []
    if not differences:
        lines.append("No schema differences detected.")
    else:
        lines.append("| Path | Change | Source | Target |")
        lines.append("|---|---|---|---|")
        for difference in differences:
            lines.append(
                "| `{}` | `{}` | `{}` | `{}` |".format(
                    _markdown_cell(difference.get("path", "")),
                    _markdown_cell(difference.get("change", "")),
                    _markdown_cell(_json_preview(difference.get("source"))),
                    _markdown_cell(_json_preview(difference.get("target"))),
                )
            )

    snapshot = report.get("data_snapshot") or {}
    lines.extend(["", "## Data snapshot (read-only, informational)", ""])
    if not snapshot.get("enabled", True):
        lines.append("Row counts were skipped for this run.")
    else:
        source_counts = snapshot.get("source_row_counts") or {}
        target_counts = snapshot.get("target_row_counts") or {}
        tables = sorted(set(source_counts) | set(target_counts))
        if not tables:
            lines.append("No public tables were found for row counting.")
        else:
            lines.append("| Table | Source rows | Target rows | Match |")
            lines.append("|---|---:|---:|---|")
            for table in tables:
                source_value = source_counts.get(table)
                target_value = target_counts.get(table)
                match = "yes" if source_value == target_value else "no"
                lines.append(
                    f"| `{_markdown_cell(table)}` | "
                    f"{'n/a' if source_value is None else source_value} | "
                    f"{'n/a' if target_value is None else target_value} | "
                    f"{match} |"
                )
        row_diffs = snapshot.get("row_count_differences") or []
        lines.append("")
        lines.append(
            "Row-count differences: "
            + ("none" if not row_diffs else f"{len(row_diffs)} table(s)")
            + ". These are informational and do not affect the parity exit code."
        )

    catalog = report.get("catalog") or {}
    source_catalog = catalog.get("source") or {}
    target_catalog = catalog.get("target") or {}
    lines.extend(
        [
            "",
            "## Captured catalog object counts",
            "",
            "| Category | Source | Target |",
            "|---|---:|---:|",
        ]
    )
    for category in CATALOG_CATEGORIES:
        source_count = len(source_catalog.get(category) or {})
        target_count = len(target_catalog.get(category) or {})
        lines.append(f"| `{category}` | {source_count} | {target_count} |")
    lines.append("")
    return "\n".join(lines)


def _sanitize_error(message: Any) -> str:
    text = str(message)
    text = _DATABASE_URL_RE.sub("<redacted-database-url>", text)
    text = _URL_USERINFO_RE.sub(r"\1<redacted>@", text)
    text = _PASSWORD_RE.sub(r"\1<redacted>", text)
    return text


def resolve_dsn(env_name: str) -> str:
    """Resolve a PostgreSQL DSN from an env var name without echoing its value."""
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise ParityError(f"{env_name} is not set")
    if value.startswith("postgresql+psycopg://"):
        value = "postgresql://" + value[len("postgresql+psycopg://") :]
    if not (
        value.startswith("postgresql://") or value.startswith("postgres://")
    ):
        raise ParityError(
            f"{env_name} does not contain a PostgreSQL connection URL"
        )
    return value


def _fetch_all(
    cursor: Any, query: str, params: tuple[Any, ...] | None = None
) -> list[dict[str, Any]]:
    cursor.execute(query, params)
    return [dict(row) for row in cursor.fetchall()]


_TABLES_SQL = """
SELECT c.relname AS table_name,
       c.relkind::text AS relkind
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND c.relkind IN ('r', 'p')
ORDER BY c.relname
"""

_COLUMNS_SQL = """
SELECT c.relname AS table_name,
       a.attnum AS ordinal_position,
       a.attname AS column_name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       NOT a.attnotnull AS nullable,
       pg_get_expr(d.adbin, d.adrelid) AS default_expression,
       a.attidentity::text AS identity_kind,
       a.attgenerated::text AS generated_kind
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = %s
  AND c.relkind IN ('r', 'p')
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY c.relname, a.attnum
"""

_INDEXES_SQL = """
SELECT t.relname AS table_name,
       ic.relname AS index_name,
       i.indisunique,
       i.indisvalid,
       i.indisready,
       i.indisprimary,
       i.indisexclusion,
       pg_get_indexdef(i.indexrelid) AS definition,
       pg_get_expr(i.indpred, i.indrelid) AS predicate,
       (
           SELECT array_agg(a.attname ORDER BY k.ord)
           FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute a
             ON a.attrelid = t.oid AND a.attnum = k.attnum
           WHERE k.ord <= i.indnkeyatts
       ) AS columns
FROM pg_class t
JOIN pg_namespace n ON n.oid = t.relnamespace
JOIN pg_index i ON i.indrelid = t.oid
JOIN pg_class ic ON ic.oid = i.indexrelid
WHERE n.nspname = %s
  AND t.relkind IN ('r', 'p')
ORDER BY t.relname, ic.relname
"""

_CONSTRAINTS_SQL = """
SELECT t.relname AS table_name,
       c.conname AS constraint_name,
       c.contype::text AS constraint_type,
       pg_get_constraintdef(c.oid, true) AS definition,
       c.condeferrable,
       c.condeferred,
       c.confupdtype::text AS on_update,
       c.confdeltype::text AS on_delete,
       rn.nspname AS referenced_schema,
       rt.relname AS referenced_table,
       (
           SELECT array_agg(a.attname ORDER BY k.ord)
           FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute a
             ON a.attrelid = c.conrelid AND a.attnum = k.attnum
       ) AS columns,
       (
           SELECT array_agg(a.attname ORDER BY k.ord)
           FROM unnest(c.confkey) WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute a
             ON a.attrelid = c.confrelid AND a.attnum = k.attnum
       ) AS referenced_columns
FROM pg_constraint c
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
LEFT JOIN pg_class rt ON rt.oid = c.confrelid
LEFT JOIN pg_namespace rn ON rn.oid = rt.relnamespace
WHERE n.nspname = %s
  AND t.relkind IN ('r', 'p')
  AND c.contype IN ('p', 'u', 'f', 'c', 'x')
ORDER BY t.relname, c.conname
"""

_SEQUENCES_SQL = """
SELECT c.relname AS sequence_name,
       format_type(s.seqtypid, NULL) AS data_type,
       s.seqstart AS start_value,
       s.seqincrement AS increment_by,
       s.seqmin AS min_value,
       s.seqmax AS max_value,
       s.seqcache AS cache_size,
       s.seqcycle AS cycle,
       own.owned_by
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_sequence s ON s.seqrelid = c.oid
LEFT JOIN LATERAL (
    SELECT tn.nspname || '.' || tc.relname || '.' || a.attname AS owned_by
    FROM pg_depend dep
    JOIN pg_class tc ON tc.oid = dep.refobjid
    JOIN pg_namespace tn ON tn.oid = tc.relnamespace
    JOIN pg_attribute a
      ON a.attrelid = dep.refobjid AND a.attnum = dep.refobjsubid
    WHERE dep.objid = c.oid
      AND dep.classid = 'pg_class'::regclass
      AND dep.refclassid = 'pg_class'::regclass
      AND dep.deptype IN ('a', 'i')
    LIMIT 1
) own ON TRUE
WHERE n.nspname = %s
ORDER BY c.relname
"""

_VIEWS_SQL = """
SELECT c.relname AS view_name,
       c.relkind::text AS relkind,
       pg_get_viewdef(c.oid, true) AS definition
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND c.relkind IN ('v', 'm')
ORDER BY c.relname
"""

_FUNCTIONS_SQL = """
SELECT p.proname AS function_name,
       p.prokind::text AS routine_kind,
       pg_get_function_identity_arguments(p.oid) AS identity_arguments,
       format_type(p.prorettype, NULL) AS return_type,
       l.lanname AS language,
       p.provolatile::text AS volatility,
       p.prosecdef AS security_definer,
       CASE
           WHEN p.prokind IN ('f', 'p') THEN pg_get_functiondef(p.oid)
           ELSE NULL
       END AS definition
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
JOIN pg_language l ON l.oid = p.prolang
WHERE n.nspname = %s
  AND p.prokind IN ('f', 'p', 'a', 'w')
ORDER BY p.proname, pg_get_function_identity_arguments(p.oid)
"""

_TRIGGERS_SQL = """
SELECT t.relname AS table_name,
       tg.tgname AS trigger_name,
       pg_get_triggerdef(tg.oid, true) AS definition,
       tg.tgenabled::text AS enabled
FROM pg_trigger tg
JOIN pg_class t ON t.oid = tg.tgrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = %s
  AND NOT tg.tgisinternal
  AND t.relkind IN ('r', 'p')
ORDER BY t.relname, tg.tgname
"""

_EXTENSIONS_SQL = """
SELECT e.extname AS extension_name,
       n.nspname AS schema_name,
       e.extversion AS version
FROM pg_extension e
JOIN pg_namespace n ON n.oid = e.extnamespace
ORDER BY e.extname
"""

_SCHEMA_GRANTS_SQL = """
SELECT 'schema'::text AS scope,
       n.nspname AS schema_name,
       n.nspname AS object_name,
       'schema'::text AS object_kind,
       NULL::text AS arguments,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC'
            ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_namespace n
CROSS JOIN LATERAL aclexplode(n.nspacl) AS a
WHERE n.nspname = %s
"""

_RELATION_GRANTS_SQL = """
SELECT 'relation'::text AS scope,
       n.nspname AS schema_name,
       c.relname AS object_name,
       c.relkind::text AS object_kind,
       NULL::text AS arguments,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC'
            ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL aclexplode(c.relacl) AS a
WHERE n.nspname = %s
  AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
"""

_FUNCTION_GRANTS_SQL = """
SELECT 'function'::text AS scope,
       n.nspname AS schema_name,
       p.proname AS object_name,
       p.prokind::text AS object_kind,
       pg_get_function_identity_arguments(p.oid) AS arguments,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC'
            ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
CROSS JOIN LATERAL aclexplode(p.proacl) AS a
WHERE n.nspname = %s
"""

_DEFAULT_PRIVILEGES_SQL = """
SELECT COALESCE(n.nspname, '*') AS schema_name,
       pg_get_userbyid(d.defaclrole) AS owner,
       d.defaclobjtype::text AS object_type,
       CASE WHEN a.grantee = 0 THEN 'PUBLIC'
            ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_default_acl d
LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
CROSS JOIN LATERAL aclexplode(d.defaclacl) AS a
WHERE d.defaclnamespace = 0 OR n.nspname = %s
"""

_MIGRATION_TABLE_CANDIDATES_SQL = """
SELECT n.nspname AS schema_name,
       c.relname AS table_name
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND c.relname IN ('schema_migrations', 'alembic_version', '_prisma_migrations')
ORDER BY n.nspname, c.relname
"""

_SCHEMA_EXISTS_SQL = "SELECT 1 AS present FROM pg_namespace WHERE nspname = %s"


def _capture_migration_history(cursor: Any) -> list[dict[str, Any]]:
    import psycopg.sql as sql

    candidates = _fetch_all(cursor, _MIGRATION_TABLE_CANDIDATES_SQL)
    history: list[dict[str, Any]] = []
    for candidate in candidates:
        schema_name = str(candidate["schema_name"])
        table_name = str(candidate["table_name"])
        cursor.execute(
            """
            SELECT a.attname AS column_name
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s
              AND c.relname = %s
              AND a.attnum > 0
              AND NOT a.attisdropped
            ORDER BY a.attnum
            """,
            (schema_name, table_name),
        )
        columns = [str(row["column_name"]) for row in cursor.fetchall()]
        preferred: list[str]
        if table_name == "schema_migrations":
            preferred = ["version", "name"]
        elif table_name == "alembic_version":
            preferred = ["version_num"]
        elif table_name == "_prisma_migrations":
            preferred = ["migration_name", "checksum", "applied_steps_count"]
        else:
            preferred = []
        selected = [column for column in preferred if column in columns]
        select_parts = [
            sql.SQL("{}").format(sql.Identifier(column)) for column in selected
        ]
        if table_name == "_prisma_migrations":
            if "finished_at" in columns:
                select_parts.append(
                    sql.SQL("(finished_at IS NOT NULL) AS finished")
                )
            if "rolled_back_at" in columns:
                select_parts.append(
                    sql.SQL("(rolled_back_at IS NOT NULL) AS rolled_back")
                )
        if not select_parts:
            fallback = [
                column for column in columns if column != "statements"
            ]
            select_parts = [
                sql.SQL("{}").format(sql.Identifier(column))
                for column in fallback
            ]
        if not select_parts:
            history.append(
                {
                    "schema_name": schema_name,
                    "table_name": table_name,
                    "records": [],
                }
            )
            continue
        query = sql.SQL("SELECT {} FROM {}.{}").format(
            sql.SQL(", ").join(select_parts),
            sql.Identifier(schema_name),
            sql.Identifier(table_name),
        )
        cursor.execute(query)
        records = [dict(row) for row in cursor.fetchall()]
        history.append(
            {
                "schema_name": schema_name,
                "table_name": table_name,
                "records": records,
            }
        )
    return history


def capture_catalog(cursor: Any, schema: str = "public") -> dict[str, Any]:
    """Capture raw catalog rows using the supplied read-only cursor."""
    params = (schema,)
    raw: dict[str, Any] = {
        "tables": _fetch_all(cursor, _TABLES_SQL, params),
        "columns": _fetch_all(cursor, _COLUMNS_SQL, params),
        "indexes": _fetch_all(cursor, _INDEXES_SQL, params),
        "constraints": _fetch_all(cursor, _CONSTRAINTS_SQL, params),
        "sequences": _fetch_all(cursor, _SEQUENCES_SQL, params),
        "views": _fetch_all(cursor, _VIEWS_SQL, params),
        "functions": _fetch_all(cursor, _FUNCTIONS_SQL, params),
        "triggers": _fetch_all(cursor, _TRIGGERS_SQL, params),
        "extensions": _fetch_all(cursor, _EXTENSIONS_SQL),
        "migration_history": _capture_migration_history(cursor),
        "grants": (
            _fetch_all(cursor, _SCHEMA_GRANTS_SQL, params)
            + _fetch_all(cursor, _RELATION_GRANTS_SQL, params)
            + _fetch_all(cursor, _FUNCTION_GRANTS_SQL, params)
        ),
        "default_privileges": _fetch_all(
            cursor, _DEFAULT_PRIVILEGES_SQL, params
        ),
    }
    return raw


def collect_row_counts(
    cursor: Any, schema: str, table_names: list[str]
) -> dict[str, int]:
    """Count rows in each schema table using the current read-only transaction."""
    import psycopg.sql as sql

    counts: dict[str, int] = {}
    for table_name in sorted(set(table_names)):
        query = sql.SQL("SELECT COUNT(*) AS row_count FROM {}.{}").format(
            sql.Identifier(schema), sql.Identifier(table_name)
        )
        cursor.execute(query)
        row = cursor.fetchone()
        counts[table_name] = int(row["row_count"])
    return counts


def capture_database(
    dsn: str,
    schema: str = "public",
    *,
    include_row_counts: bool = True,
    connect_timeout: int = 10,
) -> tuple[dict[str, Any], dict[str, int] | None]:
    """Connect, enforce a read-only transaction, and capture catalog metadata."""
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ParityError("psycopg v3 is required to connect to PostgreSQL") from exc

    connection = psycopg.connect(
        dsn,
        connect_timeout=connect_timeout,
        row_factory=dict_row,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SHOW transaction_read_only")
            read_only_row = cursor.fetchone()
            read_only_value = (
                read_only_row.get("transaction_read_only")
                if isinstance(read_only_row, dict)
                else read_only_row[0]
            )
            if str(read_only_value).lower() != "on":
                raise ParityError(
                    "refusing to continue: the transaction is not read-only"
                )
            cursor.execute(_SCHEMA_EXISTS_SQL, (schema,))
            if cursor.fetchone() is None:
                raise ParityError(f"schema {schema!r} does not exist")
            raw = capture_catalog(cursor, schema)
            row_counts = (
                collect_row_counts(
                    cursor,
                    schema,
                    [str(row["table_name"]) for row in raw["tables"]],
                )
                if include_row_counts
                else None
            )
            connection.rollback()
            return raw, row_counts
    except Exception:
        try:
            connection.rollback()
        except Exception:
            pass
        raise
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only PostgreSQL schema parity for Supabase migration "
            "validation. DSNs are read from env vars and never printed."
        )
    )
    parser.add_argument(
        "--source-env",
        "--source-env-name",
        dest="source_env",
        default=DEFAULT_SOURCE_ENV,
        help=f"Env var name for source DSN (default: {DEFAULT_SOURCE_ENV}).",
    )
    parser.add_argument(
        "--target-env",
        "--target-env-name",
        dest="target_env",
        default=DEFAULT_TARGET_ENV,
        help=f"Env var name for target DSN (default: {DEFAULT_TARGET_ENV}).",
    )
    parser.add_argument(
        "--schema",
        default="public",
        help="Schema to compare (default: public).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Write deterministic JSON report to this path (default: stdout).",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        help="Write the Markdown parity report to this path.",
    )
    parser.add_argument(
        "--skip-row-counts",
        action="store_true",
        help="Skip the informational public-schema row-count snapshot.",
    )
    parser.add_argument(
        "--connect-timeout",
        type=int,
        default=10,
        help="Connection timeout in seconds (default: 10).",
    )
    args = parser.parse_args(argv)

    try:
        source_dsn = resolve_dsn(args.source_env)
        target_dsn = resolve_dsn(args.target_env)
        include_row_counts = not args.skip_row_counts
        source_raw, source_row_counts = capture_database(
            source_dsn,
            args.schema,
            include_row_counts=include_row_counts,
            connect_timeout=args.connect_timeout,
        )
        target_raw, target_row_counts = capture_database(
            target_dsn,
            args.schema,
            include_row_counts=include_row_counts,
            connect_timeout=args.connect_timeout,
        )
        report = build_report(
            source_raw,
            target_raw,
            schema=args.schema,
            source_row_counts=source_row_counts,
            target_row_counts=target_row_counts,
            row_counts_enabled=include_row_counts,
        )
        json_text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        markdown_text = render_markdown(report) + "\n"
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json_text, encoding="utf-8")
        else:
            sys.stdout.write(json_text)
        if args.markdown_out:
            args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_out.write_text(markdown_text, encoding="utf-8")
    except Exception as exc:
        error_report = {
            "tool": "supabase_schema_parity",
            "report_version": REPORT_VERSION,
            "read_only": True,
            "parity": False,
            "differences": [],
            "error": _sanitize_error(f"{type(exc).__name__}: {exc}"),
        }
        sys.stdout.write(
            json.dumps(error_report, indent=2, sort_keys=True) + "\n"
        )
        return EXIT_ERROR
    return EXIT_PARITY if report["parity"] else EXIT_DIFFERENCES


if __name__ == "__main__":
    raise SystemExit(main())
