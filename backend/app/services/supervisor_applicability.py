"""Supervisor applicability classification (orthogonal to discovery status)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models import Scholarship
from ..models_supervisor import ScholarshipSupervisorApplicability

APPLICABILITY_VALUES = frozenset(
    {
        "SUPERVISOR_REQUIRED",
        "SUPERVISOR_OPTIONAL",
        "SUPERVISOR_NOT_APPLICABLE",
        "APPLICABILITY_UNKNOWN",
    }
)


def ensure_applicability_row(db: Session, scholarship_id: int) -> ScholarshipSupervisorApplicability:
    row = db.execute(
        __import__("sqlalchemy").select(ScholarshipSupervisorApplicability).where(
            ScholarshipSupervisorApplicability.scholarship_id == scholarship_id
        )
    ).scalar_one_or_none()
    if row is not None:
        return row
    row = ScholarshipSupervisorApplicability(
        scholarship_id=scholarship_id,
        applicability_status="APPLICABILITY_UNKNOWN",
        classification_method="default_unknown",
        reviewer_status="unreviewed",
        confidence=0,
    )
    db.add(row)
    db.flush()
    return row


def classify_applicability(
    scholarship: Scholarship,
    *,
    official_text: str | None = None,
) -> dict[str, Any]:
    """Return a classification dict. Never upgrades unknown to not-applicable.

    Without official evidence that supervisor discovery is not required, the
    result is APPLICABILITY_UNKNOWN. This function does not inspect degree titles
    as a proxy for applicability.
    """
    status = "APPLICABILITY_UNKNOWN"
    evidence = None
    method = "no_evidence_default"
    confidence = 0
    if official_text:
        lowered = official_text.lower()
        # Only explicit policy statements count; never degree titles.
        if "supervisor is not required" in lowered or "no supervisor" in lowered:
            status = "SUPERVISOR_NOT_APPLICABLE"
            evidence = official_text[:1000]
            method = "official_policy_text"
            confidence = 70
        elif "supervisor required" in lowered or "potential supervisor" in lowered:
            status = "SUPERVISOR_REQUIRED"
            evidence = official_text[:1000]
            method = "official_policy_text"
            confidence = 70
    return {
        "applicability_status": status,
        "source_url": getattr(scholarship, "official_source_url", None),
        "policy_evidence": evidence,
        "classification_method": method,
        "confidence": confidence,
    }


def persist_applicability(db: Session, scholarship: Scholarship, classification: dict[str, Any]) -> None:
    row = ensure_applicability_row(db, scholarship.id)
    new_status = classification["applicability_status"]
    new_confidence = classification.get("confidence") or 0
    # Do not overwrite a verified stronger classification with a weaker one
    # (e.g. an evidence-backed required/optional with an unknown default).
    existing_status = row.applicability_status
    existing_confidence = row.confidence or 0
    stronger = {"SUPERVISOR_REQUIRED", "SUPERVISOR_OPTIONAL", "SUPERVISOR_NOT_APPLICABLE"}
    if existing_status in stronger and new_status == "APPLICABILITY_UNKNOWN":
        return
    if existing_status in stronger and new_status in stronger and existing_confidence > new_confidence:
        return
    row.applicability_status = new_status
    row.source_url = classification.get("source_url")
    row.policy_evidence = classification.get("policy_evidence")
    row.retrieval_timestamp = datetime.now(timezone.utc)
    row.classification_method = classification.get("classification_method")
    row.reviewer_status = "unreviewed"
    row.confidence = classification.get("confidence")
    db.commit()


def applicability_distribution(db: Session, *, eligible_only: bool = True) -> dict[str, int]:
    from sqlalchemy import func, select

    from ..models import Scholarship
    from ..repositories.scholarships import public_visibility_conditions

    query = select(ScholarshipSupervisorApplicability.applicability_status, func.count()).join(
        Scholarship, Scholarship.id == ScholarshipSupervisorApplicability.scholarship_id
    )
    if eligible_only:
        for condition in public_visibility_conditions():
            query = query.where(condition)
    rows = db.execute(query.group_by(ScholarshipSupervisorApplicability.applicability_status)).all()
    return {str(r[0]): r[1] for r in rows}
