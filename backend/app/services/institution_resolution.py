"""Institution resolution for scholarship supervisor intelligence.

A scholarship's own official source is not necessarily a university. This module
classifies the institutional relationship of an eligible scholarship and persists
it, with evidence, before any faculty discovery is attempted.

It never guesses an institution. Where the official evidence does not identify a
host, the relationship is recorded as unresolved / no-fixed-host honestly.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from .supervisor_gating import host_is_official, registrable_domain
from .supervisor_status import InstitutionRelationshipType

GOVERNMENT_HOST_MARKERS = (".gov", ".gob", ".gov.", "government")
FOUNDATION_MARKERS = ("stiftung", "foundation", "freiheit")
FUNDING_ORG_MARKERS = ("daad", "campusfrance", "campus france", "ec.europa", "europa.eu", "chevening", "fulbright", "commonwealth", "erasmus", "marie-sklodowska", "marie sklodowska")


def _host_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        netloc = urlparse(url).netloc
    except Exception:
        return ""
    return (netloc or "").lower().split(":")[0]


def _registrable(url_or_host: str) -> str:
    h = _host_of(url_or_host) if "://" in (url_or_host or "") else (url_or_host or "")
    return registrable_domain(h)


def _is_foundation(scholarship, source_host: str) -> bool:
    haystack = " ".join([
        str(getattr(scholarship, "official_source", "") or ""),
        str(getattr(scholarship, "title", "") or ""),
        source_host or "",
    ]).lower()
    return any(m in haystack for m in FOUNDATION_MARKERS)


def classify_scholarship_institution(scholarship) -> list[dict]:
    """Return a list of institution-relationship dicts for one scholarship.

    Each dict: {relationship_type, institution_name, official_domain, country,
    evidence_source_url, evidence_source_type, evidence_summary, confidence}.
    An empty institution (official_domain None) means no resolved institution.
    """
    results: list[dict] = []
    source_url = getattr(scholarship, "official_source_url", None)
    source_host = _host_of(source_url)
    country = getattr(scholarship, "country", None)

    # No official source URL at all: institution not yet identified
    if not source_url or not source_host:
        results.append({
            "relationship_type": InstitutionRelationshipType.INSTITUTION_NOT_YET_IDENTIFIED.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "none",
            "evidence_summary": "No official source URL available; institution cannot be identified from current data.",
            "confidence": 10,
        })
        return results

    # Government programme host.
    if source_host and any(m in source_host for m in GOVERNMENT_HOST_MARKERS):
        results.append({
            "relationship_type": InstitutionRelationshipType.GOVERNMENT_OR_PROGRAMME_FUNDED.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_government_programme",
            "evidence_summary": f"Official source host {source_host} is a government domain.",
            "confidence": 70,
        })
        return results

    # Foundation / sponsor: even if the domain passes a generic suffix check,
    # a foundation is a sponsor, not a university. Do not treat it as a host.
    if _is_foundation(scholarship, source_host):
        sponsor_name = getattr(scholarship, "official_source", None) or source_host or "sponsor"
        results.append({
            "relationship_type": InstitutionRelationshipType.FOUNDATION_OR_SPONSOR_FUNDED.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_foundation",
            "evidence_summary": f"Source host {source_host or 'unknown'} is a foundation/sponsor ({sponsor_name}), not an academic institution; no fixed host institution identified.",
            "confidence": 50,
        })
        return results

    # Government / programme-funded: European Commission, DAAD, Campus France, etc.
    gov_haystack = " ".join([
        str(getattr(scholarship, "official_source", "") or ""),
        str(getattr(scholarship, "title", "") or ""),
        source_host or "",
    ]).lower()
    if (source_host.endswith(".eu") or source_host.endswith(".europa.eu")
            or any(m in gov_haystack for m in FUNDING_ORG_MARKERS)
            or any(m in source_host for m in GOVERNMENT_HOST_MARKERS)):
        results.append({
            "relationship_type": InstitutionRelationshipType.GOVERNMENT_OR_PROGRAMME_FUNDED.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_government_programme",
            "evidence_summary": f"Source host {source_host or 'unknown'} is a government/programme owner, not a single host university; institution selection is programme-dependent.",
            "confidence": 60,
        })
        return results

    # Institutional host: the scholarship's own source IS the institution.
    if source_host and host_is_official(source_host):
        domain = _registrable(source_host)
        name = getattr(scholarship, "official_source", None) or domain
        results.append({
            "relationship_type": InstitutionRelationshipType.SINGLE_HOST_INSTITUTION.value,
            "institution_name": name,
            "official_domain": domain,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_institution_domain",
            "evidence_summary": f"Official source host {source_host} is an institutional domain.",
            "confidence": 80,
        })
        return results

    # Foundation / sponsor funded: source host is not institutional. Do not guess.
    # Look for explicit student-selected / institution-pending language in details.
    details_text = ""
    for field in ("official_details", "applicant_utility", "programme_verification", "description", "notes"):
        val = getattr(scholarship, field, None)
        if isinstance(val, dict):
            details_text += " " + " ".join(str(v) for v in val.values() if v is not None)
        elif isinstance(val, str):
            details_text += " " + val
        elif isinstance(val, list):
            details_text += " " + " ".join(str(v) for v in val)
    details_lower = details_text.lower()

    if any(k in details_lower for k in ("student chooses", "student-selected", "student selected", "choose your university", "choose the university")):
        results.append({
            "relationship_type": InstitutionRelationshipType.STUDENT_SELECTED_INSTITUTION.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_scholarship_sponsor",
            "evidence_summary": "Official documentation indicates the student selects the institution.",
            "confidence": 60,
        })
        return results

    if any(k in details_lower for k in ("after admission", "after selection", "assigned after", "institution allocated")):
        results.append({
            "relationship_type": InstitutionRelationshipType.UNIVERSITY_ASSIGNMENT_PENDING.value,
            "institution_name": None,
            "official_domain": None,
            "country": country,
            "evidence_source_url": source_url,
            "evidence_source_type": "official_scholarship_sponsor",
            "evidence_summary": "Official documentation indicates institution assignment is deferred.",
            "confidence": 60,
        })
        return results

    # Check for conflicting institution evidence (multiple hosts suggested)
    # This would require additional data sources; for now, we explicitly mark
    # the no-fixed-host case as NO_FIXED_HOST_INSTITUTION for clarity.
    sponsor_name = getattr(scholarship, "official_source", None) or source_host or "sponsor"
    results.append({
        "relationship_type": InstitutionRelationshipType.NO_FIXED_HOST_INSTITUTION.value,
        "institution_name": None,
        "official_domain": None,
        "country": country,
        "evidence_source_url": source_url,
        "evidence_source_type": "official_scholarship_sponsor",
        "evidence_summary": f"Source host {source_host or 'unknown'} is a scholarship sponsor/foundation, not an institutional domain; no fixed host institution identified.",
        "confidence": 50,
    })
    return results


def resolve_institutions_for_scholarship(db: Session, scholarship) -> list:
    """Persist institution relationships for one scholarship. Idempotent."""
    from app.models_supervisor import Institution, ScholarshipInstitutionRelationship

    rels = classify_scholarship_institution(scholarship)
    persisted = []
    for r in rels:
        inst = None
        domain = r.get("official_domain")
        if domain:
            inst = db.query(Institution).filter(Institution.official_domain == domain).first()
            if inst is None:
                inst = Institution(
                    official_name=r.get("institution_name") or domain,
                    country=r.get("country"),
                    official_domain=domain,
                    canonical_url=r.get("evidence_source_url"),
                    verification_status="verified" if r["relationship_type"] == InstitutionRelationshipType.SINGLE_HOST_INSTITUTION.value else "unverified",
                    source_evidence=[{
                        "source_url": r.get("evidence_source_url"),
                        "source_type": r.get("evidence_source_type"),
                        "summary": r.get("evidence_summary"),
                        "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    }],
                )
                db.add(inst)
                db.flush()

        # Idempotent upsert by (scholarship, institution, relationship_type).
        existing = (
            db.query(ScholarshipInstitutionRelationship)
            .filter(
                ScholarshipInstitutionRelationship.scholarship_id == scholarship.id,
                ScholarshipInstitutionRelationship.institution_id == (inst.id if inst else None),
                ScholarshipInstitutionRelationship.relationship_type == r["relationship_type"],
            )
            .first()
        )
        if existing is None:
            row = ScholarshipInstitutionRelationship(
                scholarship_id=scholarship.id,
                institution_id=inst.id if inst else None,
                relationship_type=r["relationship_type"],
                relationship_status="resolved" if inst is not None else "unresolved",
                evidence_source_url=r.get("evidence_source_url"),
                evidence_source_type=r.get("evidence_source_type"),
                evidence_summary=r.get("evidence_summary"),
                resolved_at=datetime.now(timezone.utc) if inst is not None else None,
                confidence=r.get("confidence"),
                is_current=True,
            )
            db.add(row)
            db.flush()
            persisted.append(row)
        else:
            existing.relationship_status = "resolved" if inst is not None else existing.relationship_status
            existing.evidence_summary = r.get("evidence_summary") or existing.evidence_summary
            existing.confidence = r.get("confidence") if r.get("confidence") is not None else existing.confidence
            existing.is_current = True
            db.flush()
            persisted.append(existing)
    db.commit()
    return persisted


def get_institution_relationships(db: Session, scholarship_id: int) -> list:
    from app.models_supervisor import ScholarshipInstitutionRelationship, Institution

    rows = (
        db.query(ScholarshipInstitutionRelationship)
        .filter(ScholarshipInstitutionRelationship.scholarship_id == scholarship_id)
        .order_by(ScholarshipInstitutionRelationship.id)
        .all()
    )
    out = []
    for row in rows:
        inst = None
        if row.institution_id:
            inst = db.query(Institution).filter(Institution.id == row.institution_id).first()
        out.append({
            "id": row.id,
            "scholarship_id": row.scholarship_id,
            "institution_id": row.institution_id,
            "institution_name": inst.official_name if inst else None,
            "official_domain": inst.official_domain if inst else None,
            "relationship_type": row.relationship_type,
            "relationship_status": row.relationship_status,
            "evidence_source_url": row.evidence_source_url,
            "evidence_source_type": row.evidence_source_type,
            "evidence_summary": row.evidence_summary,
            "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
            "confidence": row.confidence,
            "is_current": row.is_current,
        })
    return out