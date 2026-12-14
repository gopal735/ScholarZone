#!/usr/bin/env python3
"""
Test: No static fallback returns where live DB result is required.

Ensures that no endpoint silently falls back to static data when a live
database result is required. With gates ON, an empty DB must return 0
not a static fallback.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Force production-like gates ON for these tests
os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"
os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED"] = "true"
os.environ["SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE"] = "true"
os.environ["SCHOLARZONE_PUBLIC_ALLOW_THIRD_PARTY_IMAGE"] = "false"

# Must reset settings cache after env var changes
from app.core import config as config_module
for attr in ("get_settings", "_get_settings"):
    candidate = getattr(config_module, attr, None)
    if candidate is not None:
        clear = getattr(candidate, "cache_clear", None)
        if callable(clear):
            clear()


@pytest.fixture(scope="module")
def client():
    """Test client with isolated in-memory database."""
    import tempfile
    from app.database import reset_database_connections, init_database, get_session_factory
    from app.models import Base
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.main import app
    
    # Create isolated database
    db_path = os.path.join(tempfile.mkdtemp(), "no_fallback.db")
    os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{db_path}"
    
    reset_database_connections()
    init_database()
    
    with TestClient(app) as test_client:
        yield test_client
    
    reset_database_connections()


def test_scholarships_endpoint_requires_db(client):
    """With gates ON, empty DB must return 0 not static fallback."""
    response = client.get("/api/scholarships")
    assert response.status_code == 200
    data = response.json()
    
    # Must have pagination structure
    assert "pagination" in data
    assert "total" in data["pagination"]
    
    # With empty DB and gates ON, total MUST be 0
    # A static fallback would return > 0
    assert data["pagination"]["total"] == 0, (
        f"Expected 0 scholarships with empty DB and gates ON, got {data['pagination']['total']}. "
        "This indicates a static fallback is being used."
    )
    
    # Items must be empty list
    assert data["items"] == []


def test_scholarships_stats_endpoint_requires_db(client):
    """Stats endpoint must reflect actual DB state, not static data."""
    response = client.get("/api/scholarships/stats")
    assert response.status_code == 200
    data = response.json()
    
    # With empty DB and gates ON, total must be 0
    assert data["total"] == 0, (
        f"Expected stats.total=0 with empty DB and gates ON, got {data['total']}. "
        "This indicates a static fallback is being used."
    )
    
    # Other counts should also be 0
    assert data["countries"] == 0
    assert data["fully_funded"] == 0
    assert data["verified"] == 0


def test_scholarship_detail_endpoint_requires_db(client):
    """Detail endpoint must return 404 for non-existent IDs, not static data."""
    response = client.get("/api/scholarships/99999")
    assert response.status_code == 404, (
        "Detail endpoint should return 404 for non-existent ID in empty DB. "
        "A static fallback might return a cached record."
    )


def test_match_endpoint_requires_db(client):
    """Match endpoint must work with empty DB (return empty results), not static data."""
    response = client.post("/api/scholarships/match", json={
        "profile": {
            "current_country": "Germany",
            "target_countries": ["Germany"],
            "degree_level": "Master",
            "field_of_study": "Computer Science",
            "gpa": 3.5,
            "language_scores": {"english": "IELTS 7.0"},
            "funding_needs": "full",
            "preferences": {}
        }
    })
    assert response.status_code == 200
    data = response.json()
    
    # With empty DB, must return empty results
    assert data["total"] == 0, (
        f"Expected match.total=0 with empty DB, got {data['total']}. "
        "This indicates a static fallback is being used."
    )
    assert data["results"] == []


def test_countries_endpoint_requires_db(client):
    """Countries endpoint must reflect actual DB state."""
    response = client.get("/api/countries")
    assert response.status_code == 200
    data = response.json()
    
    # With empty DB, must return empty list
    assert data == [], (
        f"Expected empty countries list with empty DB, got {len(data)} items. "
        "This indicates a static fallback is being used."
    )


def test_country_detail_endpoint_requires_db(client):
    """Country detail endpoint must return 404 for non-existent countries."""
    response = client.get("/api/countries/DE")
    assert response.status_code == 404, (
        "Country detail should return 404 for non-existent country in empty DB. "
        "A static fallback might return cached data."
    )


def test_no_static_files_in_api_responses(client):
    """Verify API responses don't contain markers of static file serving."""
    # The snapshot file should not be served directly by API endpoints
    response = client.get("/api/scholarships")
    assert response.status_code == 200
    
    # Response should be JSON from DB query, not static file
    # This is more of a structural test - if we get proper pagination,
    # it's coming from the API logic
    data = response.json()
    assert "pagination" in data
    assert "items" in data
    assert "page" in data["pagination"]
    assert "limit" in data["pagination"]


def test_frontend_snapshot_not_served_by_api():
    """Ensure the frontend snapshot is not accidentally served by API routes."""
    from app.main import app
    from starlette.testclient import TestClient
    
    with TestClient(app) as test_client:
        # API routes should not serve the static snapshot file
        response = test_client.get("/scholarships-snapshot.json")
        # Should be 404 (not found) or redirected to frontend
        # The API should not serve this file
        assert response.status_code in (404, 307, 308), (
            f"API should not serve scholarships-snapshot.json directly, got {response.status_code}"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
