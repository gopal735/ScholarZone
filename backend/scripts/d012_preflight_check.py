#!/usr/bin/env python3
"""
D-012 Duplicate Preflight Check for saved_scholarships

Checks for existing non-NULL duplicate (user_id, scholarship_id) pairs
that would block the unique constraint migration.

Usage:
    python scripts/d012_preflight_check.py [--database-url URL]

Exit codes:
    0 = No duplicates found, migration can proceed
    1 = Duplicates found, migration blocked
    2 = Database connection error
    3 = Table does not exist
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Add backend to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def get_database_url() -> str:
    """Get database URL from environment or settings."""
    # First check for explicit environment variable
    if url := os.environ.get("SCHOLARZONE_DATABASE_URL"):
        return url

    # Fall back to settings
    try:
        from app.core.config import get_settings
        return get_settings().database_url
    except Exception as e:
        print(f"ERROR: Could not determine database URL: {e}", file=sys.stderr)
        sys.exit(2)


def check_duplicates(engine: Engine) -> tuple[bool, list[dict]]:
    """
    Check for non-NULL duplicate (user_id, scholarship_id) pairs.

    Returns:
        (has_duplicates, duplicate_details)
    """
    with engine.connect() as conn:
        # Check if table exists
        inspector = __import__('sqlalchemy').inspect(engine)
        if not inspector.has_table("saved_scholarships"):
            print("ERROR: Table 'saved_scholarships' does not exist", file=sys.stderr)
            sys.exit(3)

        # Query for non-NULL duplicates
        result = conn.execute(text("""
            SELECT user_id, scholarship_id, COUNT(*) as count
            FROM saved_scholarships
            WHERE scholarship_id IS NOT NULL
            GROUP BY user_id, scholarship_id
            HAVING COUNT(*) > 1
            ORDER BY count DESC, user_id, scholarship_id
        """)).mappings().all()

        duplicates = [dict(row) for row in result]
        return len(duplicates) > 0, duplicates


def check_null_duplicates(engine: Engine) -> tuple[bool, list[dict]]:
    """
    Check for NULL scholarship_id duplicates per user.
    These are allowed by the partial unique index but reported for awareness.
    """
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT user_id, COUNT(*) as count
            FROM saved_scholarships
            WHERE scholarship_id IS NULL
            GROUP BY user_id
            HAVING COUNT(*) > 1
            ORDER BY count DESC, user_id
        """)).mappings().all()

        duplicates = [dict(row) for row in result]
        return len(duplicates) > 0, duplicates


def main() -> int:
    parser = argparse.ArgumentParser(description="D-012 Preflight check for saved_scholarships unique constraint")
    parser.add_argument("--database-url", help="Database URL (overrides environment/settings)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    args = parser.parse_args()

    database_url = args.database_url or get_database_url()

    # Rewrite postgresql:// to postgresql+psycopg:// for SQLAlchemy 2.0
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]

    print(f"D-012 Preflight Check")
    print(f"Database: {database_url.split('@')[-1] if '@' in database_url else database_url}")
    print()

    try:
        engine = create_engine(database_url, pool_pre_ping=True)
    except Exception as e:
        print(f"ERROR: Failed to create database engine: {e}", file=sys.stderr)
        return 2

    # Check non-NULL duplicates (blocks migration)
    has_dupes, duplicates = check_duplicates(engine)

    if has_dupes:
        print("❌ MIGRATION BLOCKED: Non-NULL duplicate (user_id, scholarship_id) pairs found")
        print()
        print(f"Total duplicate groups: {len(duplicates)}")
        print()
        print("Details:")
        for dup in duplicates:
            print(f"  user_id={dup['user_id']}, scholarship_id={dup['scholarship_id']}, count={dup['count']}")
        print()
        print("ACTION REQUIRED: Run the duplicate remediation script before applying migration.")
        print("No automatic deletion will be performed by the migration.")
        return 1
    else:
        print("✅ No non-NULL duplicates found. Migration can proceed.")
        print()

    # Check NULL duplicates (informational)
    has_null_dupes, null_duplicates = check_null_duplicates(engine)
    if has_null_dupes:
        print("ℹ️  Note: NULL scholarship_id duplicates found (allowed by partial unique index):")
        for dup in null_duplicates:
            print(f"  user_id={dup['user_id']}, null_count={dup['count']}")
        print()
        print("These are detached history rows and do not block the migration.")
    else:
        print("✅ No NULL scholarship_id duplicates found.")

    # Summary statistics
    with engine.connect() as conn:
        total = conn.execute(text("SELECT COUNT(*) FROM saved_scholarships")).scalar()
        with_scholarship = conn.execute(text("SELECT COUNT(*) FROM saved_scholarships WHERE scholarship_id IS NOT NULL")).scalar()
        without_scholarship = conn.execute(text("SELECT COUNT(*) FROM saved_scholarships WHERE scholarship_id IS NULL")).scalar()
        unique_users = conn.execute(text("SELECT COUNT(DISTINCT user_id) FROM saved_scholarships")).scalar()

        print()
        print("Summary:")
        print(f"  Total saved_scholarships rows: {total}")
        print(f"  With scholarship_id: {with_scholarship}")
        print(f"  Without scholarship_id (detached): {without_scholarship}")
        print(f"  Unique users: {unique_users}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
