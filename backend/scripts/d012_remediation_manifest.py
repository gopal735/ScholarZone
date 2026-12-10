#!/usr/bin/env python3
"""
D-012 Duplicate Remediation Manifest Generator

Generates a detailed manifest of all duplicate (user_id, scholarship_id) pairs
in saved_scholarships for owner decision on remediation strategy.

This script DOES NOT modify any data. It only produces a report.

Usage:
    python scripts/d012_remediation_manifest.py [--database-url URL] [--output FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Add backend to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def get_database_url() -> str:
    """Get database URL from environment or settings."""
    if url := os.environ.get("SCHOLARZONE_DATABASE_URL"):
        return url
    try:
        from app.core.config import get_settings
        return get_settings().database_url
    except Exception as e:
        print(f"ERROR: Could not determine database URL: {e}", file=sys.stderr)
        sys.exit(2)


def generate_manifest(engine: Engine) -> dict:
    """Generate the complete remediation manifest."""
    with engine.connect() as conn:
        # Non-NULL duplicates (blocks migration)
        nonnull_dupes = conn.execute(text("""
            SELECT
                user_id,
                scholarship_id,
                COUNT(*) as duplicate_count,
                MIN(id) as first_id,
                MAX(id) as last_id,
                MIN(created_at) as first_created,
                MAX(created_at) as last_created,
                BOOL_OR(scholarship_title_snapshot IS NOT NULL) as has_title_snapshot
            FROM saved_scholarships
            WHERE scholarship_id IS NOT NULL
            GROUP BY user_id, scholarship_id
            HAVING COUNT(*) > 1
            ORDER BY duplicate_count DESC, user_id, scholarship_id
        """)).mappings().all()

        # NULL duplicates per user (informational)
        null_dupes = conn.execute(text("""
            SELECT
                user_id,
                COUNT(*) as null_count,
                MIN(id) as first_id,
                MAX(id) as last_id,
                MIN(created_at) as first_created,
                MAX(created_at) as last_created,
                BOOL_OR(scholarship_title_snapshot IS NOT NULL) as has_title_snapshot
            FROM saved_scholarships
            WHERE scholarship_id IS NULL
            GROUP BY user_id
            HAVING COUNT(*) > 1
            ORDER BY null_count DESC, user_id
        """)).mappings().all()

        # Get scholarship titles for non-NULL duplicates
        scholarship_ids = [d['scholarship_id'] for d in nonnull_dupes]
        scholarship_titles = {}
        if scholarship_ids:
            placeholders = ','.join([':id' + str(i) for i in range(len(scholarship_ids))])
            params = {f'id{i}': sid for i, sid in enumerate(scholarship_ids)}
            titles = conn.execute(text(f"""
                SELECT id, title FROM scholarships WHERE id IN ({placeholders})
            """), params).mappings().all()
            scholarship_titles = {t['id']: t['title'] for t in titles}

        # Get user emails for context
        all_user_ids = list(set([d['user_id'] for d in nonnull_dupes] + [d['user_id'] for d in null_dupes]))
        user_emails = {}
        if all_user_ids:
            placeholders = ','.join([':uid' + str(i) for i in range(len(all_user_ids))])
            params = {f'uid{i}': uid for i, uid in enumerate(all_user_ids)}
            emails = conn.execute(text(f"""
                SELECT id, email FROM users WHERE id IN ({placeholders})
            """), params).mappings().all()
            user_emails = {e['id']: e['email'] for e in emails}

        # Total stats
        total_rows = conn.execute(text("SELECT COUNT(*) FROM saved_scholarships")).scalar()
        total_users = conn.execute(text("SELECT COUNT(DISTINCT user_id) FROM saved_scholarships")).scalar()

        manifest = {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "database": "postgresql" if "postgresql" in str(engine.url) else "sqlite",
            "summary": {
                "total_saved_scholarships_rows": total_rows,
                "total_unique_users": total_users,
                "nonnull_duplicate_groups": len(nonnull_dupes),
                "nonnull_duplicate_rows": sum(d['duplicate_count'] for d in nonnull_dupes),
                "null_duplicate_users": len(null_dupes),
                "null_duplicate_rows": sum(d['null_count'] for d in null_dupes),
            },
            "nonnull_duplicates": [
                {
                    "user_id": d['user_id'],
                    "user_email": user_emails.get(d['user_id']),
                    "scholarship_id": d['scholarship_id'],
                    "scholarship_title": scholarship_titles.get(d['scholarship_id']),
                    "duplicate_count": d['duplicate_count'],
                    "rows": {
                        "first_id": d['first_id'],
                        "last_id": d['last_id'],
                        "first_created": d['first_created'].isoformat() if d['first_created'] else None,
                        "last_created": d['last_created'].isoformat() if d['last_created'] else None,
                    },
                    "has_title_snapshot": d['has_title_snapshot'],
                    "remediation_options": [
                        "KEEP_FIRST: Retain earliest row (by created_at), delete others",
                        "KEEP_LAST: Retain latest row (by created_at), delete others",
                        "KEEP_ALL: Manual review required - cannot auto-resolve",
                    ],
                }
                for d in nonnull_dupes
            ],
            "null_duplicates": [
                {
                    "user_id": d['user_id'],
                    "user_email": user_emails.get(d['user_id']),
                    "null_count": d['null_count'],
                    "rows": {
                        "first_id": d['first_id'],
                        "last_id": d['last_id'],
                        "first_created": d['first_created'].isoformat() if d['first_created'] else None,
                        "last_created": d['last_created'].isoformat() if d['last_created'] else None,
                    },
                    "has_title_snapshot": d['has_title_snapshot'],
                    "note": "These are detached history rows. Partial unique index allows multiple NULLs per user. No migration block.",
                    "remediation_options": [
                        "KEEP_ALL: No action needed (allowed by constraint)",
                        "CONSOLIDATE: Keep one representative row per user",
                    ],
                }
                for d in null_dupes
            ],
        }

        return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="D-012 Duplicate Remediation Manifest Generator")
    parser.add_argument("--database-url", help="Database URL (overrides environment/settings)")
    parser.add_argument("--output", "-o", help="Output file path (default: stdout)")
    parser.add_argument("--format", choices=["json", "text"], default="json", help="Output format")
    args = parser.parse_args()

    database_url = args.database_url or get_database_url()

    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]

    print(f"Generating D-012 remediation manifest...", file=sys.stderr)

    try:
        engine = create_engine(database_url, pool_pre_ping=True)
    except Exception as e:
        print(f"ERROR: Failed to create database engine: {e}", file=sys.stderr)
        return 2

    manifest = generate_manifest(engine)

    output = json.dumps(manifest, indent=2, default=str)

    if args.output:
        Path(args.output).write_text(output)
        print(f"Manifest written to {args.output}", file=sys.stderr)
    else:
        print(output)

    # Also print human-readable summary to stderr
    summary = manifest['summary']
    print(f"\n=== D-012 Remediation Manifest Summary ===", file=sys.stderr)
    print(f"Generated: {manifest['generated_at']}", file=sys.stderr)
    print(f"Database: {manifest['database']}", file=sys.stderr)
    print(f"Total rows: {summary['total_saved_scholarships_rows']}", file=sys.stderr)
    print(f"Unique users: {summary['total_unique_users']}", file=sys.stderr)
    print(f"Non-NULL duplicate groups: {summary['nonnull_duplicate_groups']} ({summary['nonnull_duplicate_rows']} rows)", file=sys.stderr)
    print(f"NULL duplicate users: {summary['null_duplicate_users']} ({summary['null_duplicate_rows']} rows)", file=sys.stderr)

    if summary['nonnull_duplicate_groups'] > 0:
        print(f"\n⚠️  MIGRATION BLOCKED: {summary['nonnull_duplicate_groups']} non-NULL duplicate groups must be resolved.", file=sys.stderr)
        print(f"Run this script with --output to save the full manifest for owner review.", file=sys.stderr)
        return 1

    print(f"\n✅ No blocking duplicates found. Migration can proceed.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
