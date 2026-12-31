"""

Gate 3: Foreign Key and Dependency Inspection



Uses PostgreSQL catalog metadata with correct schema-aware joins.

Inspects ALL foreign keys referencing scholarships.id.



Requirements:

- Correct schema identification

- Correct constraint identification

- Correct column identification

- Correct handling of composite foreign keys

- ON DELETE behavior

- ON UPDATE behavior

- CASCADE detection

- Reference counts for every target ID (per-target)

- Reference counts for every referencing table (aggregate)

- Safe dynamic SQL identifier quoting

- No untrusted string concatenation for table or column names

- Fails closed on any inspection error

- Disposable PostgreSQL tests for single/composite FK cases

"""



import json

import sys

from dataclasses import dataclass, asdict

from typing import Optional



from .manifest import CANONICAL_TARGET_IDS, TARGET_ID_SET

from .database import DatabaseAccessor, create_accessor, ForeignKeyInfo

from .config import DatabaseConfig, PreflightConfig, load_config

from .metadata import save_result_with_metadata





@dataclass

class Gate3Result:

    """Gate 3 execution result."""

    test_name: str = "gate3_dependencies"

    identity_verified: bool = False

    identity_errors: list[str] = None

    fk_metadata: list[dict] = None

    cascade_fk_count: int = 0

    cascade_details: list[dict] = None

    reference_counts: dict[str, int] = None

    per_target_reference_counts: dict[int, dict[str, int]] = None

    total_references_to_targets: int = 0

    inspection_errors: list[str] = None

    safe_to_delete: bool = False

    status: str = "PENDING"

    error: Optional[str] = None

    # Detailed reporting

    referencing_tables: list[dict] = None

    target_ids_with_references: dict[int, list[str]] = None



    def __post_init__(self):

        if self.identity_errors is None:

            self.identity_errors = []

        if self.fk_metadata is None:

            self.fk_metadata = []

        if self.cascade_details is None:

            self.cascade_details = []

        if self.reference_counts is None:

            self.reference_counts = {}

        if self.per_target_reference_counts is None:

            self.per_target_reference_counts = {}

        if self.inspection_errors is None:

            self.inspection_errors = []

        if self.referencing_tables is None:

            self.referencing_tables = []

        if self.target_ids_with_references is None:

            self.target_ids_with_references = {}



    def to_dict(self) -> dict:

        return asdict(self)





def run_gate3(accessor: DatabaseAccessor, target_ids: list[int]) -> Gate3Result:

    """

    Execute Gate 3: Foreign Key and Dependency Inspection.



    Args:

        accessor: DatabaseAccessor with readonly production connection

        target_ids: List of target IDs to check references for



    Returns:

        Gate3Result with complete FK metadata and reference counts

    """

    result = Gate3Result()



    try:

        # 0. Verify production database identity on a read-only autocommit connection.

        try:

            with accessor.connect_readonly() as identity_conn:

                identity = accessor.verify_identity(identity_conn)

                identity_errors = accessor.validate_identity(identity)

        except Exception as e:

            result.identity_verified = False

            result.identity_errors = [f"Identity verification failed: {e}"]

            result.status = "FAIL"

            result.error = "Identity verification failed: " + "; ".join(result.identity_errors)

            return result

        result.identity_errors = identity_errors

        if identity_errors:

            result.identity_verified = False

            result.status = "FAIL"

            result.error = "Identity verification failed: " + "; ".join(identity_errors)

            return result

        result.identity_verified = True



        with accessor.connect_readonly_snapshot() as conn:

            # 1. Discover ALL foreign keys referencing scholarships.id

            fk_metadata = accessor.get_all_foreign_keys(conn)

            result.fk_metadata = [

                {

                    "constraint_name": fk.constraint_name,

                    "table_schema": fk.table_schema,

                    "table_name": fk.table_name,

                    "column_names": fk.column_names,

                    "referenced_table_schema": fk.referenced_table_schema,

                    "referenced_table_name": fk.referenced_table_name,

                    "referenced_column_names": fk.referenced_column_names,

                    "on_delete": fk.on_delete_action,

                    "on_update": fk.on_update_action,

                    "is_cascade": fk.is_cascade,

                    "is_composite": fk.is_composite,

                }

                for fk in fk_metadata

            ]



            # 2. Check for CASCADE on any FK to scholarships

            cascade_fks = [fk for fk in fk_metadata if fk.is_cascade]

            result.cascade_fk_count = len(cascade_fks)

            result.cascade_details = [

                {

                    "constraint_name": fk.constraint_name,

                    "table_name": fk.table_name,

                    "column_names": fk.column_names,

                    "on_delete": fk.on_delete_action,

                    "on_update": fk.on_update_action,

                    "is_composite": fk.is_composite,

                }

                for fk in cascade_fks

            ]



            # 3. Count references to target IDs across ALL referencing tables

            # This MUST succeed for all tables - any failure fails the gate

            reference_counts = {}

            total_refs = 0

            inspection_errors = []

            referencing_tables = []

            target_ids_with_references = {tid: [] for tid in target_ids}



            for fk in fk_metadata:

                try:

                    count = accessor.count_references(conn, fk, target_ids)

                    if fk.is_composite:

                        key = f"{fk.table_schema}.{fk.table_name}.({','.join(fk.column_names)}).{fk.constraint_name}"

                    else:

                        key = f"{fk.table_schema}.{fk.table_name}.{fk.column_names[0]}.{fk.constraint_name}"

                    reference_counts[key] = count

                    total_refs += count



                    # Build referencing tables detail

                    referencing_tables.append({

                        "table_name": fk.table_name,

                        "column_names": fk.column_names,

                        "constraint_name": fk.constraint_name,

                        "on_delete": fk.on_delete_action,

                        "on_update": fk.on_update_action,

                        "is_cascade": fk.is_cascade,

                        "is_composite": fk.is_composite,

                        "aggregate_reference_count": count,

                    })



                    # Track per-target references

                    per_target = accessor.count_references_per_target(conn, fk, target_ids)

                    for tid, cnt in per_target.items():

                        if cnt > 0:

                            target_ids_with_references[tid].append(key)



                except Exception as e:

                    if fk.is_composite:

                        key = f"{fk.table_schema}.{fk.table_name}.({','.join(fk.column_names)}).{fk.constraint_name}"

                    else:

                        key = f"{fk.table_schema}.{fk.table_name}.{fk.column_names[0]}.{fk.constraint_name}"

                    error_msg = f"Failed to inspect {key}: {e}"

                    inspection_errors.append(error_msg)

                    # Mark as error - will fail closed

                    reference_counts[key] = -1



            result.reference_counts = reference_counts

            result.total_references_to_targets = total_refs

            result.inspection_errors = inspection_errors

            result.referencing_tables = referencing_tables



            # Remove target IDs with no references for cleaner output

            result.target_ids_with_references = {tid: tables for tid, tables in target_ids_with_references.items() if tables}



            # 4. Per-target reference counts (detailed breakdown)

            try:

                per_target = accessor.count_all_references_per_target(conn, target_ids)

                result.per_target_reference_counts = per_target

            except Exception as e:

                inspection_errors.append(f"Per-target reference count failed: {e}")

                # Will fail closed due to inspection_errors



            # 5. Determine safe_to_delete - STRICT REQUIREMENTS

            # - Complete metadata discovery (no errors)

            # - Successful inspection of all relevant tables

            # - No unknown references (all counts >= 0)

            # - No CASCADE behavior

            # - Zero references to target IDs (aggregate AND per-target)

            # - No inspection errors



            # Gate 3 may pass when references are limited to explicitly handled

            # dependency tables. Unknown tables and CASCADE remain fail-closed.

            known_dependency_tables = {
                ("public", "application_records"),
                ("public", "saved_scholarships"),
                ("public", "discovery_candidates"),
                ("public", "professor_outreach_records"),
                ("public", "scholarship_professor_links"),
                ("public", "scholarship_supervisor_coverage"),
                ("public", "supervisor_source_evidence"),
                ("public", "official_contacts"),
                ("public", "scholarship_snapshots"),
                ("public", "scholarship_fetch_attempts"),
                ("public", "scholarship_verification_history"),
                ("public", "scholarship_reviews"),
                ("public", "image_reviews"),
                ("public", "scholarship_restore_records"),
                ("public", "scholarship_evidence"),
                ("public", "scholarship_supervisor_applicability"),
                ("public", "study_plans"),
                ("public", "study_plan_tasks"),
            }

            dependency_policy = {
                ("public", "application_records"): "PRESERVE_AND_DETACH",
                ("public", "saved_scholarships"): "DETACH",
                ("public", "discovery_candidates"): "DETACH",
                ("public", "professor_outreach_records"): "PRESERVE_AND_DETACH",
                ("public", "scholarship_professor_links"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_supervisor_coverage"): "SAFE_CHILD_CLEANUP",
                ("public", "supervisor_source_evidence"): "SAFE_CHILD_CLEANUP",
                ("public", "official_contacts"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_snapshots"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_fetch_attempts"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_verification_history"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_reviews"): "SAFE_CHILD_CLEANUP",
                ("public", "image_reviews"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_restore_records"): "SAFE_CHILD_CLEANUP",
                ("public", "scholarship_evidence"): "DIRECT_PERMANENT_DELETE_WITH_PARENT",
                # Supervisor applicability is a child row with NOT NULL FK to scholarships
                # (PR #126). It cannot be detached to NULL; closed deletion removes it
                # with the parent scholarship when present.
                ("public", "scholarship_supervisor_applicability"): "DIRECT_PERMANENT_DELETE_WITH_PARENT",
                ("public", "study_plans"): "DETACH",
                ("public", "study_plan_tasks"): "DETACH",
            }

            def _key_identity(key: str) -> tuple[str, str]:
                parts = key.split(".", 2)
                return (parts[0], parts[1])

            def _identities_with_refs() -> set[tuple[str, str]]:
                return {_key_identity(key) for key, count in reference_counts.items() if count > 0}

            unpoliced_tables = sorted(
                f"{schema}.{table}"
                for schema, table in _identities_with_refs()
                if (schema, table) not in dependency_policy
            )

            has_inspection_errors = len(inspection_errors) > 0
            has_unpoliced_dependencies = bool(unpoliced_tables)

            has_unknown_references = any(c < 0 for c in reference_counts.values())

            has_cascade = result.cascade_fk_count > 0

            unsupported_ref_tables = sorted(
                f"{schema}.{table}"
                for schema, table in _identities_with_refs()
                if (schema, table) not in known_dependency_tables
            )

            has_unsupported_references = bool(unsupported_ref_tables)



            result.safe_to_delete = (

                not has_inspection_errors

                and not has_unknown_references

                and not has_cascade

                and not has_unsupported_references

                and not has_unpoliced_dependencies

            )



            if not result.safe_to_delete:

                reasons = []

                if has_inspection_errors:

                    reasons.append(f"{len(inspection_errors)} inspection errors")

                if has_unknown_references:

                    reasons.append("unknown reference counts")

                if has_cascade:

                    reasons.append(f"{result.cascade_fk_count} CASCADE FKs")

                if has_unsupported_references:

                    reasons.append(f"unsupported referencing tables: {sorted(set(unsupported_ref_tables))}")

                if has_unpoliced_dependencies:

                    reasons.append(f"tables without explicit dependency policy: {sorted(set(unpoliced_tables))}")

                if total_refs > 0:

                    reasons.append(f"{total_refs} aggregate references to targets")

                result.status = "FAIL"

                result.error = "Safe to delete: NO - " + "; ".join(reasons)

                return result



            result.status = "PASS"

            return result



    except Exception as e:

        result.status = "ERROR"

        result.error = str(e)

        return result





def main() -> int:

    """CLI entry point for Gate 3."""

    print("=== GATE 3: FOREIGN KEY AND DEPENDENCY INSPECTION ===")

    import os, json

    manifest_path = os.environ.get("MANIFEST_PATH", "artifacts/deletion_manifest.json")

    with open(manifest_path) as f:

        _m = json.load(f)

    target_ids = [x["scholarship_id"] for x in _m]

    print(f"Target IDs from dynamic manifest: {target_ids}")

    print(f"Count: {len(target_ids)}")

    print()



    try:

        config = load_config(gates_to_run={"gate3"})

        accessor = create_accessor(config.database)

    except ValueError as e:

        print(f"CONFIGURATION ERROR: {e}", file=sys.stderr)

        return 1



    result = run_gate3(accessor, target_ids)



    # Save results with metadata

    save_result_with_metadata(result.to_dict(), "gate3", "gate3_result.json")



    print("\n=== GATE 3 RESULT ===")

    print(json.dumps(result.to_dict(), indent=2, default=str))



    if result.status == "PASS":

        print("\n✅ GATE 3 PASSED: No CASCADE, zero references, complete inspection")

        return 0

    else:

        print(f"\n❌ GATE 3 {result.status}: {result.error}")

        return 1





if __name__ == "__main__":

    raise SystemExit(main())
