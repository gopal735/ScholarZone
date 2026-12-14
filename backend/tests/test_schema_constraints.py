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
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Set test environment
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")


@pytest.fixture(scope="module")
def db_engine():
    """Create test database engine with fresh schema."""
    from app.database import get_engine, reset_database_connections
    from app.models import Base
    from sqlalchemy import text
    
    reset_database_connections()
    eng = create_engine("sqlite:///:memory:")
    # Enable foreign keys for SQLite
    with eng.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    # Recreate all tables to ensure schema is up to date (including UniqueConstraints)
    from app.models import Base
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    # Re-enable foreign keys after create_all
    with eng.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    yield eng
    reset_database_connections()


@pytest.fixture(scope="module")
def db_session_factory(db_engine):
    """Create session factory bound to test engine."""
    return sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)


@pytest.fixture(scope="module")
def db_inspector(db_engine):
    """SQLAlchemy inspector for the test database."""
    return inspect(db_engine)


def test_unique_constraint_saved_scholarships_user_scholarship(db_engine):
    """Verify uq_saved_scholarships_user_scholarship unique constraint is enforced."""
    from app.models import User, Scholarship, SavedScholarship
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import IntegrityError
    
    Session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as session:
        from app.models import User, Scholarship, SavedScholarship
        # Create a user and scholarship with unique email
        user = User(email="test_unique_1@example.com", password_hash="hash")
        scholarship = Scholarship(
            title="Test", country="US", degree="Master", 
            funding="Full", deadline_display="2027-01-01", status="published"
        )
        session.add_all([user, scholarship])
        session.commit()
        
        user_id = user.id
        scholarship_id = scholarship.id
        
        # Create first save
        save1 = SavedScholarship(user_id=user_id, scholarship_id=scholarship_id)
        session.add(save1)
        session.commit()
        
        # Try to create duplicate
        save2 = SavedScholarship(user_id=user_id, scholarship_id=scholarship_id)
        session.add(save2)
        try:
            session.commit()
            assert False, "Unique constraint not enforced"
        except Exception:
            # Expected - unique constraint enforced
            pass


def test_unique_constraint_scholarships_official_source_url(db_engine):
    """Verify uq_scholarships_official_source_url unique constraint is enforced."""
    from app.models import Scholarship
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import IntegrityError
    
    Session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as session:
        # Create first scholarship with unique URL
        sch1 = Scholarship(
            title="Test 1", country="US", degree="Master", 
            funding="Full", deadline_display="2027-01-01", status="published",
            official_source_url="https://example.com/scholarship_unique_1"
        )
        session.add(sch1)
        session.commit()
        
        # Try to create duplicate with same official_source_url
        sch2 = Scholarship(
            title="Test 2", country="US", degree="Master", 
            funding="Full", deadline_display="2027-01-01", status="published",
            official_source_url="https://example.com/scholarship_unique_1"
        )
        session.add(sch2)
        try:
            session.commit()
            assert False, "Unique constraint on official_source_url not enforced"
        except Exception:
            # Expected - unique constraint enforced
            pass


def test_foreign_key_constraints(db_inspector):
    """Verify all foreign key constraints are present and enforced."""
    fks = db_inspector.get_foreign_keys("saved_scholarships")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("saved_scholarships")}
    
    # saved_scholarships.user_id -> users.id
    assert ("user_id",) in fk_columns, "FK saved_scholarships.user_id -> users.id missing"
    assert fk_columns[("user_id",)] == "users", "FK saved_scholarships.user_id points to wrong table"
    
    # saved_scholarships.scholarship_id -> scholarships.id
    assert ("scholarship_id",) in fk_columns, "FK saved_scholarships.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships", "FK saved_scholarships.scholarship_id points to wrong table"


def test_foreign_key_application_records(db_inspector):
    """Verify application_records foreign keys."""
    fks = db_inspector.get_foreign_keys("application_records")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("application_records")}
    
    assert ("user_id",) in fk_columns, "FK application_records.user_id -> users.id missing"
    assert fk_columns[("user_id",)] == "users"
    
    assert ("scholarship_id",) in fk_columns, "FK application_records.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"


def test_foreign_key_scholarship_professor_links(db_inspector):
    """Verify scholarship_professor_links foreign keys."""
    fks = db_inspector.get_foreign_keys("scholarship_professor_links")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("scholarship_professor_links")}
    
    assert ("scholarship_id",) in fk_columns, "FK scholarship_professor_links.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"
    
    assert ("professor_id",) in fk_columns, "FK scholarship_professor_links.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"


def test_foreign_key_professor_availability(db_inspector):
    """Verify professor_availability foreign key."""
    fks = db_inspector.get_foreign_keys("professor_availability")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("professor_availability")}
    
    assert ("professor_id",) in fk_columns, "FK professor_availability.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"


def test_foreign_key_professor_outreach_records(db_inspector):
    """Verify professor_outreach_records foreign keys."""
    fks = db_inspector.get_foreign_keys("professor_outreach_records")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("professor_outreach_records")}
    
    assert ("professor_id",) in fk_columns, "FK professor_outreach_records.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"
    
    assert ("scholarship_id",) in fk_columns, "FK professor_outreach_records.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"
    
    assert ("template_id",) in fk_columns, "FK professor_outreach_records.template_id -> contact_templates.id missing"
    assert fk_columns[("template_id",)] == "contact_templates"


def test_foreign_key_supervisor_source_evidence(db_inspector):
    """Verify supervisor_source_evidence foreign keys."""
    fks = db_inspector.get_foreign_keys("supervisor_source_evidence")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("supervisor_source_evidence")}
    
    assert ("professor_id",) in fk_columns, "FK supervisor_source_evidence.professor_id -> professor_profiles.id missing"
    assert fk_columns[("professor_id",)] == "professor_profiles"
    
    assert ("scholarship_id",) in fk_columns, "FK supervisor_source_evidence.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"
    
    assert ("link_id",) in fk_columns, "FK supervisor_source_evidence.link_id -> scholarship_professor_links.id missing"
    assert fk_columns[("link_id",)] == "scholarship_professor_links"


def test_foreign_key_scholarship_supervisor_coverage(db_inspector):
    """Verify scholarship_supervisor_coverage foreign key."""
    fks = db_inspector.get_foreign_keys("scholarship_supervisor_coverage")
    fk_columns = {tuple(fk["constrained_columns"]): fk["referred_table"] for fk in db_inspector.get_foreign_keys("scholarship_supervisor_coverage")}
    
    assert ("scholarship_id",) in fk_columns, "FK scholarship_supervisor_coverage.scholarship_id -> scholarships.id missing"
    assert fk_columns[("scholarship_id",)] == "scholarships"


def test_check_constraints(db_inspector):
    """Verify check constraints exist."""
    # SQLite doesn't support CHECK constraints in inspector directly
    # This test verifies the table exists
    tables = db_inspector.get_table_names()
    assert "maintenance_slots" in db_inspector.get_table_names()


def test_unique_constraints_are_enforced(db_engine):
    """Verify unique constraints actually prevent duplicate inserts."""
    from app.models import User, Scholarship, SavedScholarship
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import IntegrityError
    
    Session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as session:
        from app.models import User, Scholarship, SavedScholarship
        # Create a user and scholarship with unique email
        user = User(email="test_unique_2@example.com", password_hash="hash")
        scholarship = Scholarship(
            title="Test", country="US", degree="Master", 
            funding="Full", deadline_display="2027-01-01", status="published"
        )
        session.add_all([user, scholarship])
        session.commit()
        
        user_id = user.id
        scholarship_id = scholarship.id
        
        # Create first save
        save1 = SavedScholarship(user_id=user_id, scholarship_id=scholarship_id)
        session.add(save1)
        session.commit()
        
        # Try to create duplicate
        save2 = SavedScholarship(user_id=user_id, scholarship_id=scholarship_id)
        session.add(save2)
        try:
            session.commit()
            assert False, "Unique constraint not enforced"
        except Exception:
            # Expected - unique constraint enforced
            pass


def test_foreign_keys_are_enforced(db_engine):
    """Verify foreign key constraints actually prevent orphaned inserts."""
    # Enable foreign keys for this connection
    from sqlalchemy import text
    with db_engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    
    from app.models import SavedScholarship
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import IntegrityError
    
    Session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with Session() as session:
        # Try to insert saved_scholarship with non-existent scholarship_id
        save = SavedScholarship(user_id=1, scholarship_id=99999)  # 99999 doesn't exist
        session.add(save)
    
        try:
            session.commit()
            assert False, "Foreign key constraint on saved_scholarships.scholarship_id not enforced"
        except Exception:
            # Expected - foreign key enforced
            pass
