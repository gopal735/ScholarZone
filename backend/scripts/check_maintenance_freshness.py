#!/usr/bin/env python3
"""
Check maintenance freshness.

Fails if last successful maintenance run > 25 hours ago.
Runs in CI daily via cron workflow.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import create_engine, text, func, select
from sqlalchemy.orm import Session


def main() -> int:
    db_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    if not db_url:
        print("ERROR: SCHOLARZONE_DATABASE_URL environment variable not set", file=sys.stderr)
        return 1

    # Normalize PostgreSQL URL
    if db_url.startswith("postgresql://"):
        db_url = "postgresql+psycopg://" + db_url[len("postgresql://"):]

    connect_args = {"connect_timeout": 10} if db_url.startswith("postgresql") else {}
    engine = create_engine(db_url, pool_pre_ping=True, connect_args=connect_args)

    try:
        with engine.connect() as conn:
            # Check if maintenance_runs table exists
            inspector = inspect(engine)
            if "maintenance_runs" not in inspector.get_table_names():
                print("WARNING: maintenance_runs table does not exist")
                return 0
            
            # Get last successful maintenance run
            result = conn.execute(text("""
                SELECT completed_at, status, stage
                FROM maintenance_runs
                WHERE status = 'completed'
                ORDER BY completed_at DESC
                LIMIT 1
            """)).fetchone()
            
            if not result:
                print("FAIL: No successful maintenance runs found", file=sys.stderr)
                return 1
            
            completed_at = result.completed_at
            if isinstance(completed_at, str):
                completed_at = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
            
            # Ensure timezone awareness
            if completed_at.tzinfo is None:
                completed_at = completed_at.replace(tzinfo=timezone.utc)
            
            now = datetime.now(timezone.utc)
            age = now - completed_at
            age_hours = age.total_seconds() / 3600
            
            print(f"Last successful maintenance run: {completed_at.isoformat()}")
            print(f"Age: {age_hours:.1f} hours")
            
            # Threshold: 25 hours (allows for daily cron with 1 hour buffer)
            THRESHOLD_HOURS = 25
            
            if age_hours > THRESHOLD_HOURS:
                print(f"FAIL: Maintenance run older than {THRESHOLD_HOURS} hours", file=sys.stderr)
                return 1
            
            print(f"PASS: Maintenance run within {THRESHOLD_HOURS} hour threshold")
            return 0
            
    except Exception as e:
        print(f"[FAIL] Unexpected error: {e}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
