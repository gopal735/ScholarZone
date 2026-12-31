"""Compatibility guard: owner decision 2026-12-19.

DIRECT PERMANENT DELETION WITH PARENT. No evidence archive / no hidden retention.
The old archive-based retention tests were intentionally retired; this module
guards against reintroducing archive semantics.
"""

import inspect

from app.services import closed_deletion
from app.services.purge_preflight.database import ForeignKeyInfo, DatabaseIdentity
from app.services.purge_preflight.gate3_dependencies import run_gate3


def test_closed_deletion_has_no_archive_evidence_path():
    src = inspect.getsource(closed_deletion)
    assert "_archive_gate6_evidence" not in src
    assert "ScholarshipEvidenceArchive" not in src
    assert "preserved_gate6_evidence" not in src
    assert "deleted_gate6_evidence" in src
    assert "def _delete_gate6_evidence" in src


def test_gate3_policy_is_direct_permanent_delete_not_archive():
    class _Accessor:
        def connect_readonly(self):
            class _Conn:
                def __enter__(self_inner):
                    return self_inner
                def __exit__(self_inner, exc_type, exc, tb):
                    return False
            return _Conn()

        def connect_readonly_snapshot(self):
            class _Conn:
                def __enter__(self_inner):
                    return self_inner
                def __exit__(self_inner, exc_type, exc, tb):
                    return False
            return _Conn()

        def verify_identity(self, conn):
            return DatabaseIdentity(
                database_name="scholarzone", server_version="PostgreSQL 16",
                current_user="readonly", server_address="db.example.com",
                server_port=5432, neon_project_id=None, neon_branch_id=None,
                neon_branch_name=None, is_read_only=True, in_transaction=False,
                connection_host="db.example.com", provider="postgres",
                is_in_recovery=False,
            )

        def validate_identity(self, identity):
            return []

        def get_all_foreign_keys(self, conn):
            return [
                ForeignKeyInfo(
                    constraint_name="fk_scholarship_evidence_scholarship_id",
                    table_schema="public",
                    table_name="scholarship_evidence",
                    column_names=["scholarship_id"],
                    referenced_table_schema="public",
                    referenced_table_name="scholarships",
                    referenced_column_names=["id"],
                    on_delete_action="NO ACTION",
                    on_update_action="NO ACTION",
                    is_cascade=False,
                    is_composite=False,
                )
            ]

        def count_references(self, conn, fk, target_ids):
            return 1

        def count_references_per_target(self, conn, fk, target_ids):
            return {target_ids[0]: 1}

        def count_all_references_per_target(self, conn, target_ids):
            return {target_ids[0]: {"public.scholarship_evidence": 1}}

    result = run_gate3(_Accessor(), [999])
    assert result.status == "PASS"
    assert result.safe_to_delete is True
    policy_by_table = {r["table_name"]: r for r in result.referencing_tables}
    assert "scholarship_evidence" in policy_by_table
    # No archive policy/table is part of runtime dependency handling.
    assert "scholarship_evidence_archive" not in policy_by_table
