"""Evidence-backed canonical institution registry helpers.

Builds/updates `institutions` and links them to scholarships via
`scholarship_institution_relationships` using only verified evidence already
present in the database (verified professor profiles and their official
profile URLs). No institutions are fabricated.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.orm import Session


def _normalize_domain(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = (urlparse(url).hostname or "").lower().strip()
    except Exception:
        return None
    if not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    return host or None


def _looks_like_domain_name(name: str | None) -> bool:
    if not name:
        return True
    n = name.strip().lower()
    return "." in n and " " not in n


def ensure_institution_from_verified_profile(db: Session, profile: dict) -> int | None:
    """Upsert a canonical institution from a verified professor profile.

    Evidence: official_profile_url on the institution's own domain and the
    verified professor profile row. Returns institution id or None.
    """
    domain = _normalize_domain(profile.get("official_profile_url"))
    name = (profile.get("institution_name") or "").strip()
    if not domain or not name:
        return None

    # Official name: prefer plausible name; fallback to domain (never invented).
    official_name = name if not _looks_like_domain_name(name) else domain
    canonical_url = f"https://{domain}"
    now = datetime.now(timezone.utc)
    evidence = {
        "source": "verified_professor_profile",
        "profile_id": profile.get("id"),
        "official_profile_url": profile.get("official_profile_url"),
        "institution_name_observed": name,
        "verified_at": profile.get("last_verified_at").isoformat() if profile.get("last_verified_at") else None,
    }

    row = db.execute(
        text("SELECT id, official_name, source_evidence FROM institutions WHERE official_domain = :d"),
        {"d": domain},
    ).fetchone()
    if row:
        inst_id = row[0]
        # Merge evidence; don't downgrade a good name to domain.
        existing_evidence = row[2] if isinstance(row[2], dict) else {}
        profiles = existing_evidence.get("profiles", [])
        if profile.get("id") not in profiles:
            profiles.append(profile.get("id"))
        existing_evidence["profiles"] = profiles
        existing_evidence["last_seen"] = now.isoformat()
        # Upgrade name if existing is domain-like and new is better
        existing_name = row[1] or ""
        new_name = existing_name
        if _looks_like_domain_name(existing_name) and not _looks_like_domain_name(official_name):
            new_name = official_name
        db.execute(
            text(
                "UPDATE institutions SET official_name=:n, canonical_url=COALESCE(canonical_url,:u), "
                "source_evidence=CAST(:e AS json), verification_status='verified', updated_at=:now WHERE id=:id"
            ),
            {"n": new_name, "u": canonical_url, "e": json_dumps(existing_evidence), "now": now, "id": inst_id},
        )
        return inst_id

    db.execute(
        text(
            "INSERT INTO institutions (official_name,country,official_domain,canonical_url,verification_status,source_evidence,created_at,updated_at) "
            "VALUES (:n,:c,:d,:u,'verified',CAST(:e AS json),:now,:now)"
        ),
        {
            "n": official_name,
            "c": None,
            "d": domain,
            "u": canonical_url,
            "e": json_dumps({"profiles": [profile.get("id")], "first_profile": evidence, "created_from": "verified_professor_profile"}),
            "now": now,
        },
    )
    inst_id = db.execute(text("SELECT id FROM institutions WHERE official_domain=:d"), {"d": domain}).scalar_one()
    return int(inst_id)


def json_dumps(obj) -> str:
    import json

    return json.dumps(obj, default=str)


def link_scholarship_academic_host_from_verified_links(db: Session, scholarship_id: int) -> int:
    """Create academic_host relationships for a scholarship based on verified
    professor links. Only uses existing verified links as evidence. Idempotent.
    """
    rows = db.execute(
        text(
            """
            SELECT l.id, l.evidence_source_url, l.evidence_source_type, l.verification_status,
                   p.id as prof_id, p.institution_name, p.official_profile_url, p.last_verified_at,
                   s.country
            FROM scholarship_professor_links l
            JOIN professor_profiles p ON p.id = l.professor_id
            JOIN scholarships s ON s.id = l.scholarship_id
            WHERE l.scholarship_id = :sid
              AND l.verification_status IN ('verified','verified_supervisor','verified_potential_supervisor')
              AND p.profile_status = 'active'
              AND p.entity_type = 'REAL_PERSON_FACULTY'
            """
        ),
        {"sid": scholarship_id},
    ).fetchall()
    created = 0
    now = datetime.now(timezone.utc)
    for r in rows:
        profile = {
            "id": r[4],
            "institution_name": r[5],
            "official_profile_url": r[6],
            "last_verified_at": r[7],
            "country": r[8],
        }
        inst_id = ensure_institution_from_verified_profile(db, profile)
        if not inst_id:
            continue
        evidence_url = r[1] or r[6]
        # upsert relationship
        exists = db.execute(
            text(
                "SELECT id FROM scholarship_institution_relationships "
                "WHERE scholarship_id=:sid AND institution_id=:iid AND relationship_type='academic_host'"
            ),
            {"sid": scholarship_id, "iid": inst_id},
        ).fetchone()
        if exists:
            db.execute(
                text(
                    "UPDATE scholarship_institution_relationships SET relationship_status='VERIFIED_SINGLE_HOST', "
                    "evidence_source_url=:url, evidence_source_type='verified_faculty_link', evidence_summary=:es, "
                    "resolved_at=:now, confidence=90, is_current=true, updated_at=:now WHERE id=:id"
                ),
                {
                    "url": evidence_url,
                    "es": f"Derived from verified faculty link {r[0]} (profile {r[4]})",
                    "now": now,
                    "id": exists[0],
                },
            )
        else:
            db.execute(
                text(
                    "INSERT INTO scholarship_institution_relationships "
                    "(scholarship_id,institution_id,relationship_type,relationship_status,evidence_source_url,evidence_source_type,evidence_summary,resolved_at,confidence,is_current,created_at,updated_at) "
                    "VALUES (:sid,:iid,'academic_host','VERIFIED_SINGLE_HOST',:url,'verified_faculty_link',:es,:now,90,true,:now,:now)"
                ),
                {
                    "sid": scholarship_id,
                    "iid": inst_id,
                    "url": evidence_url,
                    "es": f"Derived from verified faculty link {r[0]} (profile {r[4]})",
                    "now": now,
                },
            )
            created += 1
    return created


def backfill_institutions_and_hosts(db: Session) -> dict:
    """Populate institutions and academic_host relationships from all verified
    faculty links for eligible scholarships. Idempotent. Returns counts."""
    from ..repositories.scholarships import public_visibility_conditions
    from ..models import Scholarship

    eligible_ids = [r[0] for r in db.execute(
        __import__("sqlalchemy").select(Scholarship.id).where(*public_visibility_conditions())
    ).all()]
    # only scholarships that have verified links
    linked_ids = [r[0] for r in db.execute(
        text(
            "SELECT DISTINCT l.scholarship_id FROM scholarship_professor_links l "
            "JOIN scholarships s ON s.id=l.scholarship_id "
            "WHERE l.verification_status IN ('verified','verified_supervisor','verified_potential_supervisor')"
        )
    ).all()]
    target_ids = [sid for sid in linked_ids if sid in set(eligible_ids)]
    created = 0
    for sid in target_ids:
        created += link_scholarship_academic_host_from_verified_links(db, sid)
    db.commit()
    inst_count = db.execute(text("SELECT count(*) FROM institutions")).scalar() or 0
    rel_count = db.execute(text("SELECT count(*) FROM scholarship_institution_relationships")).scalar() or 0
    return {"eligible_linked_scholarships": len(target_ids), "relationships_created": created, "institutions": inst_count, "relationships_total": rel_count}


__all__ = [
    "backfill_institutions_and_hosts",
    "ensure_institution_from_verified_profile",
    "link_scholarship_academic_host_from_verified_links",
]
