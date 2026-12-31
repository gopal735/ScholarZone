"""Unit tests for the read-only PostgreSQL schema parity tooling.

All tests use synthetic catalog payloads; no live database is contacted.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts import supabase_schema_parity as parity  # noqa: E402


def _raw_catalog() -> dict[str, list[dict]]:
    return {
        "tables": [
            {"table_name": "scholarships", "relkind": "r"},
            {"table_name": "study_plans", "relkind": "r"},
        ],
        "columns": [
            {
                "table_name": "scholarships",
                "ordinal_position": 1,
                "column_name": "id",
                "data_type": "integer",
                "nullable": False,
                "default_expression": "nextval('scholarships_id_seq'::regclass)",
                "identity_kind": "d",
                "generated_kind": "",
            },
            {
                "table_name": "scholarships",
                "ordinal_position": 2,
                "column_name": "legacy_id",
                "data_type": "integer",
                "nullable": True,
                "default_expression": None,
                "identity_kind": "",
                "generated_kind": "",
            },
            {
                "table_name": "scholarships",
                "ordinal_position": 3,
                "column_name": "funding_details",
                "data_type": "json",
                "nullable": True,
                "default_expression": None,
                "identity_kind": "",
                "generated_kind": "",
            },
            {
                "table_name": "study_plans",
                "ordinal_position": 1,
                "column_name": "id",
                "data_type": "integer",
                "nullable": False,
                "default_expression": None,
                "identity_kind": "a",
                "generated_kind": "",
            },
            {
                "table_name": "study_plans",
                "ordinal_position": 2,
                "column_name": "created_at",
                "data_type": "timestamp with time zone",
                "nullable": False,
                "default_expression": "now()",
                "identity_kind": "",
                "generated_kind": "",
            },
        ],
        "indexes": [
            {
                "table_name": "scholarships",
                "index_name": "uq_scholarships_legacy_id",
                "indisunique": True,
                "indisvalid": True,
                "indisready": True,
                "indisprimary": False,
                "indisexclusion": False,
                "definition": (
                    "CREATE UNIQUE INDEX  uq_scholarships_legacy_id "
                    "ON public.scholarships USING btree (legacy_id)"
                ),
                "predicate": None,
                "columns": ["legacy_id"],
            },
            {
                "table_name": "saved_scholarships",
                "index_name": "uq_saved_scholarships_user_scholarship_active",
                "indisunique": True,
                "indisvalid": True,
                "indisready": True,
                "indisprimary": False,
                "indisexclusion": False,
                "definition": (
                    "CREATE UNIQUE INDEX "
                    "uq_saved_scholarships_user_scholarship_active "
                    "ON public.saved_scholarships USING btree "
                    "(user_id, scholarship_id) "
                    "WHERE (scholarship_id IS NOT NULL)"
                ),
                "predicate": "(scholarship_id IS NOT NULL)",
                "columns": ["user_id", "scholarship_id"],
            },
        ],
        "constraints": [
            {
                "table_name": "scholarships",
                "constraint_name": "scholarships_pkey",
                "constraint_type": "p",
                "definition": "PRIMARY KEY (id)",
                "condeferrable": False,
                "condeferred": False,
                "on_update": "a",
                "on_delete": "a",
                "referenced_schema": None,
                "referenced_table": None,
                "columns": ["id"],
                "referenced_columns": None,
            },
            {
                "table_name": "study_plans",
                "constraint_name": "study_plans_user_id_fkey",
                "constraint_type": "f",
                "definition": (
                    "FOREIGN KEY (user_id) REFERENCES users(id) "
                    "ON DELETE CASCADE"
                ),
                "condeferrable": False,
                "condeferred": False,
                "on_update": "a",
                "on_delete": "c",
                "referenced_schema": "public",
                "referenced_table": "users",
                "columns": ["user_id"],
                "referenced_columns": ["id"],
            },
        ],
        "sequences": [
            {
                "sequence_name": "scholarships_id_seq",
                "data_type": "integer",
                "start_value": 1,
                "increment_by": 1,
                "min_value": 1,
                "max_value": 2147483647,
                "cache_size": 1,
                "cycle": False,
                "owned_by": "public.scholarships.id",
            }
        ],
        "views": [
            {
                "view_name": "v_active_scholarships",
                "relkind": "v",
                "definition": "SELECT id FROM scholarships WHERE is_active",
            }
        ],
        "functions": [
            {
                "function_name": "normalize_text",
                "routine_kind": "f",
                "identity_arguments": "text",
                "return_type": "text",
                "language": "sql",
                "volatility": "i",
                "security_definer": False,
                "definition": (
                    "CREATE FUNCTION public.normalize_text(text) RETURNS text "
                    "LANGUAGE sql IMMUTABLE AS $$ SELECT lower($1) $$"
                ),
            }
        ],
        "triggers": [
            {
                "table_name": "scholarships",
                "trigger_name": "trg_touch",
                "definition": (
                    "CREATE TRIGGER trg_touch BEFORE UPDATE ON scholarships "
                    "FOR EACH ROW EXECUTE FUNCTION touch()"
                ),
                "enabled": "O",
            }
        ],
        "extensions": [
            {"extension_name": "pgcrypto", "schema_name": "extensions", "version": "1.3"}
        ],
        "migration_history": [
            {
                "schema_name": "supabase_migrations",
                "table_name": "schema_migrations",
                "records": [
                    {"version": "2", "name": "second"},
                    {"version": "1", "name": "first"},
                ],
            }
        ],
        "grants": [
            {
                "scope": "relation",
                "schema_name": "public",
                "object_name": "scholarships",
                "object_kind": "r",
                "arguments": None,
                "grantee": "scholarzone_v17_runtime",
                "grantor": "postgres",
                "privilege_type": "SELECT",
                "is_grantable": False,
            },
            {
                "scope": "schema",
                "schema_name": "public",
                "object_name": "public",
                "object_kind": "schema",
                "arguments": None,
                "grantee": "PUBLIC",
                "grantor": "postgres",
                "privilege_type": "USAGE",
                "is_grantable": False,
            },
        ],
        "default_privileges": [
            {
                "schema_name": "public",
                "owner": "postgres",
                "object_type": "r",
                "grantee": "scholarzone_v17_runtime",
                "grantor": "postgres",
                "privilege_type": "SELECT",
                "is_grantable": False,
            }
        ],
    }


def _raw_without_study_plans() -> dict[str, list[dict]]:
    raw = copy.deepcopy(_raw_catalog())
    raw["tables"] = [row for row in raw["tables"] if row["table_name"] != "study_plans"]
    raw["columns"] = [row for row in raw["columns"] if row["table_name"] != "study_plans"]
    raw["constraints"] = [
        row for row in raw["constraints"] if row["table_name"] != "study_plans"
    ]
    return raw


def test_normalize_catalog_canonicalizes_metadata():
    normalized = parity.normalize_catalog(_raw_catalog())

    scholarship_id = normalized["tables"]["scholarships"]["columns"]["id"]
    assert scholarship_id == {
        "ordinal": 1,
        "type": "integer",
        "nullable": False,
        "default": "nextval('scholarships_id_seq'::regclass)",
        "identity": "by_default",
        "generated": None,
    }
    assert normalized["tables"]["study_plans"]["columns"]["id"]["identity"] == "always"
    assert (
        normalized["tables"]["study_plans"]["columns"]["created_at"]["type"]
        == "timestamptz"
    )
    assert (
        normalized["tables"]["scholarships"]["columns"]["legacy_id"]["nullable"]
        is True
    )

    active_index = normalized["indexes"][
        "saved_scholarships.uq_saved_scholarships_user_scholarship_active"
    ]
    assert active_index["unique"] is True
    assert active_index["valid"] is True
    assert active_index["ready"] is True
    assert active_index["predicate"] == "scholarship_id IS NOT NULL"
    assert active_index["columns"] == ["user_id", "scholarship_id"]
    assert "CREATE UNIQUE INDEX" in active_index["definition"]

    assert (
        normalized["constraints"]["scholarships.scholarships_pkey"]["type"]
        == "primary_key"
    )
    fk = normalized["constraints"]["study_plans.study_plans_user_id_fkey"]
    assert fk["type"] == "foreign_key"
    assert fk["referenced_table"] == "public.users"
    assert fk["on_delete"] == "cascade"
    assert fk["on_update"] == "no_action"

    assert normalized["sequences"]["scholarships_id_seq"]["increment"] == 1
    assert normalized["views"]["v_active_scholarships"]["kind"] == "view"
    assert normalized["functions"]["normalize_text(text)"]["volatility"] == "immutable"
    assert normalized["triggers"]["scholarships.trg_touch"]["enabled"] == "origin"
    assert normalized["extensions"]["pgcrypto"]["version"] == "1.3"

    records = normalized["migration_history"][
        "supabase_migrations.schema_migrations"
    ]["records"]
    assert [record["version"] for record in records] == ["1", "2"]

    assert normalized["default_privileges"][
        "default:public:postgres:table:scholarzone_v17_runtime:SELECT:postgres"
    ] == {"grantable": False}
    assert normalized["grants"][
        "relation:public.scholarships:scholarzone_v17_runtime:SELECT:postgres"
    ] == {"grantable": False, "kind": "r"}
    assert normalized["grants"][
        "schema:public:PUBLIC:USAGE:postgres"
    ] == {"grantable": False}


def test_normalize_catalog_is_order_independent():
    raw = _raw_catalog()
    shuffled = copy.deepcopy(raw)
    for key, rows in shuffled.items():
        shuffled[key] = list(reversed(rows))

    first = json.dumps(parity.normalize_catalog(raw), sort_keys=True)
    second = json.dumps(parity.normalize_catalog(shuffled), sort_keys=True)
    assert first == second


def test_normalize_expression_strips_outer_parentheses_and_whitespace():
    assert parity.normalize_expression("  ( scholarship_id   IS NOT NULL ) ") == (
        "scholarship_id IS NOT NULL"
    )
    assert parity.normalize_expression("((a = 1))") == "a = 1"
    assert parity.normalize_expression("   ") is None


def test_diff_catalogs_equivalent_payloads_have_no_differences():
    source = parity.normalize_catalog(_raw_catalog())
    target = parity.normalize_catalog(_raw_catalog())
    assert parity.diff_catalogs(source, target) == []


def test_diff_catalogs_reports_missing_and_changed_objects():
    source = parity.normalize_catalog(_raw_catalog())
    mutated = copy.deepcopy(_raw_catalog())
    mutated["tables"] = [
        row for row in mutated["tables"] if row["table_name"] != "study_plans"
    ]
    mutated["columns"] = [
        row for row in mutated["columns"] if row["table_name"] != "study_plans"
    ]
    mutated["constraints"] = [
        row for row in mutated["constraints"] if row["table_name"] != "study_plans"
    ]
    for column in mutated["columns"]:
        if (
            column["table_name"] == "scholarships"
            and column["column_name"] == "funding_details"
        ):
            column["data_type"] = "jsonb"
    for index in mutated["indexes"]:
        if index["index_name"] == "uq_saved_scholarships_user_scholarship_active":
            index["indisvalid"] = False
    mutated["sequences"][0]["increment_by"] = 2
    mutated["views"] = []
    mutated["extensions"] = []
    mutated["migration_history"][0]["records"] = [
        {"version": "1", "name": "first"}
    ]
    mutated["grants"] = [
        row for row in mutated["grants"] if row["scope"] == "schema"
    ]
    mutated["default_privileges"][0]["is_grantable"] = True
    target = parity.normalize_catalog(mutated)

    differences = parity.diff_catalogs(source, target)
    paths = {difference["path"]: difference["change"] for difference in differences}
    assert paths["tables.study_plans"] == "missing_in_target"
    assert (
        paths["tables.scholarships.columns.funding_details.type"] == "changed"
    )
    assert (
        paths[
            "indexes.saved_scholarships."
            "uq_saved_scholarships_user_scholarship_active.valid"
        ]
        == "changed"
    )
    assert paths["sequences.scholarships_id_seq.increment"] == "changed"
    assert paths["views.v_active_scholarships"] == "missing_in_target"
    assert paths["extensions.pgcrypto"] == "missing_in_target"
    assert (
        paths[
            "migration_history.supabase_migrations.schema_migrations.records"
        ]
        == "changed"
    )
    assert (
        paths[
            "grants.relation:public.scholarships:scholarzone_v17_runtime:SELECT:postgres"
        ]
        == "missing_in_target"
    )
    assert (
        paths[
            "default_privileges.default:public:postgres:table:"
            "scholarzone_v17_runtime:SELECT:postgres.grantable"
        ]
        == "changed"
    )
    assert differences == sorted(
        differences, key=lambda item: (item["path"], item["change"])
    )


def test_build_report_keeps_row_counts_separate_from_parity():
    report = parity.build_report(
        _raw_catalog(),
        _raw_catalog(),
        source_row_counts={"scholarships": 5},
        target_row_counts={"scholarships": 0},
    )
    assert report["parity"] is True
    assert report["difference_count"] == 0
    assert report["differences"] == []
    snapshot = report["data_snapshot"]
    assert snapshot["read_only"] is True
    assert snapshot["affects_parity"] is False
    assert snapshot["source_row_counts"] == {"scholarships": 5}
    assert snapshot["target_row_counts"] == {"scholarships": 0}
    assert snapshot["row_count_differences"] == [
        {"table": "scholarships", "source": 5, "target": 0}
    ]


def test_build_report_marks_parity_false_on_catalog_differences():
    report = parity.build_report(_raw_catalog(), _raw_without_study_plans())
    assert report["parity"] is False
    assert report["difference_count"] >= 1
    assert report["differences_by_category"]["tables"] >= 1
    assert "tables.study_plans" in {
        difference["path"] for difference in report["differences"]
    }


def test_report_and_markdown_are_deterministic():
    first = parity.build_report(
        _raw_catalog(),
        _raw_without_study_plans(),
        source_row_counts={"scholarships": 1, "study_plans": 2},
        target_row_counts={"scholarships": 0, "study_plans": 0},
    )
    second = parity.build_report(
        _raw_catalog(),
        _raw_without_study_plans(),
        source_row_counts={"scholarships": 1, "study_plans": 2},
        target_row_counts={"scholarships": 0, "study_plans": 0},
    )
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert parity.render_markdown(first) == parity.render_markdown(second)
    markdown = parity.render_markdown(first)
    assert "Catalog parity: `FAIL`" in markdown
    assert "tables.study_plans" in markdown
    assert "Data snapshot (read-only, informational)" in markdown
    assert "row counts do not affect parity" in markdown


def test_render_markdown_pass_report():
    report = parity.build_report(_raw_catalog(), _raw_catalog())
    markdown = parity.render_markdown(report)
    assert "Catalog parity: `PASS`" in markdown
    assert "No catalog differences detected." in markdown
    assert "triggers" in markdown


def test_sanitize_error_redacts_dsn_and_passwords():
    message = (
        "connection failed for postgresql://user:supersecret@db.example.com:5432/postgres "
        "password=another-secret"
    )
    sanitized = parity._sanitize_error(message)
    assert "supersecret" not in sanitized
    assert "another-secret" not in sanitized
    assert "db.example.com" not in sanitized
    assert "<redacted-database-url>" in sanitized
    assert "password=<redacted>" in sanitized


def test_resolve_dsn_uses_named_env_var_without_leaking_value(monkeypatch):
    monkeypatch.setenv("SZ_TEST_SOURCE", "postgresql+psycopg://u:p@host/db")
    resolved = parity.resolve_dsn("SZ_TEST_SOURCE")
    assert resolved == "postgresql://u:p@host/db"

    monkeypatch.delenv("SZ_TEST_SOURCE")
    with pytest.raises(parity.ParityError) as exc_info:
        parity.resolve_dsn("SZ_TEST_SOURCE")
    assert "SZ_TEST_SOURCE" in str(exc_info.value)
    assert "u:p@host" not in str(exc_info.value)


def test_main_returns_2_when_env_vars_are_missing(monkeypatch, capsys):
    monkeypatch.delenv("SZ_MISSING_SOURCE", raising=False)
    monkeypatch.delenv("SZ_MISSING_TARGET", raising=False)
    code = parity.main(
        [
            "--source-env",
            "SZ_MISSING_SOURCE",
            "--target-env",
            "SZ_MISSING_TARGET",
        ]
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert code == 2
    assert payload["parity"] is False
    assert "SZ_MISSING_SOURCE is not set" in payload["error"]
    assert "postgresql://" not in captured.out
    assert "postgres://" not in captured.out
