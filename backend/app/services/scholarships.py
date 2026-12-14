"""Business-level operations for scholarship discovery."""

from datetime import date, timedelta
from math import ceil

from sqlalchemy import asc, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from ..models import Scholarship
from ..repositories.scholarships import (
    get_scholarship_by_id,
    list_scholarships,
    public_visibility_conditions,
    detail_visibility_conditions,
)
from ..services.lifecycle_classification import compute_lifecycle, lifecycle_counts
from ..schemas import PaginationMetadata, ScholarshipListResponse, ScholarshipQuery, ScholarshipVerificationUpdate


def get_scholarship_directory(session: Session, query: ScholarshipQuery) -> ScholarshipListResponse:
    scholarships, total = list_scholarships(session, query)
    # Attach server-authoritative lifecycle to each item.
    for s in scholarships:
        try:
            s.lifecycle = compute_lifecycle(s)
        except Exception:
            s.lifecycle = None
    # Lifecycle counts scoped to the active (non-lifecycle) filters.
    count_query = query.model_copy(update={"lifecycle": None, "page": 1, "limit": 100000})
    count_rows, _ = list_scholarships(session, count_query)
    counts = lifecycle_counts(count_rows)
    return ScholarshipListResponse(
        items=scholarships,
        pagination=PaginationMetadata(
            page=query.page,
            limit=query.limit,
            total=total,
            total_pages=ceil(total / query.limit) if total else 0,
        ),
        lifecycle_counts=counts,
    )


def get_scholarship_details(session: Session, scholarship_id: int):
    """The public read path for one scholarship, scoped to the detail universe.

    The directory (/scholarships) uses public_visibility_conditions which excludes
    closed, archived, and quarantined records. The detail endpoint uses
    detail_visibility_conditions which allows closed records for historical
    reference but still excludes archived and quarantined records.

    This separation preserves programme identity: a scholarship whose cycle has
    ended remains accessible at its detail URL for reference, but does not appear
    in the live directory. Archived and quarantined records remain fully hidden.
    """
    scholarship = session.scalar(
        select(Scholarship)
        .where(Scholarship.id == scholarship_id)
        .where(*detail_visibility_conditions())
    )
    if scholarship is None:
        # The caller turns this into the same 404 a missing id produces, so the
        # response cannot be used to discover that a hidden record exists.
        return None

    try:
        scholarship.lifecycle = compute_lifecycle(scholarship)
    except Exception:
        scholarship.lifecycle = None

    # D-008: GET must be side-effect free. Older rows may contain NULL for list
    # fields; normalize in-memory for response compatibility without persisting.
    # Use set_committed_value so SQLAlchemy does not mark the session dirty.
    for field in (
        "eligibility",
        "benefits",
        "coverage",
        "requirements",
        "documents",
        "application_method",
    ):
        if getattr(scholarship, field) is None:
            set_committed_value(scholarship, field, [])

    return scholarship


def pending_review_conditions(today: date | None = None):
    """The one definition of "this record is awaiting a verification decision".

    A record qualifies on any one of three independent grounds, so the queue is
    not merely "status says needs_review": a record can also fall due for periodic
    re-verification, or have never been verified at all. Expressed once here so
    the queue and any count derived from it cannot drift apart.
    """
    return (
        or_(
            Scholarship.verification_status == "needs_review",
            Scholarship.next_verification_due <= (today or date.today()),
            Scholarship.last_verified_date.is_(None),
        )
    )


def get_verification_queue(session: Session) -> list[Scholarship]:
    statement = (
        select(Scholarship)
        .where(pending_review_conditions())
        .order_by(Scholarship.next_verification_due.asc().nullsfirst())
    )
    return list(session.scalars(statement))


def verify_scholarship(session: Session, scholarship_id: int, payload: ScholarshipVerificationUpdate) -> Scholarship | None:
    scholarship = get_scholarship_by_id(session, scholarship_id)
    if scholarship is None:
        return None

    scholarship.last_verified_date = date.today()
    scholarship.next_verification_due = date.today() + timedelta(days=90)
    scholarship.verification_status = payload.verification_status
    scholarship.verified_by = payload.verified_by
    scholarship.verification_notes = payload.verification_notes

    session.commit()
    session.refresh(scholarship)
    return scholarship
