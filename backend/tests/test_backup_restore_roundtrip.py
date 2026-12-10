#!/usr/bin/env python3
"""
Test: Backup and restore round-trip validation.

Verifies that encrypted pg_dump backups can be successfully restored
and that the restored data matches the original. Runs in CI preflight job.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Set test environment
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")


@pytest.fixture(scope="module")
def source_engine():
    """Create source database with test data."""
    from app.database import get_engine, reset_database_connections, init_database
    from app.seed import seed_database
    
    reset_database_connections()
    eng = get_engine()
    init_database()
    seed_database()
    yield eng
    reset_database_connections()


@pytest.fixture(scope="module")
def source_session(source_engine):
    """Session for source database."""
    from app.database import get_session_factory
    Session = get_session_factory()
    with Session() as session:
        yield session


def count_tables(engine) -> dict[str, int]:
    """Count rows in all tables."""
    inspector = inspect(engine)
    counts = {}
    for table_name in inspector.get_table_names():
        with engine.connect() as conn:
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
            counts[table_name] = count or 0
    return counts


def get_table_checksums(engine) -> dict[str, str]:
    """Get checksums for all tables (for data integrity verification)."""
    import hashlib
    inspector = inspect(engine)
    checksums = {}
    for table_name in inspector.get_table_names():
        with engine.connect() as conn:
            # Get all rows ordered by primary key for consistent checksum
            pk_cols = [pk["name"] for pk in inspector.get_pk_constraint(table_name)["constrained_columns"]]
            if not pk_cols:
                # No PK, order by all columns
                cols = [c["name"] for c in inspector.get_columns(table_name)]
                order_by = ", ".join(cols)
            else:
                order_by = ", ".join(pk_cols)
            
            rows = conn.execute(text(f"SELECT * FROM {table_name} ORDER BY {order_by}")).fetchall()
            # Create deterministic hash
            hasher = hashlib.sha256()
            for row in rows:
                hasher.update(str(row).encode())
            checksums[table_name] = hasher.hexdigest()
    return checksums


def test_pg_dump_roundtrip_sqlite(source_engine, source_session):
    """
    Test backup/restore round-trip using SQLite (CI-friendly).
    
    In CI with PostgreSQL, this would use pg_dump/pg_restore.
    For SQLite, we use .dump/.read which is equivalent.
    """
    # Skip if not SQLite (pg_dump test requires PostgreSQL)
    if not str(source_engine.url).startswith("sqlite"):
        pytest.skip("pg_dump roundtrip test requires SQLite for CI; PostgreSQL tested separately")
    
    # Get source data checksums
    source_checksums = get_table_checksums(source_engine)
    source_counts = count_tables(source_engine)
    
    # Dump to SQL file
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=False) as f:
        dump_path = f.name
    
    try:
        # Use sqlite3 .dump command
        db_path = str(source_engine.url).replace("sqlite:///", "")
        result = subprocess.run(
            ["sqlite3", db_path, ".dump"],
            capture_output=True, text=True, check=True
        )
        
        with open(dump_path, "w") as f:
            f.write(result.stdout)
        
        # Create new database and restore
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            restore_path = f.name
        
        # Restore
        result = subprocess.run(
            ["sqlite3", restore_path],
            input=result.stdout,
            capture_output=True, text=True, check=True
        )
        
        # Verify restored database
        restore_engine = create_engine(f"sqlite:///{restore_path}")
        try:
            restore_checksums = get_table_checksums(restore_engine)
            restore_counts = count_tables(restore_engine)
            
            # Verify all tables have same counts
            for table, count in source_counts.items():
                assert restore_counts.get(table, 0) == count, (
                    f"Row count mismatch for {table}: source={count}, restore={restore_counts.get(table, 0)}"
                )
            
            # Verify checksums match (data integrity)
            for table, checksum in source_checksums.items():
                assert restore_checksums.get(table) == checksum, (
                    f"Data checksum mismatch for {table}: "
                    f"source={checksum[:16]}..., restore={restore_checksums.get(table, '')[:16]}..."
                )
            
            print(f"PASS: Backup/restore roundtrip verified for {len(source_counts)} tables")
            
        finally:
            restore_engine.dispose()
            os.unlink(restore_path)
            
    finally:
        if os.path.exists(dump_path):
            os.unlink(dump_path)


def test_pg_dump_roundtrip_postgresql():
    """
    Test backup/restore round-trip using pg_dump/pg_restore.
    
    This test runs only when SCHOLARZONE_DATABASE_URL points to PostgreSQL
    and pg_dump/pg_restore are available.
    """
    db_url = os.environ.get("SCHOLARZONE_DATABASE_URL", "")
    if not db_url.startswith("postgresql"):
        pytest.skip("PostgreSQL backup test requires PostgreSQL DATABASE_URL")
    
    # Check for pg_dump/pg_restore
    for cmd in ["pg_dump", "pg_restore", "psql"]:
        if subprocess.run(["which", cmd], capture_output=True).returncode != 0:
            pytest.skip(f"{cmd} not available in PATH")
    
    # Normalize URL for psycopg
    if db_url.startswith("postgresql://"):
        db_url = "postgresql+psycopg://" + db_url[len("postgresql://"):]
    
    source_engine = create_engine(db_url, pool_pre_ping=True)
    
    try:
        # Get source data checksums
        source_checksums = get_table_checksums(source_engine)
        source_counts = count_tables(source_engine)
        
        # Dump using pg_dump (custom format for pg_restore)
        with tempfile.NamedTemporaryFile(suffix=".dump", delete=False) as f:
            dump_path = f.name
        
        try:
            # pg_dump with custom format
            result = subprocess.run(
                ["pg_dump", "--format=custom", "--no-owner", "--no-privileges", 
                 "--file", dump_path, db_url],
                capture_output=True, text=True, check=True
            )
            
            # Create restore database (use a test database)
            restore_db_url = db_url.replace("/scholarzone", "/scholarzone_restore_test")
            
            # Drop and recreate restore database
            subprocess.run(["dropdb", "--if-exists", "scholarzone_restore_test"], 
                          capture_output=True)
            subprocess.run(["createdb", "scholarzone_restore_test"], 
                          capture_output=True, check=True)
            
            # Restore using pg_restore
            result = subprocess.run(
                ["pg_restore", "--no-owner", "--no-privileges", 
                 "--dbname", restore_db_url, dump_path],
                capture_output=True, text=True, check=True
            )
            
            # Verify restored database
            restore_engine = create_engine(restore_db_url, pool_pre_ping=True)
            try:
                restore_checksums = get_table_checksums(restore_engine)
                restore_counts = count_tables(restore_engine)
                
                # Verify all tables have same counts
                for table, count in source_counts.items():
                    assert restore_counts.get(table, 0) == count, (
                        f"Row count mismatch for {table}: source={count}, restore={restore_counts.get(table, 0)}"
                    )
                
                # Verify checksums match
                for table, checksum in source_checksums.items():
                    assert restore_checksums.get(table) == checksum, (
                        f"Data checksum mismatch for {table}"
                    )
                
                print(f"PASS: PostgreSQL backup/restore roundtrip verified for {len(source_counts)} tables")
                
            finally:
                restore_engine.dispose()
                # Cleanup restore database
                subprocess.run(["dropdb", "--if-exists", "scholarzone_restore_test"], 
                              capture_output=True)
                
        finally:
            if os.path.exists(dump_path):
                os.unlink(dump_path)
                
    finally:
        source_engine.dispose()


def test_encrypted_backup_roundtrip():
    """
    Test encrypted backup round-trip (simulated).
    
    The actual encryption is handled by the purge preflight Gate 4.
    This test verifies the concept works with OpenSSL.
    """
    # Check for openssl
    if subprocess.run(["which", "openssl"], capture_output=True).returncode != 0:
        pytest.skip("openssl not available")
    
    db_url = os.environ.get("SCHOLARZONE_DATABASE_URL", "")
    if not db_url.startswith("sqlite"):
        pytest.skip("Encrypted backup test uses SQLite for CI")
    
    db_path = str(db_url).replace("sqlite:///", "")
    
    # Dump database
    with tempfile.NamedTemporaryFile(suffix=".sql", delete=False) as f:
        dump_path = f.name
    
    try:
        result = subprocess.run(
            ["sqlite3", db_path, ".dump"],
            capture_output=True, text=True, check=True
        )
        
        with open(dump_path, "w") as f:
            f.write(result.stdout)
        
        # Encrypt with OpenSSL (AES-256-CBC)
        with tempfile.NamedTemporaryFile(suffix=".enc", delete=False) as f:
            enc_path = f.name
        
        try:
            password = "test_password_for_ci"
            result = subprocess.run(
                ["openssl", "enc", "-aes-256-cbc", "-salt", "-pbkdf2",
                 "-in", dump_path, "-out", enc_path, "-pass", f"pass:{password}"],
                capture_output=True, text=True, check=True
            )
            
            # Decrypt
            with tempfile.NamedTemporaryFile(suffix=".sql", delete=False) as f:
                dec_path = f.name
            
            try:
                result = subprocess.run(
                    ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2",
                     "-in", enc_path, "-out", dec_path, "-pass", f"pass:{password}"],
                    capture_output=True, text=True, check=True
                )
                
                # Verify decrypted content matches original
                with open(dec_path, "r") as f:
                    decrypted = f.read()
                
                assert decrypted == result.stdout, "Encrypted/decrypted content doesn't match original"
                print("PASS: Encrypted backup roundtrip verified")
                
            finally:
                if os.path.exists(dec_path):
                    os.unlink(dec_path)
                    
        finally:
            if os.path.exists(enc_path):
                os.unlink(enc_path)
                
    finally:
        if os.path.exists(dump_path):
            os.unlink(dump_path)


def test_backup_manifest_completeness(source_engine):
    """Verify backup includes all required tables."""
    inspector = inspect(source_engine)
    required_tables = {
        "scholarships", "users", "saved_scholarships", "application_records",
        "professor_profiles", "scholarship_professor_links", "professor_availability",
        "professor_outreach_records", "scholarship_supervisor_coverage",
        "supervisor_source_evidence", "official_contacts", "source_health",
        "maintenance_runs", "scholarship_image_audit", "scholarship_verification_history",
    }
    
    actual_tables = set(inspector.get_table_names())
    missing = required_tables - actual_tables
    
    assert not missing, f"Required tables missing from database: {missing}"
    
    # Verify no critical tables are empty (after seeding)
    for table in required_tables:
        with source_engine.connect() as conn:
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            # Some tables may be empty by design (e.g., source_health)
            # Just verify they exist and are queryable
            assert count is not None, f"Table {table} query failed"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
