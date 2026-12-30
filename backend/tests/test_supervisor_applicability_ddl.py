"""Supervisor applicability / official contacts DDL contract tests.

Verifies the canonical DDL source of truth carries both tables for PostgreSQL
and SQLite, that their uniqueness contracts and indexes have the expected
names, and that migrate_schema and schema_manifest expectations include them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.supervisor_ddl import NEW_TABLE_DDL, NEW_TABLE_INDEXES

EXPECTED = {
    "official_contacts": {
        "unique_constraint": "uq_official_contact_scholarship_url",
        "indexes": [
            "ix_official_contacts_scholarship_id",
            "ix_official_contacts_institution",
            "ix_official_contacts_verification",
        ],
    },
    "scholarship_supervisor_applicability": {
        "unique_constraint": "uq_supervisor_applicability_scholarship",
        "indexes": [
            "ix_supervisor_applicability_status",
            "ix_supervisor_applicability_scholarship_id",
        ],
    },
}


def test_supervisor_tables_present_in_canonical_ddl_for_both_dialects():
    for table_name, spec in EXPECTED.items():
        assert table_name in NEW_TABLE_DDL
        for dialect in ("postgresql", "sqlite"):
            ddl = NEW_TABLE_DDL[table_name][dialect]
            assert spec["unique_constraint"] in ddl, (table_name, dialect)

        table_indexes = " ".join(NEW_TABLE_INDEXES.get(table_name, []))
        for index_name in spec["indexes"]:
            assert index_name in table_indexes, table_name


def test_migrate_schema_expected_schema_covers_supervisor_tables():
    import migrate_schema

    for dialect in ("postgresql", "sqlite"):
        expected = migrate_schema.get_expected_schema(dialect)
        assert set(EXPECTED) <= set(expected)
        for table_name, spec in EXPECTED.items():
            table = expected[table_name]
            constraint_names = {
                constraint["name"] for constraint in table["composite_constraints"]
            }
            assert spec["unique_constraint"] in constraint_names, (table_name, dialect)
            index_names = {index["name"] for index in table["indexes"]}
            assert set(spec["indexes"]) <= index_names, (table_name, dialect)


def test_schema_manifest_covers_supervisor_tables():
    manifest = json.loads((BACKEND_DIR / "schema_manifest.json").read_text(encoding="utf-8"))
    for table_name, spec in EXPECTED.items():
        assert table_name in manifest["tables"]
        table = manifest["tables"][table_name]
        unique_names = {
            constraint["name"] for constraint in table.get("unique_constraints", [])
        }
        assert spec["unique_constraint"] in unique_names, table_name
        index_names = {index["name"] for index in table.get("indexes", [])}
        assert set(spec["indexes"]) <= index_names, table_name


def test_professor_profile_entity_type_in_ddl_and_manifest():
    for dialect in ("postgresql", "sqlite"):
        ddl = NEW_TABLE_DDL["professor_profiles"][dialect]
        assert "entity_type" in ddl, dialect
        assert "REAL_PERSON_FACULTY" in ddl, dialect

    manifest = json.loads((BACKEND_DIR / "schema_manifest.json").read_text(encoding="utf-8"))
    columns = {
        column["name"]: column
        for column in manifest["tables"]["professor_profiles"]["columns"]
    }
    assert "entity_type" in columns
    assert columns["entity_type"]["nullable"] is False
    assert "REAL_PERSON_FACULTY" in columns["entity_type"]["default"]
