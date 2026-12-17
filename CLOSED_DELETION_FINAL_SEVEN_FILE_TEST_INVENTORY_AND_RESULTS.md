# Closed Deletion Final - Seven File Test Inventory and Results

**Worktree:** `C:\Users\GopaL\Desktop\Projects folder\sz-closed-deletion-final`  
**Date:** 2026-12-14  
**Environment:** Windows 11, Python 3.13.1, pytest 8.4.2  
**PostgreSQL Availability:** ❌ NOT AVAILABLE (TEST_POSTGRESQL_URL / TEST_DATABASE_URL not set)

---

## Summary

| Test File | Tests Collected | Passed | Failed | Skipped | Errors |
|-----------|-----------------|--------|--------|---------|--------|
| test_closed_deletion_postgresql.py | 2 | 0 | 0 | 2 | 0 |
| test_study_planner_deletion_postgresql.py | 4 | 0 | 0 | 4 | 0 |
| test_deadline_postgresql_integration.py | 2 | 0 | 0 | 2 | 0 |
| test_purge_preflight.py | 64 | 61 | 0 | 3 | 0 |
| test_closed_record_audit_schema_compat.py | 2 | 2 | 0 | 0 | 0 |
| test_migration.py | 8 | 8 | 0 | 0 | 0 |
| test_closed_deletion_remediation.py | 29 | 29 | 0 | 0 | 0 |
| **TOTAL** | **111** | **100** | **0** | **11** | **0** |

---

## Detailed Results Per Test File

### 1. `backend/tests/test_closed_deletion_postgresql.py`

**Status:** ⚠️ **ALL SKIPPED** (PostgreSQL unavailable)

| Test | Result | Reason |
|------|--------|--------|
| `TestPostgreSQLDeletionRace::test_reopened_scholarship_skipped_with_row_lock` | SKIPPED | `TEST_POSTGRESQL_URL not set` |
| `TestPostgreSQLDeletionRace::test_future_cycle_added_skips_deletion` | SKIPPED | `TEST_POSTGRESQL_URL not set` |

**Notes:** Both tests require a live PostgreSQL instance. These are integration tests that verify row-level locking behavior and future cycle detection in closed deletion logic. Will be verified in remote CI where PostgreSQL is provisioned.

---

### 2. `backend/tests/test_study_planner_deletion_postgresql.py`

**Status:** ⚠️ **ALL SKIPPED** (PostgreSQL unavailable)

| Test | Result | Reason |
|------|--------|--------|
| `TestStudyPlannerDeletionPostgreSQL::test_study_planner_detach_preserves_rows` | SKIPPED | `TEST_POSTGRESQL_URL not set` |
| `TestStudyPlannerDeletionPostgreSQL::test_study_planner_rollback_restores_fks` | SKIPPED | `TEST_POSTGRESQL_URL not set` |
| `TestStudyPlannerDeletionPostgreSQL::test_study_planner_late_dependency_detected` | SKIPPED | `TEST_POSTGRESQL_URL not set` |
| `TestStudyPlannerDeletionPostgreSQL::test_gate3_study_planner_unknown_fk_check` | SKIPPED | `TEST_POSTGRESQL_URL not set` |

**Notes:** All four tests require PostgreSQL to verify foreign key behavior during study planner deletion, rollback semantics, and cascade detection. Will be verified in remote CI.

---

### 3. `backend/tests/test_deadline_postgresql_integration.py`

**Status:** ⚠️ **ALL SKIPPED** (PostgreSQL unavailable)

| Test | Result | Reason |
|------|--------|--------|
| `TestPostgreSQLDeadlineIntegration::test_deadline_window_boundaries` | SKIPPED | `TEST_POSTGRESQL_URL not set` |
| `TestPostgreSQLDeadlineIntegration::test_deadline_window_rejects_above_365` | SKIPPED | `TEST_POSTGRESQL_URL not set` |

**Notes:** Tests verify deadline window boundary enforcement and rejection of windows exceeding 365 days at the database level. Requires PostgreSQL for constraint validation. Will be verified in remote CI.

---

### 4. `backend/tests/test_purge_preflight.py`

**Status:** ✅ **MOSTLY PASSED** (61 passed, 3 skipped)

| Test | Result |
|------|--------|
| `test_canonical_target_ids` | ✅ PASSED |
| `test_manifest_validation_errors` | ✅ PASSED |
| `test_gate1_rollback_test_fixture_ids` | ✅ PASSED |
| `test_gate1_idempotency_test_fixture_ids` | ✅ PASSED |
| `test_gate1_primary_test_fixture_count` | ✅ PASSED |
| `test_gate2_future_deadline_rejection` | ✅ PASSED |
| `test_gate3_cascade_detection` | ✅ PASSED |
| `test_gate3_composite_fk` | ✅ PASSED |
| `test_gate4_synthetic_gpg_keys` | ✅ PASSED |
| `test_gate4_test_mode_flag` | ✅ PASSED |
| `test_gate5_classification_logic` | ✅ PASSED |
| `test_gate5_validate_classifications` | ✅ PASSED |
| `test_gate6_cycle_validation_logic` | ✅ PASSED |
| `test_gate7_secret_detection_patterns` | ✅ PASSED |
| `test_gate7_purge_files_only_check` | ✅ PASSED |
| `test_gate7_production_mutation_scanning` | ✅ PASSED |
| `test_workflow_yaml_syntax` | ✅ PASSED |
| `TestSchemaCompatCheck::test_missing_database_config` | ✅ PASSED |
| `TestSchemaCompatCheck::test_empty_database` | ✅ PASSED |
| `TestSchemaCompatCheck::test_missing_scholarships_table` | ✅ PASSED |
| `TestSchemaCompatCheck::test_partial_schema` | ✅ PASSED |
| `TestSchemaCompatCheck::test_missing_required_image_field` | ✅ PASSED |
| `TestSchemaCompatCheck::test_connection_refused` | ✅ PASSED |
| `TestSchemaCompatCheck::test_checker_read_only_behavior` | ✅ PASSED |
| `TestSchemaCompatCheck::test_password_redaction` | ✅ PASSED |
| `test_gate1_integration_with_disposable_db` | ⚠️ SKIPPED (`TEST_DATABASE_URL not set`) |
| `test_gate2_integration_pg16_real_db` | ⚠️ SKIPPED (`TEST_DATABASE_URL or SCHOLARZONE_DATABASE_URL_RO not set`) |
| `test_gate2_integration_pg18_real_db` | ⚠️ SKIPPED (`TEST_DATABASE_URL or SCHOLARZONE_DATABASE_URL_RO not set`) |
| `test_summary_status_determination` | ✅ PASSED |
| `test_summary_skipped_not_passed` | ✅ PASSED |
| `test_regression_incorrect_database_identity` | ✅ PASSED |
| `test_regression_elevated_database_role` | ✅ PASSED |
| `test_regression_missing_gate_specific_config` | ✅ PASSED |
| `test_regression_missing_target_ids` | ✅ PASSED |
| `test_regression_incorrect_status_deadline_classification` | ✅ PASSED |
| `test_regression_unresolved_foreign_key_references` | ✅ PASSED |
| `test_regression_missing_gpg_keys` | ✅ PASSED |
| `test_regression_backup_storage_failure` | ✅ PASSED |
| `test_regression_restore_failure` | ✅ PASSED |
| `test_regression_invalid_pitr_evidence` | ✅ PASSED |
| `test_regression_credential_leakage` | ✅ PASSED |
| `test_regression_postgresql_version_compatibility` | ✅ PASSED |
| `test_github_scripts_wrapper_imports` | ✅ PASSED |
| `test_regression_missing_durable_backup_config` | ✅ PASSED |
| `test_regression_remote_checksum_mismatch` | ✅ PASSED |
| `test_regression_restore_from_remote_backup_failure` | ✅ PASSED |
| `test_regression_missing_pitr_evidence` | ✅ PASSED |
| `test_regression_role_membership_privilege_escalation` | ✅ PASSED |
| `test_regression_schema_create_privilege` | ✅ PASSED |
| `test_regression_sequence_write_privilege` | ✅ PASSED |
| `test_regression_dynamic_sql_detection` | ✅ PASSED |
| `test_regression_indirect_mutation_detection` | ✅ PASSED |
| `test_regression_security_definer_without_fixed_search_path` | ✅ PASSED |
| `test_regression_trigger_function_detection` | ✅ PASSED |
| `test_regression_c_function_uncertain` | ✅ PASSED |
| `test_regression_volatile_function_unclear_side_effects` | ✅ PASSED |
| `test_regression_azure_oidc_auth` | ✅ PASSED |
| `test_regression_neon_api_contract_project` | ✅ PASSED |
| `test_regression_neon_api_contract_branches` | ✅ PASSED |
| `test_regression_neon_api_contract_branch_not_found` | ✅ PASSED |
| `test_regression_neon_api_contract_auth_failure` | ✅ PASSED |
| `test_regression_neon_api_contract_project_not_found` | ✅ PASSED |
| `test_regression_neon_api_contract_connection_error` | ✅ PASSED |
| `test_regression_gate5_classification_mismatch` | ✅ PASSED |

**Notes:** 61 unit tests covering all 7 gates of the purge preflight validation passed. Only 3 integration tests (requiring live PostgreSQL) were skipped. Excellent coverage of preflight logic without database dependency.

---

### 5. `backend/tests/test_closed_record_audit_schema_compat.py`

**Status:** ✅ **ALL PASSED** (2 passed, 0 skipped)

| Test | Result |
|------|--------|
| `test_closed_record_audit_uses_frontend_lifecycle_classifier` | ✅ PASSED |
| `test_closed_record_audit_loads_without_optional_legacy_id_column` | ✅ PASSED |

**Notes:** Both schema compatibility tests pass. They verify the audit module works with the frontend lifecycle classifier and handles missing optional legacy columns gracefully.

---

### 6. `backend/tests/test_migration.py`

**Status:** ✅ **ALL PASSED** (8 passed, 0 skipped)

| Test | Result |
|------|--------|
| `test_sqlite_migration_preserves_schema` | ✅ PASSED |
| `test_sqlite_migration_with_existing_data` | ✅ PASSED |
| `test_sqlite_migration_fk_enforcement_comprehensive` | ✅ PASSED |
| `test_sqlite_migration_preserves_index_sql` | ✅ PASSED |
| `test_sqlite_migration_preserves_trigger_sql` | ✅ PASSED |
| `test_sqlite_ddl_transactional_rollback` | ✅ PASSED |
| `test_sqlite_migration_injected_failure_rollback` | ✅ PASSED |
| `test_sqlite_migration_index_sql_strict` | ✅ PASSED |

**Warnings:** 2x `SADeprecationWarning` for `_ConnectionFairy.connection` attribute (non-breaking, deprecated since SQLAlchemy 2.0)

**Notes:** All 8 SQLite-based migration tests pass, covering schema preservation, data integrity, FK enforcement, index/trigger preservation, transactional rollback, and failure injection scenarios. Uses SQLite so no PostgreSQL required.

---

### 7. `backend/tests/test_closed_deletion_remediation.py`

**Status:** ✅ **ALL PASSED** (29 passed, 0 skipped)

| Test | Result |
|------|--------|
| `test_effective_closed_past_deadline_open` | ✅ PASSED |
| `test_effective_archived_future_cycle_exception` | ✅ PASSED |
| `test_application_history_preserved` | ✅ PASSED |
| `test_source_evidence_link_id_cleanup` | ✅ PASSED |
| `test_tombstone_created_and_reimport_blocked` | ✅ PASSED |
| `test_rollback_counters_reset` | ✅ PASSED |
| `test_manifest_round_trip_nonzero_linked_records` | ✅ PASSED |
| `test_manifest_round_trip_zero_linked_records` | ✅ PASSED |
| `test_manifest_loader_corrupted_json_fails_closed` | ✅ PASSED |
| `test_manifest_loader_altered_fingerprint_fails_closed` | ✅ PASSED |
| `test_manifest_loader_unsupported_schema_version_fails_closed` | ✅ PASSED |
| `test_manifest_loader_missing_required_field_fails_closed` | ✅ PASSED |
| `test_protected_candidate_excluded_from_manifest` | ✅ PASSED |
| `test_protected_after_manifest_creation_is_skipped_on_execute` | ✅ PASSED |
| `test_dependency_row_mutation_blocks_execution` | ✅ PASSED |
| `test_sqlite_nonempty_manifest_is_rejected_and_preserves_rows` | ✅ PASSED |
| `test_cli_flags_mutually_exclusive` | ✅ PASSED |
| `test_all_snapshot_fields_populated` | ✅ PASSED |
| `test_existing_snapshots_not_overwritten` | ✅ PASSED |
| `test_lifecycle_expired_upcoming_stored_status` | ✅ PASSED |
| `test_lifecycle_deadline_display_fallback` | ✅ PASSED |
| `test_lifecycle_month_precision_last_day` | ✅ PASSED |
| `test_lifecycle_exact_precision` | ✅ PASSED |
| `test_lifecycle_qualitative_no_rollover` | ✅ PASSED |
| `test_lifecycle_genuine_future_opening` | ✅ PASSED |
| `test_lifecycle_recurring_cycle_month` | ✅ PASSED |
| `test_lifecycle_open_preserved` | ✅ PASSED |
| `test_lifecycle_upcoming_preserved` | ✅ PASSED |
| `test_application_list_linked_first` | ✅ PASSED |

**Notes:** All 29 remediation tests pass, covering effective status computation, application history preservation, manifest integrity, tombstone creation, rollback behavior, CLI validation, and comprehensive lifecycle state testing.

---

## PostgreSQL-Dependent Tests Summary

The following **8 integration tests** were skipped due to missing PostgreSQL and **must be verified in remote CI**:

| Test File | Skipped Tests | Description |
|-----------|---------------|-------------|
| `test_closed_deletion_postgresql.py` | 2 | Row-lock race conditions, future cycle skip logic |
| `test_study_planner_deletion_postgresql.py` | 4 | FK detach/rollback, late dependency detection, unknown FK check |
| `test_deadline_postgresql_integration.py` | 2 | Deadline window boundaries, >365 day rejection |
| `test_purge_preflight.py` | 3 | Gate 1 disposable DB, Gate 2 PG16/PG18 real DB integration |

**Total PostgreSQL-dependent tests skipped: 11**

---

## Conclusion

✅ **Unit/Logic Tests: 100/111 PASSED** - All non-PostgreSQL tests pass  
⚠️ **Integration Tests: 11/111 SKIPPED** - Require PostgreSQL (will run in CI)  
❌ **Failures: 0** - No test failures detected

The test suite validates the closed deletion remediation logic comprehensively at the unit level. The 11 PostgreSQL integration tests cover database-specific behaviors (row locking, FK cascades, constraint enforcement) that require a live database and will execute in the CI pipeline where PostgreSQL is provisioned.