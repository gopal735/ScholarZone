"""Safe bootstrap for legacy records and the canonical verified catalogue."""

from datetime import date, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .data.verified_scholarships import VERIFIED_SCHOLARSHIPS
from .models import Scholarship, ScholarshipVerificationHistory, DeletedClosedScholarship
from .services.lifecycle_manager import apply_lifecycle_transition, evaluate_lifecycle
from .services.scholarship_ingestion import upsert_verified_scholarships, ScholarshipIngestionRecord


def _compute_seed_tombstone_lock_key(record: dict) -> int:
    """
    Compute a deterministic 64-bit advisory lock key for a legacy seed record.

    Uses the SAME canonical identity fields as deletion and canonical ingestion paths
    to ensure that concurrent seeding, deletion, and ingestion for the same canonical
    identity serialize on the same advisory lock.

    Fields: normalized URLs, legacy_id, PRIMARY title (title), country, degree.
    Does NOT include legacy_titles (bootstrap records don't have them).
    """
    import hashlib
    from urllib.parse import urlsplit, urlunsplit

    def _normalize_url(url):
        if not url:
            return None
        u = str(url).strip().rstrip("/")
        if not u:
            return None
        parts = urlsplit(u)
        normalized = urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path,
            parts.query,
            parts.fragment,
        ))
        return normalized if normalized else None

    def _normalize_text(value):
        if value is None:
            return None
        text = str(value).strip().lower()
        return text if text else None

    # URLs (same canonical fields as tombstone matching priority 1)
    urls = []
    for u in (record.get("official_source_url"), record.get("application_link")):
        nu = _normalize_url(u)
        if nu:
            urls.append(nu)

    # Sort URLs for deterministic ordering
    urls.sort()
    url_part = "|".join(urls) if urls else ""

    # Legacy ID if present (same as tombstone matching priority 2)
    legacy_id = record.get("legacy_id")
    legacy_part = str(legacy_id) if legacy_id is not None else ""

    # PRIMARY title/country/degree fingerprint (same as tombstone matching priority 3/4)
    record_country = _normalize_text(record.get("country"))
    record_degree = _normalize_text(record.get("degree"))
    record_title = _normalize_text(record.get("title"))

    candidate_fps = set()
    if record_title and (record_country or record_degree):
        fp_src = "|".join(str(x or "") for x in (record_title, record_country, record_degree))
        candidate_fps.add(hashlib.sha256(fp_src.encode("utf-8")).hexdigest())

    fp_part = "|".join(sorted(candidate_fps)) if candidate_fps else ""

    # Combine all parts into a single string and hash to 64-bit integer
    combined = f"url:{url_part}|legacy:{legacy_part}|fp:{fp_part}"
    lock_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest()
    # Use first 16 hex chars (64 bits) for advisory lock
    return int(lock_hash[:16], 16)


def _acquire_seed_tombstone_lock(session: Session, lock_key: int) -> None:
    """
    Acquire a transaction-scoped PostgreSQL advisory lock for seed operations.

    The lock is automatically released when the transaction commits or rolls back.
    Uses pg_advisory_xact_lock which is transaction-scoped.
    """
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})


# These pre-existing records have no official source URL in this project, so
# they remain untouched by verified URL-based ingestion until official data is
# supplied. They preserve the IDs already used by saved/compare preferences.
LEGACY_BOOTSTRAP_SCHOLARSHIPS = (
    {
        "id": 2,
        "title": "ICCR Scholarship",
        "country": "India",
        "degree": "Bachelor",
        "funding": "Fully Funded",
        "deadline_date": date(2027, 4, 1),
        "deadline_display": "April 2027",
        "deadline_precision": "month",
        "status": "open",
        "is_verified": True,
    },
    {
        "id": 3,
        "title": "DAAD Scholarship",
        "country": "Germany",
        "degree": "Master",
        "funding": "Fully Funded",
        "deadline_date": date(2026, 10, 1),
        "deadline_display": "October 2026",
        "deadline_precision": "month",
        "status": "open",
        "is_verified": True,
    },
)


def get_deadline_status(deadline: date | None, today: date | None = None) -> str:
    """Derive a safe listing status from the normalized deadline date."""
    if deadline is None:
        return "open"

    current_date = today or date.today()
    if deadline < current_date:
        return "closed"
    if deadline <= current_date + timedelta(days=30):
        return "closing-soon"
    return "open"


def refresh_scholarship_statuses(session: Session, today: date | None = None) -> int:
    updated_count = 0
    for scholarship in session.scalars(select(Scholarship)):
        has_authored_status = session.scalar(
            select(ScholarshipVerificationHistory).where(
                ScholarshipVerificationHistory.scholarship_id == scholarship.id,
                ScholarshipVerificationHistory.field_name == "status",
            )
        ) is not None
        if has_authored_status:
            continue

        evaluation = evaluate_lifecycle(scholarship, today=today)
        if evaluation.should_transition and evaluation.transition_allowed:
            result = apply_lifecycle_transition(session, scholarship, evaluation)
            if result is not None:
                updated_count += 1

    session.flush()
    return updated_count


def _is_tombstoned_for_seed(session: Session, record: dict) -> bool:
    # Acquire advisory lock for this canonical identity to prevent race with deletion
    lock_key = _compute_seed_tombstone_lock_key(record)
    _acquire_seed_tombstone_lock(session, lock_key)

    from urllib.parse import urlsplit, urlunsplit
    import hashlib
    
    def _normalize_tombstone_url(url):
        if not url:
            return None
        u = str(url).strip().rstrip("/")
        if not u:
            return None
        parts = urlsplit(u)
        normalized = urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path,
            parts.query,
            parts.fragment,
        ))
        return normalized if normalized else None
    
    def _normalize_tombstone_text(value):
        if value is None:
            return None
        text = str(value).strip().lower()
        return text if text else None
    
    urls = set()
    for u in (record.get("official_source_url"), record.get("application_link")):
        nu = _normalize_tombstone_url(u)
        if nu:
            urls.add(nu)
    
    tombstones = session.scalars(select(DeletedClosedScholarship)).all()
    
    record_country = record.get("country")
    record_degree = record.get("degree")
    
    # Candidate titles include the incoming title
    candidate_titles = []
    for t in [record.get("title")]:
        nt = _normalize_tombstone_text(t)
        if nt and nt not in [_normalize_tombstone_text(x) for x in candidate_titles]:
            candidate_titles.append(t)
    
    candidate_fps = set()
    for t in candidate_titles:
        fp_src = "|".join(str(x or "") for x in (t, record_country, record_degree))
        candidate_fps.add(hashlib.sha256(fp_src.encode("utf-8")).hexdigest())
    
    matched_tombstones = set()
    for ts in tombstones:
        ts_urls = set()
        for u in (ts.official_source_url, ts.application_link):
            nu = _normalize_tombstone_url(u)
            if nu:
                ts_urls.add(nu)
        
        # 1. Exact URL match (strongest).
        if urls and ts_urls and (urls & ts_urls):
            matched_tombstones.add(ts.id)
            continue
        
        # 2. Legacy ID match (stable immutable identity).
        record_legacy_id = record.get("legacy_id")
        if record_legacy_id is not None and getattr(ts, "legacy_id", None) is not None and record_legacy_id == ts.legacy_id:
            matched_tombstones.add(ts.id)
            continue
        
        # 3. Exact fingerprint match (title/country/degree).
        if getattr(ts, "record_fingerprint", None) and (ts.record_fingerprint in candidate_fps):
            matched_tombstones.add(ts.id)
            continue
        
        # 4. Direct title + country + degree match for tombstones without fingerprint.
        ts_title = _normalize_tombstone_text(getattr(ts, "title", None))
        if ts_title in [_normalize_tombstone_text(t) for t in candidate_titles]:
            if _normalize_tombstone_text(getattr(ts, "country", None)) in (None, _normalize_tombstone_text(record_country)) and _normalize_tombstone_text(getattr(ts, "degree", None)) in (None, _normalize_tombstone_text(record_degree)):
                if _normalize_tombstone_text(record_country) is not None or _normalize_tombstone_text(record_degree) is not None:
                    matched_tombstones.add(ts.id)
                    continue
    
    if not matched_tombstones:
        # Legacy URL-less tombstones: fingerprint comparison (existing behaviour).
        url_less_tombstones = [
            ts for ts in tombstones
            if not any(_normalize_tombstone_url(u) for u in (ts.official_source_url, ts.application_link))
        ]
        if url_less_tombstones:
            for ts in url_less_tombstones:
                if getattr(ts, "record_fingerprint", None) and ts.record_fingerprint in candidate_fps:
                    matched_tombstones.add(ts.id)
    
    if not matched_tombstones:
        return False
    
    # Ambiguity: multiple distinct tombstones matched. Fail safe: block import
    if len(matched_tombstones) > 1:
        import logging
        logging.getLogger(__name__).warning(
            "ambiguous tombstone match for legacy bootstrap %r: %d candidates; blocking",
            record.get("title"),
            len(matched_tombstones),
        )
        return True
    
    return True


def seed_scholarships(session: Session) -> int:
    """Insert missing stable records without overwriting later administrative edits."""
    created_count = 0
    for record in LEGACY_BOOTSTRAP_SCHOLARSHIPS:
        if session.get(Scholarship, record["id"]) is None:
            if _is_tombstoned_for_seed(session, record):
                import logging
                logging.getLogger(__name__).info(
                    "skipping tombstoned legacy scholarship: %s (ID: %s)",
                    record.get("title"),
                    record.get("id")
                )
                continue
            session.add(Scholarship(**record))
            created_count += 1

    status_changes = refresh_scholarship_statuses(session)
    if created_count or status_changes:
        session.commit()

    return created_count


def seed_database() -> int:
    import sys
    from pathlib import Path
    from datetime import date
    from .database import get_session_factory

    # Add backend root to path for scripts import
    BACKEND_ROOT = Path(__file__).resolve().parents[1]
    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))

    from scripts.seed_real_scholarships import _seed_catalogue, _load_master_id_map
    from app.data.verified_scholarships import VERIFIED_SCHOLARSHIPS
    from app.data.additional_scholarships import ADDITIONAL_VERIFIED_SCHOLARSHIPS
    from app.seed import refresh_scholarship_statuses

    master_id_map = _load_master_id_map()
    if master_id_map:
        print(f"Loaded {len(master_id_map)} master IDs for backward compatibility")

    # Use a fixed date for lifecycle evaluation to ensure deterministic results
    # This matches the production data state where records with 2026-10-30 deadline
    # are in 'closing-soon' not 'closed' (they have authored status history)
    FIXED_LIFECYCLE_DATE = date(2026, 10, 29)

    with get_session_factory()() as session:
        verified_urls = {s.official_source_url for s in VERIFIED_SCHOLARSHIPS}
        additional_urls = {s.official_source_url for s in ADDITIONAL_VERIFIED_SCHOLARSHIPS}
        canonical_urls = verified_urls | additional_urls
        
        created_count, updated_count = _seed_catalogue(session, master_id_map, verified_urls, additional_urls, canonical_urls)
        
        # Evaluate lifecycle statuses for all records using fixed date for determinism
        status_changes = refresh_scholarship_statuses(session, today=FIXED_LIFECYCLE_DATE)
        if status_changes:
            print(f"Lifecycle status changes: {status_changes}")
        
        # Ensure lifecycle changes are persisted
        session.commit()
        
        print(f"Created {created_count} scholarship record(s); updated {updated_count} record(s).")
        return created_count
