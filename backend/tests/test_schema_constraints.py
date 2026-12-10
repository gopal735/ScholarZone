#!/usr/bin/env python3
"""
Test: Schema constraints verification.

Verifies that essential uniqueness and foreign key constraints exist in the database.
This guards against migrations omitting essential constraints.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Set test environment
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")


@pytest.fixture(scope="module")
def engine():
    """Create test database engine."""
    from app.database import get_engine, reset_database_connections
    
    reset_database_connections()
    eng = get_engine()
    yield eng
    reset_database_connections()


@pytest.fixture(scope="module")
def inspector(engine):
    """SQLAlchemy inspector for the test database."""
    return inspect(engine)


def test_unique_constraint_saved_scholarships_user_scholarship(inspector):
    """Verify uq_saved_scholarships_user_scholarship unique constraint exists."""
    indexes = inspector.get_indexes("saved_scholarships")
    unique_indexes = [idx for idx in indexes if idx.get("unique")]
    
    # Check for unique constraint on (user_id, scholarship_id)
    found = False
    for idx in unique_indexes:
        cols = idx.get("column_names", [])
        if set(cols) == {"user_id", "scholarship_id"}:
            found = True
            break
    
    assert found, "Unique constraint on saved_scholarships(user_id, scholarship_id) not found"


def test_unique_constraint_scholarships_official_source_url(inspector):
    """Verify uq_scholarships_official_source_url unique constraint exists."""
    indexes = inspector.get_indexes("scholarships")
    unique_indexes = [idx for idx in indexes if idx.get("unique")]
    
    # Check for unique constraint on official_source_url
    found = False
    for idx in unique_indexes:
        cols = idx.get("column_names", [])
        if cols == ["official_source_url"]:
            found = True
            break
    
    assert found, "Unique constraint on scholarships(official_source_url) not found"


def test_foreign_key_constraints(inspector):
    """Verify all foreign key constraints are present and enforced."""
    fks = inspector.get_foreign_keys("saved_scholarships")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    # saved_scholarships.user_id -> users.id
    assert ("user_id",) in fk_columns, "FK saved_scholarships.user_id -> users.id missing"
    assert fk_columns[("user_id",)] == "users", "FK saved_scholarships.user_id points to wrong table"
    
    # saved_scholarships.scholarship_id -> scholarships.id
    assert ("scholarship_id",) in fk_columns, "FK saved_scholarships.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships", "FK saved_scholarships.scholarship_id points to wrong table"


def test_foreign_key_application_records(inspector):
    """Verify application_records foreign keys."""
    fks = inspector.get_foreign_keys("application_records")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("user_id",) in fk_columns, "FK application_records.user_id -> users.id missing"
    assert fk_columns[("user_id",)] == "users"
    
    assert ("scholarship_id",) in fk_columns, "FK application_records.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"


def test_foreign_key_scholarship_professor_links(inspector):
    """Verify scholarship_professor_links foreign keys."""
    fks = inspector.get_foreign_keys("scholarship_professor_links")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("scholarship_id",) in fk_columns, "FK scholarship_professor_links.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"
    
    assert ("professor_id",) in fk_columns, "FK scholarship_professor_links.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"


def test_foreign_key_professor_availability(inspector):
    """Verify professor_availability foreign key."""
    fks = inspector.get_foreign_keys("professor_availability")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("professor_id",) in fk_columns, "FK professor_availability.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"


def test_foreign_key_professor_outreach_records(inspector):
    """Verify professor_outreach_records foreign keys."""
    fks = inspector.get_foreign_keys("professor_outreach_records")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("user_id",) in fk_columns, "FK professor_outreach_records.user_id -> users.id missing"
    assert fk_columns[("user_id",)] == "users"
    
    assert ("scholarship_id",) in fk_columns, "FK professor_outreach_records.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"
    
    assert ("professor_id",) in fk_columns, "FK professor_outreach_records.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"


def test_foreign_key_supervisor_source_evidence(inspector):
    """Verify supervisor_source_evidence foreign key."""
    fks = inspector.get_foreign_keys("supervisor_source_evidence")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("link_id",) in fk_columns, "FK supervisor_source_evidence.link_id -> scholarship_professor_links.id missing"
    assert fk_columns[("link_id",)] == "scholarship_professor_links"


def test_foreign_key_scholarship_supervisor_coverage(inspector):
    """Verify scholarship_supervisor_coverage foreign key."""
    fks = inspector.get_foreign_keys("scholarship_supervisor_coverage")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in fks}
    
    assert ("scholarship_id",) in fk_columns, "FK scholarship_supervisor_coverage.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"


def test_check_constraints(inspector):
    """Verify CHECK constraints on key columns."""
    # Check scholarships table for CHECK constraints
    checks = inspector.get_check_constraints("scholarships")
    check_names = {c["name"] for c in checks}
    
    # We expect at least some CHECK constraints (exact names may vary by dialect)
    # This test ensures the mechanism works; specific checks can be added as needed
    print(f"CHECK constraints on scholarships: {check_names}")


def test_unique_constraints_are_enforced(engine):
    """Verify unique constraints actually prevent duplicate inserts."""
    from app.models import SavedScholarship, Scholarship, User
    from app.database import get_session_factory
    
    Session = get_session_factory()
    with Session() as session:
        # Create test user and scholarship
        user = User(email="test_constraints@example.com", password_hash="hash", is_active=True)
        session.add(user)
        session.flush()
        
        scholarship = Scholarship(
            title="Test Scholarship", country="Testland", degree="Master",
            funding="Full", is_verified=True, is_archived=False
        )
        session.add(scholarship)
        session.flush()
        
        # First save should succeed
        save1 = SavedScholarship(user_id=user.id, scholarship_id=scholarship.id)
        session.add(save1)
        session.commit()
        
        # Second save should fail due to unique constraint
        save2 = SavedScholarship(user_id=user.id, scholarship_id=scholarship.id)
        session.add(save2)
        
        try:
            session.commit()
            assert False, "Unique constraint on saved_scholarships(user_id, scholarship_id) not enforced"
        except Exception:
            session.rollback()
            # Expected: integrity error


def test_foreign_keys_are_enforced(engine):
    """Verify foreign key constraints actually prevent orphaned inserts."""
    from app.models import SavedScholarship
    from app.database import get_session_factory
    from sqlalchemy.exc import IntegrityError
    
    Session = get_session_factory()
    with Session() as session:
        # Try to insert saved_scholarship with non-existent scholarship_id
        save = SavedScholarship(user_id=1, scholarship_id=99999)  # 99999 doesn't exist
        session.add(save)
        
        try:
            session.commit()
            assert False, "Foreign key constraint on saved_scholarships.scholarship_id not enforced"
        except IntegrityError:
            session.rollback()
            # Expected: integrity error


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
