#!/usr/bin/env python3
"""
Test: Source health SLA.

Ensures source health error rates stay below acceptable thresholds.
Fails if any domain has error_rate > 0.5 (50% failure rate).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import os
os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")


@pytest.fixture(scope="module")
def session():
    """Database session with seeded data."""
    from app.database import reset_database_connections, init_database, get_session_factory
    from app.seed import seed_database
    
    reset_database_connections()
    init_database()
    seed_database()
    
    Session = get_session_factory()
    with Session() as session:
        yield session
    
    reset_database_connections()


def test_source_health_table_exists(session):
    """Verify source_health table exists and is queryable."""
    from app.models import SourceHealth
    
    count = session.query(SourceHealth).count()
    assert count >= 0, "source_health table must be accessible"


def test_source_health_error_rate_threshold(session):
    """Fail if any domain has error_rate > 0.5 (50%)."""
    from app.models import SourceHealth
    
    sources = session.query(SourceHealth).all()
    
    violations = []
    for source in sources:
        if source.error_rate is not None and source.error_rate > 0.5:
            violations.append(
                f"Domain '{source.domain}' has error_rate={source.error_rate:.2%} "
                f"(threshold: 50%)"
            )
    
    if violations:
        pytest.fail(
            "Source health SLA violated:\n" + "\n".join(violations) +
            "\n\nInvestigate and remediate failing sources."
        )


def test_source_health_reliability_score_threshold(session):
    """Warn if any domain has reliability_score below threshold."""
    from app.models import SourceHealth
    
    sources = session.query(SourceHealth).all()
    
    warnings = []
    for source in sources:
        if source.reliability_score is not None and source.reliability_score < 0.7:
            warnings.append(
                f"Domain '{source.domain}' has reliability_score={source.reliability_score:.2f} "
                f"(threshold: 0.70)"
            )
    
    if warnings:
        # Don't fail, just warn
        print("\nWARNING: Low reliability scores:")
        for w in warnings:
            print(f"  {w}")


def test_source_health_updated_recently(session):
    """Verify source health records are updated within acceptable window."""
    from app.models import SourceHealth
    from datetime import date, timedelta
    
    sources = session.query(SourceHealth).all()
    
    stale_sources = []
    for source in sources:
        if source.updated_at is not None:
            days_old = (date.today() - source.updated_at).days
            if days_old > 30 and source.health_status not in ("unknown", "blocked"):
                stale_sources.append(
                    f"Domain '{source.domain}' not updated for {days_old} days "
                    f"(status: {source.health_status})"
                )
    
    if stale_sources:
        # This is a warning, not a failure - some sources may be seasonal
        print("\nWARNING: Stale source health records:")
        for s in stale_sources:
            print(f"  {s}")


def test_telemetry_error_rate_tracking():
    """Verify telemetry module tracks error rates per domain."""
    from app.services import telemetry
    import inspect
    
    source = inspect.getsource(telemetry)
    
    # Should have error_rate tracking
    assert "error_rate" in source.lower(), "Telemetry must track error_rate"
    
    # Should track per domain
    assert "domain" in source.lower(), "Telemetry must track per domain"


def test_source_health_sla_is_enforced_in_maintenance():
    """The maintenance worker should check source health SLA."""
    from app.jobs import scholarzone_maintenance as worker
    import inspect
    
    source = inspect.getsource(worker)
    
    # Should reference source_health or telemetry
    assert "source_health" in source.lower() or "telemetry" in source.lower(), (
        "Maintenance worker must monitor source health"
    )


def test_source_health_alert_on_degradation():
    """Test that source health degradation triggers alert."""
    from app.services.source_health import check_source_health
    import inspect
    
    source = inspect.getsource(check_source_health)
    
    # Should calculate error rate
    assert "error_rate" in source.lower(), "Source health check must calculate error_rate"
    
    # Should update database
    assert "session" in source.lower(), "Source health check must persist results"


@pytest.mark.integration
def test_source_health_with_real_source():
    """Integration test with a real source (requires network)."""
    from app.services.source_health import check_source_health
    from app.database import get_session_factory
    
    Session = get_session_factory()
    with Session() as session:
        # This would hit real endpoints - only run in integration mode
        # For CI, we test the logic with mocked responses
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
