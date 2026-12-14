#!/usr/bin/env python3
"""
Test: Concurrent save idempotency.

Verifies that the unique constraint on saved_scholarships(user_id, scholarship_id)
prevents duplicate saves under concurrent access.
"""

from __future__ import annotations

import threading
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import os
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")


@pytest.fixture(scope="function")
def client(tmp_path_factory):
    """Test client with isolated database."""
    from app.database import reset_database_connections, init_database, get_session_factory
    from app.models import Base
    from app.seed import seed_database
    from app.main import app
    import tempfile
    
    db_path = tmp_path_factory.mktemp("data") / "concurrent_save.db"
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path}"
    
    reset_database_connections()
    init_database()
    seed_database()
    
    with TestClient(app) as test_client:
        yield test_client
    
    reset_database_connections()


def get_authenticated_client(client, email="concurrent_test@example.com"):
    """Register and login a user, return authenticated client."""
    reg = client.post("/api/auth/register", json={"email": email, "password": "testpass123"})
    assert reg.status_code == 200
    
    login = client.post("/api/auth/login", json={"email": email, "password": "testpass123"})
    assert login.status_code == 200
    return client


def test_concurrent_save_is_idempotent(client):
    """Test that concurrent save attempts for same user+scholarship result in exactly one row."""
    from app.database import get_session_factory
    from app.models import Scholarship
    
    # Get a scholarship ID
    Session = get_session_factory()
    with Session() as session:
        scholarship = session.query(Scholarship).order_by(Scholarship.id.asc()).first()
        assert scholarship is not None
        scholarship_id = scholarship.id
    
    # Authenticate
    client = get_authenticated_client(client)
    
    # Barrier to synchronize threads
    num_threads = 10
    barrier = threading.Barrier(num_threads)
    results = []
    
    def attempt_save():
        barrier.wait()  # All threads wait here until released simultaneously
        response = client.post(f"/api/dashboard/saved?scholarship_id={scholarship_id}")
        results.append(response)
    
    # Launch concurrent save attempts
    threads = [threading.Thread(target=attempt_save) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    # All requests should succeed (idempotent API)
    success_count = sum(1 for r in results if r.status_code in (200, 201))
    conflict_count = sum(1 for r in results if r.status_code == 409)
    
    # Idempotent API: all requests should succeed
    assert success_count == num_threads, f"Expected all {num_threads} saves to succeed, got {success_count}"
    assert conflict_count == 0, f"Expected 0 conflicts (idempotent API), got {conflict_count}"
    
    # Verify only one row exists in database
    listed = client.get("/api/dashboard/saved")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1


def test_concurrent_save_different_users(client):
    """Concurrent saves by different users for same scholarship should all succeed."""
    from app.database import get_session_factory
    from app.models import Scholarship
    
    Session = get_session_factory()
    with Session() as session:
        scholarship = session.query(Scholarship).order_by(Scholarship.id.asc()).first()
        scholarship_id = scholarship.id
    
    num_users = 5
    barrier = threading.Barrier(num_users)
    results = []
    
    def save_for_user(user_num):
        # Each user needs their own client (session)
        from fastapi.testclient import TestClient
        from app.main import app
        user_client = TestClient(app)
        
        email = f"user{user_num}_concurrent@example.com"
        reg = user_client.post("/api/auth/register", json={"email": email, "password": "testpass123"})
        assert reg.status_code == 200
        
        login = user_client.post("/api/auth/login", json={"email": email, "password": "testpass123"})
        assert login.status_code == 200
        
        barrier.wait()
        response = user_client.post(f"/api/dashboard/saved?scholarship_id={scholarship_id}")
        results.append((user_num, response))
    
    threads = [threading.Thread(target=save_for_user, args=(i,)) for i in range(num_users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    # All should succeed (different users)
    for user_num, response in results:
        assert response.status_code in (200, 201), f"User {user_num} save failed: {response.status_code}"
    
    # Each user should see 1 saved scholarship
    for user_num, _ in results:
        from fastapi.testclient import TestClient
        from app.main import app
        user_client = TestClient(app)
        email = f"user{user_num}_concurrent@example.com"
        user_client.post("/api/auth/login", json={"email": email, "password": "testpass123"})
        listed = user_client.get("/api/dashboard/saved")
        assert listed.status_code == 200
        assert listed.json()["count"] == 1


def test_concurrent_save_different_scholarships(client):
    """Concurrent saves for different scholarships by same user should all succeed."""
    from app.database import get_session_factory
    from app.models import Scholarship
    from fastapi.testclient import TestClient
    from app.main import app
    from app.repositories.scholarships import public_visibility_conditions
    
    Session = get_session_factory()
    with Session() as session:
        scholarships = session.query(Scholarship).filter(*public_visibility_conditions()).order_by(Scholarship.id.asc()).limit(5).all()
        assert len(scholarships) >= 5
        scholarship_ids = [s.id for s in scholarships]
    
    # Create ONE authenticated client for all threads (same user)
    c = TestClient(app)
    reg = c.post("/api/auth/register", json={"email": "concurrent_schol@example.com", "password": "testpass123"})
    assert reg.status_code == 200
    login = c.post("/api/auth/login", json={"email": "concurrent_schol@example.com", "password": "testpass123"})
    assert login.status_code == 200
    
    num_scholarships = 5
    barrier = threading.Barrier(num_scholarships)
    results = []
    
    def save_scholarship(schol_id, client):
        barrier.wait()
        response = client.post(f"/api/dashboard/saved?scholarship_id={schol_id}")
        results.append((schol_id, response))
    
    threads = [threading.Thread(target=save_scholarship, args=(sid, c)) for sid in scholarship_ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    # All should succeed (different scholarships)
    for schol_id, response in results:
        assert response.status_code in (200, 201), f"Scholarship {schol_id} save failed: {response.status_code}"
    
    # User should see all 5 saved
    listed = c.get("/api/dashboard/saved")
    assert listed.status_code == 200
    assert listed.json()["count"] == 5


def test_unique_constraint_exists_at_db_level(client):
    """Verify the unique constraint exists at database level."""
    from app.database import get_session_factory
    from app.models import SavedScholarship, User, Scholarship
    from sqlalchemy.exc import IntegrityError
    from app.services.auth import hash_password
    
    Session = get_session_factory()
    with Session() as session:
        # Get a scholarship (should exist from seed)
        scholarship = session.query(Scholarship).first()
        assert scholarship is not None
        
        # Get or create a user
        user = session.query(User).first()
        if user is None:
            user = User(email="test_unique@example.com", password_hash=hash_password("testpass123"))
            session.add(user)
            session.commit()
            session.refresh(user)
        
        # Create first save
        save1 = SavedScholarship(user_id=user.id, scholarship_id=scholarship.id)
        session.add(save1)
        session.commit()
        
        # Try to create duplicate
        save2 = SavedScholarship(user_id=user.id, scholarship_id=scholarship.id)
        session.add(save2)
        
        try:
            session.commit()
            pytest.fail("Unique constraint not enforced at database level")
        except IntegrityError:
            session.rollback()
            # Expected


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
