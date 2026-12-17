"""Shared tombstone locking utility.

Provides a single, canonical implementation for advisory locking across all
tombstone-related pathways: permanent deletion, canonical ingestion, and
legacy seed/bootstrap.

Key design decisions:
- One lock key derivation function used by all three paths.
- PostgreSQL: transaction-scoped advisory locks via pg_advisory_xact_lock.
- SQLite: BEGIN IMMEDIATE transaction serialization (no cross-process safety
  claim, but safe for single-process test/seed scenarios).
- Lock keys are deterministic, signed 64-bit integers compatible with
  PostgreSQL bigint.
- No Python runtime-dependent hash() usage.
- Identical identity inputs produce identical lock keys across all paths.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# Must match the attributes set by app.database._install_sqlite_begin_immediate.
_SQLITE_IMMEDIATE_ATTR = "_sz_sqlite_begin_immediate"
_SQLITE_IMMEDIATE_REQUESTED = "_sz_sqlite_begin_immediate_requested"


class LockError(RuntimeError):
    """Raised when a tombstone lock cannot be acquired safely.

    Failing closed is mandatory: a missing lock must never silently degrade
    into an unprotected check/write.
    """


def _compute_canonical_lock_key(
    official_source_url: Optional[str],
    application_link: Optional[str],
    legacy_id: Optional[int],
    title: Optional[str],
    country: Optional[str],
    degree: Optional[str],
) -> int:
    """Alias for :func:`compute_canonical_lock_key` (pre-public naming)."""
    return compute_canonical_lock_key(
        official_source_url=official_source_url,
        application_link=application_link,
        legacy_id=legacy_id,
        title=title,
        country=country,
        degree=degree,
    )


def _normalize_tombstone_url(value: Optional[str]) -> Optional[str]:
    """Alias for :func:`_normalize_url` used by tombstone matching."""
    return _normalize_url(value)


def _normalize_tombstone_text(value: Optional[str]) -> Optional[str]:
    """Alias for :func:`_normalize_text` used by tombstone matching."""
    return _normalize_text(value)


def _acquire_tombstone_lock(session: Session, lock_key: int) -> None:
    """Alias for :func:`acquire_tombstone_lock` (pre-public naming)."""
    acquire_tombstone_lock(session, lock_key)


def _normalize_url(url: Optional[str]) -> Optional[str]:
    """Normalize a URL for consistent identity comparison."""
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


def _normalize_text(value: Optional[str]) -> Optional[str]:
    """Normalize text for consistent fingerprinting."""
    if value is None:
        return None
    text = str(value).strip().lower()
    return text if text else None


def compute_canonical_lock_key(
    official_source_url: Optional[str],
    application_link: Optional[str],
    legacy_id: Optional[int],
    title: Optional[str],
    country: Optional[str],
    degree: Optional[str],
) -> int:
    """
    Compute a deterministic signed 64-bit advisory lock key from canonical identity fields.

    This is the SINGLE source of truth for lock key derivation across all paths:
    - Deletion (execute_deletion)
    - Canonical ingestion (scholarship_ingestion._is_tombstoned)
    - Legacy seed (seed._is_tombstoned_for_seed)

    Uses: normalized URLs, legacy_id, primary title, country, degree.
    Does NOT include legacy_titles to ensure consistent cross-path locking.

    Returns: signed 64-bit integer (0 to 2^63-1) compatible with pg_advisory_xact_lock.
    """
    # URLs (same canonical fields as tombstone matching priority 1)
    urls = []
    for u in (official_source_url, application_link):
        nu = _normalize_url(u)
        if nu:
            urls.append(nu)
    urls.sort()
    url_part = "|".join(urls) if urls else ""

    # Legacy ID (same as tombstone matching priority 2)
    legacy_part = str(legacy_id) if legacy_id is not None else ""

    # Primary title/country/degree fingerprint (same as tombstone matching priority 3/4)
    # Use ONLY the primary title (not legacy_titles) for lock key consistency
    record_country = _normalize_text(country)
    record_degree = _normalize_text(degree)
    record_title = _normalize_text(title)

    candidate_fps = set()
    if record_title and (record_country or record_degree):
        fp_src = "|".join(str(x or "") for x in (record_title, record_country, record_degree))
        candidate_fps.add(hashlib.sha256(fp_src.encode("utf-8")).hexdigest())

    fp_part = "|".join(sorted(candidate_fps)) if candidate_fps else ""

    # Combine all parts into a single string and hash to 64-bit integer
    combined = f"url:{url_part}|legacy:{legacy_part}|fp:{fp_part}"
    lock_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest()
    # Use first 16 hex chars (64 bits) for advisory lock, clamp to signed 64-bit range
    lock_key = int(lock_hash[:16], 16)
    # pg_advisory_xact_lock expects signed bigint, so clamp to 2^63-1
    return lock_key % (2**63)


def _is_postgresql(engine: Engine) -> bool:
    """Check if the engine is PostgreSQL."""
    return getattr(engine.dialect, "name", "") == "postgresql"


def _is_sqlite(engine: Engine) -> bool:
    """Check if the engine is SQLite."""
    name = getattr(engine.dialect, "name", "")
    return name in ("sqlite", "sqlite+pysqlite")


def _ensure_sqlite_immediate(session: Session) -> None:
    """Ensure the session's SQLite transaction holds the write lock (BEGIN IMMEDIATE)."""
    engine = session.get_bind()
    if not getattr(engine, _SQLITE_IMMEDIATE_ATTR, False):
        raise LockError(
            "SQLite engine is not configured for IMMEDIATE transactions; refusing "
            "to run a tombstone check without a write lock. Use the application "
            "engine (app.database.get_engine) or configure isolation_level=None "
            "with a BEGIN IMMEDIATE 'begin' listener."
        )

    if session.in_transaction():
        # A deferred transaction may already be active (autoflush/SELECT before the
        # tombstone check). SQLite cannot upgrade a deferred transaction to
        # IMMEDIATE. If no writes are pending, roll back the read-only transaction
        # and restart as IMMEDIATE so the lock is real. If writes are pending,
        # fail closed.
        has_pending_writes = bool(session.new or session.dirty or session.deleted)
        if has_pending_writes:
            print(f"DEBUG: session.new={session.new}, session.dirty={session.dirty}, session.deleted={session.deleted}")
            raise LockError(
                "SQLite transaction is already active with pending writes before "
                "tombstone lock acquisition; refusing to continue because a deferred "
                "transaction cannot be safely upgraded to BEGIN IMMEDIATE."
            )
        # Read-only autobegun transaction: safe to restart as IMMEDIATE.
        session.rollback()

    session.begin()
    # Request BEGIN IMMEDIATE for the lazy begin triggered by connection checkout.
    try:
        from app.database import request_sqlite_begin_immediate, reset_sqlite_begin_immediate

        token = request_sqlite_begin_immediate()
    except Exception:
        token = None
    try:
        conn = session.connection()
        # Also set the per-connection marker (used by the listener as a fallback).
        conn.info[_SQLITE_IMMEDIATE_REQUESTED] = True
    finally:
        if token is not None:
            try:
                from app.database import reset_sqlite_begin_immediate as _reset

                _reset(token)
            except Exception:
                pass


def acquire_tombstone_lock(session: Session, lock_key: int) -> None:
    """Acquire the canonical tombstone lock for ``lock_key``.

    PostgreSQL: transaction-scoped advisory lock (``pg_advisory_xact_lock``),
    released on commit/rollback.

    SQLite: the transaction must already be IMMEDIATE (the application engine
    installs a BEGIN IMMEDIATE "begin" listener). If no transaction is active,
    one is started so it becomes IMMEDIATE. A missing or unsupported lock
    raises :class:`LockError`; it never falls back to an unlocked operation.

    The lock must be acquired before the tombstone check and held until the
    enclosing transaction commits or rolls back.
    """
    if isinstance(lock_key, bool) or not isinstance(lock_key, int):
        raise LockError(f"Lock key must be an int, got {type(lock_key).__name__}")
    if not (0 <= lock_key <= 2**63 - 1):
        raise LockError(f"Lock key {lock_key} is outside the signed 64-bit range")

    engine = session.get_bind()
    dialect = getattr(engine.dialect, "name", "")

    if _is_postgresql(engine):
        # Transaction-scoped: released when the enclosing transaction ends.
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
        logger.debug("Acquired PostgreSQL advisory lock for key %s", lock_key)
        return

    if _is_sqlite(engine):
        _ensure_sqlite_immediate(session)
        logger.debug("Acquired SQLite IMMEDIATE transaction for lock key %s", lock_key)
        return

    # Unknown dialect: fail closed rather than claim protection we do not have.
    raise LockError(
        f"Unsupported database dialect {dialect!r}: refusing to run without a "
        f"tombstone lock for key {lock_key}"
    )


def release_tombstone_lock(session: Session, lock_key: int) -> None:
    """
    Release a tombstone lock.

    Note: For PostgreSQL, pg_advisory_xact_lock is transaction-scoped and
    automatically released on commit/rollback. For SQLite, the transaction
    serialization is also transaction-scoped. This function is a no-op but
    provided for API symmetry and future extensibility.
    """
    # Both our locking strategies are transaction-scoped and auto-release.
    # No explicit release needed.
    logger.debug("Tombstone lock for key %s will be released on transaction end", lock_key)


def is_tombstoned(
    session: Session,
    official_source_url: Optional[str],
    application_link: Optional[str],
    legacy_id: Optional[int],
    title: Optional[str],
    country: Optional[str],
    degree: Optional[str],
    legacy_titles: tuple[str, ...] = (),
) -> bool:
    """
    Check if a scholarship identity is tombstoned (blocked from re-import).

    This is the unified tombstone check used by all three paths.
    Acquires the appropriate advisory lock before checking to prevent races
    with concurrent deletion.

    Args:
        session: SQLAlchemy session
        official_source_url: Primary official source URL
        application_link: Application link URL (legacy)
        legacy_id: Legacy numeric ID
        title: Primary scholarship title
        country: Country
        degree: Degree level
        legacy_titles: Legacy title variants (used for matching, NOT for lock key)

    Returns:
        True if the identity is tombstoned and import should be blocked.
    """
    from ..models import DeletedClosedScholarship
    from sqlalchemy import select

    # Compute the canonical lock key (without legacy_titles)
    lock_key = compute_canonical_lock_key(
        official_source_url=official_source_url,
        application_link=application_link,
        legacy_id=legacy_id,
        title=title,
        country=country,
        degree=degree,
    )

    # Acquire lock to serialize with deletion
    acquire_tombstone_lock(session, lock_key)

    # Normalize URLs for matching
    urls = set()
    for u in (official_source_url, application_link):
        nu = _normalize_url(u)
        if nu:
            urls.add(nu)

    # Load all tombstones
    tombstones = session.scalars(select(DeletedClosedScholarship)).all()

    record_country = _normalize_text(country)
    record_degree = _normalize_text(degree)

    # Candidate titles include the incoming title and legacy titles
    candidate_titles = []
    for t in [title] + list(legacy_titles or ()):
        nt = _normalize_text(t)
        if nt and nt not in [_normalize_text(x) for x in candidate_titles]:
            candidate_titles.append(t)

    # Build fingerprint set from candidate titles
    candidate_fps = set()
    for t in candidate_titles:
        fp_src = "|".join(str(x or "") for x in (t, record_country, record_degree))
        candidate_fps.add(hashlib.sha256(fp_src.encode("utf-8")).hexdigest())

    matched_tombstones = set()
    for ts in tombstones:
        ts_urls = set()
        for u in (ts.official_source_url, ts.application_link):
            nu = _normalize_url(u)
            if nu:
                ts_urls.add(nu)

        # 1. Exact URL match (strongest).
        if urls and ts_urls and (urls & ts_urls):
            matched_tombstones.add(ts.id)
            continue

        # 2. Legacy ID match (stable immutable identity).
        if legacy_id is not None and getattr(ts, "legacy_id", None) is not None and legacy_id == ts.legacy_id:
            matched_tombstones.add(ts.id)
            continue

        # 3. Exact fingerprint match (title/country/degree, including legacy titles).
        if getattr(ts, "record_fingerprint", None) and (ts.record_fingerprint in candidate_fps):
            matched_tombstones.add(ts.id)
            continue

        # 4. Direct title + country + degree match for tombstones without fingerprint.
        ts_title = _normalize_text(getattr(ts, "title", None))
        if ts_title in [_normalize_text(t) for t in candidate_titles]:
            ts_country = _normalize_text(getattr(ts, "country", None))
            ts_degree = _normalize_text(getattr(ts, "degree", None))
            if ts_country in (None, record_country) and ts_degree in (None, record_degree):
                if record_country is not None or record_degree is not None:
                    matched_tombstones.add(ts.id)
                    continue

    if not matched_tombstones:
        # Legacy URL-less tombstones: fingerprint comparison (existing behaviour).
        url_less_tombstones = [
            ts for ts in tombstones
            if not any(_normalize_url(u) for u in (ts.official_source_url, ts.application_link))
        ]
        if url_less_tombstones:
            for ts in url_less_tombstones:
                if getattr(ts, "record_fingerprint", None) and ts.record_fingerprint in candidate_fps:
                    matched_tombstones.add(ts.id)

    if not matched_tombstones:
        return False

    # Ambiguity: multiple distinct tombstones matched. Fail safe: block import
    if len(matched_tombstones) > 1:
        logger.warning(
            "ambiguous tombstone match for %r: %d candidates; blocking import",
            title,
            len(matched_tombstones),
        )
    return True


def _is_tombstoned_no_lock(
    session: Session,
    official_source_url: Optional[str],
    application_link: Optional[str],
    legacy_id: Optional[int],
    title: Optional[str],
    country: Optional[str],
    degree: Optional[str],
    legacy_titles: tuple[str, ...] = (),
) -> bool:
    """
    Check if a scholarship identity is tombstoned WITHOUT acquiring the lock.

    This is used when the caller has already acquired the tombstone lock
    (e.g., in upsert_verified_scholarships where the lock is acquired upfront).

    Args match is_tombstoned() - see that function for full documentation.
    """
    from ..models import DeletedClosedScholarship
    from sqlalchemy import select

    # Normalize URLs for matching
    urls = set()
    for u in (official_source_url, application_link):
        nu = _normalize_url(u)
        if nu:
            urls.add(nu)

    # Load all tombstones
    tombstones = session.scalars(select(DeletedClosedScholarship)).all()

    record_country = _normalize_text(country)
    record_degree = _normalize_text(degree)

    # Candidate titles include the incoming title and legacy titles
    candidate_titles = []
    for t in [title] + list(legacy_titles or ()):
        nt = _normalize_text(t)
        if nt and nt not in [_normalize_text(x) for x in candidate_titles]:
            candidate_titles.append(t)

    # Build fingerprint set from candidate titles
    candidate_fps = set()
    for t in candidate_titles:
        fp_src = "|".join(str(x or "") for x in (t, record_country, record_degree))
        candidate_fps.add(hashlib.sha256(fp_src.encode("utf-8")).hexdigest())

    matched_tombstones = set()
    for ts in tombstones:
        ts_urls = set()
        for u in (ts.official_source_url, ts.application_link):
            nu = _normalize_url(u)
            if nu:
                ts_urls.add(nu)

        # 1. Exact URL match (strongest).
        if urls and ts_urls and (urls & ts_urls):
            matched_tombstones.add(ts.id)
            continue

        # 2. Legacy ID match (stable immutable identity).
        if legacy_id is not None and getattr(ts, "legacy_id", None) is not None and legacy_id == ts.legacy_id:
            matched_tombstones.add(ts.id)
            continue

        # 3. Exact fingerprint match (title/country/degree, including legacy titles).
        if getattr(ts, "record_fingerprint", None) and (ts.record_fingerprint in candidate_fps):
            matched_tombstones.add(ts.id)
            continue

        # 4. Direct title + country + degree match for tombstones without fingerprint.
        ts_title = _normalize_text(getattr(ts, "title", None))
        if ts_title in [_normalize_text(t) for t in candidate_titles]:
            ts_country = _normalize_text(getattr(ts, "country", None))
            ts_degree = _normalize_text(getattr(ts, "degree", None))
            if ts_country in (None, record_country) and ts_degree in (None, record_degree):
                if record_country is not None or record_degree is not None:
                    matched_tombstones.add(ts.id)
                    continue

    if not matched_tombstones:
        # Legacy URL-less tombstones: fingerprint comparison (existing behaviour).
        url_less_tombstones = [
            ts for ts in tombstones
            if not any(_normalize_url(u) for u in (ts.official_source_url, ts.application_link))
        ]
        if url_less_tombstones:
            for ts in url_less_tombstones:
                if getattr(ts, "record_fingerprint", None) and ts.record_fingerprint in candidate_fps:
                    matched_tombstones.add(ts.id)

    if not matched_tombstones:
        return False

    # Ambiguity: multiple distinct tombstones matched. Fail safe: block import
    if len(matched_tombstones) > 1:
        logger.warning(
            "ambiguous tombstone match for %r: %d candidates; blocking import",
            title,
            len(matched_tombstones),
        )
        return True

    return True

    return True