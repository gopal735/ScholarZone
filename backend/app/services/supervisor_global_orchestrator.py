"""Resumable global supervisor discovery orchestrator."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Scholarship
from ..models_supervisor import ScholarshipSupervisorCoverage
from .supervisor_discovery import discover_for_scholarship
from .supervisor_applicability import classify_applicability, persist_applicability


def eligible_uncovered_ids(db: Session, *, reference_date=None) -> list[int]:
    from .supervisor_coverage import mission_eligible_ids

    universe_ids = mission_eligible_ids(db, reference_date=reference_date)
    covered = {
        r[0]
        for r in db.execute(select(ScholarshipSupervisorCoverage.scholarship_id)).all()
    }
    return [sid for sid in universe_ids if sid not in covered]


def process_one(db_factory, scholarship_id: int, *, reference_date=None) -> dict[str, Any]:
    session = db_factory()
    try:
        sch = session.get(Scholarship, scholarship_id)
        if sch is None:
            return {"id": scholarship_id, "status": "missing_scholarship"}
        from .supervisor_coverage import mission_eligible_ids

        eligible_ids = set(mission_eligible_ids(session, reference_date=reference_date))
        if scholarship_id not in eligible_ids:
            return {"id": scholarship_id, "status": "excluded_not_eligible"}
        # applicability classification (default unknown unless official evidence)
        classification = classify_applicability(sch, official_text=None)
        persist_applicability(session, sch, classification)
        outcome = discover_for_scholarship(session, sch)
        # Persist evidence-backed academic host mappings from any verified links.
        try:
            from .supervisor_institution_registry import link_scholarship_academic_host_from_verified_links
            link_scholarship_academic_host_from_verified_links(session, scholarship_id)
        except Exception:
            pass
        session.commit()
        return {
            "id": scholarship_id,
            "status": outcome.status,
            "pages_fetched": outcome.pages_fetched,
            "professors_found": outcome.professors_found,
            "applicability": classification["applicability_status"],
        }
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        try:
            from .supervisor_coverage import ensure_coverage_row

            row, _ = ensure_coverage_row(session, scholarship_id)
            row.status = "failed_unknown"
            row.last_error_summary = f"{type(exc).__name__}: {exc}"[:500]
            row.last_checked_at = datetime.now(timezone.utc)
            session.commit()
        except Exception:
            session.rollback()
        return {"id": scholarship_id, "status": "failed_unknown", "error": f"{type(exc).__name__}: {exc}"[:200]}
    finally:
        session.close()


def process_batch(db: Session, batch_size: int = 10, checkpoint_path: str | None = None) -> dict[str, Any]:
    from ..database import get_session_factory

    factory = get_session_factory()
    ids = eligible_uncovered_ids(db)
    # DB is the source of truth for what is uncovered; the checkpoint is only
    # an audit trail and must never cause a record to be skipped without a
    # coverage row backing it.
    to_process = list(ids)[:batch_size]
    results = []
    completed: set[int] = set()
    for sid in to_process:
        res = process_one(factory, sid)
        results.append(res)
        # only count as completed when a coverage row now exists
        try:
            chk = factory()
            from app.models_supervisor import ScholarshipSupervisorCoverage
            exists = chk.execute(__import__("sqlalchemy").select(ScholarshipSupervisorCoverage).where(ScholarshipSupervisorCoverage.scholarship_id == sid)).scalar_one_or_none()
            chk.close()
            if exists is not None:
                completed.add(sid)
        except Exception:
            pass
        if checkpoint_path:
            Path(checkpoint_path).write_text(
                json.dumps(
                    {
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "completed_ids": sorted(completed),
                        "last_processed_id": sid,
                        "remaining_count": len([i for i in ids if i not in completed]),
                    },
                    indent=2,
                )
            )
    return {
        "batch_size": batch_size,
        "processed_this_batch": len(results),
        "results": results,
        "remaining_uncovered": len([i for i in ids if i not in completed]),
        "total_uncovered_at_start": len(ids),
    }

def eligible_unresolved_ids(db: Session, statuses=None, *, reference_date=None) -> list[int]:
    """Eligible scholarship IDs whose coverage outcome is still unresolved/retryable."""
    if statuses is None:
        statuses = [
            "source_blocked",
            "source_requires_rendering",
            "no_verified_supervisor_found",
            "search_pending",
        ]
    from .supervisor_coverage import mission_eligible_ids

    universe_ids = set(mission_eligible_ids(db, reference_date=reference_date))
    rows = db.execute(
        select(ScholarshipSupervisorCoverage.scholarship_id, ScholarshipSupervisorCoverage.status).where(
            ScholarshipSupervisorCoverage.status.in_(statuses)
        )
    ).all()
    return sorted({sid for sid, _ in rows if sid in universe_ids})


def process_retry_batch(db: Session, batch_size: int = 10, checkpoint_path: str | None = None, statuses=None) -> dict[str, Any]:
    from ..database import get_session_factory

    factory = get_session_factory()
    ids = eligible_unresolved_ids(db, statuses=statuses)
    already_done = set()
    if checkpoint_path and Path(checkpoint_path).exists():
        try:
            already_done = set(json.loads(Path(checkpoint_path).read_text()).get("completed_ids", []))
        except Exception:
            already_done = set()
    ids = [i for i in ids if i not in already_done]
    to_process = list(ids)[:batch_size]
    results = []
    completed: set[int] = set(already_done)
    for sid in to_process:
        res = process_one(factory, sid)
        results.append(res)
        try:
            chk = factory()
            from app.models_supervisor import ScholarshipSupervisorCoverage

            exists = chk.execute(
                __import__("sqlalchemy").select(ScholarshipSupervisorCoverage).where(
                    ScholarshipSupervisorCoverage.scholarship_id == sid
                )
            ).scalar_one_or_none()
            chk.close()
            if exists is not None:
                completed.add(sid)
        except Exception:
            pass
        if checkpoint_path:
            Path(checkpoint_path).write_text(
                json.dumps(
                    {
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "completed_ids": sorted(already_done | completed),
                        "last_processed_id": sid,
                        "remaining_count": len([i for i in ids if i not in completed]),
                    },
                    indent=2,
                )
            )
    return {
        "batch_size": batch_size,
        "processed_this_batch": len(results),
        "results": results,
        "remaining_uncovered": len([i for i in ids if i not in completed]),
        "total_unresolved_at_start": len(ids),
    }
