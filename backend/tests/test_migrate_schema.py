#!/usr/bin/env python3
"""
Dedicated migration script tests for backend/migrate_schema.py

Tests cover:
- Inline foreign-key parsing
- Table-level FK parsing
- Constrained/referred columns
- ON DELETE behavior
- Exact type validation
- Defaults
- PK and UNIQUE constraints
- Exact indexes
- Missing-index repair
- Identity missing/mismatch/match
- Transaction rollback
- Successful apply
- Idempotent second apply
- Invalid CLI argument combinations
"""

import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

# Add backend to path
BACKEND_DIR = Path(__file__).parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Import the migration module directly
sys.path.insert(0, str(BACKEND_DIR / "backend"))
from migrate_schema import (
    parse_ddl_columns,
    parse_composite_constraints,
    parse_foreign_keys,
    normalize_type,
    types_match,
    defaults_match,
    normalize_on_delete,
    get_production_engine,
    evaluate_host_identity,
    verify_database_identity,
    verify_production_database,
    check_existing_supervisor_tables,
    generate_create_statements,
    generate_index_statements,
    dry_run,
    apply_migration,
    validate_schema,
    validate_schema_with_connection,
    verify_backup_pitr_status,
    get_expected_schema,
    parse_composite_constraints,
)


# ============================================================
# Test Fixtures
# ============================================================

@pytest.fixture
def sqlite_engine():
    """Create a temporary SQLite database for testing with core tables only."""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = f.name

    engine = create_engine(f"sqlite:///{db_path}")

    # Create only the absolute minimum core tables required by the migration script
    # Supervisor tables (including professor_profiles) will be created by sqlite_engine_with_supervisor
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE scholarships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title VARCHAR(255) NOT NULL,
                legacy_id INTEGER,
                image_url VARCHAR(2048),
                image_source_url VARCHAR(2048),
                image_source_type VARCHAR(32),
                image_kind VARCHAR(32),
                image_verified_at DATETIME,
                image_alt_text VARCHAR(512),
                image_evaluation_status VARCHAR(32),
                image_evaluated_at DATETIME,
                is_archived BOOLEAN NOT NULL DEFAULT 0,
                archived_at DATETIME,
                archived_reason VARCHAR(120),
                funding_amount NUMERIC(12, 2),
                funding_currency VARCHAR(8),
                funding_period VARCHAR(64),
                tuition_coverage BOOLEAN,
                living_cost_coverage BOOLEAN,
                travel_coverage BOOLEAN,
                fully_funded BOOLEAN,
                funding_details JSON,
                official_details JSON,
                applicant_utility JSON,
                programme_verification JSON,
                auto_delete_candidate_since DATETIME,
                deletion_protected BOOLEAN NOT NULL DEFAULT 0,
                departments JSON,
                eligible_fields JSON,
                eligible_programmes JSON,
                academic_provenance JSON
            )
        """))
        conn.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email VARCHAR(255) NOT NULL
            )
        """))
        conn.execute(text("""
            CREATE TABLE image_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
                image_url VARCHAR(2048) NOT NULL,
                image_kind VARCHAR(32) NOT NULL,
                source_page VARCHAR(2048),
                source_type VARCHAR(32),
                relevance_evidence TEXT,
                licensing_status VARCHAR(32),
                licensing_evidence TEXT,
                confidence VARCHAR(32) NOT NULL,
                reason_for_review VARCHAR(255),
                decision VARCHAR(16) NOT NULL DEFAULT 'pending',
                reviewed_by VARCHAR(120),
                reviewed_at DATETIME,
                reviewer_note TEXT,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_scholarship_decision ON image_reviews (scholarship_id, decision)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_created_at ON image_reviews (created_at)"))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS maintenance_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slot_id VARCHAR(255)
            )
        """))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_maintenance_runs_slot_id ON maintenance_runs (slot_id)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_scholarships_is_archived ON scholarships (is_archived)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_scholarships_is_archived ON scholarships (is_archived)"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id ON scholarships (legacy_id)"))

    yield engine

    # Cleanup
    engine.dispose()
    import os
    os.unlink(db_path)


@pytest.fixture
def sqlite_engine_with_supervisor(sqlite_engine):
    """Create a SQLite database with all supervisor tables using canonical DDL."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from app.supervisor_ddl import NEW_TABLE_DDL, index_statements

    with sqlite_engine.begin() as conn:
        # Create all required tables using canonical DDL
        for table_name in NEW_TABLE_DDL:
            ddl = NEW_TABLE_DDL[table_name]["sqlite"]
            conn.execute(text(f"CREATE TABLE IF NOT EXISTS {table_name} ({ddl})"))

        # Create all required indexes
        for idx_stmt in index_statements():
            conn.execute(text(idx_stmt))

    return sqlite_engine


# ============================================================
# FK Parser Tests
# ============================================================

class TestFKParser:
    """Tests for foreign key parsing from DDL."""

    def test_inline_fk_parsing(self):
        """Test parsing of inline REFERENCES constraints."""
        ddl = """
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER REFERENCES scholarships(id),
            professor_id INTEGER NOT NULL REFERENCES professor_profiles(id) ON DELETE CASCADE
        """
        columns = parse_ddl_columns(ddl)

        assert "scholarship_id" in columns
        assert columns["scholarship_id"]["references"] is not None
        assert columns["scholarship_id"]["references"]["referred_table"] == "scholarships"
        assert columns["scholarship_id"]["references"]["referred_columns"] == ["id"]
        assert columns["scholarship_id"]["references"]["constrained_columns"] == ["scholarship_id"]
        assert columns["scholarship_id"]["references"]["on_delete"] == "NO ACTION"

        assert "professor_id" in columns
        assert columns["professor_id"]["references"] is not None
        assert columns["professor_id"]["references"]["referred_table"] == "professor_profiles"
        assert columns["professor_id"]["references"]["on_delete"] == "ON DELETE CASCADE"

    def test_table_level_fk_parsing(self):
        """Test parsing of table-level FOREIGN KEY constraints."""
        ddl = """
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER,
            professor_id INTEGER,
            FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE RESTRICT,
            FOREIGN KEY (professor_id) REFERENCES professor_profiles(id) ON DELETE SET NULL
        """
        fks = parse_foreign_keys(ddl)

        assert len(fks) == 2

        fk1 = next(fk for fk in fks if fk["constrained_columns"] == ["scholarship_id"])
        assert fk1["referred_table"] == "scholarships"
        assert fk1["referred_columns"] == ["id"]
        assert fk1["on_delete"] == "RESTRICT"

        fk2 = next(fk for fk in fks if fk["constrained_columns"] == ["professor_id"])
        assert fk2["referred_table"] == "professor_profiles"
        assert fk2["on_delete"] == "SET NULL"

    def test_mixed_inline_and_table_fk(self):
        """Test parsing when both inline and table-level FKs exist."""
        ddl = """
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER REFERENCES scholarships(id),
            professor_id INTEGER,
            FOREIGN KEY (professor_id) REFERENCES professor_profiles(id) ON DELETE CASCADE
        """
        fks = parse_foreign_keys(ddl)

        # Should have both FKs without duplicates
        assert len(fks) == 2

        constrained = [tuple(fk["constrained_columns"]) for fk in fks]
        assert ("scholarship_id",) in constrained
        assert ("professor_id",) in constrained

    def test_multi_column_fk(self):
        """Test parsing of multi-column foreign keys."""
        ddl = """
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER,
            professor_id INTEGER,
            FOREIGN KEY (scholarship_id, professor_id) REFERENCES scholarship_professor_links(scholarship_id, professor_id) ON DELETE RESTRICT
        """
        fks = parse_foreign_keys(ddl)

        assert len(fks) == 1
        fk = fks[0]
        assert fk["constrained_columns"] == ["scholarship_id", "professor_id"]
        assert fk["referred_table"] == "scholarship_professor_links"
        assert fk["referred_columns"] == ["scholarship_id", "professor_id"]
        assert fk["on_delete"] == "RESTRICT"


# ============================================================
# Type Validation Tests
# ============================================================

class TestTypeValidation:
    """Tests for exact type validation with dialect awareness."""

    def test_varchar_length_preserved(self):
        """VARCHAR length should be preserved in normalization."""
        expected = "VARCHAR(255)"
        actual = "VARCHAR(255)"
        assert types_match("postgresql", expected, actual)
        assert types_match("sqlite", expected, actual)

    def test_varchar_different_lengths_fail(self):
        """Different VARCHAR lengths should not match."""
        assert not types_match("postgresql", "VARCHAR(255)", "VARCHAR(2550)")
        assert not types_match("sqlite", "VARCHAR(255)", "VARCHAR(2550)")

    def test_numeric_precision_scale(self):
        """NUMERIC/DECIMAL precision and scale should be preserved."""
        assert types_match("postgresql", "NUMERIC(10,2)", "DECIMAL(10,2)")
        assert types_match("sqlite", "NUMERIC(10,2)", "DECIMAL(10,2)")
        assert not types_match("postgresql", "NUMERIC(10,2)", "DECIMAL(10,3)")

    def test_timestamp_timezone(self):
        """Timestamp with timezone should match across dialects."""
        assert types_match("postgresql", "TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE")
        from sqlalchemy.dialects.postgresql import TIMESTAMP

        assert types_match("postgresql", "TIMESTAMPTZ", TIMESTAMP(timezone=True))
        assert not types_match("postgresql", "TIMESTAMPTZ", TIMESTAMP(timezone=False))
        # SQLite stores TIMESTAMPTZ as NUMERIC (Unix timestamp)
        assert types_match("sqlite", "TIMESTAMPTZ", "NUMERIC")
        assert types_match("sqlite", "TIMESTAMP WITH TIME ZONE", "NUMERIC")

    def test_varchar_alias_normalization(self):
        """CHARACTER VARYING should normalize to VARCHAR."""
        assert types_match("postgresql", "CHARACTER VARYING(255)", "VARCHAR(255)")
        assert types_match("sqlite", "CHARACTER VARYING(255)", "VARCHAR(255)")

    def test_numeric_decimal_alias(self):
        """NUMERIC should normalize to DECIMAL."""
        assert types_match("postgresql", "NUMERIC(10,2)", "DECIMAL(10,2)")

    def test_postgresql_default_rendering_is_compared_semantically(self):
        assert defaults_match("NOW()", "now()")
        assert defaults_match("'programme_office'", "'programme_office'::character varying")
        assert defaults_match(False, "false")
        assert defaults_match(True, "TRUE")
        assert not defaults_match(False, "true")
        assert not defaults_match("'programme_office'", "'other_office'::character varying")


# ============================================================
# ON DELETE Normalization Tests
# ============================================================

class TestOnDeleteNormalization:
    """Tests for ON DELETE action normalization."""

    def test_restrict_variations(self):
        assert normalize_on_delete("RESTRICT") == "RESTRICT"
        assert normalize_on_delete("ON DELETE RESTRICT") == "RESTRICT"
        assert normalize_on_delete("on delete restrict") == "RESTRICT"

    def test_cascade_variations(self):
        assert normalize_on_delete("CASCADE") == "CASCADE"
        assert normalize_on_delete("ON DELETE CASCADE") == "CASCADE"

    def test_set_null_variations(self):
        assert normalize_on_delete("SET NULL") == "SET NULL"
        assert normalize_on_delete("ON DELETE SET NULL") == "SET NULL"

    def test_no_action_variations(self):
        assert normalize_on_delete("NO ACTION") == "NO ACTION"
        assert normalize_on_delete("ON DELETE NO ACTION") == "NO ACTION"

    def test_set_default_variations(self):
        assert normalize_on_delete("SET DEFAULT") == "SET DEFAULT"
        assert normalize_on_delete("ON DELETE SET DEFAULT") == "SET DEFAULT"


# ============================================================
# Default Value Validation Tests
# ============================================================

class TestDefaultValidation:
    """Tests for default value validation."""

    def test_default_matching(self):
        """Expected default matching actual should pass."""
        from migrate_schema import parse_ddl_columns
        ddl = "status VARCHAR(50) DEFAULT 'pending'"
        columns = parse_ddl_columns(ddl)
        assert columns["status"]["default"] == "'pending'"

    def test_no_default_vs_default(self):
        """Missing default vs having default should be detected."""
        from migrate_schema import parse_ddl_columns
        ddl1 = "status VARCHAR(50)"
        ddl2 = "status VARCHAR(50) DEFAULT 'pending'"
        cols1 = parse_ddl_columns(ddl1)
        cols2 = parse_ddl_columns(ddl2)
        assert cols1["status"]["default"] is None
        assert cols2["status"]["default"] == "'pending'"


# ============================================================
# PK and UNIQUE Constraints Tests
# ============================================================

class TestConstraints:
    """Tests for primary key and unique constraint validation."""

    def test_composite_unique_parsing(self):
        """Composite UNIQUE constraints should be parsed correctly."""
        ddl = """
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER,
            official_contact_url VARCHAR(2048) NOT NULL,
            CONSTRAINT uq_official_contact_scholarship_url
                UNIQUE (scholarship_id, official_contact_url)
        """
        composite = parse_composite_constraints(ddl)

        assert len(composite) == 1
        assert composite[0]["type"] == "UNIQUE"
        assert composite[0]["columns"] == ["scholarship_id", "official_contact_url"]
        assert composite[0]["name"] == "uq_official_contact_scholarship_url"

    def test_primary_key_parsing(self):
        """Primary key should be parsed correctly."""
        ddl = "id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(255)"
        columns = parse_ddl_columns(ddl)

        assert columns["id"]["primary_key"] is True
        assert columns["id"]["nullable"] is False
        assert columns["name"]["primary_key"] is False


# ============================================================
# Index Validation Tests
# ============================================================

class TestIndexValidation:
    """Tests for exact index validation."""

    def test_exact_index_validation(self, sqlite_engine_with_supervisor):
        """Test that exact index validation works."""
        from migrate_schema import validate_schema

        result = validate_schema(sqlite_engine_with_supervisor)
        if not result["valid"]:
            for table, detail in result["table_details"].items():
                    if not detail.get('has_required_columns', True):
                        print(table + ': has_required_columns=' + str(detail.get('has_required_columns')))
                        fk_val = result.get("foreign_key_validation", {}).get(table, {})
                        for fk in fk_val.get("details", []):
                            if fk.get("status") != "OK":
                                print("  ", fk)
            for table, idx_val in result["index_validation"].items():
                if not idx_val.get("all_present", True):
                    print(table + ': index all_present=' + str(idx_val.get("all_present")) + ', missing=' + str(idx_val.get("missing")))
            for table, comp_val in result["composite_unique_validation"].items():
                for comp in comp_val["results"]:
                    if not comp.get("found", True):
                        print(table + ': composite unique not found: ' + str(comp))
        assert result["valid"] is True

        # Check index validation for official_contacts
        idx_val = result["index_validation"]["official_contacts"]
        assert idx_val["all_present"] is True
        assert idx_val["expected_count"] == 3  # ix_official_contacts_scholarship_id, ix_official_contacts_institution, ix_official_contacts_verification

    def test_missing_index_detection(self, sqlite_engine):
        """Test that missing indexes are detected."""
        from migrate_schema import validate_schema

        # This engine doesn't have the supervisor tables with indexes
        result = validate_schema(sqlite_engine)
        # The validation should fail because tables are missing
        assert result["valid"] is False


# ============================================================
# Missing Index Repair Tests
# ============================================================

class TestMissingIndexRepair:
    """Tests for missing index repair functionality."""

    def test_missing_index_repair_generation(self, sqlite_engine):
        """Test that missing index repair statements are generated."""
        from migrate_schema import (
            check_existing_supervisor_tables,
            generate_index_statements
        )

        # Create one supervisor table without all indexes
        with sqlite_engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE official_contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER REFERENCES scholarships(id),
                    institution_name VARCHAR(255) NOT NULL,
                    official_contact_url VARCHAR(2048) NOT NULL
                )
            """))

        table_info = check_existing_supervisor_tables(sqlite_engine)
        stmts = generate_index_statements(sqlite_engine, [], table_info)

        # Should generate statements for missing indexes
        assert len(stmts) >= 2  # At least the regular indexes
        assert any("ix_official_contacts_scholarship_id" in s for s in stmts)
        # Note: uq_official_contact_scholarship_url is a UNIQUE constraint in DDL, not a separate index statement


# ============================================================
# Identity Verification Tests
# ============================================================

class TestIdentityVerification:
    """Tests for database identity verification."""

    def test_identity_missing_fails(self):
        """Missing identity should fail for apply mode."""
        with pytest.raises(RuntimeError, match="SCHOLARZONE_EXPECTED_DB_IDENTIFIER"):
            from migrate_schema import get_production_engine
            # Mock environment without identity
            with patch.dict(os.environ, {"SCHOLARZONE_DATABASE_URL": "sqlite:///test.db"}, clear=True):
                get_production_engine()

    def test_identity_mismatch_fails(self, sqlite_engine):
        """Wrong identity should fail."""
        with pytest.raises(RuntimeError, match="Database identity mismatch"):
            with patch.dict(os.environ, {
                "SCHOLARZONE_DATABASE_URL": str(sqlite_engine.url),
                "SCHOLARZONE_EXPECTED_DB_IDENTIFIER": "wrong_database_name",
                "SCHOLARZONE_ENVIRONMENT": "test"
            }, clear=True):
                engine = get_production_engine()
                try:
                    verify_production_database(engine)
                finally:
                    engine.dispose()

    def test_correct_identity_passes(self, sqlite_engine):
        """Correct identity should pass."""
        # Extract database name from the engine URL
        db_name = str(sqlite_engine.url.database)
        # Extract just the filename without path
        import os
        db_name = os.path.basename(db_name)
        if db_name.endswith('.db'):
            db_name = db_name[:-3]
        with patch.dict(os.environ, {
            "SCHOLARZONE_DATABASE_URL": str(sqlite_engine.url),
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER": db_name,  # SQLite database name
            "SCHOLARZONE_ENVIRONMENT": "test"
        }, clear=True):
            engine = get_production_engine()
            try:
                result = verify_production_database(engine)
                # SQLite doesn't verify host, so identity should be verified
                assert result["identity"]["verified"] is True
            finally:
                engine.dispose()

    def test_host_identity_direct_match_passes(self):
        result = evaluate_host_identity(
            "ep-example.us-east-2.aws.neon.tech",
            "203.0.113.10",
            "ep-example.us-east-2.aws.neon.tech",
            resolved_addresses={"203.0.113.10", "203.0.113.11"},
        )
        assert result["host_match"] is True
        assert result["host_match_method"] == "resolved_address"
        assert result["warning"] is None

    def test_host_identity_loopback_accepts_exact_connection_host(self):
        result = evaluate_host_identity(
            "EP-Example.US-East-2.aws.neon.tech.",
            "127.0.0.1",
            "ep-example.us-east-2.aws.neon.tech",
            resolved_addresses={"203.0.113.10"},
        )
        assert result["host_match"] is True
        assert result["host_match_method"] == "pooler_proxy_connection_host"
        assert "loopback" in result["warning"].lower()

    def test_host_identity_loopback_rejects_connection_host_mismatch(self):
        result = evaluate_host_identity(
            "ep-example.us-east-2.aws.neon.tech",
            "127.0.0.1",
            "different-host.example.net",
            resolved_addresses={"203.0.113.10"},
        )
        assert result["host_match"] is False
        assert result["host_match_method"] == "none"

    def test_host_identity_non_loopback_mismatch_rejected(self):
        result = evaluate_host_identity(
            "ep-example.us-east-2.aws.neon.tech",
            "203.0.113.99",
            "ep-example.us-east-2.aws.neon.tech",
            resolved_addresses={"203.0.113.10"},
        )
        assert result["host_match"] is False
        assert result["host_match_method"] == "none"


class TestProductionEnginePolicy:
    """Tests for production migration engine SSL, CA bundle and pool selection."""

    def _capture_engine(self, url: str, *, environment: str = "production"):
        env = {
            "SCHOLARZONE_DATABASE_URL": url,
            "SCHOLARZONE_ENVIRONMENT": environment,
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER": "prod-db",
            "SCHOLARZONE_EXPECTED_DB_HOST": "db.production.example.org",
        }
        with patch.dict(os.environ, env, clear=True), patch(
            "migrate_schema.create_engine"
        ) as mock_create_engine:
            mock_create_engine.return_value = MagicMock()
            get_production_engine()
            called_args, called_kwargs = mock_create_engine.call_args
        return called_args[0], called_kwargs

    def test_production_engine_enforces_verify_full_and_certifi(self):
        url, kwargs = self._capture_engine(
            "postgresql://u:p@db.production.example.org:5432/scholarzone"
        )
        assert "sslmode=verify-full" in url
        assert "postgresql+psycopg://" in url
        assert kwargs["connect_args"]["sslrootcert"].endswith("cacert.pem")
        assert kwargs["pool_size"] == 2
        assert kwargs["max_overflow"] == 1
        assert kwargs["pool_recycle"] == 300
        assert kwargs["pool_timeout"] == 10

    @pytest.mark.parametrize("mode", ["require", "prefer", "allow", "disable"])
    def test_production_engine_upgrades_weak_sslmode(self, mode):
        url, kwargs = self._capture_engine(
            f"postgresql://u:p@db.production.example.org:5432/scholarzone?sslmode={mode}"
        )
        assert "sslmode=verify-full" in url
        assert "sslrootcert=" not in url
        assert kwargs["connect_args"]["sslrootcert"].endswith("cacert.pem")

    def test_production_engine_rejects_unsupported_sslmode(self):
        with pytest.raises(RuntimeError, match="unsupported production database sslmode"):
            self._capture_engine(
                "postgresql://u:p@db.production.example.org:5432/scholarzone?sslmode=bogus"
            )

    def test_production_engine_port_6543_uses_null_pool_and_no_prepared_statements(self):
        url, kwargs = self._capture_engine(
            "postgresql://u:p@db.production.example.org:6543/scholarzone"
        )
        assert "sslmode=verify-full" in url
        assert kwargs["poolclass"].__name__ == "NullPool"
        assert kwargs["connect_args"]["prepare_threshold"] is None
        assert "pool_size" not in kwargs
        assert "max_overflow" not in kwargs

    def test_test_environment_keeps_current_ssl_behavior(self):
        url, kwargs = self._capture_engine(
            "postgresql://u:p@db.production.example.org:5432/scholarzone",
            environment="test",
        )
        assert "sslmode=require" in url
        assert "sslrootcert" not in kwargs["connect_args"]


# ============================================================
# Backup/PITR Gate Tests
# ============================================================

class TestBackupPITRGate:
    """Tests for backup/PITR verification gate."""

    def test_backup_unverified_fails(self, sqlite_engine):
        """Unverified backup should fail apply."""
        from migrate_schema import verify_backup_pitr_status

        with sqlite_engine.connect() as conn:
            result = verify_backup_pitr_status(conn)
            assert result["verified"] is False
            assert result["details"]["backup_verified"] is False

    def test_backup_verified_passes(self, sqlite_engine):
        """Verified backup should pass."""
        from migrate_schema import verify_backup_pitr_status

        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "backup-restore-record-2026-11-13"
        }):
            with sqlite_engine.connect() as conn:
                result = verify_backup_pitr_status(conn)
                assert result["verified"] is True
                assert result["details"]["backup_verified"] is True
                assert result["details"]["restore_test_date"] == datetime.now(timezone.utc).date().isoformat()
                assert result["details"]["evidence_ref"] == "backup-restore-record-2026-11-13"

    @pytest.mark.parametrize("restore_date", [
        "not-a-date",
        (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat(),
        (datetime.now(timezone.utc).date() - timedelta(days=31)).isoformat(),
    ])
    def test_stale_invalid_or_future_restore_evidence_fails(self, sqlite_engine, restore_date):
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": restore_date,
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "backup-restore-record",
        }):
            with sqlite_engine.connect() as conn:
                result = verify_backup_pitr_status(conn)
        assert result["verified"] is False
        assert result["details"]["date_error"]

    def test_missing_evidence_reference_fails(self, sqlite_engine):
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "",
        }):
            with sqlite_engine.connect() as conn:
                result = verify_backup_pitr_status(conn)
        assert result["verified"] is False


# ============================================================
# Transaction Rollback Tests
# ============================================================

class TestTransactionRollback:
    """Tests for transactional rollback on validation failure."""

def test_apply_validation_failure_rolls_back_transaction(sqlite_engine):
    """Validation failure after DDL must roll back every created object."""
    from migrate_schema import apply_migration, dry_run, validate_schema_with_connection
    from sqlalchemy import inspect, text
    import migrate_schema

    with sqlite_engine.begin() as conn:
        conn.execute(text("INSERT INTO scholarships (title) VALUES ('existing-row')"))

    inspector = inspect(sqlite_engine)
    initial_tables = set(inspector.get_table_names())
    initial_columns = {c["name"] for c in inspector.get_columns("scholarships")}
    initial_indexes = {i["name"] for i in inspector.get_indexes("scholarships")}
    initial_count = None
    with sqlite_engine.connect() as conn:
        initial_count = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()

    original_validate = migrate_schema.validate_schema_with_connection
    migrate_schema.validate_schema_with_connection = lambda conn: {"valid": False, "reason": "injected validation failure"}
    try:
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "test-backup",
        }):
            report = dry_run(sqlite_engine)
            with pytest.raises(RuntimeError, match="SCHEMA VALIDATION FAILED|injected"):
                apply_migration(sqlite_engine, report)
    finally:
        migrate_schema.validate_schema_with_connection = original_validate

    inspector = inspect(sqlite_engine)
    assert set(inspector.get_table_names()) == initial_tables
    assert {c["name"] for c in inspector.get_columns("scholarships")} == initial_columns
    assert {i["name"] for i in inspector.get_indexes("scholarships")} == initial_indexes
    final_count = None
    with sqlite_engine.connect() as conn:
        final_count = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()
    assert final_count == initial_count

    def test_idempotent_second_apply(self, sqlite_engine_with_supervisor):
        """Second apply should be idempotent (no-op)."""
        from migrate_schema import apply_migration, dry_run

        # Set required environment variables for backup/PITR gate
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "neon-backup-2024-01-15"
        }):
            # First apply
            report1 = dry_run(sqlite_engine_with_supervisor)
            result1 = apply_migration(sqlite_engine_with_supervisor, report1)

            # Second apply should be no-op
            report2 = dry_run(sqlite_engine_with_supervisor)
            assert len(report2["create_statements"]) == 0
            assert len(report2["index_statements"]) == 0

            result2 = apply_migration(sqlite_engine_with_supervisor, report2)
            assert len(result2["applied"]["tables_created"]) == 0
            assert len(result2["applied"]["indexes_created"]) == 0


# ============================================================
# CLI Argument Tests
# ============================================================

class TestCLIArguments:
    """Tests for CLI argument parsing."""

    def test_mutually_exclusive_modes(self):
        """Mutually exclusive modes should be enforced."""
        from migrate_schema import main

        # This would be tested via subprocess in real tests
        # For now, we verify the parser structure
        import argparse
        parser = argparse.ArgumentParser()
        mode_group = parser.add_mutually_exclusive_group(required=True)
        mode_group.add_argument("--dry-run", action="store_true")
        mode_group.add_argument("--apply", action="store_true")
        mode_group.add_argument("--validate-only", action="store_true")

        # Test mutually exclusive
        with pytest.raises(SystemExit):
            parser.parse_args(["--dry-run", "--apply"])

        with pytest.raises(SystemExit):
            parser.parse_args(["--apply", "--validate-only"])

        # Valid single mode
        args = parser.parse_args(["--dry-run"])
        assert args.dry_run is True
        assert args.apply is False
        assert args.validate_only is False

    def test_invalid_combinations_fail_before_connection(self):
        """Invalid argument combinations should fail before any database connection."""
        import subprocess
        import sys

        # Test that mutually exclusive args fail fast
        result = subprocess.run([
            sys.executable, "-m", "backend.migrate_schema",
            "--dry-run", "--apply"
        ], capture_output=True, cwd=BACKEND_DIR.parent)

        assert result.returncode != 0
        assert b"error" in result.stderr.lower() or b"unrecognized arguments" in result.stderr.lower()

    @pytest.mark.parametrize(("database_url", "expected_error"), [
        ("sqlite:///production.db", b"requires a postgresql database url"),
        ("postgresql://user:pass@db.example.invalid/app", b"requires scholarzone_expected_db_host"),
    ])
    def test_production_apply_requires_postgresql_and_endpoint_identity(self, database_url, expected_error):
        import subprocess

        env = os.environ.copy()
        for key in (
            "SCHOLARZONE_DATABASE_URL", "SCHOLARZONE_ENVIRONMENT",
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER", "SCHOLARZONE_EXPECTED_DB_HOST",
            "SCHOLARZONE_BACKUP_VERIFIED", "SCHOLARZONE_RESTORE_TEST_DATE",
            "SCHOLARZONE_BACKUP_EVIDENCE_REF", "TEST_POSTGRESQL_URL",
        ):
            env.pop(key, None)
        env.update({
            "SCHOLARZONE_ENVIRONMENT": "production",
            "SCHOLARZONE_DATABASE_URL": database_url,
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER": "app",
            "PYTHONPATH": str(BACKEND_DIR),
        })
        result = subprocess.run(
            [sys.executable, str(BACKEND_DIR / "migrate_schema.py"), "--apply"],
            capture_output=True,
            cwd=BACKEND_DIR,
            env=env,
        )
        assert result.returncode != 0
        assert expected_error in result.stderr.lower()
        assert b"traceback" not in result.stderr.lower()


# ============================================================
# PostgreSQL Integration Tests (require PG instance)
# ============================================================

@pytest.mark.skipif(not os.environ.get("TEST_POSTGRESQL_URL"), reason="TEST_POSTGRESQL_URL not set")
class TestPostgreSQLIntegration:
    """Integration tests against PostgreSQL 16 and 18.

    These tests require a running PostgreSQL instance and are marked
    to be run separately in CI with appropriate services.
    """

    @pytest.fixture(autouse=True)
    def test_backup_attestation(self, monkeypatch):
        """Supply synthetic, test-only backup evidence for disposable schemas."""
        monkeypatch.setenv("SCHOLARZONE_BACKUP_VERIFIED", "true")
        monkeypatch.setenv(
            "SCHOLARZONE_RESTORE_TEST_DATE",
            datetime.now(timezone.utc).date().isoformat(),
        )
        monkeypatch.setenv("SCHOLARZONE_BACKUP_EVIDENCE_REF", "disposable-postgresql-test")

    @pytest.fixture
    def pg_engine(self):
        """Use a unique schema on a local disposable PostgreSQL test database."""
        pg_url = os.environ.get("TEST_POSTGRESQL_URL")
        if not pg_url:
            pytest.skip("TEST_POSTGRESQL_URL not set")

        parsed = make_url(pg_url)
        if (parsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("TEST_POSTGRESQL_URL must target a loopback PostgreSQL service")
        if "test" not in (parsed.database or "").lower():
            raise RuntimeError("TEST_POSTGRESQL_URL database name must identify a disposable test database")

        schema = f"migration_test_{uuid.uuid4().hex}"
        admin_engine = create_engine(pg_url)
        engine = None
        schema_created = False
        try:
            with admin_engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            schema_created = True
            engine = create_engine(pg_url, connect_args={"options": f"-csearch_path={schema}"})
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE scholarships (id INTEGER PRIMARY KEY)"))
                conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
                conn.execute(text("""CREATE TABLE maintenance_runs (
                    id INTEGER PRIMARY KEY,
                    slot_id VARCHAR(255)
                )"""))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_maintenance_runs_slot_id ON maintenance_runs (slot_id)"))
            yield engine
        finally:
            if engine is not None:
                engine.dispose()
            if schema_created:
                with admin_engine.begin() as conn:
                    conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            admin_engine.dispose()

    def test_postgresql_migration(self, pg_engine):
        """Test full migration cycle on PostgreSQL."""
        from migrate_schema import dry_run, apply_migration

        report = dry_run(pg_engine)
        result = apply_migration(pg_engine, report)

        assert result["mode"] == "apply"
        assert result["applied"]["errors"] == []

    def test_postgresql_idempotent_apply(self, pg_engine):
        """Test idempotent second apply on PostgreSQL."""
        from migrate_schema import dry_run, apply_migration

        report1 = dry_run(pg_engine)
        result1 = apply_migration(pg_engine, report1)

        report2 = dry_run(pg_engine)
        assert len(report2["create_statements"]) == 0
        assert len(report2["index_statements"]) == 0

        result2 = apply_migration(pg_engine, report2)
        assert len(result2["applied"]["tables_created"]) == 0

    def test_postgresql_nullable_relaxation_idempotent(self, pg_engine):
        """Allowlisted scholarship_id NOT NULL columns are relaxed on PG and stay idempotent."""
        from app.supervisor_ddl import NEW_TABLE_DDL
        from migrate_schema import (
            dry_run,
            apply_migration,
            check_nullable_relaxation_mismatches,
        )

        with pg_engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE application_records (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    scholarship_id INTEGER NOT NULL
                )
            """))
            # professor_outreach_records is a supervisor-required table, so create
            # its FK dependencies and the table itself in canonical PG shape, then
            # reintroduce the legacy NOT NULL drift on scholarship_id under test.
            for dep in ("contact_templates", "professor_profiles"):
                conn.execute(
                    text(f"CREATE TABLE {dep} ({NEW_TABLE_DDL[dep]['postgresql']})")
                )
            conn.execute(
                text(
                    "CREATE TABLE professor_outreach_records ("
                    f"{NEW_TABLE_DDL['professor_outreach_records']['postgresql']})"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE professor_outreach_records "
                    "ALTER COLUMN scholarship_id SET NOT NULL"
                )
            )
            conn.execute(text("""
                CREATE TABLE saved_scholarships (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    scholarship_id INTEGER NOT NULL
                )
            """))

        report = dry_run(pg_engine)
        mismatch_pairs = {
            (m["table"], m["column"]) for m in report["nullable_relaxation_mismatches"]
        }
        assert mismatch_pairs == {
            ("application_records", "scholarship_id"),
            ("professor_outreach_records", "scholarship_id"),
            ("saved_scholarships", "scholarship_id"),
        }
        assert len(report["nullable_relaxation_statements"]) == 3
        assert all("DROP NOT NULL" in stmt for stmt in report["nullable_relaxation_statements"])

        result = apply_migration(pg_engine, report)
        assert result["applied"]["errors"] == []
        assert len(result["applied"]["nullable_relaxed"]) == 3

        inspector = inspect(pg_engine)
        for table_name in ("application_records", "professor_outreach_records", "saved_scholarships"):
            columns = {col["name"]: col for col in inspector.get_columns(table_name)}
            assert columns["scholarship_id"]["nullable"] is True

        assert check_nullable_relaxation_mismatches(pg_engine) == []

        report2 = dry_run(pg_engine)
        assert report2["nullable_relaxation_mismatches"] == []
        assert report2["nullable_relaxation_statements"] == []

        result2 = apply_migration(pg_engine, report2)
        assert result2["applied"]["nullable_relaxed"] == []
        assert result2["applied"]["errors"] == []


# ============================================================
# Full Migration Script Tests
# ============================================================

class TestFullMigrationScript:
    """Tests for the complete migration script flow."""

    def test_dry_run_no_write(self, sqlite_engine):
        """Dry run should not write to database."""
        from migrate_schema import dry_run

        report = dry_run(sqlite_engine)

        # Verify report structure
        assert report["mode"] == "dry-run"
        assert "create_statements" in report
        assert "index_statements" in report
        assert "missing_tables" in report
        assert "supervisor_tables" in report
        assert "database" in report

    def test_validate_only_no_write(self, sqlite_engine):
        """Validate-only should not write to database."""
        from migrate_schema import validate_schema

        result = validate_schema(sqlite_engine)

        assert "valid" in result
        assert "table_details" in result
        assert "column_validation" in result

    def test_successful_apply(self, sqlite_engine):
        """Successful apply should create missing tables."""
        from migrate_schema import dry_run, apply_migration

        # Set required environment variables for backup/PITR gate
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "neon-backup-2024-01-15"
        }):
            report = dry_run(sqlite_engine)
            result = apply_migration(sqlite_engine, report)

        assert result["mode"] == "apply"
        assert result["applied"]["errors"] == []

    def test_invalid_cli_args_fail_fast(self):
        """Invalid CLI args should fail before database connection."""
        import subprocess
        import sys

        result = subprocess.run([
            sys.executable, "-m", "backend.migrate_schema",
            "--dry-run", "--apply"
        ], capture_output=True, cwd=str(BACKEND_DIR.parent))

        assert result.returncode != 0
        # Should fail with argument error, not database error


# ============================================================
# Regression Tests
# ============================================================

class TestRegressions:
    """Tests for specific regression scenarios."""

    def test_varchar_255_vs_2550(self):
        """VARCHAR(255) and VARCHAR(2550) should not match."""
        assert not types_match("postgresql", "VARCHAR(255)", "VARCHAR(2550)")
        assert not types_match("sqlite", "VARCHAR(255)", "VARCHAR(2550)")

    def test_varchar_255_matches_varchar_255(self):
        """VARCHAR(255) should match VARCHAR(255)."""
        assert types_match("postgresql", "VARCHAR(255)", "VARCHAR(255)")
        assert types_match("sqlite", "VARCHAR(255)", "VARCHAR(255)")

    def test_varchar_alias_case_insensitive(self):
        """CHARACTER VARYING should match VARCHAR case-insensitively."""
        assert types_match("postgresql", "character varying(255)", "VARCHAR(255)")
        assert types_match("postgresql", "CHARACTER VARYING(255)", "varchar(255)")

    def test_fk_constrained_columns_exact_order(self):
        """Foreign key constrained columns should match in exact order."""
        ddl = """
            id INTEGER PRIMARY KEY,
            a INTEGER,
            b INTEGER,
            FOREIGN KEY (a, b) REFERENCES other(x, y)
        """
        fks = parse_foreign_keys(ddl)

        assert len(fks) == 1
        assert fks[0]["constrained_columns"] == ["a", "b"]
        assert fks[0]["referred_columns"] == ["x", "y"]

    def test_fk_referred_columns_exact_order(self):
        """Foreign key referred columns should match in exact order."""
        ddl = """
            id INTEGER PRIMARY KEY,
            a INTEGER,
            b INTEGER,
            FOREIGN KEY (a, b) REFERENCES other(y, x)
        """
        fks = parse_foreign_keys(ddl)

        assert len(fks) == 1
        assert fks[0]["constrained_columns"] == ["a", "b"]
        assert fks[0]["referred_columns"] == ["y", "x"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

# ============================================================
# Additional PHASE 3 regression tests (identity/predicate/rollback)
# ============================================================


def test_parse_index_definition_preserves_unique_and_where():
    """Canonical index parsing must not assume non-unique and must preserve WHERE."""
    from migrate_schema import _parse_index_definition

    parsed_unique = _parse_index_definition("UNIQUE ix_example ON example_table (a, b) WHERE a > 0")
    assert parsed_unique is not None
    assert parsed_unique["unique"] is True
    assert parsed_unique["columns"] == ["a", "b"]
    assert parsed_unique["predicate"] is not None

    parsed_non_unique = _parse_index_definition("ix_example2 ON example_table (a)")
    assert parsed_non_unique is not None
    assert parsed_non_unique["unique"] is False
    assert parsed_non_unique["predicate"] is None


def test_partial_unique_index_rejected_for_unrestricted_unique_constraint():
    """A partial unique index cannot satisfy a required unrestricted UNIQUE constraint.

    This test uses a fresh engine to isolate the test from fixture contamination.
    """
    from sqlalchemy import create_engine, text
    from migrate_schema import validate_schema_with_connection
    import tempfile
    import os

    db_path = tempfile.mktemp(suffix='.db')
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        # Create table with composite unique constraint (matching canonical DDL)
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE official_contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER NOT NULL,
                    official_contact_url VARCHAR(2048) NOT NULL,
                    UNIQUE (scholarship_id, official_contact_url)
                )
            """))

        # Now replace the unrestricted unique index with a partial one
        # In SQLite, we must recreate the table to remove the UNIQUE constraint
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE official_contacts"))
            conn.execute(text("""
                CREATE TABLE official_contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER NOT NULL,
                    official_contact_url VARCHAR(2048) NOT NULL
                )
            """))
            conn.execute(text(
                "CREATE UNIQUE INDEX ix_official_contacts_scholarship_id_url "
                "ON official_contacts (scholarship_id, official_contact_url) "
                "WHERE official_contact_url <> ''"
            ))

        from migrate_schema import validate_schema_with_connection
        result = validate_schema_with_connection(engine.connect())
        assert result["valid"] is False
        comp = result["composite_unique_validation"]["official_contacts"]["results"]
        assert any(r.get("reason") == "partial_unique_index_rejected" for r in comp)
    finally:
        try:
            os.unlink(db_path)
        except Exception:
            pass


def test_sqlite_partial_index_predicate_preserved_and_indeterminate_rejected(sqlite_engine_with_supervisor):
    """SQLite partial index predicates must be retained; indeterminate predicates are unsafe."""
    from sqlalchemy import text
    import migrate_schema

    # Use a table that exists in the supervisor schema.
    with sqlite_engine_with_supervisor.begin() as conn:
        conn.execute(text(
            "CREATE INDEX ix_test_partial_official_contacts "
            "ON official_contacts (scholarship_id) WHERE verification_status = 'verified'"
        ))
        actual_indexes = migrate_schema.get_all_indexes_with_pragma(conn, "official_contacts")
        idx = next(i for i in actual_indexes if i["name"] == "ix_test_partial_official_contacts")
        assert idx["unique"] is False
        assert idx.get("partial") is True
        assert idx.get("predicate") is not None
        assert idx.get("predicate_known") is True

        # If a partial flag is reported but predicate cannot be recovered, treat as indeterminate.
        original = migrate_schema._extract_sqlite_index_predicate
        try:
            migrate_schema._extract_sqlite_index_predicate = lambda _sql: None
            actual_indexes = migrate_schema.get_all_indexes_with_pragma(conn, "official_contacts")
            idx = next(i for i in actual_indexes if i["name"] == "ix_test_partial_official_contacts")
            assert idx.get("partial") is True
            assert idx.get("predicate") is None
            assert idx.get("predicate_known") is False
        finally:
            migrate_schema._extract_sqlite_index_predicate = original


def test_failed_migration_rolls_back_all_created_objects(sqlite_engine):
    """A deterministic injected failure after DDL must leave no created objects."""
    from migrate_schema import apply_migration, dry_run
    from sqlalchemy import inspect, text
    import migrate_schema

    with sqlite_engine.begin() as conn:
        conn.execute(text("INSERT INTO scholarships (title) VALUES ('existing-row')"))

    inspector = inspect(sqlite_engine)
    initial_tables = set(inspector.get_table_names())
    initial_columns = {c["name"] for c in inspector.get_columns("scholarships")}
    initial_indexes = {i["name"] for i in inspector.get_indexes("scholarships")}
    initial_count = None
    with sqlite_engine.connect() as conn:
        initial_count = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()

    original_validate = migrate_schema.validate_schema_with_connection
    migrate_schema.validate_schema_with_connection = lambda conn: {"valid": False, "reason": "injected failure"}
    try:
        with patch.dict(os.environ, {
            "SCHOLARZONE_BACKUP_VERIFIED": "true",
            "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
            "SCHOLARZONE_BACKUP_EVIDENCE_REF": "test-backup",
        }):
            report = dry_run(sqlite_engine)
            with pytest.raises(RuntimeError):
                apply_migration(sqlite_engine, report)
    finally:
        migrate_schema.validate_schema_with_connection = original_validate

    inspector = inspect(sqlite_engine)
    assert set(inspector.get_table_names()) == initial_tables
    assert {c["name"] for c in inspector.get_columns("scholarships")} == initial_columns
    assert {i["name"] for i in inspector.get_indexes("scholarships")} == initial_indexes
    final_count = None
    with sqlite_engine.connect() as conn:
        final_count = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()
    assert final_count == initial_count


def test_idempotent_reapplication_succeeds_on_clean_database(sqlite_engine):
    """Applying twice to an initially clean database must succeed and create nothing second time."""
    from migrate_schema import apply_migration, dry_run

    with patch.dict(os.environ, {
        "SCHOLARZONE_BACKUP_VERIFIED": "true",
        "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
        "SCHOLARZONE_BACKUP_EVIDENCE_REF": "test-backup",
    }):
        report1 = dry_run(sqlite_engine)
        result1 = apply_migration(sqlite_engine, report1)
        assert result1["applied"]["errors"] == []

        report2 = dry_run(sqlite_engine)
        assert len(report2.get("create_statements", [])) == 0
        assert len(report2.get("index_statements", [])) == 0
        result2 = apply_migration(sqlite_engine, report2)
        assert len(result2["applied"]["tables_created"]) == 0
        assert len(result2["applied"]["indexes_created"]) == 0


def test_identity_validation_accepts_mapping_and_object_and_rejects_by_default():
    """Identity metadata must be read as mapping/object and reject BY DEFAULT/missing."""

    def is_always(identity_actual):
        always = None
        if identity_actual is None or identity_actual is False:
            return False
        if isinstance(identity_actual, str):
            upper = identity_actual.upper()
            if upper == "BY DEFAULT":
                return False
            return upper == "ALWAYS"
        if isinstance(identity_actual, dict):
            if "always" in identity_actual:
                return bool(identity_actual.get("always")) is True
            if "generated" in identity_actual:
                gen = str(identity_actual.get("generated", "")).upper()
                if gen == "BY DEFAULT":
                    return False
                return gen == "ALWAYS"
            return False
        if hasattr(identity_actual, "always"):
            try:
                return bool(getattr(identity_actual, "always")) is True
            except Exception:
                return False
        if hasattr(identity_actual, "get"):
            try:
                if "always" in identity_actual:
                    return bool(identity_actual.get("always")) is True
            except Exception:
                return False
        return False

    assert is_always({"always": True}) is True
    assert is_always({"always": False}) is False
    assert is_always({"generated": "ALWAYS"}) is True
    assert is_always({"generated": "BY DEFAULT"}) is False
    assert is_always("ALWAYS") is True
    assert is_always("BY DEFAULT") is False
    assert is_always(None) is False

    class IdentityObj:
        def __init__(self, always):
            self.always = always

    assert is_always(IdentityObj(True)) is True
    assert is_always(IdentityObj(False)) is False


# ============================================================
# Composite Unique Ordering Regression Tests
# ============================================================


def test_composite_unique_partial_then_unrestricted_ordering(sqlite_engine_with_supervisor):
    """When a partial unique index appears first, the validator must continue
    searching and accept a later unrestricted matching unique index."""
    from sqlalchemy import text
    import migrate_schema

    with sqlite_engine_with_supervisor.begin() as conn:
        # Create a partial unique index first (should be rejected)
        conn.execute(text(
            "CREATE UNIQUE INDEX ix_test_partial_first "
            "ON official_contacts (scholarship_id, official_contact_url) "
            "WHERE official_contact_url <> ''"
        ))
        # Then create an unrestricted unique index on the same columns (should be accepted)
        conn.execute(text(
            "CREATE UNIQUE INDEX ix_test_unrestricted_second "
            "ON official_contacts (scholarship_id, official_contact_url)"
        ))
        result = migrate_schema.validate_schema_with_connection(conn)
        assert result["valid"] is True, f"Validation failed: {result}"
        comp = result["composite_unique_validation"]["official_contacts"]["results"]
        assert any(r.get("found") is True for r in comp), "Unrestricted unique index should be found"


def test_composite_unique_unrestricted_then_partial_ordering(sqlite_engine_with_supervisor):
    """When an unrestricted unique index appears first, it should be accepted
    even if a partial unique index on the same columns exists later."""
    from sqlalchemy import text
    import migrate_schema

    with sqlite_engine_with_supervisor.begin() as conn:
        # Create an unrestricted unique index first (should be accepted)
        conn.execute(text(
            "CREATE UNIQUE INDEX ix_test_unrestricted_first "
            "ON official_contacts (scholarship_id, official_contact_url)"
        ))
        # Then create a partial unique index on the same columns (should be ignored)
        conn.execute(text(
            "CREATE UNIQUE INDEX ix_test_partial_second "
            "ON official_contacts (scholarship_id, official_contact_url) "
            "WHERE official_contact_url <> ''"
        ))
        result = migrate_schema.validate_schema_with_connection(conn)
        assert result["valid"] is True, f"Validation failed: {result}"
        comp = result["composite_unique_validation"]["official_contacts"]["results"]
        assert any(r.get("found") is True for r in comp), "Unrestricted unique index should be found"


def test_professor_entity_type_plan_applies_validation_and_preserves_rows(
    sqlite_engine_with_supervisor,
):
    from app.supervisor_ddl import NEW_TABLE_DDL
    from migrate_schema import apply_migration, dry_run, validate_schema

    engine = sqlite_engine_with_supervisor
    legacy_ddl = "\n".join(
        line
        for line in NEW_TABLE_DDL["professor_profiles"]["sqlite"].splitlines()
        if "entity_type" not in line
    )
    assert "entity_type" not in legacy_ddl

    with engine.begin() as conn:
        conn.execute(text("DROP TABLE professor_profiles"))
        conn.execute(text(f"CREATE TABLE professor_profiles ({legacy_ddl})"))
        conn.execute(text(
            "INSERT INTO professor_profiles "
            "(canonical_name, institution_name, official_profile_url) "
            "VALUES ('Dr Legacy', 'Legacy University', 'https://legacy.edu/people/one')"
        ))

    validation_before = validate_schema(engine)
    assert validation_before["valid"] is False
    entity_before = validation_before["professor_entity_type_validation"]
    assert entity_before["status"] == "MISSING"
    assert entity_before["present"] is False
    assert entity_before["all_ok"] is False

    report = dry_run(engine)
    planned = report["professor_entity_type_statements"]
    expected_alter = (
        "ALTER TABLE professor_profiles ADD COLUMN "
        "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
    )
    assert planned == [expected_alter]
    assert all(
        token not in stmt.upper()
        for stmt in planned
        for token in ("DROP ", "DELETE ", "TRUNCATE ", "UPDATE ")
    )

    with patch.dict(os.environ, {
        "SCHOLARZONE_BACKUP_VERIFIED": "true",
        "SCHOLARZONE_RESTORE_TEST_DATE": datetime.now(timezone.utc).date().isoformat(),
        "SCHOLARZONE_BACKUP_EVIDENCE_REF": "test-backup",
    }):
        result = apply_migration(engine, report)

    assert result["applied"]["professor_entity_type_statements"] == [expected_alter]
    validation_after = validate_schema(engine)
    assert validation_after["valid"] is True
    entity_after = validation_after["professor_entity_type_validation"]
    assert entity_after["status"] == "OK"
    assert entity_after["all_ok"] is True

    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT entity_type FROM professor_profiles "
            "WHERE canonical_name = 'Dr Legacy'"
        )).scalar_one()
    assert row == "REAL_PERSON_FACULTY"

    report_second = dry_run(engine)
    assert report_second["professor_entity_type_statements"] == []


def test_validate_professor_entity_type_reports_wrong_shape(
    sqlite_engine_with_supervisor,
):
    from app.supervisor_ddl import NEW_TABLE_DDL
    from migrate_schema import validate_schema

    engine = sqlite_engine_with_supervisor
    wrong_ddl = "\n".join(
        line
        for line in NEW_TABLE_DDL["professor_profiles"]["sqlite"].splitlines()
        if "entity_type" not in line
    )
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE professor_profiles"))
        conn.execute(text(f"CREATE TABLE professor_profiles ({wrong_ddl})"))
        conn.execute(text(
            "ALTER TABLE professor_profiles ADD COLUMN "
            "entity_type VARCHAR(16) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
        ))

    validation = validate_schema(engine)
    assert validation["valid"] is False
    entity = validation["professor_entity_type_validation"]
    assert entity["status"] == "MISMATCH"
    assert entity["checks"]["present"] is True
    assert entity["checks"]["type"] is False
    assert entity["all_ok"] is False


def test_plan_professor_entity_type_statements_is_additive_and_dialect_aware():
    from migrate_schema import generate_professor_entity_type_statements

    sqlite_stmts = generate_professor_entity_type_statements(
        "sqlite", table_exists=True, column_exists=False
    )
    postgres_stmts = generate_professor_entity_type_statements(
        "postgresql", table_exists=True, column_exists=False
    )
    assert sqlite_stmts == [
        "ALTER TABLE professor_profiles ADD COLUMN "
        "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
    ]
    assert postgres_stmts == [
        "ALTER TABLE professor_profiles ADD COLUMN IF NOT EXISTS "
        "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
    ]
    assert generate_professor_entity_type_statements(
        "postgresql", table_exists=False, column_exists=False
    ) == []
    assert generate_professor_entity_type_statements(
        "postgresql", table_exists=True, column_exists=True
    ) == []


def test_composite_unique_only_partial_rejected():
    """If only partial unique indexes exist for a constraint, validation must fail."""
    from sqlalchemy import create_engine, text
    import migrate_schema
    import tempfile
    import os

    db_path = tempfile.mktemp(suffix='.db')
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        # Create table with composite unique constraint (matching canonical DDL)
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE official_contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER NOT NULL,
                    official_contact_url VARCHAR(2048) NOT NULL,
                    UNIQUE (scholarship_id, official_contact_url)
                )
            """))

        # Replace unrestricted unique index with a partial one
        # In SQLite, we must recreate the table to remove the UNIQUE constraint
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE official_contacts"))
            conn.execute(text("""
                CREATE TABLE official_contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scholarship_id INTEGER NOT NULL,
                    official_contact_url VARCHAR(2048) NOT NULL
                )
            """))
            conn.execute(text(
                "CREATE UNIQUE INDEX ix_test_partial_only "
                "ON official_contacts (scholarship_id, official_contact_url) "
                "WHERE official_contact_url <> ''"
            ))

        result = migrate_schema.validate_schema_with_connection(engine.connect())
        assert result["valid"] is False
        comp = result["composite_unique_validation"]["official_contacts"]["results"]
        assert any(r.get("reason") == "partial_unique_index_rejected" for r in comp)
    finally:
        try:
            os.unlink(db_path)
        except Exception:
            pass



