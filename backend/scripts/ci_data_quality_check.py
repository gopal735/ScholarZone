#!/usr/bin/env python3
"""
CI Data Quality Gate: fails on any HIGH severity data quality finding.

This script reuses the audit logic from audit_data_quality.py but runs against
a real database (via SCHOLARZONE_DATABASE_URL) and exits non-zero on any
HIGH or CRITICAL severity finding.

Usage:
    SCHOLARZONE_DATABASE_URL=... python -m backend.scripts.ci_data_quality_check
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import create_engine, text, func, select
from sqlalchemy.orm import Session

# Import models
from app.models import Base
import app.models_supervisor  # noqa: F401,F403 - registers supervisor tables
from app.models import (
    Scholarship, User, SavedScholarship, ApplicationRecord,
    ProfessorProfile, ScholarshipProfessorLink, ProfessorAvailability,
    ProfessorOutreachRecord, ScholarshipSupervisorCoverage,
    SupervisorSourceEvidence, OfficialContact
)

# Valid value sets (mirrored from audit_data_quality.py)
VALID_SCHOLARSHIP_STATUSES = {"open", "closed", "archived", "upcoming", "pending"}
VALID_VERIFICATION_STATUSES = {"active", "pending", "expired", "failed", "unverified", "verified", "needs_review", "quarantined"}
VALID_IMAGE_EVALUATION_STATUSES = {"pending", "approved", "rejected", "no_image_found", "unusable", "needs_review"}
VALID_DEADLINE_PRECISIONS = {"exact", "day", "month", "approximate", "rolling", "varies", "unknown", "recurring"}
VALID_APPLICATION_STATES = {"saved", "planning", "in_progress", "submitted", "withdrawn"}
VALID_PROFESSOR_STATUSES = {"active", "retired", "deceased", "unverified", "on_leave"}
VALID_LINK_VERIFICATION_STATUSES = {"verified", "unverified", "disputed", "retracted"}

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

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


class CIDataQualityCheck:
    """Runs data quality checks and exits non-zero on HIGH/CRITICAL findings."""

    def __init__(self, engine):
        self.engine = engine
        self.findings = []
        self.high_or_critical_count = 0

    def add_finding(self, category: str, record_id: str, record_type: str, evidence: str,
                    affected_fields: list, proposed_action: str, confidence: float,
                    reversibility: str, owner_approval: bool, severity: str = "medium"):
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
        self.findings.append(finding)
        if SEVERITY_ORDER.get(severity, 1) >= SEVERITY_ORDER["high"]:
            self.high_or_critical_count += 1
            print(f"[FAIL] {severity.upper()}: {category} - {record_id} - {evidence}", file=sys.stderr)
        else:
            print(f"[WARN] {severity.upper()}: {category} - {record_id} - {evidence}")

    def run_all_checks(self):
        with self.engine.connect() as conn:
            self._check_duplicate_scholarships(conn)
            self._check_duplicate_user_scholarships(conn)
            self._check_orphaned_fks(conn)
            self._check_invalid_statuses(conn)
            self._check_inconsistent_closed_state(conn)
            self._check_malformed_deadlines(conn)
            self._check_invalid_date_ranges(conn)
            self._check_malformed_json(conn)
            self._check_missing_provenance(conn)
            self._check_stale_verification(conn)
            self._check_broken_relationships(conn)
            self._check_invalid_urls(conn)
            self._check_field_conflicts(conn)
            self._check_unexpected_nulls(conn)
            self._check_quality_affecting(conn)

    # --- Check implementations ---

    def _check_duplicate_scholarships(self, conn):
        # Duplicate official_source_url
        dup_urls = conn.execute(text("""
            SELECT official_source_url, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
            FROM scholarships
            WHERE official_source_url IS NOT NULL
            GROUP BY official_source_url
            HAVING COUNT(*) > 1
        """)).fetchall()
        for row in dup_urls:
            self.add_finding(
                "duplicate_scholarship", f"scholarship_url:{row.official_source_url}", "scholarship",
                f"Duplicate official_source_url '{row.official_source_url}' found on {row.cnt} records (IDs: {row.ids})",
                ["official_source_url"],
                "Merge records, keeping the most complete/verified one; delete duplicates",
                0.95, "reversible_with_backup", True, "high"
            )

        # Duplicate legacy_id
        dup_legacy = conn.execute(text("""
            SELECT legacy_id, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
            FROM scholarships
            WHERE legacy_id IS NOT NULL
            GROUP BY legacy_id
            HAVING COUNT(*) > 1
        """)).fetchall()
        for row in dup_legacy:
            self.add_finding(
                "duplicate_scholarship", f"scholarship_legacy:{row.legacy_id}", "scholarship",
                f"Duplicate legacy_id '{row.legacy_id}' found on {row.cnt} records (IDs: {row.ids})",
                ["legacy_id"],
                "Investigate and resolve legacy_id collision; likely data import issue",
                0.90, "reversible_with_backup", True, "high"
            )

    def _check_duplicate_user_scholarships(self, conn):
        # Saved scholarships duplicates
        dup_saved = conn.execute(text("""
            SELECT user_id, scholarship_id, COUNT(*) as cnt, GROUP_CONCAT(id) as ids
            FROM saved_scholarships
            WHERE scholarship_id IS NOT NULL
            GROUP BY user_id, scholarship_id
            HAVING COUNT(*) > 1
        """)).fetchall()
        for row in dup_saved:
            self.add_finding(
                "duplicate_user_scholarship", f"saved_scholarship_user{row.user_id}_schol{row.scholarship_id}",
                "saved_scholarship",
                f"Duplicate saved_scholarship for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
                ["user_id", "scholarship_id"],
                "Delete duplicate rows, keep the earliest created_at",
                0.95, "reversible_with_backup", False, "medium"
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
            self.add_finding(
                "duplicate_user_scholarship", f"application_user{row.user_id}_schol{row.scholarship_id}",
                "application_record",
                f"Duplicate application_record for user_id={row.user_id}, scholarship_id={row.scholarship_id} (count: {row.cnt}, IDs: {row.ids})",
                ["user_id", "scholarship_id"],
                "Delete duplicate rows, keep the most advanced state",
                0.95, "reversible_with_backup", False, "medium"
            )

    def _check_orphaned_fks(self, conn):
        # Orphaned saved_scholarships
        orphaned_saved = conn.execute(text("""
            SELECT ss.id, ss.user_id, ss.scholarship_id
            FROM saved_scholarships ss
            LEFT JOIN scholarships s ON ss.scholarship_id = s.id
            WHERE ss.scholarship_id IS NOT NULL AND s.id IS NULL
        """)).fetchall()
        for row in orphaned_saved:
            self.add_finding(
                "orphaned_fk", f"saved_scholarship:{row.id}", "saved_scholarship",
                f"Orphaned saved_scholarship ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
                ["scholarship_id"],
                "Set scholarship_id to NULL and preserve scholarship_title_snapshot, or delete if no snapshot",
                0.90, "reversible", False, "high"
            )

        # Orphaned application_records
        orphaned_apps = conn.execute(text("""
            SELECT ar.id, ar.user_id, ar.scholarship_id
            FROM application_records ar
            LEFT JOIN scholarships s ON ar.scholarship_id = s.id
            WHERE ar.scholarship_id IS NOT NULL AND s.id IS NULL
        """)).fetchall()
        for row in orphaned_apps:
            self.add_finding(
                "orphaned_fk", f"application_record:{row.id}", "application_record",
                f"Orphaned application_record ID {row.id}: scholarship_id={row.scholarship_id} does not exist",
                ["scholarship_id"],
                "Set scholarship_id to NULL and preserve snapshot fields, or delete if no snapshot",
                0.90, "reversible", False, "high"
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
            self.add_finding(
                "orphaned_fk", f"scholarship_professor_link:{row.id}", "scholarship_professor_link",
                f"Orphaned link ID {row.id}: missing {', '.join(missing)}",
                ["scholarship_id", "professor_id"],
                "Delete orphaned link rows",
                0.95, "reversible_with_backup", False, "high"
            )

        # Orphaned professor availability
        orphaned_avail = conn.execute(text("""
            SELECT pa.id, pa.professor_id
            FROM professor_availability pa
            LEFT JOIN professor_profiles p ON pa.professor_id = p.id
            WHERE p.id IS NULL
        """)).fetchall()
        for row in orphaned_avail:
            self.add_finding(
                "orphaned_fk", f"professor_availability:{row.id}", "professor_availability",
                f"Orphaned availability ID {row.id}: professor_id={row.professor_id} does not exist",
                ["professor_id"],
                "Delete orphaned availability row",
                0.95, "reversible_with_backup", False, "high"
            )

        # Orphaned outreach records
        orphaned_outreach = conn.execute(text("""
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
                self.add_finding(
                    "orphaned_fk", f"professor_outreach:{row.id}", "professor_outreach_record",
                    f"Orphaned outreach ID {row.id}: missing {', '.join(missing)}",
                    ["user_id", "scholarship_id", "professor_id"],
                    "Delete orphaned outreach row",
                    0.95, "reversible_with_backup", False, "high"
                )

    def _check_invalid_statuses(self, conn):
        # Scholarship status
        invalid_status = conn.execute(text("""
            SELECT id, status FROM scholarships
            WHERE status NOT IN ('open', 'closed', 'archived', 'upcoming', 'pending')
        """)).fetchall()
        for row in invalid_status:
            self.add_finding(
                "invalid_status", f"scholarship:{row.id}", "scholarship",
                f"Invalid scholarship status '{row.status}'",
                ["status"], "Correct to valid status based on deadline_date and is_archived",
                0.85, "reversible", False, "medium"
            )

        # Verification status
        invalid_verif = conn.execute(text("""
            SELECT id, verification_status FROM scholarships
            WHERE verification_status NOT IN ('active', 'pending', 'expired', 'failed', 'unverified', 'verified', 'needs_review', 'quarantined')
        """)).fetchall()
        for row in invalid_verif:
            self.add_finding(
                "invalid_status", f"scholarship_verif:{row.id}", "scholarship",
                f"Invalid verification_status '{row.verification_status}'",
                ["verification_status"], "Correct to valid verification status",
                0.85, "reversible", False, "medium"
            )

        # Image evaluation status
        invalid_img_eval = conn.execute(text("""
            SELECT id, image_evaluation_status FROM scholarships
            WHERE image_evaluation_status IS NOT NULL
            AND image_evaluation_status NOT IN ('pending', 'approved', 'rejected', 'no_image_found', 'unusable', 'needs_review')
        """)).fetchall()
        for row in invalid_img_eval:
            self.add_finding(
                "invalid_status", f"scholarship_img_eval:{row.id}", "scholarship",
                f"Invalid image_evaluation_status '{row.image_evaluation_status}'",
                ["image_evaluation_status"], "Correct to valid image evaluation status",
                0.85, "reversible", False, "low"
            )

        # Application state
        invalid_app_state = conn.execute(text("""
            SELECT id, state FROM application_records
            WHERE state NOT IN ('saved', 'planning', 'in_progress', 'submitted', 'withdrawn')
        """)).fetchall()
        for row in invalid_app_state:
            self.add_finding(
                "invalid_status", f"application:{row.id}", "application_record",
                f"Invalid application state '{row.state}'",
                ["state"], "Correct to valid application state",
                0.85, "reversible", False, "medium"
            )

        # Professor profile status
        invalid_prof_status = conn.execute(text("""
            SELECT id, profile_status FROM professor_profiles
            WHERE profile_status NOT IN ('active', 'retired', 'deceased', 'unverified', 'on_leave')
        """)).fetchall()
        for row in invalid_prof_status:
            self.add_finding(
                "invalid_status", f"professor:{row.id}", "professor_profile",
                f"Invalid professor profile_status '{row.profile_status}'",
                ["profile_status"], "Correct to valid profile status",
                0.85, "reversible", False, "low"
            )

        # Professor link verification status
        invalid_link_verif = conn.execute(text("""
            SELECT id, verification_status FROM scholarship_professor_links
            WHERE verification_status NOT IN ('verified', 'unverified', 'disputed', 'retracted')
        """)).fetchall()
        for row in invalid_link_verif:
            self.add_finding(
                "invalid_status", f"prof_link:{row.id}", "scholarship_professor_link",
                f"Invalid link verification_status '{row.verification_status}'",
                ["verification_status"], "Correct to valid verification status",
                0.85, "reversible", False, "low"
            )

    def _check_inconsistent_closed_state(self, conn):
        # Archived but status != closed/archived
        inconsistent_archived = conn.execute(text("""
            SELECT id, status, is_archived, deadline_date
            FROM scholarships
            WHERE is_archived = 1 AND status NOT IN ('closed', 'archived')
        """)).fetchall()
        for row in inconsistent_archived:
            self.add_finding(
                "inconsistent_closed_state", f"scholarship:{row.id}", "scholarship",
                f"Scholarship is_archived=TRUE but status='{row.status}' (expected 'closed' or 'archived')",
                ["status", "is_archived"],
                "Update status to 'archived' or set is_archived=FALSE if incorrectly archived",
                0.90, "reversible", True, "medium"
            )

        # Status closed/archived but not is_archived
        inconsistent_status = conn.execute(text("""
            SELECT id, status, is_archived, deadline_date
            FROM scholarships
            WHERE status IN ('closed', 'archived') AND is_archived = 0
        """)).fetchall()
        for row in inconsistent_status:
            self.add_finding(
                "inconsistent_closed_state", f"scholarship:{row.id}", "scholarship",
                f"Scholarship status='{row.status}' but is_archived=FALSE",
                ["status", "is_archived"],
                "Set is_archived=TRUE and populate archived_at/archived_reason, or change status to 'open'",
                0.90, "reversible", True, "medium"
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
            self.add_finding(
                "inconsistent_closed_state", f"scholarship_delete:{row.id}", "scholarship",
                f"Auto-delete candidate since {row.auto_delete_candidate_since} but has inconsistent state: {', '.join(issues)}",
                ["auto_delete_candidate_since", "deletion_protected", "is_archived", "status"],
                "Review auto-delete eligibility; clear auto_delete_candidate_since if conditions not met",
                0.85, "reversible", True, "high"
            )

    def _check_malformed_deadlines(self, conn):
        # Missing deadline_date but has deadline_display
        missing_deadline_date = conn.execute(text("""
            SELECT id, deadline_display, deadline_date, deadline_precision
            FROM scholarships
            WHERE deadline_date IS NULL AND deadline_display IS NOT NULL AND deadline_display != ''
        """)).fetchall()
        for row in missing_deadline_date:
            self.add_finding(
                "malformed_deadline", f"scholarship:{row.id}", "scholarship",
                f"Missing deadline_date but has deadline_display='{row.deadline_display[:100]}' with precision='{row.deadline_precision}'",
                ["deadline_date", "deadline_display", "deadline_precision"],
                "Parse deadline_display to extract deadline_date where possible, or set deadline_precision='unknown'",
                0.70, "reversible", False, "medium"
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
            self.add_finding(
                "malformed_deadline", f"scholarship:{row.id}", "scholarship",
                f"Deadline_date {row.deadline_date} is in the past but status='{row.status}' and not archived",
                ["deadline_date", "status", "is_archived"],
                "Update status to 'closed' or 'archived', or verify if deadline_date is incorrect",
                0.85, "reversible", True, "high"
            )

        # Invalid deadline_precision
        invalid_precision = conn.execute(text("""
            SELECT id, deadline_precision FROM scholarships
            WHERE deadline_precision NOT IN ('exact', 'day', 'month', 'approximate', 'rolling', 'varies', 'unknown', 'recurring')
        """)).fetchall()
        for row in invalid_precision:
            self.add_finding(
                "malformed_deadline", f"scholarship:{row.id}", "scholarship",
                f"Invalid deadline_precision '{row.deadline_precision}'",
                ["deadline_precision"], "Correct to valid deadline_precision value",
                0.90, "reversible", False, "low"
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
            self.add_finding(
                "malformed_deadline", f"application:{row.id}", "application_record",
                f"Application in state '{row.state}' but scholarship_deadline_date_snapshot {row.scholarship_deadline_date_snapshot} is in the past",
                ["scholarship_deadline_date_snapshot", "state"],
                "Review application state; may need to update to 'withdrawn' or 'submitted'",
                0.75, "reversible", True, "medium"
            )

    def _check_invalid_date_ranges(self, conn):
        # created_at > updated_at
        invalid_dates = conn.execute(text("""
            SELECT id, created_at, updated_at
            FROM scholarships
            WHERE created_at > updated_at
        """)).fetchall()
        for row in invalid_dates:
            self.add_finding(
                "invalid_date_range", f"scholarship:{row.id}", "scholarship",
                f"created_at ({row.created_at}) > updated_at ({row.updated_at})",
                ["created_at", "updated_at"], "Fix timestamps; typically set updated_at = created_at",
                0.90, "reversible", False, "low"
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
            self.add_finding(
                "invalid_date_range", f"scholarship:{row.id}", "scholarship",
                f"last_verified_at ({row.last_verified_at}) > next_verification_due ({row.next_verification_due})",
                ["last_verified_at", "next_verification_due"],
                "Correct verification dates; next_verification_due should be after last_verified_at",
                0.85, "reversible", False, "medium"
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
            self.add_finding(
                "invalid_date_range", f"scholarship:{row.id}", "scholarship",
                f"image_verified_at ({row.image_verified_at}) > image_evaluated_at ({row.image_evaluated_at})",
                ["image_verified_at", "image_evaluated_at"],
                "Correct image verification/evaluation dates",
                0.85, "reversible", False, "low"
            )

    def _check_malformed_json(self, conn):
        json_fields = [
            "eligibility", "benefits", "coverage", "requirements", "documents",
            "application_method", "selection_notes", "departments", "eligible_fields",
            "eligible_programmes", "funding_details", "official_details", "applicant_utility",
            "programme_verification", "academic_provenance"
        ]

        for field in json_fields:
            # Empty arrays on verified scholarships
            empty_verified = conn.execute(text(f"""
                SELECT id, {field} FROM scholarships
                WHERE is_verified = 1 AND ({field} IS NULL OR {field} = '[]' OR {field} = '')
            """)).fetchall()
            for row in empty_verified:
                val = getattr(row, field)
                severity = "medium" if field in ["eligibility", "benefits", "coverage", "requirements"] else "low"
                self.add_finding(
                    "malformed_json", f"scholarship:{row.id}", "scholarship",
                    f"Verified scholarship has empty/null {field}: '{val}'",
                    [field],
                    "Populate from official source or mark as intentionally empty in provenance",
                    0.60, "reversible", False, severity
                )

            # Malformed JSON
            malformed = conn.execute(text(f"""
                SELECT id, {field} FROM scholarships
                WHERE {field} IS NOT NULL AND {field} != '' AND {field} != '[]'
                AND json_valid({field}) = 0
            """)).fetchall()
            for row in malformed:
                val = getattr(row, field)
                self.add_finding(
                    "malformed_json", f"scholarship:{row.id}", "scholarship",
                    f"Malformed JSON in {field}: '{str(val)[:100]}'",
                    [field], "Repair JSON or reset to empty array",
                    0.95, "reversible_with_backup", False, "high"
                )

        # Professor profile JSON fields
        prof_json_fields = ["research_areas", "research_keywords", "discovery_url_patterns"]
        for field in prof_json_fields:
            malformed = conn.execute(text(f"""
                SELECT id, {field} FROM professor_profiles
                WHERE {field} IS NOT NULL AND {field} != '' AND {field} != '[]'
                AND json_valid({field}) = 0
            """)).fetchall()
            for row in malformed:
                val = getattr(row, field)
                self.add_finding(
                    "malformed_json", f"professor:{row.id}", "professor_profile",
                    f"Malformed JSON in {field}: '{str(val)[:100]}'",
                    [field], "Repair JSON or reset to empty array",
                    0.95, "reversible_with_backup", False, "high"
                )

    def _check_missing_provenance(self, conn):
        # Missing official_source_url
        missing_source_url = conn.execute(text("""
            SELECT id, title, official_source, official_source_url
            FROM scholarships
            WHERE official_source_url IS NULL OR official_source_url = ''
        """)).fetchall()
        for row in missing_source_url:
            self.add_finding(
                "missing_provenance", f"scholarship:{row.id}", "scholarship",
                f"Missing official_source_url (official_source='{row.official_source}')",
                ["official_source_url"],
                "Add official source URL from research or mark as unverifiable",
                0.80, "reversible", False, "high"
            )

        # Verified scholarships missing official_source
        missing_source_name = conn.execute(text("""
            SELECT id, title, official_source, official_source_url
            FROM scholarships
            WHERE is_verified = 1 AND (official_source IS NULL OR official_source = '')
        """)).fetchall()
        for row in missing_source_name:
            self.add_finding(
                "missing_provenance", f"scholarship_verif:{row.id}", "scholarship",
                f"Verified scholarship missing official_source (url='{row.official_source_url}')",
                ["official_source"], "Add official source name",
                0.85, "reversible", False, "medium"
            )

        # Missing verification provenance
        missing_verif_prov = conn.execute(text("""
            SELECT id, title, is_verified, verified_by, verification_notes, last_verified_at
            FROM scholarships
            WHERE is_verified = 1 AND (verified_by IS NULL OR verified_by = '')
        """)).fetchall()
        for row in missing_verif_prov:
            self.add_finding(
                "missing_provenance", f"scholarship_verif:{row.id}", "scholarship",
                f"Verified scholarship missing verified_by attribution",
                ["verified_by", "verification_notes"], "Add verification attribution and notes",
                0.75, "reversible", False, "medium"
            )

        # Professor links missing evidence_source_url
        missing_link_evidence = conn.execute(text("""
            SELECT id, scholarship_id, professor_id, evidence_source_url
            FROM scholarship_professor_links
            WHERE evidence_source_url IS NULL OR evidence_source_url = ''
        """)).fetchall()
        for row in missing_link_evidence:
            self.add_finding(
                "missing_provenance", f"prof_link:{row.id}", "scholarship_professor_link",
                f"Professor link missing evidence_source_url",
                ["evidence_source_url", "evidence_source_type"],
                "Add evidence source URL or mark link as unverified",
                0.85, "reversible", False, "high"
            )

    def _check_stale_verification(self, conn):
        # Scholarships not verified in > 1 year
        stale_verif = conn.execute(text("""
            SELECT id, title, last_verified_at, next_verification_due, is_verified, verification_status
            FROM scholarships
            WHERE is_verified = 1
            AND last_verified_at IS NOT NULL
            AND last_verified_at < date('now', '-1 year')
        """)).fetchall()
        for row in stale_verif:
            self.add_finding(
                "stale_verification", f"scholarship:{row.id}", "scholarship",
                f"Scholarship last verified on {row.last_verified_at} (>1 year ago), verification_status='{row.verification_status}', next_due={row.next_verification_due}",
                ["last_verified_at", "next_verification_due", "verification_status"],
                "Schedule re-verification; update verification_status if expired",
                0.80, "reversible", False, "medium"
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
            self.add_finding(
                "stale_verification", f"professor:{row.id}", "professor_profile",
                f"Professor last verified on {row.last_verified_at} (>1 year ago), status='{row.profile_status}', next_due={row.next_verification_at}",
                ["last_verified_at", "next_verification_at", "profile_status"],
                "Schedule re-verification; consider updating profile_status",
                0.80, "reversible", False, "medium"
            )

        # Source health records not updated recently
        stale_sources = conn.execute(text("""
            SELECT id, domain, health_status, updated_at
            FROM source_health
            WHERE updated_at < date('now', '-30 days')
            AND health_status NOT IN ('unknown', 'blocked')
        """)).fetchall()
        for row in stale_sources:
            self.add_finding(
                "stale_verification", f"source_health:{row.id}", "source_health",
                f"Source health for {row.domain} not updated since {row.updated_at} (health_status='{row.health_status}')",
                ["health_status", "updated_at", "reliability_score"],
                "Refresh source health check",
                0.70, "reversible", False, "low"
            )

    def _check_broken_relationships(self, conn):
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
            self.add_finding(
                "broken_relationship", f"prof_link:{row.id}", "scholarship_professor_link",
                f"Link marked 'verified' but evidence_source_type='{row.evidence_source_type}' (not authoritative) or missing evidence_quote",
                ["verification_status", "evidence_source_type", "evidence_quote_or_summary"],
                "Downgrade verification_status to 'unverified' or add authoritative evidence",
                0.85, "reversible", True, "high"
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
            self.add_finding(
                "broken_relationship", f"supervisor_coverage:{row.id}", "scholarship_supervisor_coverage",
                f"Coverage shows verified_supervisor_count={row.verified_supervisor_count} but no professor links exist",
                ["verified_supervisor_count"],
                "Recalculate verified_supervisor_count from actual links, or add missing links",
                0.90, "reversible", False, "medium"
            )

    def _check_invalid_urls(self, conn):
        import re
        URL_PATTERN = re.compile(r'^https?://[^\s/$.?#].[^\s]*$')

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
                    severity = "medium" if field in ["official_source_url", "application_link"] else "low"
                    self.add_finding(
                        "invalid_url", f"{table}:{row.id}", table,
                        f"Invalid URL in {field}: '{val[:100]}'",
                        [field], "Correct or remove invalid URL",
                        0.85, "reversible", False, severity
                    )

        prof_url_fields = ["official_profile_url", "lab_url", "personal_academic_url"]
        for field in prof_url_fields:
            rows = conn.execute(text(f"SELECT id, {field} FROM professor_profiles WHERE {field} IS NOT NULL AND {field} != ''")).fetchall()
            for row in rows:
                val = getattr(row, field)
                if not URL_PATTERN.match(val):
                    severity = "medium" if field == "official_profile_url" else "low"
                    self.add_finding(
                        "invalid_url", f"professor:{row.id}", "professor_profile",
                        f"Invalid URL in {field}: '{val[:100]}'",
                        [field], "Correct or remove invalid URL",
                        0.85, "reversible", False, severity
                    )

        rows = conn.execute(text("SELECT id, source_url FROM supervisor_source_evidence WHERE source_url IS NOT NULL AND source_url != ''")).fetchall()
        for row in rows:
            if not URL_PATTERN.match(row.source_url):
                self.add_finding(
                    "invalid_url", f"supervisor_evidence:{row.id}", "supervisor_source_evidence",
                    f"Invalid evidence source_url: '{row.source_url[:100]}'",
                    ["source_url"], "Correct or remove invalid URL",
                    0.90, "reversible", False, "high"
                )

    def _check_field_conflicts(self, conn):
        # funding vs funding_amount/currency/period conflict
        funding_conflicts = conn.execute(text("""
            SELECT id, title, funding, funding_amount, funding_currency, funding_period, fully_funded
            FROM scholarships
            WHERE funding IS NOT NULL AND funding != ''
            AND funding_amount IS NOT NULL
        """)).fetchall()
        for row in funding_conflicts:
            funding_lower = row.funding.lower()
            if ("full" in funding_lower or "fully" in funding_lower) and row.fully_funded != True:
                self.add_finding(
                    "field_conflict", f"scholarship:{row.id}", "scholarship",
                    f"Funding label '{row.funding}' suggests fully funded but fully_funded={row.fully_funded}",
                    ["funding", "fully_funded", "funding_amount", "funding_currency"],
                    "Review and align funding label with structured funding fields",
                    0.70, "reversible", True, "medium"
                )
            elif ("partial" in funding_lower or "stipend" in funding_lower) and row.fully_funded == True:
                self.add_finding(
                    "field_conflict", f"scholarship:{row.id}", "scholarship",
                    f"Funding label '{row.funding}' suggests partial but fully_funded={row.fully_funded}",
                    ["funding", "fully_funded", "funding_amount", "funding_currency"],
                    "Review and align funding label with structured funding fields",
                    0.70, "reversible", True, "medium"
                )

        # Image fields conflict: image_url but no image_kind
        img_conflicts = conn.execute(text("""
            SELECT id, image_url, image_kind, image_source_type, image_evaluation_status
            FROM scholarships
            WHERE image_url IS NOT NULL AND image_url != ''
            AND (image_kind IS NULL OR image_kind = '')
        """)).fetchall()
        for row in img_conflicts:
            self.add_finding(
                "field_conflict", f"scholarship:{row.id}", "scholarship",
                f"Has image_url but missing image_kind",
                ["image_url", "image_kind", "image_source_type"],
                "Add image_kind classification",
                0.80, "reversible", False, "low"
            )

    def _check_unexpected_nulls(self, conn):
        # is_verified NULL
        null_verified = conn.execute(text("SELECT id FROM scholarships WHERE is_verified IS NULL")).fetchall()
        for row in null_verified:
            self.add_finding(
                "unexpected_null", f"scholarship:{row.id}", "scholarship",
                f"is_verified is NULL (should be FALSE default)",
                ["is_verified"], "Set is_verified = FALSE",
                0.95, "reversible", False, "low"
            )

        # status NULL
        null_status = conn.execute(text("SELECT id FROM scholarships WHERE status IS NULL")).fetchall()
        for row in null_status:
            self.add_finding(
                "unexpected_null", f"scholarship:{row.id}", "scholarship",
                f"status is NULL (should have default 'open')",
                ["status"], "Set status = 'open'",
                0.95, "reversible", False, "medium"
            )

        # Legacy residue on non-master records
        legacy_residue = conn.execute(text("""
            SELECT id, legacy_id, title
            FROM scholarships
            WHERE legacy_id IS NOT NULL
            AND id NOT IN (1, 2, 3)
        """)).fetchall()
        for row in legacy_residue:
            self.add_finding(
                "unexpected_null", f"scholarship:{row.id}", "scholarship",
                f"Non-master scholarship has legacy_id={row.legacy_id} (possible legacy residue)",
                ["legacy_id"], "Verify if legacy_id is correct; clear if not from master snapshot",
                0.60, "reversible", True, "low"
            )

    def _check_quality_affecting(self, conn):
        # Missing country
        missing_country = conn.execute(text("SELECT id, title FROM scholarships WHERE country IS NULL OR country = ''")).fetchall()
        for row in missing_country:
            self.add_finding(
                "quality_affecting", f"scholarship:{row.id}", "scholarship",
                f"Missing country - affects geographic filtering and matching",
                ["country"], "Add country from official source",
                0.90, "reversible", False, "high"
            )

        # Missing degree
        missing_degree = conn.execute(text("SELECT id, title FROM scholarships WHERE degree IS NULL OR degree = ''")).fetchall()
        for row in missing_degree:
            self.add_finding(
                "quality_affecting", f"scholarship:{row.id}", "scholarship",
                f"Missing degree - affects degree-level matching",
                ["degree"], "Add degree from official source",
                0.90, "reversible", False, "high"
            )

        # Missing funding
        missing_funding = conn.execute(text("SELECT id, title FROM scholarships WHERE funding IS NULL OR funding = ''")).fetchall()
        for row in missing_funding:
            self.add_finding(
                "quality_affecting", f"scholarship:{row.id}", "scholarship",
                f"Missing funding label - affects public display and filtering",
                ["funding"], "Add funding label from official source",
                0.85, "reversible", False, "medium"
            )

        # Missing title
        missing_title = conn.execute(text("SELECT id FROM scholarships WHERE title IS NULL OR title = ''")).fetchall()
        for row in missing_title:
            self.add_finding(
                "quality_affecting", f"scholarship:{row.id}", "scholarship",
                f"Missing title - critical for all display and matching",
                ["title"], "Add title from official source or delete record",
                0.95, "reversible_with_backup", True, "critical"
            )

        # Empty eligibility on verified scholarships
        empty_eligibility = conn.execute(text("""
            SELECT id, title FROM scholarships
            WHERE is_verified = 1 AND (eligibility IS NULL OR eligibility = '[]' OR eligibility = '')
        """)).fetchall()
        for row in empty_eligibility:
            self.add_finding(
                "quality_affecting", f"scholarship:{row.id}", "scholarship",
                f"Verified scholarship has empty eligibility - affects matching algorithm",
                ["eligibility", "eligibility_summary"],
                "Populate eligibility from official source",
                0.80, "reversible", False, "high"
            )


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
        # Verify connection
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        print("Running CI data quality checks...")
        checker = CIDataQualityCheck(engine)
        checker.run_all_checks()

        print(f"\n=== SUMMARY ===")
        print(f"Total findings: {len(checker.findings)}")
        print(f"HIGH/CRITICAL findings: {checker.high_or_critical_count}")

        if checker.high_or_critical_count > 0:
            print("FAIL: Data quality gate failed due to HIGH/CRITICAL findings", file=sys.stderr)
            return 1

        print("PASS: No HIGH/CRITICAL data quality issues found")
        return 0

    except Exception as e:
        print(f"[FAIL] Unexpected error: {e}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
