#!/usr/bin/env python3
"""
Gate 4: No-Backup Compliance Verification

Verifies that the purge workflow contains no backup/export/snapshot operations
and no prohibited payload persistence paths. This gate REPLACES the old
Gate 4 backup gate and fails closed if any backup/compliance violations exist.

This gate checks:
1. No pg_dump, pg_dumpall, COPY TO, or backup commands in workflow/scripts
2. No full manifest artifacts with per-record payload
3. No scholarship payload in logs/artifacts/reports
4. No tombstone payload persistence (title, country, degree, URLs)
5. No evidence archive copy creation
6. Only approved aggregate metadata/digests retained
"""

import sys
import os
import re
import json
import subprocess
from pathlib import Path
from typing import List, Tuple

# Add backend to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))


class Gate4Result:
    """Gate 4 execution result."""

    def __init__(self):
        self.test_name = "gate4_no_backup_compliance"
        self.violations: List[str] = []
        self.warnings: List[str] = []
        self.checked_paths: List[str] = []
        self.status = "PENDING"

    def add_violation(self, msg: str):
        self.violations.append(msg)
        self.status = "FAIL"

    def add_warning(self, msg: str):
        self.warnings.append(msg)

    def add_check(self, path: str):
        self.checked_paths.append(path)

    def to_dict(self):
        return {
            "test_name": self.test_name,
            "status": self.status,
            "violations": self.violations,
            "warnings": self.warnings,
            "checked_paths": self.checked_paths,
        }

    def __str__(self):
        return json.dumps(self.to_dict(), indent=2)


def check_workflow_no_backup() -> Tuple[List[str], List[str]]:
    """Check workflow files for backup-related operations."""
    violations = []
    warnings = []
    workflow_dir = Path(".github/workflows")

    backup_patterns = [
        (r"pg_dump", "pg_dump backup command"),
        (r"pg_dumpall", "pg_dumpall backup command"),
        (r"pg_basebackup", "pg_basebackup command"),
        (r"COPY\s+TO", "COPY TO export command"),
        (r"BACKUP", "BACKUP command"),
        (r"gate4_backup", "Gate 4 backup script reference"),
        (r"SCHOLARZONE_DATABASE_URL_BACKUP", "Backup database URL secret"),
        (r"GPG_PUBLIC_KEY", "GPG public key secret (backup)"),
        (r"GPG_PRIVATE_KEY", "GPG private key secret (backup)"),
        (r"GPG_RECIPIENT", "GPG recipient secret (backup)"),
        (r"GPG_EXPECTED_FINGERPRINT", "GPG fingerprint secret (backup)"),
        (r"DURABLE_STORAGE_PROVIDER", "Durable storage provider secret (backup)"),
        (r"DURABLE_STORAGE_BUCKET", "Durable storage bucket secret (backup)"),
        (r"DURABLE_STORAGE_REGION", "Durable storage region secret (backup)"),
        (r"DURABLE_STORAGE_CREDENTIAL", "Durable storage credential secret (backup)"),
        (r"DURABLE_STORAGE_CREDENTIAL_SECRET", "Durable storage credential secret (backup)"),
        (r"RESTORE_TEST_PGHOST", "Restore test host secret (backup)"),
        (r"RESTORE_TEST_PGPORT", "Restore test port secret (backup)"),
        (r"RESTORE_TEST_PGUSER", "Restore test user secret (backup)"),
        (r"RESTORE_TEST_PGPASSWORD", "Restore test password secret (backup)"),
        (r"NEON_API_KEY", "Neon API key secret (backup)"),
        (r"AZURE_CLIENT_ID", "Azure client ID secret (backup)"),
        (r"AZURE_TENANT_ID", "Azure tenant ID secret (backup)"),
        (r"AZURE_SUBSCRIPTION_ID", "Azure subscription ID secret (backup)"),
        (r"production-backup", "Production backup environment"),
        (r"gate4-backup-result", "Gate 4 backup result artifact"),
        (r"gate4_backup\.py", "Gate 4 backup script"),
    ]

    for wf_file in workflow_dir.glob("*.yml"):
        try:
            content = wf_file.read_text(encoding="utf-8")
            for pattern, desc in backup_patterns:
                if re.search(pattern, content, re.IGNORECASE):
                    violations.append(f"{wf_file}: contains {desc} (pattern: {pattern})")
        except Exception as e:
            warnings.append(f"Could not read {wf_file}: {e}")

    return violations, warnings


def check_scripts_no_payload() -> Tuple[List[str], List[str]]:
    """Check scripts for payload persistence patterns."""
    violations = []
    warnings = []
    scripts_dir = Path(".github/scripts")

    payload_patterns = [
        (r"save_manifest\s*\(", "save_manifest call (persists full manifest)"),
        (r"deletion_manifest\.json", "Full manifest artifact"),
        (r"manifest_metadata\.json", "Manifest metadata artifact"),
        (r"ScholarshipEvidenceArchive", "Evidence archive table (payload copy)"),
        (r"_archive_gate6_evidence", "Gate 6 evidence archival (payload copy)"),
        (r"DeletedClosedScholarship", "Tombstone with payload fields"),
        (r"official_source_url", "Tombstone official_source_url field"),
        (r"application_link", "Tombstone application_link field"),
        (r"\.title\s*=", "Tombstone title field"),
        (r"\.country\s*=", "Tombstone country field"),
        (r"\.degree\s*=", "Tombstone degree field"),
        (r"legacy_id", "Tombstone legacy_id field"),
        (r"record_fingerprint", "Tombstone record_fingerprint field"),
        (r"supporting_excerpt", "Evidence archive excerpt field"),
        (r"excerpt_hash", "Evidence archive excerpt_hash field"),
        (r"source_title", "Evidence archive source_title field"),
        (r"official_domain", "Evidence archive official_domain field"),
        (r"official_url", "Evidence archive official_url field"),
        (r"provenance", "Evidence archive provenance field"),
        (r"reviewer", "Evidence archive reviewer field"),
        (r"decision", "Evidence archive decision field"),
        (r"retrieval_date", "Evidence archive retrieval_date field"),
        (r"deadline_precision", "Evidence archive deadline_precision field"),
        (r"skipped_scholarship_ids", "Report skipped IDs (payload)"),
        (r"skipped_scholarships", "Report skipped scholarships (payload)"),
        (r"first five scholarship IDs", "Prints scholarship IDs to logs"),
        (r"first five scholarship", "Prints scholarship sample to logs"),
        (r"scholarship_id.*title.*country", "Logs scholarship details"),
    ]

    for script_file in scripts_dir.glob("*.py"):
        # Skip the auditor itself to avoid self-triggering
        if script_file.name == "gate4_no_backup_compliance.py":
            continue
        try:
            content = script_file.read_text(encoding="utf-8")
            for pattern, desc in payload_patterns:
                if re.search(pattern, content, re.IGNORECASE):
                    violations.append(f"{script_file}: contains {desc} (pattern: {pattern})")
        except Exception as e:
            warnings.append(f"Could not read {script_file}: {e}")

    return violations, warnings


def check_models_no_payload() -> Tuple[List[str], List[str]]:
    """Check models for prohibited payload fields."""
    violations = []
    warnings = []
    models_file = Path("backend/app/models.py")

    try:
        content = models_file.read_text(encoding="utf-8")

        # Check DeletedClosedScholarship
        if "class DeletedClosedScholarship" in content:
            # Look for payload fields in the class
            class_start = content.find("class DeletedClosedScholarship")
            class_end = content.find("\nclass ", class_start + 1)
            if class_end == -1:
                class_end = len(content)
            class_content = content[class_start:class_end]

            payload_fields = [
                "official_source_url",
                "application_link",
                "title",
                "country",
                "degree",
                "legacy_id",
                "record_fingerprint",
            ]
            for field in payload_fields:
                if field in class_content:
                    violations.append(f"models.py: DeletedClosedScholarship contains prohibited payload field: {field}")

        # Check ScholarshipEvidenceArchive
        if "class ScholarshipEvidenceArchive" in content:
            class_start = content.find("class ScholarshipEvidenceArchive")
            class_end = content.find("\nclass ", class_start + 1)
            if class_end == -1:
                class_end = len(content)
            class_content = content[class_start:class_end]

            payload_fields = [
                "official_domain",
                "official_url",
                "source_title",
                "deadline",
                "deadline_precision",
                "supporting_excerpt",
                "excerpt_hash",
                "retrieval_date",
                "reviewer",
                "decision",
                "provenance",
                "content_hash",
            ]
            for field in payload_fields:
                if field in class_content:
                    violations.append(f"models.py: ScholarshipEvidenceArchive contains prohibited payload field: {field}")

    except Exception as e:
        warnings.append(f"Could not read models.py: {e}")

    return violations, warnings


def check_closed_deletion_service() -> Tuple[List[str], List[str]]:
    """Check closed_deletion.py for prohibited operations."""
    violations = []
    warnings = []
    service_file = Path("backend/app/services/closed_deletion.py")

    try:
        content = service_file.read_text(encoding="utf-8")

        prohibited = [
            ("_archive_gate6_evidence", "Archives gate6 evidence (payload copy)"),
            ("ScholarshipEvidenceArchive", "Uses evidence archive table"),
            ("DeletedClosedScholarship", "Creates tombstones with payload"),
            ("save_deletion_manifest", "Saves full manifest with payload"),
            ("save_manifest", "Saves full manifest with payload"),
        ]

        for pattern, desc in prohibited:
            if pattern in content:
                violations.append(f"closed_deletion.py: contains {desc} (pattern: {pattern})")

    except Exception as e:
        warnings.append(f"Could not read closed_deletion.py: {e}")

    return violations, warnings


def check_execute_deletion() -> Tuple[List[str], List[str]]:
    """Check execute_deletion.py for payload persistence."""
    violations = []
    warnings = []
    exec_file = Path(".github/scripts/execute_deletion.py")

    try:
        content = exec_file.read_text(encoding="utf-8")

        prohibited = [
            ("deletion-manifest", "Downloads full manifest artifact"),
            ("preflight-summary", "Downloads preflight summary"),
            ("deletion_report.json", "Creates deletion report artifact"),
            ("skipped_scholarship_ids", "Report contains skipped IDs"),
            ("skipped_scholarships", "Report contains skipped scholarships"),
            ("save_report", "Saves report with payload"),
        ]

        for pattern, desc in prohibited:
            if pattern in content:
                violations.append(f"execute_deletion.py: contains {desc} (pattern: {pattern})")

    except Exception as e:
        warnings.append(f"Could not read execute_deletion.py: {e}")

    return violations, warnings


def check_generate_final_report() -> Tuple[List[str], List[str]]:
    """Check generate_final_report.py for payload logging."""
    violations = []
    warnings = []
    report_file = Path(".github/scripts/generate_final_report.py")

    try:
        content = report_file.read_text(encoding="utf-8")

        prohibited = [
            ("first five scholarship", "Logs scholarship sample"),
            ("scholarship_id.*title.*country", "Logs scholarship details"),
            ("deletion_manifest.json", "Loads full manifest"),
        ]

        for pattern, desc in prohibited:
            if re.search(pattern, content, re.IGNORECASE):
                violations.append(f"generate_final_report.py: contains {desc} (pattern: {pattern})")

    except Exception as e:
        warnings.append(f"Could not read generate_final_report.py: {e}")

    return violations, warnings


def main() -> int:
    print("=== GATE 4: NO-BACKUP COMPLIANCE VERIFICATION ===")
    print()

    result = Gate4Result()

    # Run all checks
    checks = [
        ("Workflow backup operations", check_workflow_no_backup),
        ("Script payload persistence", check_scripts_no_payload),
        ("Model payload fields", check_models_no_payload),
        ("Closed deletion service", check_closed_deletion_service),
        ("Execute deletion script", check_execute_deletion),
        ("Generate final report", check_generate_final_report),
    ]

    all_violations = []
    all_warnings = []

    for name, check_fn in checks:
        print(f"Checking {name}...")
        violations, warnings = check_fn()
        if violations:
            print(f"  VIOLATIONS: {len(violations)}")
            for v in violations:
                print(f"  - {v}")
        else:
            print(f"  PASS")
        all_violations.extend(violations)
        all_warnings.extend(warnings)

    result.violations = all_violations
    result.warnings = all_warnings

    # Add checked paths for audit
    result.checked_paths = [
        ".github/workflows/",
        ".github/scripts/",
        "backend/app/models.py",
        "backend/app/services/closed_deletion.py",
    ]

    if all_violations:
        result.status = "FAIL"
        print(f"\n=== GATE 4 FAILED: {len(all_violations)} violation(s) ===")
        for v in all_violations:
            print(f"  - {v}")
    else:
        result.status = "PASS"
        print("\n=== GATE 4 PASSED: No backup/payload violations ===")

    if all_warnings:
        print(f"\nWarnings ({len(all_warnings)}):")
        for w in all_warnings:
            print(f"  - {w}")

    # Save result
    import json
    with open("gate4_result.json", "w") as f:
        json.dump(result.to_dict(), f, indent=2)

    return 0 if result.status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())