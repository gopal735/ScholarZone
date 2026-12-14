#!/usr/bin/env python3
"""
Comprehensive read-only data quality audit for ScholarZone database.

This script:
1. Creates a disposable SQLite database with all tables from the models
2. Populates it with data from verified_scholarships, additional_scholarships, and master_recovered
3. Runs comprehensive data quality checks
4. Produces the three required deliverables
"""

import json
import sqlite3
import hashlib
from datetime import date, datetime
from pathlib import Path
from typing import Any
from collections import defaultdict

# Add backend to path
BACKEND_ROOT = Path(__file__).resolve().parent / "backend"
import sys
sys.path.insert(0, str(BACKEND_ROOT))

# Now import SQLAlchemy and models
from sqlalchemy import (
    create_engine, inspect, text, func, select, or_, and_,
    Integer, String, Text, Date, DateTime, Boolean, Numeric, JSON, ForeignKey, Index, UniqueConstraint
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON

# Import models to register them
from app.models import Base
from app.models_supervisor import *  # noqa: F403,F401
from app.services.scholarship_ingestion import ScholarshipIngestionRecord, upsert_verified_scholarships
from app.data.verified_scholarships import VERIFIED_SCHOLARSHIPS, EIFFEL_OFFICIAL_SOURCE_URL, SWISS_ESKAS_OFFICIAL_SOURCE_URL
from app.data.additional_scholarships import (
    UK_SCHOLARSHIPS, CANADA_SCHOLARSHIPS, FRANCE_SCHOLARSHIPS,
    SPAIN_SCHOLARSHIPS, SINGAPORE_SCHOLARSHIPS, INDIA_SCHOLARSHIPS, USA_SCHOLARSHIPS
)

# Constants for valid status values
VALID_SCHOLARSHIP_STATUSES = {"open", "closed", "archived", "upcoming", "pending"}
VALID_VERIFICATION_STATUSES = {"active", "pending", "expired", "failed", "unverified", "verified"}
VALID_IMAGE_EVALUATION_STATUSES = {"pending", "approved", "rejected", "no_image_found", "unusable", "needs_review"}
VALID_DEADLINE_PRECISIONS = {"exact", "day", "month", "approximate", "rolling", "varies", "unknown", "recurring"}
VALID_IMAGE_KINDS = {"program_image", "official_banner", "institution_logo", "sponsor_logo", "placeholder"}
VALID_IMAGE_SOURCE_TYPES = {"official_scholarship", "official_provider", "institution_website", "sponsor_website", "manual"}

# Data quality issue categories
ISSUE_CATEGORIES = {
    "duplicate_scholarship": "Duplicate scholarship records",
    "duplicate_user_scholarship": "Duplicate user-scholarship relationships",
    "orphaned_fk": "Orphaned foreign-key relationships",
    "invalid_status": "Invalid or inconsistent status values",
    "inconsistent_closed_state": "Closed/archived/quarantined records with inconsistent state",
    "malformed_deadline": "Missing, malformed, contradictory deadlines",
    "invalid_date_range": "Invalid date ranges",
    "malformed_json": "Empty, malformed, inconsistent JSON/list fields",
    "missing_provenance": "Missing source provenance",
    "stale_verification": "Stale source verification metadata",
    "broken_relationship": "Broken or inconsistent relationships",
    "invalid_url": "Invalid URLs and unusable source references",
    "field_conflict": "Records with data conflicts between authoritative and derived fields",
    "unexpected_null": "Unexpected NULL values and legacy schema residue",
    "quality_affecting": "Quality issues affecting eligibility, matching, filtering, or public display",
}

# Create disposable SQLite database
DB_PATH = Path("/tmp/scholarzone_audit.db")
if DB_PATH.exists():
    DB_PATH.unlink()

engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
Base.metadata.create_all(engine)

# Now populate with data
session = Session(engine)

# Collect all scholarship records
ALL_SCHOLARSHIPS = list(VERIFIED_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(UK_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(CANADA_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(FRANCE_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(SPAIN_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(SINGAPORE_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(INDIA_SCHOLARSHIPS)
ALL_SCHOLARSHIPS.extend(USA_SCHOLARSHIPS)

# Also load master recovered
with open(BACKEND_ROOT / "data" / "master_recovered_scholarships.json", "r") as f:
    master_recovered = json.load(f)

# Convert master recovered to ingestion records
def parse_date(v):
    if v is None:
        return None
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return v

def parse_datetime(v):
    if v is None:
        return None
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
    return v

master_urls = {s.official_source_url for s in ALL_SCHOLARSHIPS}
for item in master_recovered:
    url = item.get("official_source_url")
    if url in master_urls:
        continue
    record = ScholarshipIngestionRecord(
        name=item["name"],
        country=item["country"],
        degree_levels=item["degree_levels"],
        funding_type=item["funding_type"],
        deadline=item["deadline"],
        deadline_date=parse_date(item.get("deadline_date")),
        deadline_precision=item.get("deadline_precision", "unknown"),
        application_period=item.get("application_period", ""),
        eligibility_summary=item.get("eligibility_summary", ""),
        coverage=item.get("coverage", []),
        required_documents=item.get("required_documents", []),
        official_source_url=item["official_source_url"],
        official_source=item.get("official_source", ""),
        is_verified=item.get("is_verified", False),
        english_requirement=item.get("english_requirement", "See official source for English requirements."),
        best_fit=item.get("best_fit", ""),
        notes=item.get("notes", ""),
        image_url=item.get("image_url", ""),
        image_source_url=item.get("image_source_url", ""),
        image_source_type=item.get("image_source_type", ""),
        image_verified_at=parse_datetime(item.get("image_verified_at")),
        image_kind=item.get("image_kind", "program_image"),
        image_alt_text=item.get("image_alt_text", ""),
        preferred_id=item.get("original_id"),
    )
    ALL_SCHOLARSHIPS.append(record)

print(f"Total scholarship records to ingest: {len(ALL_SCHOLARSHIPS)}")

# Ingest all scholarships
created, updated = upsert_verified_scholarships(session, ALL_SCHOLARSHIPS)
print(f"Created: {created}, Updated: {updated}")
session.commit()

# Add some test user data for relationship testing
from app.models import User, SavedScholarship, ApplicationRecord, UserSession
from datetime import timedelta

# Create test users
test_users = [
    User(email="student1@example.com", password_hash="hash1", is_active=True),
    User(email="student2@example.com", password_hash="hash2", is_active=True),
    User(email="inactive@example.com", password_hash="hash3", is_active=False),
]
session.add_all(test_users)
session.commit()

# Create some saved scholarships (including potential duplicates and orphans)
scholarships = session.execute(select(Base.metadata.tables["scholarships"])).fetchall()
scholarship_ids = [s.id for s in scholarships]

if scholarship_ids:
    # Normal saves
    session.add_all([
        SavedScholarship(user_id=1, scholarship_id=scholarship_ids[0]),
        SavedScholarship(user_id=1, scholarship_id=scholarship_ids[1] if len(scholarship_ids) > 1 else scholarship_ids[0]),
        SavedScholarship(user_id=2, scholarship_id=scholarship_ids[0]),
    ])
    # Potential duplicate
    session.add(SavedScholarship(user_id=1, scholarship_id=scholarship_ids[0]))
    # Orphaned (scholarship_id that doesn't exist)
    session.add(SavedScholarship(user_id=1, scholarship_id=99999))
    # NULL scholarship_id (detached)
    session.add(SavedScholarship(user_id=1, scholarship_id=None, scholarship_title_snapshot="Detached Scholarship"))

    # Application records
    session.add_all([
        ApplicationRecord(user_id=1, scholarship_id=scholarship_ids[0], state="in_progress"),
        ApplicationRecord(user_id=1, scholarship_id=scholarship_ids[1] if len(scholarship_ids) > 1 else scholarship_ids[0], state="submitted"),
        ApplicationRecord(user_id=2, scholarship_id=scholarship_ids[0], state="saved"),
        # Duplicate application
        ApplicationRecord(user_id=1, scholarship_id=scholarship_ids[0], state="planning"),
        # Orphaned application
        ApplicationRecord(user_id=1, scholarship_id=99999, state="saved"),
        # NULL scholarship_id
        ApplicationRecord(user_id=1, scholarship_id=None, state="saved", scholarship_name_snapshot="Detached App"),
    ])

session.commit()

print("Database populated successfully.")

# ============================================================
# DATA QUALITY AUDIT FUNCTIONS
# ============================================================

audit_findings = []
remediation_manifest = []
metrics = {
    "total_scholarships": 0,
    "total_users": 0,
    "total_saved_scholarships": 0,
    "total_applications": 0,
    "total_professor_profiles": 0,
    "total_professor_links": 0,
    "issues_by_category": defaultdict(int),
    "issues_by_severity": defaultdict(int),
    "records_with_issues": 0,
}

def add_finding(category: str, record_id: str, record_type: str, evidence: str, 
                affected_fields: list, proposed_action: str, confidence: float,
                reversibility: str, owner_approval: bool, severity: str = "medium"):
    """Add a finding to the audit."""
    finding = {
        "category": category,
        "record_identifier": record_id,
        "record_type": record_type,
        "evidence": evidence,
        "affected_fields": affected_fields,
        "proposed_action": proposed_action,
        "confidence": confidence,
        "reversibility": reversibility,
        "owner_approval_required": owner_approval,
        "severity": severity,
    }
    audit_findings.append(finding)
    metrics["issues_by_category"][category] += 1
    metrics["issues_by_severity"][severity] += 1

def add_manifest_entry(record_id: str, category: str, evidence: str, 
                       affected_fields: list, proposed_action: str, confidence: float,
                       reversibility: str, owner_approval: bool):
    """Add an entry to the remediation manifest."""
    entry = {
        "stable_record_identifier": record_id,
        "issue_category": category,
        "evidence": evidence,
        "affected_fields": affected_fields,
        "proposed_action": proposed_action,
        "confidence": confidence,
        "reversibility": reversibility,
        "owner_approval_required": owner_approval,
    }
    remediation_manifest.append(entry)

# ---- 1. Duplicate Scholarship Records ----
print("\n=== Checking for duplicate scholarship records ===")

# By official_source_url (should be unique per constraint)
with engine.connect() as conn:
    dup_urls = conn.execute(text("""
        SELECT official_source_url, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
        FROM scholarships
        WHERE official_source_url IS NOT NULL
        GROUP BY official_source_url
        HAVING COUNT(*) > 1
    """)).fetchall()
    
    for row in dup_urls:
        add_finding(
            "duplicate_scholarship",
            f"scholarship_url:{row.official_source_url}",
            "scholarship",
            f"Duplicate official_source_url '{row.official_source_url}' found on {row.cnt} records (IDs: {row.ids})",
            ["official_source_url"],
            "Merge records, keeping the most complete/verified one; delete duplicates",
            0.95,
            "reversible_with_backup",
            True,
            "high"
        )
        add_manifest_entry(
            f"scholarship_url:{row.official_source_url}",
            "duplicate_scholarship",
            f"Duplicate official_source_url '{row.official_source_url}' found on {row.cnt} records (IDs: {row.ids})",
            ["official_source_url"],
            "Merge records, keeping the most complete/verified one; delete duplicates",
            0.95,
            "reversible_with_backup",
            True
        )

    # By legacy_id (should be unique)
    dup_legacy = conn.execute(text("""
        SELECT legacy_id, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
        FROM scholarships
        WHERE legacy_id IS NOT NULL
        GROUP BY legacy_id
        HAVING COUNT(*) > 1
    """)).fetchall()
    
    for row in dup_legacy:
        add_finding(
            "duplicate_scholarship",
            f"scholarship_legacy:{row.legacy_id}",
            "scholarship",
            f"Duplicate legacy_id '{row.legacy_id}' found on {row.cnt} records (IDs: {row.ids})",
            ["legacy_id"],
            "Investigate and resolve legacy_id collision; likely data import issue",
            0.90,
            "reversible_with_backup",
            True,
            "high"
        )
        add_manifest_entry(
            f"scholarship_legacy:{row.legacy_id}",
            "duplicate_scholarship",
            f"Duplicate legacy_id '{row.legacy_id}' found on {row.cnt} records (IDs: {row.ids})",
            ["legacy_id"],
            "Investigate and resolve legacy_id collision; likely data import issue",
            0.90,
            "reversible_with_backup",
            True
        )

    # Potential duplicates by title+country (fuzzy)
    potential_dups = conn.execute(text("""
        SELECT title, country, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
        FROM scholarships
        GROUP BY LOWER(TRIM(title)), LOWER(TRIM(country))
        HAVING COUNT(*) > 1
    """)).fetchall()
    
    for row in potential_dups:
        # Skip if already caught by URL or legacy_id
        url_check = conn.execute(text("""
            SELECT COUNT(DISTINCT official_source_url) FROM scholarships
            WHERE LOWER(TRIM(title)) = LOWER(TRIM(?)) AND LOWER(TRIM(country)) = LOWER(TRIM(?))
        """), (row.title, row.country)).scalar()
        if url_check > 1:
            add_finding(
                "duplicate_scholarship",
                f"scholarship_title_country:{hashlib.md5(f'{row.title}{row.country}'.encode()).hexdigest()[:12]}",
                "scholarship",
                f"Potential duplicate scholarships with same title '{row.title}' and country '{row.country}' on {row.cnt} records (IDs: {row.ids}) - different URLs",
                ["title", "country"],
                "Human review required: verify if these are distinct programmes or true duplicates",
                0.60,
                "reversible",
                True,
                "medium"
            )
            add_manifest_entry(
                f"scholarship_title_country:{hashlib.md5(f'{row.title}{row.country}'.encode()).hexdigest()[:12]}",
                "duplicate_scholarship",
                f"Potential duplicate scholarships with same title '{row.title}' and country '{row.country}' on {row.cnt} records (IDs: {row.ids}) - different URLs",
                ["title", "country"],
                "Human review required: verify if these are distinct programmes or true duplicates",
                0.60,
                "reversible",
                True
            )

# ---- 2. Duplicate User-Scholarship Relationships ----
print("\n=== Checking for duplicate user-scholarship relationships ===")

with engine.connect() as conn:
    # Saved scholarships duplicates
    dup_saved = conn.execute(text("""
        SELECT user_id, scholarship_id, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
        FROM saved_scholarships
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
    """)).fetchall()
    
    for row in dup_saved:
        add_finding(
            "duplicate_user_scholarship",
            f"saved_scholarship_user{row.user_id}_schol{row.scholarship_id}",
            "saved_scholarship",
            f"Duplicate saved_scholarship for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
            ["user_id", "scholarship_id"],
            "Delete duplicate rows, keep the earliest created_at",
            0.95,
            "reversible_with_backup",
            False,
            "medium"
        )
        add_manifest_entry(
            f"saved_scholarship_user{row.user_id}_schol{row.scholarship_id}",
            "duplicate_user_scholarship",
            f"Duplicate saved_scholarship for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
            ["user_id", "scholarship_id"],
            "Delete duplicate rows, keep the earliest created_at",
            0.95,
            "reversible_with_backup",
            False
        )

    # Application records duplicates
    dup_apps = conn.execute(text("""
        SELECT user_id, scholarship_id, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
        FROM application_records
        WHERE scholarship_id IS NOT NULL
        GROUP BY user_id, scholarship_id
        HAVING COUNT(*) > 1
    """)).fetchall()
    
    for row in dup_apps:
        add_finding(
            "duplicate_user_scholarship",
            f"application_user{row.user_id}_schol{row.scholarship_id}",
            "application_record",
            f"Duplicate application_record for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
            ["user_id", "scholarship_id"],
            "Delete duplicate rows, keep the most advanced state",
            0.95,
            "reversible_with_backup",
            False,
            "medium"
        )
        add_manifest_entry(
            f"application_user{row.user_id}_schol{row.scholarship_id}",
            "duplicate_user_scholarship",
            f"Duplicate application_record for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
            ["user_id", "scholarship_id"],
            "Delete duplicate rows, keep the most advanced state",
            0.95,
            "reversible_with_backup",
            False
        )

# ---- 3. Orphaned Foreign Key Relationships ----
print("\n=== Checking for orphaned foreign key relationships ===")

with engine.connect() as conn:
    # Orphaned saved_scholarships
    orphaned_saved = conn.execute(text("""
        SELECT ss.id, ss.user_id, ss.scholarship_id
        FROM saved_scholarships ss
        LEFT JOIN scholarships s ON ss.scholarship_id = s.id
        WHERE ss.scholarship_id IS NOT NULL AND s.id IS NULL
    """)).fetchall()
    
    for row in orphaned_saved:
        add_finding(
            "orphaned_fk",
            f"saved_scholarship:{row.id}",
            "saved_scholarship",
            f"Orphaned saved_scholarship ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
            ["scholarship_id"],
            "Set scholarship_id to NULL and preserve scholarship_title_snapshot, or delete if no snapshot",
            0.90,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"saved_scholarship:{row.id}",
            "orphaned_fk",
            f"Orphaned saved_scholarship ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
            ["scholarship_id"],
            "Set scholarship_id to NULL and preserve scholarship_title_snapshot, or delete if no snapshot",
            0.90,
            "reversible",
            False
        )

    # Orphaned application_records
    orphaned_apps = conn.execute(text("""
        SELECT ar.id, ar.user_id, ar.scholarship_id
        FROM application_records ar
        LEFT JOIN scholarships s ON ar.scholarship_id = s.id
        WHERE ar.scholarship_id IS NOT NULL AND s.id IS NULL
    """)).fetchall()
    
    for row in orphaned_apps:
        add_finding(
            "orphaned_fk",
            f"application_record:{row.id}",
            "application_record",
            f"Orphaned application_record ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
            ["scholarship_id"],
            "Set scholarship_id to NULL and preserve snapshot fields, or delete if no snapshot",
            0.90,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"application_record:{row.id}",
            "orphaned_fk",
            f"Orphaned application_record ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
            ["scholarship_id"],
            "Set scholarship_id to NULL and preserve snapshot fields, or delete if no snapshot",
            0.90,
            "reversible",
            False
        )

    # Orphaned professor links
    orphaned_links = conn.execute(text("""
        SELECT spl.id, spl.scholarship_id, spl.professor_id
        FROM scholarship_professor_links spl
        LEFT JOIN scholarships s ON spl.scholarship_id = s.id
        LEFT JOIN professor_profiles p ON spl.professor_id = p.id
        WHERE s.id IS NULL OR p.id IS NULL
    """)).fetchall()
    
    for row in orphaned_links:
        missing = []
        if row.scholarship_id:
            s_check = conn.execute(text("SELECT 1 FROM scholarships WHERE id=?"), (row.scholarship_id,)).fetchone()
            if not s_check:
                missing.append(f"scholarship_id={row.scholarship_id}")
        if row.professor_id:
            p_check = conn.execute(text("SELECT 1 FROM professor_profiles WHERE id=?"), (row.professor_id,)).fetchone()
            if not p_check:
                missing.append(f"professor_id={row.professor_id}")
        
        add_finding(
            "orphaned_fk",
            f"scholarship_professor_link:{row.id}",
            "scholarship_professor_link",
            f"Orphaned link ID {row.id}: missing {', '.join(missing)}",
            ["scholarship_id", "professor_id"],
            "Delete orphaned link rows",
            0.95,
            "reversible_with_backup",
            False,
            "high"
        )
        add_manifest_entry(
            f"scholarship_professor_link:{row.id}",
            "orphaned_fk",
            f"Orphaned link ID {row.id}: missing {', '.join(missing)}",
            ["scholarship_id", "professor_id"],
            "Delete orphaned link rows",
            0.95,
            "reversible_with_backup",
            False
        )

    # Orphaned professor availability
    orphaned_avail = conn.execute(text("""
        SELECT pa.id, pa.professor_id
        FROM professor_availability pa
        LEFT JOIN professor_profiles p ON pa.professor_id = p.id
        WHERE p.id IS NULL
    """)).fetchall()
    
    for row in orphaned_avail:
        add_finding(
            "orphaned_fk",
            f"professor_availability:{row.id}",
            "professor_availability",
            f"Orphaned availability ID {row.id}: professor_id={row.professor_id} does not exist",
            ["professor_id"],
            "Delete orphaned availability row",
            0.95,
            "reversible_with_backup",
            False,
            "high"
        )
        add_manifest_entry(
            f"professor_availability:{row.id}",
            "orphaned_fk",
            f"Orphaned availability ID {row.id}: professor_id={row.professor_id} does not exist",
            ["professor_id"],
            "Delete orphaned availability row",
            0.95,
            "reversible_with_backup",
            False
        )

    # Orphaned outreach records
    orphaned_outreach = conn.execute(text(""">
        SELECT por.id, por.user_id, por.scholarship_id, por.professor_id
        FROM professor_outreach_records por
        LEFT JOIN users u ON por.user_id = u.id
        LEFT JOIN scholarships s ON por.scholarship_id = s.id
        LEFT JOIN professor_profiles p ON por.professor_id = p.id
        WHERE u.id IS NULL OR (por.scholarship_id IS NOT NULL AND s.id IS NULL) OR p.id IS NULL
    """)).fetchall()
    
    for row in orphaned_outreach:
        missing = []
        u_check = conn.execute(text("SELECT 1 FROM users WHERE id=?"), (row.user_id,)).fetchone()
        if not u_check:
            missing.append(f"user_id={row.user_id}")
        if row.scholarship_id:
            s_check = conn.execute(text("SELECT 1 FROM scholarships WHERE id=?"), (row.scholarship_id,)).fetchone()
            if not s_check:
                missing.append(f"scholarship_id={row.scholarship_id}")
        p_check = conn.execute(text("SELECT 1 FROM professor_profiles WHERE id=?"), (row.professor_id,)).fetchone()
        if not p_check:
            missing.append(f"professor_id={row.professor_id}")
        
        if missing:
            add_finding(
                "orphaned_fk",
                f"professor_outreach:{row.id}",
                "professor_outreach_record",
                f"Orphaned outreach ID {row.id}: missing {', '.join(missing)}",
                ["user_id", "scholarship_id", "professor_id"],
                "Delete orphaned outreach row",
                0.95,
                "reversible_with_backup",
                False,
                "high"
            )
            add_manifest_entry(
                f"professor_outreach:{row.id}",
                "orphaned_fk",
                f"Orphaned outreach ID {row.id}: missing {', '.join(missing)}",
                ["user_id", "scholarship_id", "professor_id"],
                "Delete orphaned outreach row",
                0.95,
                "reversible_with_backup",
                False
            )

# ---- 4. Invalid or Inconsistent Status Values ----
print("\n=== Checking for invalid status values ===")

with engine.connect() as conn:
    # Scholarship status
    invalid_status = conn.execute(text("""
        SELECT id, status FROM scholarships
        WHERE status NOT IN ('open', 'closed', 'archived', 'upcoming', 'pending')
    """)).fetchall()
    
    for row in invalid_status:
        add_finding(
            "invalid_status",
            f"scholarship:{row.id}",
            "scholarship",
            f"Invalid scholarship status '{row.status}'",
            ["status"],
            "Correct to valid status based on deadline_date and is_archived",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "invalid_status",
            f"Invalid scholarship status '{row.status}'",
            ["status"],
            "Correct to valid status based on deadline_date and is_archived",
            0.85,
            "reversible",
            False
        )

    # Verification status
    invalid_verif = conn.execute(text("""
        SELECT id, verification_status FROM scholarships
        WHERE verification_status NOT IN ('active', 'pending', 'expired', 'failed', 'unverified', 'verified')
    """)).fetchall()
    
    for row in invalid_verif:
        add_finding(
            "invalid_status",
            f"scholarship_verif:{row.id}",
            "scholarship",
            f"Invalid verification_status '{row.verification_status}'",
            ["verification_status"],
            "Correct to valid verification status",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship_verif:{row.id}",
            "invalid_status",
            f"Invalid verification_status '{row.verification_status}'",
            ["verification_status"],
            "Correct to valid verification status",
            0.85,
            "reversible",
            False
        )

    # Image evaluation status
    invalid_img_eval = conn.execute(text("""
        SELECT id, image_evaluation_status FROM scholarships
        WHERE image_evaluation_status IS NOT NULL 
        AND image_evaluation_status NOT IN ('pending', 'approved', 'rejected', 'no_image_found', 'unusable', 'needs_review')
    """)).fetchall()
    
    for row in invalid_img_eval:
        add_finding(
            "invalid_status",
            f"scholarship_img_eval:{row.id}",
            "scholarship",
            f"Invalid image_evaluation_status '{row.image_evaluation_status}'",
            ["image_evaluation_status"],
            "Correct to valid image evaluation status",
            0.85,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship_img_eval:{row.id}",
            "invalid_status",
            f"Invalid image_evaluation_status '{row.image_evaluation_status}'",
            ["image_evaluation_status"],
            "Correct to valid image evaluation status",
            0.85,
            "reversible",
            False
        )

    # Application state
    invalid_app_state = conn.execute(text("""
        SELECT id, state FROM application_records
        WHERE state NOT IN ('saved', 'planning', 'in_progress', 'submitted', 'withdrawn')
    """)).fetchall()
    
    for row in invalid_app_state:
        add_finding(
            "invalid_status",
            f"application:{row.id}",
            "application_record",
            f"Invalid application state '{row.state}'",
            ["state"],
            "Correct to valid application state",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"application:{row.id}",
            "invalid_status",
            f"Invalid application state '{row.state}'",
            ["state"],
            "Correct to valid application state",
            0.85,
            "reversible",
            False
        )

    # Professor profile status
    invalid_prof_status = conn.execute(text("""
        SELECT id, profile_status FROM professor_profiles
        WHERE profile_status NOT IN ('active', 'retired', 'deceased', 'unverified', 'on_leave')
    """)).fetchall()
    
    for row in invalid_prof_status:
        add_finding(
            "invalid_status",
            f"professor:{row.id}",
            "professor_profile",
            f"Invalid professor profile_status '{row.profile_status}'",
            ["profile_status"],
            "Correct to valid profile status",
            0.85,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"professor:{row.id}",
            "invalid_status",
            f"Invalid professor profile_status '{row.profile_status}'",
            ["profile_status"],
            "Correct to valid profile status",
            0.85,
            "reversible",
            False
        )

    # Professor link verification status
    invalid_link_verif = conn.execute(text("""
        SELECT id, verification_status FROM scholarship_professor_links
        WHERE verification_status NOT IN ('verified', 'unverified', 'disputed', 'retracted')
    """)).fetchall()
    
    for row in invalid_link_verif:
        add_finding(
            "invalid_status",
            f"prof_link:{row.id}",
            "scholarship_professor_link",
            f"Invalid link verification_status '{row.verification_status}'",
            ["verification_status"],
            "Correct to valid verification status",
            0.85,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"prof_link:{row.id}",
            "invalid_status",
            f"Invalid link verification_status '{row.verification_status}'",
            ["verification_status"],
            "Correct to valid verification status",
            0.85,
            "reversible",
            False
        )

# ---- 5. Closed/Archived/Quarantined Records with Inconsistent State ----
print("\n=== Checking for inconsistent closed/archived state ===")

with engine.connect() as conn:
    # Archived but status != closed/archived
    inconsistent_archived = conn.execute(text("""
        SELECT id, status, is_archived, deadline_date
        FROM scholarships
        WHERE is_archived = 1 AND status NOT IN ('closed', 'archived')
    """)).fetchall()
    
    for row in inconsistent_archived:
        add_finding(
            "inconsistent_closed_state",
            f"scholarship:{row.id}",
            "scholarship",
            f"Scholarship is_archived=TRUE but status='{row.status}' (expected 'closed' or 'archived')",
            ["status", "is_archived"],
            "Update status to 'archived' or set is_archived=FALSE if incorrectly archived",
            0.90,
            "reversible",
            True,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "inconsistent_closed_state",
            f"Scholarship is_archived=TRUE but status='{row.status}' (expected 'closed' or 'archived')",
            ["status", "is_archived"],
            "Update status to 'archived' or set is_archived=FALSE if incorrectly archived",
            0.90,
            "reversible",
            True
        )

    # Status closed/archived but not is_archived
    inconsistent_status = conn.execute(text("""
        SELECT id, status, is_archived, deadline_date
        FROM scholarships
        WHERE status IN ('closed', 'archived') AND is_archived = 0
    """)).fetchall()
    
    for row in inconsistent_status:
        add_finding(
            "inconsistent_closed_state",
            f"scholarship:{row.id}",
            "scholarship",
            f"Scholarship status='{row.status}' but is_archived=FALSE",
            ["status", "is_archived"],
            "Set is_archived=TRUE and populate archived_at/archived_reason, or change status to 'open'",
            0.90,
            "reversible",
            True,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "inconsistent_closed_state",
            f"Scholarship status='{row.status}' but is_archived=FALSE",
            ["status", "is_archived"],
            "Set is_archived=TRUE and populate archived_at/archived_reason, or change status to 'open'",
            0.90,
            "reversible",
            True
        )

    # Deletion candidate with inconsistent state
    inconsistent_delete = conn.execute(text("""
        SELECT id, auto_delete_candidate_since, deletion_protected, is_archived, status, deadline_date
        FROM scholarships
        WHERE auto_delete_candidate_since IS NOT NULL
        AND (deletion_protected = 1 OR is_archived = 0 OR status NOT IN ('closed', 'archived'))
    """)).fetchall()
    
    for row in inconsistent_delete:
        issues = []
        if row.deletion_protected:
            issues.append("deletion_protected=TRUE")
        if not row.is_archived:
            issues.append("is_archived=FALSE")
        if row.status not in ('closed', 'archived'):
            issues.append(f"status='{row.status}'")
        
        add_finding(
            "inconsistent_closed_state",
            f"scholarship_delete:{row.id}",
            "scholarship",
            f"Auto-delete candidate since {row.auto_delete_candidate_since} but has inconsistent state: {', '.join(issues)}",
            ["auto_delete_candidate_since", "deletion_protected", "is_archived", "status"],
            "Review auto-delete eligibility; clear auto_delete_candidate_since if conditions not met",
            0.85,
            "reversible",
            True,
            "high"
        )
        add_manifest_entry(
            f"scholarship_delete:{row.id}",
            "inconsistent_closed_state",
            f"Auto-delete candidate since {row.auto_delete_candidate_since} but has inconsistent state: {', '.join(issues)}",
            ["auto_delete_candidate_since", "deletion_protected", "is_archived", "status"],
            "Review auto-delete eligibility; clear auto_delete_candidate_since if conditions not met",
            0.85,
            "reversible",
            True
        )

# ---- 6. Missing, Malformed, Contradictory Deadlines ----
print("\n=== Checking for deadline issues ===")

with engine.connect() as conn:
    # Missing deadline_date but has deadline_display
    missing_deadline_date = conn.execute(text("""
        SELECT id, deadline_display, deadline_date, deadline_precision
        FROM scholarships
        WHERE deadline_date IS NULL AND deadline_display IS NOT NULL AND deadline_display != ''
    """)).fetchall()
    
    for row in missing_deadline_date:
        add_finding(
            "malformed_deadline",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing deadline_date but has deadline_display='{row.deadline_display[:100]}' with precision='{row.deadline_precision}'",
            ["deadline_date", "deadline_display", "deadline_precision"],
            "Parse deadline_display to extract deadline_date where possible, or set deadline_precision='unknown'",
            0.70,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "malformed_deadline",
            f"Missing deadline_date but has deadline_display='{row.deadline_display[:100]}' with precision='{row.deadline_precision}'",
            ["deadline_date", "deadline_display", "deadline_precision"],
            "Parse deadline_display to extract deadline_date where possible, or set deadline_precision='unknown'",
            0.70,
            "reversible",
            False
        )

    # Contradictory: deadline_date in past but status open/upcoming
    contradictory_deadline = conn.execute(text("""
        SELECT id, deadline_date, status, deadline_precision
        FROM scholarships
        WHERE deadline_date IS NOT NULL 
        AND deadline_date < date('now')
        AND status IN ('open', 'upcoming')
        AND is_archived = 0
    """)).fetchall()
    
    for row in contradictory_deadline:
        add_finding(
            "malformed_deadline",
            f"scholarship:{row.id}",
            "scholarship",
            f"Deadline_date {row.deadline_date} is in the past but status='{row.status}' and not archived",
            ["deadline_date", "status", "is_archived"],
            "Update status to 'closed' or 'archived', or verify if deadline_date is incorrect",
            0.85,
            "reversible",
            True,
            "high"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "malformed_deadline",
            f"Deadline_date {row.deadline_date} is in the past but status='{row.status}' and not archived",
            ["deadline_date", "status", "is_archived"],
            "Update status to 'closed' or 'archived', or verify if deadline_date is incorrect",
            0.85,
            "reversible",
            True
        )

    # Invalid deadline_precision
    invalid_precision = conn.execute(text("""
        SELECT id, deadline_precision FROM scholarships
        WHERE deadline_precision NOT IN ('exact', 'day', 'month', 'approximate', 'rolling', 'varies', 'unknown', 'recurring')
    """)).fetchall()
    
    for row in invalid_precision:
        add_finding(
            "malformed_deadline",
            f"scholarship:{row.id}",
            "scholarship",
            f"Invalid deadline_precision '{row.deadline_precision}'",
            ["deadline_precision"],
            "Correct to valid deadline_precision value",
            0.90,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "malformed_deadline",
            f"Invalid deadline_precision '{row.deadline_precision}'",
            ["deadline_precision"],
            "Correct to valid deadline_precision value",
            0.90,
            "reversible",
            False
        )

    # Application deadline snapshot issues
    app_deadline_issues = conn.execute(text("""
        SELECT id, scholarship_deadline_date_snapshot, scholarship_deadline_text_snapshot, state
        FROM application_records
        WHERE scholarship_deadline_date_snapshot IS NOT NULL 
        AND scholarship_deadline_date_snapshot < date('now')
        AND state IN ('saved', 'planning', 'in_progress')
    """)).fetchall()
    
    for row in app_deadline_issues:
        add_finding(
            "malformed_deadline",
            f"application:{row.id}",
            "application_record",
            f"Application in state '{row.state}' but scholarship_deadline_date_snapshot {row.scholarship_deadline_date_snapshot} is in the past",
            ["scholarship_deadline_date_snapshot", "state"],
            "Review application state; may need to update to 'withdrawn' or 'submitted'",
            0.75,
            "reversible",
            True,
            "medium"
        )
        add_manifest_entry(
            f"application:{row.id}",
            "malformed_deadline",
            f"Application in state '{row.state}' but scholarship_deadline_date_snapshot {row.scholarship_deadline_date_snapshot} is in the past",
            ["scholarship_deadline_date_snapshot", "state"],
            "Review application state; may need to update to 'withdrawn' or 'submitted'",
            0.75,
            "reversible",
            True
        )

# ---- 7. Invalid Date Ranges ----
print("\n=== Checking for invalid date ranges ===")

with engine.connect() as conn:
    # Scholarship created_at > updated_at
    invalid_dates = conn.execute(text("""
        SELECT id, created_at, updated_at
        FROM scholarships
        WHERE created_at > updated_at
    """)).fetchall()
    
    for row in invalid_dates:
        add_finding(
            "invalid_date_range",
            f"scholarship:{row.id}",
            "scholarship",
            f"created_at ({row.created_at}) > updated_at ({row.updated_at})",
            ["created_at", "updated_at"],
            "Fix timestamps; typically set updated_at = created_at",
            0.90,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "invalid_date_range",
            f"created_at ({row.created_at}) > updated_at ({row.updated_at})",
            ["created_at", "updated_at"],
            "Fix timestamps; typically set updated_at = created_at",
            0.90,
            "reversible",
            False
        )

    # last_verified_at > next_verification_due
    verif_dates = conn.execute(text("""
        SELECT id, last_verified_at, next_verification_due
        FROM scholarships
        WHERE last_verified_at IS NOT NULL 
        AND next_verification_due IS NOT NULL
        AND last_verified_at > next_verification_due
    """)).fetchall()
    
    for row in verif_dates:
        add_finding(
            "invalid_date_range",
            f"scholarship:{row.id}",
            "scholarship",
            f"last_verified_at ({row.last_verified_at}) > next_verification_due ({row.next_verification_due})",
            ["last_verified_at", "next_verification_due"],
            "Correct verification dates; next_verification_due should be after last_verified_at",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "invalid_date_range",
            f"last_verified_at ({row.last_verified_at}) > next_verification_due ({row.next_verification_due})",
            ["last_verified_at", "next_verification_due"],
            "Correct verification dates; next_verification_due should be after last_verified_at",
            0.85,
            "reversible",
            False
        )

    # image_verified_at > image_evaluated_at
    img_dates = conn.execute(text("""
        SELECT id, image_verified_at, image_evaluated_at
        FROM scholarships
        WHERE image_verified_at IS NOT NULL 
        AND image_evaluated_at IS NOT NULL
        AND image_verified_at > image_evaluated_at
    """)).fetchall()
    
    for row in img_dates:
        add_finding(
            "invalid_date_range",
            f"scholarship:{row.id}",
            "scholarship",
            f"image_verified_at ({row.image_verified_at}) > image_evaluated_at ({row.image_evaluated_at})",
            ["image_verified_at", "image_evaluated_at"],
            "Correct image verification/evaluation dates",
            0.85,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "invalid_date_range",
            f"image_verified_at ({row.image_verified_at}) > image_evaluated_at ({row.image_evaluated_at})",
            ["image_verified_at", "image_evaluated_at"],
            "Correct image verification/evaluation dates",
            0.85,
            "reversible",
            False
        )

# ---- 8. Empty, Malformed, Inconsistent JSON/List Fields ----
print("\n=== Checking JSON/list fields ===")

with engine.connect() as conn:
    # Check JSON fields for scholarships
    json_fields = [
        "eligibility", "benefits", "coverage", "requirements", "documents",
        "application_method", "selection_notes", "departments", "eligible_fields",
        "eligible_programmes", "funding_details", "official_details", "applicant_utility",
        "programme_verification", "academic_provenance"
    ]
    
    for field in json_fields:
        # Empty arrays that should have content (for verified scholarships)
        empty_verified = conn.execute(text(f"""
            SELECT id, {field} FROM scholarships
            WHERE is_verified = 1 AND ({field} IS NULL OR {field} = '[]' OR {field} = '')
        """)).fetchall()
        
        for row in empty_verified:
            val = getattr(row, field)
            add_finding(
                "malformed_json",
                f"scholarship:{row.id}",
                "scholarship",
                f"Verified scholarship has empty/null {field}: '{val}'",
                [field],
                "Populate from official source or mark as intentionally empty in provenance",
                0.60,
                "reversible",
                False,
                "medium" if field in ["eligibility", "benefits", "coverage", "requirements"] else "low"
            )
            add_manifest_entry(
                f"scholarship:{row.id}",
                "malformed_json",
                f"Verified scholarship has empty/null {field}: '{val}'",
                [field],
                "Populate from official source or mark as intentionally empty in provenance",
                0.60,
                "reversible",
                False
            )

        # Malformed JSON (not valid JSON)
        malformed = conn.execute(text(f"""
            SELECT id, {field} FROM scholarships
            WHERE {field} IS NOT NULL AND {field} != '' AND {field} != '[]'
            AND json_valid({field}) = 0
        """)).fetchall()
        
        for row in malformed:
            val = getattr(row, field)
            add_finding(
                "malformed_json",
                f"scholarship:{row.id}",
                "scholarship",
                f"Malformed JSON in {field}: '{str(val)[:100]}'",
                [field],
                "Repair JSON or reset to empty array",
                0.95,
                "reversible_with_backup",
                False,
                "high"
            )
            add_manifest_entry(
                f"scholarship:{row.id}",
                "malformed_json",
                f"Malformed JSON in {field}: '{str(val)[:100]}'",
                [field],
                "Repair JSON or reset to empty array",
                0.95,
                "reversible_with_backup",
                False
            )

    # Check professor profile JSON fields
    prof_json_fields = ["research_areas", "research_keywords", "discovery_url_patterns"]
    for field in prof_json_fields:
        malformed = conn.execute(text(f"""
            SELECT id, {field} FROM professor_profiles
            WHERE {field} IS NOT NULL AND {field} != '' AND {field} != '[]'
            AND json_valid({field}) = 0
        """)).fetchall()
        
        for row in malformed:
            val = getattr(row, field)
            add_finding(
                "malformed_json",
                f"professor:{row.id}",
                "professor_profile",
                f"Malformed JSON in {field}: '{str(val)[:100]}'",
                [field],
                "Repair JSON or reset to empty array",
                0.95,
                "reversible_with_backup",
                False,
                "high"
            )
            add_manifest_entry(
                f"professor:{row.id}",
                "malformed_json",
                f"Malformed JSON in {field}: '{str(val)[:100]}'",
                [field],
                "Repair JSON or reset to empty array",
                0.95,
                "reversible_with_backup",
                False
            )

# ---- 9. Missing Source Provenance ----
print("\n=== Checking for missing source provenance ===")

with engine.connect() as conn:
    # Scholarships missing official_source_url
    missing_source_url = conn.execute(text("""
        SELECT id, title, official_source, official_source_url
        FROM scholarships
        WHERE official_source_url IS NULL OR official_source_url = ''
    """)).fetchall()
    
    for row in missing_source_url:
        add_finding(
            "missing_provenance",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing official_source_url (official_source='{row.official_source}')",
            ["official_source_url"],
            "Add official source URL from research or mark as unverifiable",
            0.80,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "missing_provenance",
            f"Missing official_source_url (official_source='{row.official_source}')",
            ["official_source_url"],
            "Add official source URL from research or mark as unverifiable",
            0.80,
            "reversible",
            False
        )

    # Verified scholarships missing official_source
    missing_source_name = conn.execute(text("""
        SELECT id, title, official_source, official_source_url
        FROM scholarships
        WHERE is_verified = 1 AND (official_source IS NULL OR official_source = '')
    """)).fetchall()
    
    for row in missing_source_name:
        add_finding(
            "missing_provenance",
            f"scholarship:{row.id}",
            "scholarship",
            f"Verified scholarship missing official_source (url='{row.official_source_url}')",
            ["official_source"],
            "Add official source name",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "missing_provenance",
            f"Verified scholarship missing official_source (url='{row.official_source_url}')",
            ["official_source"],
            "Add official source name",
            0.85,
            "reversible",
            False
        )

    # Missing verification provenance
    missing_verif_prov = conn.execute(text("""
        SELECT id, title, is_verified, verified_by, verification_notes, last_verified_at
        FROM scholarships
        WHERE is_verified = 1 AND (verified_by IS NULL OR verified_by = '')
    """)).fetchall()
    
    for row in missing_verif_prov:
        add_finding(
            "missing_provenance",
            f"scholarship_verif:{row.id}",
            "scholarship",
            f"Verified scholarship missing verified_by attribution",
            ["verified_by", "verification_notes"],
            "Add verification attribution and notes",
            0.75,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship_verif:{row.id}",
            "missing_provenance",
            f"Verified scholarship missing verified_by attribution",
            ["verified_by", "verification_notes"],
            "Add verification attribution and notes",
            0.75,
            "reversible",
            False
        )

    # Professor links missing evidence_source_url
    missing_link_evidence = conn.execute(text("""
        SELECT id, scholarship_id, professor_id, evidence_source_url
        FROM scholarship_professor_links
        WHERE evidence_source_url IS NULL OR evidence_source_url = ''
    """)).fetchall()
    
    for row in missing_link_evidence:
        add_finding(
            "missing_provenance",
            f"prof_link:{row.id}",
            "scholarship_professor_link",
            f"Professor link missing evidence_source_url",
            ["evidence_source_url", "evidence_source_type"],
            "Add evidence source URL or mark link as unverified",
            0.85,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"prof_link:{row.id}",
            "missing_provenance",
            f"Professor link missing evidence_source_url",
            ["evidence_source_url", "evidence_source_type"],
            "Add evidence source URL or mark link as unverified",
            0.85,
            "reversible",
            False
        )

# ---- 10. Stale Source Verification Metadata ----
print("\n=== Checking for stale verification metadata ===")

with engine.connect() as conn:
    # Scholarships not verified in > 1 year
    stale_verif = conn.execute(text("""
        SELECT id, title, last_verified_at, next_verification_due, is_verified, verification_status
        FROM scholarships
        WHERE is_verified = 1 
        AND last_verified_at IS NOT NULL
        AND last_verified_at < date('now', '-1 year')
    """)).fetchall()
    
    for row in stale_verif:
        add_finding(
            "stale_verification",
            f"scholarship:{row.id}",
            "scholarship",
            f"Scholarship last verified on {row.last_verified_at} (>1 year ago), verification_status='{row.verification_status}', next_due={row.next_verification_due}",
            ["last_verified_at", "next_verification_due", "verification_status"],
            "Schedule re-verification; update verification_status if expired",
            0.80,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "stale_verification",
            f"Scholarship last verified on {row.last_verified_at} (>1 year ago), verification_status='{row.verification_status}', next_due={row.next_verification_due}",
            ["last_verified_at", "next_verification_due", "verification_status"],
            "Schedule re-verification; update verification_status if expired",
            0.80,
            "reversible",
            False
        )

    # Professor profiles not verified in > 1 year
    stale_prof = conn.execute(text("""
        SELECT id, canonical_name, last_verified_at, next_verification_at, profile_status
        FROM professor_profiles
        WHERE last_verified_at IS NOT NULL
        AND last_verified_at < date('now', '-1 year')
        AND profile_status = 'active'
    """)).fetchall()
    
    for row in stale_prof:
        add_finding(
            "stale_verification",
            f"professor:{row.id}",
            "professor_profile",
            f"Professor last verified on {row.last_verified_at} (>1 year ago), status='{row.profile_status}', next_due={row.next_verification_at}",
            ["last_verified_at", "next_verification_at", "profile_status"],
            "Schedule re-verification; consider updating profile_status",
            0.80,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"professor:{row.id}",
            "stale_verification",
            f"Professor last verified on {row.last_verified_at} (>1 year ago), status='{row.profile_status}', next_due={row.next_verification_at}",
            ["last_verified_at", "next_verification_at", "profile_status"],
            "Schedule re-verification; consider updating profile_status",
            0.80,
            "reversible",
            False
        )

    # Source health records not updated recently
    stale_sources = conn.execute(text("""
        SELECT id, domain, health_status, updated_at
        FROM source_health
        WHERE updated_at < date('now', '-30 days')
        AND health_status NOT IN ('unknown', 'blocked')
    """)).fetchall()
    
    for row in stale_sources:
        add_finding(
            "stale_verification",
            f"source_health:{row.id}",
            "source_health",
            f"Source health for {row.domain} not updated since {row.updated_at} (health_status='{row.health_status}')",
            ["health_status", "updated_at", "reliability_score"],
            "Refresh source health check",
            0.70,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"source_health:{row.id}",
            "stale_verification",
            f"Source health for {row.domain} not updated since {row.updated_at} (health_status='{row.health_status}')",
            ["health_status", "updated_at", "reliability_score"],
            "Refresh source health check",
            0.70,
            "reversible",
            False
        )

# ---- 11. Broken or Inconsistent Relationships ----
print("\n=== Checking for broken relationships ===")

with engine.connect() as conn:
    # Professor links with inconsistent verification_status vs evidence
    inconsistent_link_verif = conn.execute(text("""
        SELECT spl.id, spl.verification_status, spl.evidence_source_type, spl.evidence_quote_or_summary,
               spl.verified_at, se.verification_status as evidence_verif
        FROM scholarship_professor_links spl
        LEFT JOIN supervisor_source_evidence se ON se.link_id = spl.id
        WHERE spl.verification_status = 'verified' 
        AND (spl.evidence_source_type NOT IN ('official_institution', 'official_government', 'official_scholarship')
             OR spl.evidence_quote_or_summary IS NULL OR spl.evidence_quote_or_summary = '')
    """)).fetchall()
    
    for row in inconsistent_link_verif:
        add_finding(
            "broken_relationship",
            f"prof_link:{row.id}",
            "scholarship_professor_link",
            f"Link marked 'verified' but evidence_source_type='{row.evidence_source_type}' (not authoritative) or missing evidence_quote",
            ["verification_status", "evidence_source_type", "evidence_quote_or_summary"],
            "Downgrade verification_status to 'unverified' or add authoritative evidence",
            0.85,
            "reversible",
            True,
            "high"
        )
        add_manifest_entry(
            f"prof_link:{row.id}",
            "broken_relationship",
            f"Link marked 'verified' but evidence_source_type='{row.evidence_source_type}' (not authoritative) or missing evidence_quote",
            ["verification_status", "evidence_source_type", "evidence_quote_or_summary"],
            "Downgrade verification_status to 'unverified' or add authoritative evidence",
            0.85,
            "reversible",
            True
        )

    # Scholarship coverage with verified_supervisor_count > 0 but no links
    coverage_mismatch = conn.execute(text("""
        SELECT ssc.id, ssc.scholarship_id, ssc.verified_supervisor_count
        FROM scholarship_supervisor_coverage ssc
        LEFT JOIN scholarship_professor_links spl ON spl.scholarship_id = ssc.scholarship_id
        WHERE ssc.verified_supervisor_count > 0
        AND spl.id IS NULL
    """)).fetchall()
    
    for row in coverage_mismatch:
        add_finding(
            "broken_relationship",
            f"supervisor_coverage:{row.id}",
            "scholarship_supervisor_coverage",
            f"Coverage shows verified_supervisor_count={row.verified_supervisor_count} but no professor links exist",
            ["verified_supervisor_count"],
            "Recalculate verified_supervisor_count from actual links, or add missing links",
            0.90,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"supervisor_coverage:{row.id}",
            "broken_relationship",
            f"Coverage shows verified_supervisor_count={row.verified_supervisor_count} but no professor links exist",
            ["verified_supervisor_count"],
            "Recalculate verified_supervisor_count from actual links, or add missing links",
            0.90,
            "reversible",
            False
        )

# ---- 12. Invalid URLs and Unusable Source References ----
print("\n=== Checking for invalid URLs ===")

import re
URL_PATTERN = re.compile(r'^https?://[^\s/$.?#].[^\s]*$')

with engine.connect() as conn:
    # Check scholarship URLs
    url_fields = [
        ("official_source_url", "scholarship"),
        ("official_updates_url", "scholarship"),
        ("catalogue_url", "scholarship"),
        ("application_link", "scholarship"),
        ("image_url", "scholarship"),
        ("image_source_url", "scholarship"),
    ]
    
    for field, table in url_fields:
        rows = conn.execute(text(f"SELECT id, {field} FROM {table}s WHERE {field} IS NOT NULL AND {field} != ''")).fetchall()
        for row in rows:
            val = getattr(row, field)
            if not URL_PATTERN.match(val):
                add_finding(
                    "invalid_url",
                    f"{table}:{row.id}",
                    table,
                    f"Invalid URL in {field}: '{val[:100]}'",
                    [field],
                    "Correct or remove invalid URL",
                    0.85,
                    "reversible",
                    False,
                    "medium" if field in ["official_source_url", "application_link"] else "low"
                )
                add_manifest_entry(
                    f"{table}:{row.id}",
                    "invalid_url",
                    f"Invalid URL in {field}: '{val[:100]}'",
                    [field],
                    "Correct or remove invalid URL",
                    0.85,
                    "reversible",
                    False
                )

    # Check professor profile URLs
    prof_url_fields = ["official_profile_url", "lab_url", "personal_academic_url"]
    for field in prof_url_fields:
        rows = conn.execute(text(f"SELECT id, {field} FROM professor_profiles WHERE {field} IS NOT NULL AND {field} != ''")).fetchall()
        for row in rows:
            val = getattr(row, field)
            if not URL_PATTERN.match(val):
                add_finding(
                    "invalid_url",
                    f"professor:{row.id}",
                    "professor_profile",
                    f"Invalid URL in {field}: '{val[:100]}'",
                    [field],
                    "Correct or remove invalid URL",
                    0.85,
                    "reversible",
                    False,
                    "medium" if field == "official_profile_url" else "low"
                )
                add_manifest_entry(
                    f"professor:{row.id}",
                    "invalid_url",
                    f"Invalid URL in {field}: '{val[:100]}'",
                    [field],
                    "Correct or remove invalid URL",
                    0.85,
                    "reversible",
                    False
                )

    # Check evidence URLs
    rows = conn.execute(text("SELECT id, source_url FROM supervisor_source_evidence WHERE source_url IS NOT NULL AND source_url != ''")).fetchall()
    for row in rows:
        if not URL_PATTERN.match(row.source_url):
            add_finding(
                "invalid_url",
                f"supervisor_evidence:{row.id}",
                "supervisor_source_evidence",
                f"Invalid evidence source_url: '{row.source_url[:100]}'",
                ["source_url"],
                "Correct or remove invalid URL",
                0.90,
                "reversible",
                False,
                "high"
            )
            add_manifest_entry(
                f"supervisor_evidence:{row.id}",
                "invalid_url",
                f"Invalid evidence source_url: '{row.source_url[:100]}'",
                ["source_url"],
                "Correct or remove invalid URL",
                0.90,
                "reversible",
                False
            )

# ---- 13. Records with Data Conflicts Between Authoritative and Derived Fields ----
print("\n=== Checking for field conflicts ===")

with engine.connect() as conn:
    # funding vs funding_amount/currency/period conflict
    funding_conflicts = conn.execute(text("""
        SELECT id, title, funding, funding_amount, funding_currency, funding_period, fully_funded
        FROM scholarships
        WHERE funding IS NOT NULL AND funding != ''
        AND funding_amount IS NOT NULL
    """)).fetchall()
    
    for row in funding_conflicts:
        # Simple heuristic: if funding says "Full" but fully_funded is False/None, or vice versa
        funding_lower = row.funding.lower()
        if ("full" in funding_lower or "fully" in funding_lower) and row.fully_funded != True:
            add_finding(
                "field_conflict",
                f"scholarship:{row.id}",
                "scholarship",
                f"Funding label '{row.funding}' suggests fully funded but fully_funded={row.fully_funded}",
                ["funding", "fully_funded", "funding_amount", "funding_currency"],
                "Review and align funding label with structured funding fields",
                0.70,
                "reversible",
                True,
                "medium"
            )
            add_manifest_entry(
                f"scholarship:{row.id}",
                "field_conflict",
                f"Funding label '{row.funding}' suggests fully funded but fully_funded={row.fully_funded}",
                ["funding", "fully_funded", "funding_amount", "funding_currency"],
                "Review and align funding label with structured funding fields",
                0.70,
                "reversible",
                True
            )
        elif ("partial" in funding_lower or "stipend" in funding_lower) and row.fully_funded == True:
            add_finding(
                "field_conflict",
                f"scholarship:{row.id}",
                "scholarship",
                f"Funding label '{row.funding}' suggests partial but fully_funded={row.fully_funded}",
                ["funding", "fully_funded", "funding_amount", "funding_currency"],
                "Review and align funding label with structured funding fields",
                0.70,
                "reversible",
                True,
                "medium"
            )
            add_manifest_entry(
                f"scholarship:{row.id}",
                "field_conflict",
                f"Funding label '{row.funding}' suggests partial but fully_funded={row.fully_funded}",
                ["funding", "fully_funded", "funding_amount", "funding_currency"],
                "Review and align funding label with structured funding fields",
                0.70,
                "reversible",
                True
            )

    # deadline_display vs deadline_date conflict
    deadline_conflicts = conn.execute(text("""
        SELECT id, deadline_display, deadline_date, deadline_precision
        FROM scholarships
        WHERE deadline_display IS NOT NULL AND deadline_display != ''
        AND deadline_date IS NOT NULL
    """)).fetchall()
    
    for row in deadline_conflicts:
        # Check if deadline_display contains a date that contradicts deadline_date
        # This is a simple check - in practice would need more sophisticated parsing
        if row.deadline_precision == "exact" and "202" in row.deadline_display:
            # Could do more detailed parsing here
            pass

    # Image fields conflict: image_url but no image_kind
    img_conflicts = conn.execute(text("""
        SELECT id, image_url, image_kind, image_source_type, image_evaluation_status
        FROM scholarships
        WHERE image_url IS NOT NULL AND image_url != ''
        AND (image_kind IS NULL OR image_kind = '')
    """)).fetchall()
    
    for row in img_conflicts:
        add_finding(
            "field_conflict",
            f"scholarship:{row.id}",
            "scholarship",
            f"Has image_url but missing image_kind",
            ["image_url", "image_kind", "image_source_type"],
            "Add image_kind classification",
            0.80,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "field_conflict",
            f"Has image_url but missing image_kind",
            ["image_url", "image_kind", "image_source_type"],
            "Add image_kind classification",
            0.80,
            "reversible",
            False
        )

# ---- 14. Unexpected NULL Values and Legacy Schema Residue ----
print("\n=== Checking for unexpected NULLs and legacy residue ===")

with engine.connect() as conn:
    # Verified scholarships with NULL is_verified (should be False default)
    null_verified = conn.execute(text("""
        SELECT id FROM scholarships WHERE is_verified IS NULL
    """)).fetchall()
    
    for row in null_verified:
        add_finding(
            "unexpected_null",
            f"scholarship:{row.id}",
            "scholarship",
            f"is_verified is NULL (should be FALSE default)",
            ["is_verified"],
            "Set is_verified = FALSE",
            0.95,
            "reversible",
            False,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "unexpected_null",
            f"is_verified is NULL (should be FALSE default)",
            ["is_verified"],
            "Set is_verified = FALSE",
            0.95,
            "reversible",
            False
        )

    # Scholarships with NULL status (should have default)
    null_status = conn.execute(text("""
        SELECT id FROM scholarships WHERE status IS NULL
    """)).fetchall()
    
    for row in null_status:
        add_finding(
            "unexpected_null",
            f"scholarship:{row.id}",
            "scholarship",
            f"status is NULL (should have default 'open')",
            ["status"],
            "Set status = 'open'",
            0.95,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "unexpected_null",
            f"status is NULL (should have default 'open')",
            ["status"],
            "Set status = 'open'",
            0.95,
            "reversible",
            False
        )

    # Check for legacy_id on non-master records
    legacy_residue = conn.execute(text("""
        SELECT id, legacy_id, title
        FROM scholarships
        WHERE legacy_id IS NOT NULL
        AND id NOT IN (1, 2, 3)  -- Known master IDs
    """)).fetchall()
    
    for row in legacy_residue:
        add_finding(
            "unexpected_null",
            f"scholarship:{row.id}",
            "scholarship",
            f"Non-master scholarship has legacy_id={row.legacy_id} (possible legacy residue)",
            ["legacy_id"],
            "Verify if legacy_id is correct; clear if not from master snapshot",
            0.60,
            "reversible",
            True,
            "low"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "unexpected_null",
            f"Non-master scholarship has legacy_id={row.legacy_id} (possible legacy residue)",
            ["legacy_id"],
            "Verify if legacy_id is correct; clear if not from master snapshot",
            0.60,
            "reversible",
            True
        )

# ---- 15. Quality Issues Affecting Eligibility, Matching, Filtering, Public Display ----
print("\n=== Checking for quality issues affecting core functions ===")

with engine.connect() as conn:
    # Missing country (affects filtering)
    missing_country = conn.execute(text("""
        SELECT id, title FROM scholarships WHERE country IS NULL OR country = ''
    """)).fetchall()
    
    for row in missing_country:
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing country - affects geographic filtering and matching",
            ["country"],
            "Add country from official source",
            0.90,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Missing country - affects geographic filtering and matching",
            ["country"],
            "Add country from official source",
            0.90,
            "reversible",
            False
        )

    # Missing degree (affects matching)
    missing_degree = conn.execute(text("""
        SELECT id, title FROM scholarships WHERE degree IS NULL OR degree = ''
    """)).fetchall()
    
    for row in missing_degree:
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing degree - affects degree-level matching",
            ["degree"],
            "Add degree from official source",
            0.90,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Missing degree - affects degree-level matching",
            ["degree"],
            "Add degree from official source",
            0.90,
            "reversible",
            False
        )

    # Missing funding (affects display/filtering)
    missing_funding = conn.execute(text("""
        SELECT id, title FROM scholarships WHERE funding IS NULL OR funding = ''
    """)).fetchall()
    
    for row in missing_funding:
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing funding label - affects public display and filtering",
            ["funding"],
            "Add funding label from official source",
            0.85,
            "reversible",
            False,
            "medium"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Missing funding label - affects public display and filtering",
            ["funding"],
            "Add funding label from official source",
            0.85,
            "reversible",
            False
        )

    # Missing title (critical)
    missing_title = conn.execute(text("""
        SELECT id FROM scholarships WHERE title IS NULL OR title = ''
    """)).fetchall()
    
    for row in missing_title:
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Missing title - critical for all display and matching",
            ["title"],
            "Add title from official source or delete record",
            0.95,
            "reversible_with_backup",
            True,
            "critical"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Missing title - critical for all display and matching",
            ["title"],
            "Add title from official source or delete record",
            0.95,
            "reversible_with_backup",
            True
        )

    # Empty eligibility on verified scholarships (affects matching)
    empty_eligibility = conn.execute(text("""
        SELECT id, title FROM scholarships 
        WHERE is_verified = 1 AND (eligibility IS NULL OR eligibility = '[]' OR eligibility = '')
    """)).fetchall()
    
    for row in empty_eligibility:
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Verified scholarship has empty eligibility - affects matching algorithm",
            ["eligibility", "eligibility_summary"],
            "Populate eligibility from official source",
            0.80,
            "reversible",
            False,
            "high"
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Verified scholarship has empty eligibility - affects matching algorithm",
            ["eligibility", "eligibility_summary"],
            "Populate eligibility from official source",
            0.80,
            "reversible",
            False
        )

    # Verified scholarships without image (affects public display but NOT validity per mandate)
    no_image = conn.execute(text("""
        SELECT id, title, is_verified, image_url, image_evaluation_status
        FROM scholarships
        WHERE is_verified = 1 AND (image_url IS NULL OR image_url = '')
    """)).fetchall()
    
    for row in no_image:
        # Per mandate: Do NOT treat missing image as proof of invalid scholarship
        # Do NOT automatically hide public scholarships due to missing image
        add_finding(
            "quality_affecting",
            f"scholarship:{row.id}",
            "scholarship",
            f"Verified scholarship has no image (image_evaluation_status={row.image_evaluation_status}) - affects display but NOT validity per mandate",
            ["image_url", "image_kind", "image_evaluation_status"],
            "Per mandate: do NOT hide scholarship; attempt to find official image; set image_evaluation_status='no_image_found' if none exists",
            0.70,
            "reversible",
            False,
            "low"  # Low because mandate says not to hide
        )
        add_manifest_entry(
            f"scholarship:{row.id}",
            "quality_affecting",
            f"Verified scholarship has no image (image_evaluation_status={row.image_evaluation_status}) - affects display but NOT validity per mandate",
            ["image_url", "image_kind", "image_evaluation_status"],
            "Per mandate: do NOT hide scholarship; attempt to find official image; set image_evaluation_status='no_image_found' if none exists",
            0.70,
            "reversible",
            False
        )

# ============================================================
# COMPUTE FINAL METRICS
# ============================================================

with engine.connect() as conn:
    metrics["total_scholarships"] = conn.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()
    metrics["total_users"] = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
    metrics["total_saved_scholarships"] = conn.execute(text("SELECT COUNT(*) FROM saved_scholarships")).scalar()
    metrics["total_applications"] = conn.execute(text("SELECT COUNT(*) FROM application_records")).scalar()
    metrics["total_professor_profiles"] = conn.execute(text("SELECT COUNT(*) FROM professor_profiles")).scalar()
    metrics["total_professor_links"] = conn.execute(text("SELECT COUNT(*) FROM scholarship_professor_links")).scalar()
    metrics["total_supervisor_coverage"] = conn.execute(text("SELECT COUNT(*) FROM scholarship_supervisor_coverage")).scalar()
    metrics["total_source_evidence"] = conn.execute(text("SELECT COUNT(*) FROM supervisor_source_evidence")).scalar()
    metrics["total_official_contacts"] = conn.execute(text("SELECT COUNT(*) FROM official_contacts")).scalar()
    
    # Records with issues (unique record identifiers)
    affected_records = set()
    for f in audit_findings:
        affected_records.add(f["record_identifier"])
    metrics["records_with_issues"] = len(affected_records)
    
    # Convert defaultdicts to regular dicts
    metrics["issues_by_category"] = dict(metrics["issues_by_category"])
    metrics["issues_by_severity"] = dict(metrics["issues_by_severity"])

# ============================================================
# GENERATE OUTPUT FILES
# ============================================================

output_dir = Path(__file__).resolve().parent

# 1. data-quality-audit.md
audit_md = f"""# Data Quality Audit Report

**Generated:** {datetime.now().isoformat()}
**Database:** Disposable SQLite ({DB_PATH})
**Schema Version:** ScholarZone v14

## Executive Summary

- **Total Scholarships:** {metrics['total_scholarships']}
- **Total Users:** {metrics['total_users']}
- **Total Saved Scholarships:** {metrics['total_saved_scholarships']}
- **Total Applications:** {metrics['total_applications']}
- **Total Professor Profiles:** {metrics['total_professor_profiles']}
- **Total Professor Links:** {metrics['total_professor_links']}
- **Total Issues Found:** {len(audit_findings)}
- **Unique Records Affected:** {metrics['records_with_issues']}

## Issues by Category

| Category | Count |
|----------|-------|
"""

for cat, count in sorted(metrics["issues_by_category"].items(), key=lambda x: -x[1]):
    audit_md += f"| {cat} | {count} |\n"

audit_md += f"""

## Issues by Severity

| Severity | Count |
|----------|-------|
"""

for sev, count in sorted(metrics["issues_by_severity"].items(), key=lambda x: -x[1]):
    audit_md += f"| {sev} | {count} |\n"

audit_md += """

## Detailed Findings

"""

for finding in audit_findings:
    audit_md += f"""### {finding['category'].replace('_', ' ').title()} - {finding['record_identifier']}

- **Record Type:** {finding['record_type']}
- **Severity:** {finding['severity']}
- **Confidence:** {finding['confidence']:.0%}
- **Reversibility:** {finding['reversibility']}
- **Owner Approval Required:** {'Yes' if finding['owner_approval_required'] else 'No'}

**Evidence:** {finding['evidence']}

**Affected Fields:** {', '.join(finding['affected_fields'])}

**Proposed Action:** {finding['proposed_action']}

---

"""

# 2. data-remediation-manifest.json
manifest_json = {
    "generated_at": datetime.now().isoformat(),
    "database": "disposable_sqlite",
    "total_entries": len(remediation_manifest),
    "entries": remediation_manifest
}

# 3. data-integrity-metrics.json
metrics_json = {
    "generated_at": datetime.now().isoformat(),
    "database": "disposable_sqlite",
    "metrics": metrics
}

# Write files
with open(output_dir / "data-quality-audit.md", "w") as f:
    f.write(audit_md)

with open(output_dir / "data-remediation-manifest.json", "w") as f:
    json.dump(manifest_json, f, indent=2, default=str)

with open(output_dir / "data-integrity-metrics.json", "w") as f:
    json.dump(metrics_json, f, indent=2, default=str)

print(f"\n=== AUDIT COMPLETE ===")
print(f"Total findings: {len(audit_findings)}")
print(f"Manifest entries: {len(remediation_manifest)}")
print(f"Metrics computed: {len(metrics)} categories")
print(f"\nOutput files:")
print(f"  - {output_dir / 'data-quality-audit.md'}")
print(f"  - {output_dir / 'data-remediation-manifest.json'}")
print(f"  - {output_dir / 'data-integrity-metrics.json'}")

session.close()
engine.dispose()