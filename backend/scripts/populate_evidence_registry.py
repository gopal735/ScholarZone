#!/usr/bin/env python3
"""
Scholarship Evidence Registry Population Tool
==============================================

This script provides a framework for populating the scholarship_evidence table
with verified application-cycle evidence for the canonical purge target scholarships.

IMPORTANT: This script does NOT fabricate evidence. It provides a structured
interface for operators to enter verified evidence from official sources.

Each evidence record requires:
- scholarship_id: Target scholarship ID from CANONICAL_TARGET_IDS
- application_cycle: Specific cycle identifier (e.g., "2026", "2025-2026")
- official_domain: Registrable domain of the official source
- official_url: Full URL of the official source page
- source_title: Title of the source document/page
- deadline: Application deadline date (ISO format)
- deadline_precision: "day" | "month" | "unknown"
- supporting_excerpt: Relevant text excerpt from the source
- excerpt_hash: SHA256 of the supporting_excerpt
- retrieval_date: Date the evidence was retrieved
- reviewer: Identity of the person who verified this evidence
- decision: Must be "EXPIRED_VERIFIED" for purge authorization
- provenance: Optional additional context

Usage:
    python populate_evidence_registry.py --list-targets
    python populate_evidence_registry.py --template > evidence_template.json
    python populate_evidence_registry.py --populate evidence_template.json
"""

import argparse
import json
import hashlib
import sys
from datetime import date, datetime
from typing import Optional

# Add backend to path
sys.path.insert(0, 'backend')

from app.database import get_session_factory
from app.models import Scholarship, ScholarshipEvidence
from app.services.purge_preflight.manifest import CANONICAL_TARGET_IDS, TARGET_ID_SET
from sqlalchemy import select


def compute_excerpt_hash(excerpt: str) -> str:
    """Compute SHA256 hash of the supporting excerpt."""
    return hashlib.sha256(excerpt.encode('utf-8')).hexdigest()


def list_targets(session):
    """List all canonical target scholarships with basic info."""
    scholarships = session.scalars(
        select(Scholarship).where(Scholarship.id.in_(CANONICAL_TARGET_IDS))
    ).all()

    print(f"Found {len(scholarships)} target scholarships:\n")
    for s in scholarships:
        print(f"  ID: {s.id}")
        print(f"  Title: {s.title}")
        print(f"  Country: {s.country}")
        print(f"  Deadline: {s.deadline_date} ({s.deadline_precision})")
        print(f"  Status: {s.status}")
        print(f"  Official URL: {s.official_source_url}")
        print(f"  Application Period: {s.application_period}")
        print()


def get_existing_evidence(session, scholarship_id: int):
    """Get existing evidence for a scholarship."""
    return session.scalars(
        select(ScholarshipEvidence).where(
            ScholarshipEvidence.scholarship_id == scholarship_id
        )
    ).all()


def show_existing_evidence(session):
    """Show existing evidence for all targets."""
    for tid in CANONICAL_TARGET_IDS:
        evidence = get_existing_evidence(session, tid)
        if evidence:
            print(f"\nScholarship {tid}:")
            for e in evidence:
                print(f"  Cycle: {e.application_cycle}")
                print(f"  Decision: {e.decision}")
                print(f"  Deadline: {e.deadline} ({e.deadline_precision})")
                print(f"  Reviewer: {e.reviewer}")
                print(f"  Retrieved: {e.retrieval_date}")


def create_evidence_template():
    """Generate a JSON template for evidence entry."""
    template = {
        "version": "1.0",
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "targets": []
    }

    for tid in CANONICAL_TARGET_IDS:
        template["targets"].append({
            "scholarship_id": tid,
            "application_cycle": "",  # e.g., "2026", "2025-2026"
            "official_domain": "",    # e.g., "daad.de"
            "official_url": "",       # Full URL of evidence page
            "source_title": "",       # Title of source document
            "deadline": None,         # ISO date: "2026-01-15"
            "deadline_precision": "day",  # "day", "month", or "unknown"
            "supporting_excerpt": "", # Relevant text from source
            "retrieval_date": date.today().isoformat(),
            "reviewer": "",           # Operator identity
            "decision": "EXPIRED_VERIFIED",  # Must be this for purge
            "provenance": None        # Optional context
        })

    return template


def validate_evidence_entry(entry: dict) -> list[str]:
    """Validate a single evidence entry. Returns list of errors."""
    errors = []
    required = [
        "scholarship_id", "application_cycle", "official_domain",
        "official_url", "source_title", "deadline", "deadline_precision",
        "supporting_excerpt", "retrieval_date", "reviewer", "decision"
    ]

    for field in required:
        if field not in entry or not entry[field]:
            errors.append(f"Missing required field: {field}")

    if entry.get("decision") != "EXPIRED_VERIFIED":
        errors.append("decision must be 'EXPIRED_VERIFIED' for purge authorization")

    if entry.get("deadline_precision") not in ("day", "month", "unknown"):
        errors.append("deadline_precision must be 'day', 'month', or 'unknown'")

    # Validate deadline format
    if entry.get("deadline"):
        try:
            date.fromisoformat(entry["deadline"])
        except ValueError:
            errors.append("deadline must be ISO format date (YYYY-MM-DD)")

    # Validate retrieval_date format
    if entry.get("retrieval_date"):
        try:
            date.fromisoformat(entry["retrieval_date"])
        except ValueError:
            errors.append("retrieval_date must be ISO format date (YYYY-MM-DD)")

    # Validate official_domain matches official_url
    if entry.get("official_url") and entry.get("official_domain"):
        from urllib.parse import urlparse
        try:
            parsed = urlparse(entry["official_url"])
            host = parsed.netloc.lower()
            if entry["official_domain"].lower() not in host and not host.endswith("." + entry["official_domain"].lower()):
                errors.append(f"official_domain '{entry['official_domain']}' does not match official_url host '{host}'")
        except Exception:
            errors.append("official_url is not a valid URL")

    return errors


def populate_evidence(
    template_path: str,
    dry_run: bool = True,
    confirm_production_safety: bool = False,
):
    """Populate evidence from a reviewed template file.

    Safety rules:
    - dry-run validates and writes nothing
    - execute requires explicit confirmation
    - validation happens before any write
    - any validation failure aborts the whole batch (no partial writes)
    """
    with open(template_path, 'r', encoding='utf-8') as f:
        template = json.load(f)

    if template.get("version") != "1.0":
        print("ERROR: Unsupported template version")
        return False

    session_factory = get_session_factory()
    session = session_factory()

    try:
        all_valid = True
        validated = []

        for entry in template.get("targets", []):
            errors = validate_evidence_entry(entry)
            if errors:
                print(f"Validation errors for scholarship {entry.get('scholarship_id')}:")
                for err in errors:
                    print(f"  - {err}")
                all_valid = False
                continue

            scholarship = session.get(Scholarship, entry["scholarship_id"])
            if not scholarship:
                print(
                    f"Validation error for scholarship {entry['scholarship_id']}: scholarship not found in database"
                )
                all_valid = False
                continue

            excerpt = entry.get("supporting_excerpt") or ""
            if not str(excerpt).strip():
                print(
                    f"Validation error for scholarship {entry.get('scholarship_id')}: supporting_excerpt must not be empty"
                )
                all_valid = False
                continue

            validated.append(entry)

        if not all_valid:
            print("\nSome entries have validation errors. Fix them before proceeding.")
            return False

        if dry_run:
            print("\n=== DRY RUN COMPLETE ===")
            print(f"Validated {len(validated)} evidence row(s). No changes were written.")
            return True

        if not confirm_production_safety:
            print("ERROR: execute mode requires explicit production-safety confirmation")
            return False

        for entry in validated:
            excerpt_hash = compute_excerpt_hash(entry["supporting_excerpt"])
            existing = session.scalars(
                select(ScholarshipEvidence).where(
                    ScholarshipEvidence.scholarship_id == entry["scholarship_id"],
                    ScholarshipEvidence.application_cycle == entry["application_cycle"],
                )
            ).first()

            if existing:
                existing.official_domain = entry["official_domain"]
                existing.official_url = entry["official_url"]
                existing.source_title = entry["source_title"]
                existing.deadline = date.fromisoformat(entry["deadline"]) if entry["deadline"] else None
                existing.deadline_precision = entry["deadline_precision"]
                existing.supporting_excerpt = entry["supporting_excerpt"]
                existing.excerpt_hash = excerpt_hash
                existing.retrieval_date = date.fromisoformat(entry["retrieval_date"])
                existing.reviewer = entry["reviewer"]
                existing.decision = entry["decision"]
                existing.provenance = entry.get("provenance")
            else:
                session.add(
                    ScholarshipEvidence(
                        scholarship_id=entry["scholarship_id"],
                        application_cycle=entry["application_cycle"],
                        official_domain=entry["official_domain"],
                        official_url=entry["official_url"],
                        source_title=entry["source_title"],
                        deadline=date.fromisoformat(entry["deadline"]) if entry["deadline"] else None,
                        deadline_precision=entry["deadline_precision"],
                        supporting_excerpt=entry["supporting_excerpt"],
                        excerpt_hash=excerpt_hash,
                        retrieval_date=date.fromisoformat(entry["retrieval_date"]),
                        reviewer=entry["reviewer"],
                        decision=entry["decision"],
                        provenance=entry.get("provenance"),
                    )
                )

        session.commit()
        print("\n=== EVIDENCE POPULATED SUCCESSFULLY ===")
        return True

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        return False
    finally:
        session.close()


def main():
    parser = argparse.ArgumentParser(
        description="Populate scholarship_evidence registry for Gate 6 purge authorization",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/populate_evidence_registry.py --list-targets
  python scripts/populate_evidence_registry.py --show-existing
  python scripts/populate_evidence_registry.py --template > evidence_template.json
  # Edit evidence_template.json with actual verified evidence
  python scripts/populate_evidence_registry.py --populate evidence_template.json --dry-run
  python scripts/populate_evidence_registry.py --populate evidence_template.json --execute
"""
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list-targets", action="store_true",
                       help="List all canonical target scholarships")
    group.add_argument("--show-existing", action="store_true",
                       help="Show existing evidence in registry")
    group.add_argument("--template", action="store_true",
                       help="Generate empty evidence template (outputs to stdout)")
    group.add_argument("--populate", metavar="FILE",
                       help="Populate evidence from JSON template file")

    parser.add_argument("--dry-run", action="store_true", default=True,
                       help="Validate only, don't write to database (default)")
    parser.add_argument("--execute", action="store_true",
                       help="Actually write to database (requires --populate and --confirm-production-safety)")
    parser.add_argument("--confirm-production-safety", action="store_true",
                       help="Required with --execute to acknowledge the write is intentional")

    args = parser.parse_args()

    session_factory = get_session_factory()
    session = session_factory()

    try:
        if args.list_targets:
            list_targets(session)
        elif args.show_existing:
            show_existing_evidence(session)
        elif args.template:
            template = create_evidence_template()
            json.dump(template, sys.stdout, indent=2)
            print()
        elif args.populate:
            if args.execute:
                success = populate_evidence(
                    args.populate,
                    dry_run=False,
                    confirm_production_safety=args.confirm_production_safety,
                )
            else:
                success = populate_evidence(args.populate, dry_run=True)
            sys.exit(0 if success else 1)
    finally:
        session.close()


if __name__ == "__main__":
    main()