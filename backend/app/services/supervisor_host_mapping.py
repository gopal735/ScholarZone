"""Curated academic-host mapping workflow for programme administrators.

A programme/government/foundation administrator is NOT an academic host. These
helpers record, per scholarship, the administrator institution and the
one-to-many academic host institutions it is evidenced to be related to, without
fabricating any relationship or contact. Storage uses the existing
``scholarship_institution_relationships`` table so existing institution
relationships stay intact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.orm import Session

HOST_MAPPING_OUTCOMES = frozenset(
    {
        "VERIFIED_SINGLE_HOST",
        "VERIFIED_MULTI_HOST",
        "NO_ACADEMIC_HOST_IDENTIFIED",
        "PENDING_MANUAL_REVIEW",
        "SOURCE_BLOCKED",
        "INSUFFICIENT_EVIDENCE",
    }
)

REL_ADMINISTRATOR = "programme_administrator"
REL_ACADEMIC_HOST = "academic_host"


@dataclass
class AcademicHostMapping:
    scholarship_id: int
    administrator_institution_id: int | None = None
    administrator_name: str | None = None
    academic_host_institution_ids: list[int] = field(default_factory=list)
    evidence_url: str | None = None
    faculty_directory_url: str | None = None
    retrieved_at: datetime | None = None
    reviewer: str | None = None
    mapping_status: str = "PENDING_MANUAL_REVIEW"
    confidence: int | None = None
    last_verified_at: datetime | None = None


def record_administrator(
    db: Session,
    scholarship_id: int,
    institution_id: int,
    *,
    evidence_url: str,
    evidence_summary: str | None = None,
    confidence: int | None = None,
) -> None:
    db.execute(
        text(
            "INSERT INTO scholarship_institution_relationships "
            "(scholarship_id, institution_id, relationship_type, relationship_status, "
            "evidence_source_url, evidence_source_type, evidence_summary, resolved_at, confidence, is_current) "
            "VALUES (:sid, :iid, :rt, :rs, :url, :st, :es, :ra, :conf, :cur)"
        ),
        {
            "sid": scholarship_id,
            "iid": institution_id,
            "rt": REL_ADMINISTRATOR,
            "rs": "recorded",
            "url": evidence_url,
            "st": "official_programme_page",
            "es": evidence_summary,
            "ra": datetime.now(timezone.utc),
            "conf": confidence,
            "cur": True,
        },
    )
    db.commit()


def record_academic_host(
    db: Session,
    scholarship_id: int,
    institution_id: int,
    *,
    mapping_status: str,
    evidence_url: str,
    evidence_summary: str | None = None,
    confidence: int | None = None,
) -> None:
    if mapping_status not in HOST_MAPPING_OUTCOMES:
        raise ValueError(f"Unknown mapping status: {mapping_status}")
    db.execute(
        text(
            "INSERT INTO scholarship_institution_relationships "
            "(scholarship_id, institution_id, relationship_type, relationship_status, "
            "evidence_source_url, evidence_source_type, evidence_summary, resolved_at, confidence, is_current) "
            "VALUES (:sid, :iid, :rt, :rs, :url, :st, :es, :ra, :conf, :cur)"
        ),
        {
            "sid": scholarship_id,
            "iid": institution_id,
            "rt": REL_ACADEMIC_HOST,
            "rs": mapping_status,
            "url": evidence_url,
            "st": "official_programme_page",
            "es": evidence_summary,
            "ra": datetime.now(timezone.utc),
            "conf": confidence,
            "cur": True,
        },
    )
    db.commit()


def get_host_mappings(db: Session, scholarship_id: int) -> list[dict]:
    rows = db.execute(
        text(
            "SELECT scholarship_id, institution_id, relationship_type, relationship_status, "
            "evidence_source_url, resolved_at, confidence FROM scholarship_institution_relationships "
            "WHERE scholarship_id = :sid ORDER BY id"
        ),
        {"sid": scholarship_id},
    ).fetchall()
    result = []
    for r in rows:
        result.append(
            {
                "scholarship_id": r[0],
                "institution_id": r[1],
                "relationship_type": r[2],
                "mapping_status": r[3],
                "evidence_url": r[4],
                "retrieved_at": r[5],
                "confidence": r[6],
            }
        )
    return result


def host_mapping_pending_count(db: Session, scholarship_ids: Iterable[int]) -> int:
    ids_set = set(scholarship_ids)
    admin = db.execute(
        text(
            "SELECT DISTINCT scholarship_id FROM scholarship_institution_relationships "
            "WHERE relationship_type = :rt"
        ),
        {"rt": REL_ADMINISTRATOR},
    ).fetchall()
    admin_ids = {r[0] for r in admin if r[0] in ids_set}
    host = db.execute(
        text(
            "SELECT DISTINCT scholarship_id FROM scholarship_institution_relationships "
            "WHERE relationship_type = :rt"
        ),
        {"rt": REL_ACADEMIC_HOST},
    ).fetchall()
    host_ids = {r[0] for r in host if r[0] in ids_set}
    return len(admin_ids - host_ids)


__all__ = [
    "AcademicHostMapping",
    "HOST_MAPPING_OUTCOMES",
    "REL_ACADEMIC_HOST",
    "REL_ADMINISTRATOR",
    "get_host_mappings",
    "host_mapping_pending_count",
    "record_academic_host",
    "record_administrator",
]
