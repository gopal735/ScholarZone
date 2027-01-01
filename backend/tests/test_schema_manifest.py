"""Schema manifest consistency tests.

The manifest is used as the expected-schema reference by the production
migration runbook. It must stay aligned with the SQLAlchemy metadata and the
supervisor DDL source of truth.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import UniqueConstraint

from app import models_supervisor  # noqa: F401 - registers supervisor tables
from app.models import Base
from app.supervisor_ddl import NEW_TABLE_DDL

BACKEND_DIR = Path(__file__).resolve().parents[1]
MANIFEST_PATH = BACKEND_DIR / "schema_manifest.json"

FEATURE_TABLES = {
    "study_plans",
    "study_plan_tasks",
    "mentor_conversations",
    "mentor_messages",
    "official_contacts",
    "scholarship_supervisor_applicability",
}

D012_TABLES = {
    "saved_scholarships",
    "application_records",
    "professor_outreach_records",
}


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_manifest_is_valid_json_and_contains_required_tables():
    manifest = _manifest()
    assert FEATURE_TABLES <= set(manifest["tables"])
    assert D012_TABLES <= set(manifest["tables"])
    for table_name in FEATURE_TABLES | D012_TABLES:
        assert table_name in Base.metadata.tables


def test_manifest_columns_and_nullability_match_orm_metadata():
    manifest = _manifest()
    for table_name, table_spec in manifest["tables"].items():
        assert table_name in Base.metadata.tables, f"manifest table missing from ORM: {table_name}"
        orm_table = Base.metadata.tables[table_name]
        manifest_columns = {column["name"]: column for column in table_spec["columns"]}
        orm_columns = {column.name: column for column in orm_table.columns}
        assert set(manifest_columns) == set(orm_columns), table_name
        for column_name, manifest_column in manifest_columns.items():
            orm_column = orm_columns[column_name]
            assert bool(manifest_column["nullable"]) == bool(orm_column.nullable), (
                f"{table_name}.{column_name} nullability mismatch"
            )


def test_manifest_unique_constraints_and_indexes_match_orm_metadata():
    manifest = _manifest()
    for table_name, table_spec in manifest["tables"].items():
        orm_table = Base.metadata.tables[table_name]
        orm_unique_columns = {
            tuple(column.name for column in constraint.columns)
            for constraint in orm_table.constraints
            if isinstance(constraint, UniqueConstraint)
        }
        orm_unique_columns.update(
            (column.name,) for column in orm_table.columns if column.unique
        )
        manifest_unique_columns = {
            tuple(constraint["columns"])
            for constraint in table_spec.get("unique_constraints", [])
        }
        assert manifest_unique_columns == orm_unique_columns, (
            f"unique constraints mismatch for {table_name}"
        )

        orm_indexes = {index.name: index for index in orm_table.indexes}
        for index_spec in table_spec.get("indexes", []):
            index_name = index_spec["name"]
            assert index_name in orm_indexes, f"missing ORM index {index_name} on {table_name}"
            orm_index = orm_indexes[index_name]
            assert [column.name for column in orm_index.columns] == index_spec["columns"]
            assert bool(orm_index.unique) == bool(index_spec["unique"])


def test_manifest_d012_contract():
    manifest = _manifest()
    saved = manifest["tables"]["saved_scholarships"]
    columns = {column["name"]: column for column in saved["columns"]}
    assert "scholarship_title_snapshot" in columns
    assert columns["scholarship_title_snapshot"]["nullable"] is True
    assert columns["scholarship_id"]["nullable"] is True

    active = next(
        index
        for index in saved["indexes"]
        if index["name"] == "uq_saved_scholarships_user_scholarship_active"
    )
    assert active["unique"] is True
    assert active["columns"] == ["user_id", "scholarship_id"]
    assert "scholarship_id IS NOT NULL" in active["predicate"]

    for table_name in ("application_records", "professor_outreach_records"):
        table_columns = {
            column["name"]: column for column in manifest["tables"][table_name]["columns"]
        }
        assert table_columns["scholarship_id"]["nullable"] is True


def test_study_plan_tasks_unique_constraint_name_is_consistent():
    manifest = _manifest()
    manifest_unique = manifest["tables"]["study_plan_tasks"]["unique_constraints"]
    assert [constraint["name"] for constraint in manifest_unique] == [
        "uq_study_plan_tasks_plan_position"
    ]
    for dialect in ("postgresql", "sqlite"):
        ddl = NEW_TABLE_DDL["study_plan_tasks"][dialect]
        assert "uq_study_plan_tasks_plan_position" in ddl
        assert "uq_study_plan_task_plan_position" not in ddl

    orm_table = Base.metadata.tables["study_plan_tasks"]
    orm_unique_names = {
        constraint.name
        for constraint in orm_table.constraints
        if isinstance(constraint, UniqueConstraint) and constraint.name
    }
    assert "uq_study_plan_tasks_plan_position" in orm_unique_names
