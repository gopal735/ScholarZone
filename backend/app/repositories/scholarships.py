"""Database queries for scholarship discovery."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.orm import Session

from ..models import Scholarship
from ..schemas import ScholarshipQuery, ScholarshipSort, ScholarshipStatus
from ..services.taxonomy import degree_filter_bucket, funding_filter_bucket
from ..services.lifecycle_classification import compute_lifecycle, lifecycle_counts
from ..services.country_policy import excluded_country_sql_condition, is_country_publicly_allowed


def _normalise_optional_filter(value: str | None) -> str | None:
    if value is None:
        return None

    normalised = value.strip()
    return None if not normalised or normalised.casefold() == "all" else normalised


def _escape_like(value: str) -> str:
    """Treat LIKE wildcard characters as literal search text."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _json_array_item_condition(column, value: str):
    """Case-insensitive exact item match for JSON string arrays on SQLite/Postgres.
    
    Uses proper JSON element comparison via text representation with
    word boundaries to avoid false positives from substring matches.
    """
    needle = value.strip().casefold()
    # Match the quoted JSON string element with word boundaries
    # JSON arrays store strings as "value" within the array
    pattern = f'%"{_escape_like(needle)}"%'
    return cast(column, String).ilike(pattern, escape="\\")


def _funding_conditions(column, requested: str) -> list:
    """Match a requested funding filter against stored funding labels.

    A filter value is a question, not a stored string: the catalogue
    holds 96 distinct labels, and comparing with ``==`` returned 3 of 84
    master's programmes for a degree filter and 0 rows for
    ``funding=Tuition Waiver``. The taxonomy maps the request onto the
    words that state the aspect it asks about, so every row that offers
    that aspect answers.

    A request the taxonomy does not recognise keeps exact matching - it
    is a verbatim stored label, a facet name or a typo, and guessing a
    bucket for it would silently widen a filter the caller did not ask
    to widen.
    """
    lowered = func.lower(column)
    bucket = funding_filter_bucket(requested)
    if bucket is None:
        return [lowered == requested.casefold()]

    include, exclude = bucket
    conditions = [or_(*[lowered.like(f"%{_escape_like(word)}%") for word in include])]
    if exclude:
        conditions.append(
            ~or_(*[lowered.like(f"%{_escape_like(word)}%") for word in exclude])
        )
    return conditions


def _degree_conditions(column, requested: str) -> list:
    """Match a requested degree filter against stored degree labels.

    Same contract as :func:`_funding_conditions`: canonical level words
    ("Master", "Bachelor") match every row offering that level, and an
    unrecognised request keeps exact matching.
    """
    lowered = func.lower(column)
    bucket = degree_filter_bucket(requested)
    if bucket is None:
        return [lowered == requested.casefold()]
    return [or_(*[lowered.like(f"%{_escape_like(word)}%") for word in bucket])]


def _utc_today() -> date:
    """Current UTC date. Isolated so tests can freeze the clock."""
    return datetime.now(timezone.utc).date()


def public_visibility_conditions() -> list:
    """The single definition of "this record may be shown publicly in the directory".

    The directory and the homepage statistics both call this. They previously
    carried separate copies of the rule, which is how a homepage ends up
    advertising a total the directory contradicts - a failure that stays
    invisible until somebody compares the two numbers.

    The states are kept deliberately distinct:

    * ``verification_status`` is authoritative for trust labelling, not visibility.
      A record whose verification is ``needs_review`` or ``unverified`` is still
      a legitimate scholarship that belongs in the public catalogue; its trust
      label will reflect the verification state.
    * ``is_verified`` is legacy bookkeeping and must not be used as a visibility
      gate.
    * ``image_verified_at`` is about an *official* image having passed
      validation. Missing images do not make a scholarship illegitimate.
    * A record whose source was merely blocked is not untrustworthy, it is
      unevaluated. Missing images do not make the scholarship illegitimate.
    * ``image_source_type == "wikimedia"`` is a third-party host. It is not an
      official image but the scholarship itself is still legitimate.
    * ``is_archived`` is not a trust question at all. A record is archived when
      its round has closed, and it is excluded unconditionally rather than
      being left to the settings: archiving is a promise that expired
      opportunities are not offered as if they were live, and a configuration
      flag that could switch that off would quietly break the promise.
    * ``status == "closed"`` indicates a genuinely closed/expired scholarship.
      These are excluded from the public catalogue (directory/list).
    * ``verification_status == "quarantined"`` is a security/safety exclusion.
      Quarantined records represent a genuine safety concern and remain hidden.
    * Country-based exclusion: scholarships from excluded countries are hidden
      from all public paths (API, directory, stats, homepage, sitemap, AI Mentor).
      See country_policy.py for the canonical exclusion list. Russia is explicitly
      preserved and must remain visible.
    """
    conditions = [
        Scholarship.verification_status != "quarantined",
        Scholarship.is_archived.is_(False),
        Scholarship.status != "closed",
        # Country exclusion: filter out excluded countries at the database level
        # using the central country_policy SQL function (handles aliases, normalization).
        excluded_country_sql_condition(Scholarship.country),
    ]

    return conditions


def detail_visibility_conditions() -> list:
    """Visibility conditions for the scholarship detail endpoint.

    Unlike the public directory, the detail page allows access to closed records
    for historical reference. This preserves programme identity and allows users
    to reference past cycles. However, archived, quarantined, and country-excluded
    records remain excluded as they represent safety concerns or policy exclusions.
    """
    conditions = [
        Scholarship.verification_status != "quarantined",
        Scholarship.is_archived.is_(False),
        # Country exclusion applies to detail endpoint too - excluded countries
        # are not accessible even for historical reference.
        excluded_country_sql_condition(Scholarship.country),
        # status == "closed" is ALLOWED for historical detail access
    ]

    return conditions


def _filter_conditions(query: ScholarshipQuery):
    conditions = public_visibility_conditions()
    search = _normalise_optional_filter(query.search)
    country = _normalise_optional_filter(query.country)
    degree = _normalise_optional_filter(query.degree)
    funding = _normalise_optional_filter(query.funding)
    department = _normalise_optional_filter(query.department)
    eligible_field = _normalise_optional_filter(query.eligible_field)
    eligible_programme = _normalise_optional_filter(query.eligible_programme)
    programme_type = _normalise_optional_filter(query.programme_type)

    search_terms = [term for term in search.split() if term] if search else []
    if not search_terms and search:
        search_terms = [search]
    for term in search_terms:
        pattern = f"%{_escape_like(term)}%"
        conditions.append(
            or_(
                Scholarship.title.ilike(pattern, escape="\\"),
                Scholarship.description.ilike(pattern, escape="\\"),
                Scholarship.country.ilike(pattern, escape="\\"),
                Scholarship.degree.ilike(pattern, escape="\\"),
                Scholarship.funding.ilike(pattern, escape="\\"),
                Scholarship.program_type.ilike(pattern, escape="\\"),
                cast(Scholarship.departments, String).ilike(pattern, escape="\\"),
                cast(Scholarship.eligible_fields, String).ilike(pattern, escape="\\"),
                cast(Scholarship.eligible_programmes, String).ilike(pattern, escape="\\"),
            )
        )
    if country:
        # Public country filter must not be usable to surface excluded countries.
        if not is_country_publicly_allowed(country):
            conditions.append(Scholarship.id == -1)
        else:
            conditions.append(func.lower(Scholarship.country) == country.casefold())
    if degree:
        conditions.extend(_degree_conditions(Scholarship.degree, degree))
    if funding:
        conditions.extend(_funding_conditions(Scholarship.funding, funding))
    if query.fully_funded is not None:
        if query.fully_funded.value == "unknown":
            conditions.append(Scholarship.fully_funded.is_(None))
        else:
            conditions.append(Scholarship.fully_funded.is_(query.fully_funded.value == "true"))
    if department:
        conditions.append(_json_array_item_condition(Scholarship.departments, department))
    if eligible_field:
        conditions.append(_json_array_item_condition(Scholarship.eligible_fields, eligible_field))
    if eligible_programme:
        conditions.append(_json_array_item_condition(Scholarship.eligible_programmes, eligible_programme))
    if programme_type:
        conditions.append(func.lower(Scholarship.program_type) == programme_type.casefold())
    if query.deadline_month is not None:
        conditions.append(func.extract("month", Scholarship.deadline_date) == query.deadline_month)
    if query.deadline_within_days is not None:
        # Calendar-day window relative to current UTC date, inclusive.
        # Using UTC keeps API/snapshot/frontend window boundaries deterministic.
        today = _utc_today()
        cutoff = today + timedelta(days=query.deadline_within_days)
        conditions.append(Scholarship.deadline_date.is_not(None))
        conditions.append(Scholarship.deadline_date >= today)
        conditions.append(Scholarship.deadline_date <= cutoff)
    if query.status is not None:
        if query.status.value == "unknown":
            known = [status.value for status in ScholarshipStatus if status.value != "unknown"]
            conditions.append(~Scholarship.status.in_(known))
        else:
            conditions.append(Scholarship.status == query.status.value)

    return conditions


def _sort_expressions(sort: ScholarshipSort):
    null_deadline_last = case((Scholarship.deadline_date.is_(None), 1), else_=0)

    if sort is ScholarshipSort.RECOMMENDED:
        return (
            Scholarship.is_verified.desc(),
            case((Scholarship.status == "open", 0), (Scholarship.status == "closing-soon", 1), else_=2).asc(),
            Scholarship.updated_at.desc(),
            Scholarship.id.asc(),
        )
    if sort is ScholarshipSort.RECENTLY_ADDED:
        return (Scholarship.created_at.desc(), Scholarship.id.asc())
    if sort is ScholarshipSort.RECENTLY_UPDATED:
        return (Scholarship.updated_at.desc(), Scholarship.id.asc())
    if sort is ScholarshipSort.DEADLINE_SOON:
        return (null_deadline_last.asc(), Scholarship.deadline_date.asc(), Scholarship.id.asc())
    if sort is ScholarshipSort.FULLY_FUNDED:
        return (
            case((Scholarship.fully_funded.is_(True), 0), (Scholarship.fully_funded.is_(False), 1), else_=2).asc(),
            Scholarship.updated_at.desc(),
            Scholarship.id.asc(),
        )

    if sort is ScholarshipSort.DEADLINE_EARLIEST:
        return (null_deadline_last.asc(), Scholarship.deadline_date.asc(), Scholarship.id.asc())
    if sort is ScholarshipSort.DEADLINE_LATEST:
        return (null_deadline_last.asc(), Scholarship.deadline_date.desc(), Scholarship.id.asc())
    if sort is ScholarshipSort.NAME_ASC:
        return (func.lower(Scholarship.title).asc(), Scholarship.id.asc())
    if sort is ScholarshipSort.NAME_DESC:
        return (func.lower(Scholarship.title).desc(), Scholarship.id.asc())

    return _sort_expressions(ScholarshipSort.RECOMMENDED)


def list_scholarships(session: Session, query: ScholarshipQuery) -> tuple[list[Scholarship], int]:
    conditions = _filter_conditions(query)
    # Determine target lifecycle filter (normalised).
    target_lifecycle = (query.lifecycle or "").strip().lower()
    if target_lifecycle in ("", "all", "none"):
        target_lifecycle = None
    # Map frontend underscore to canonical (already underscore).
    if target_lifecycle == "closing-soon":
        target_lifecycle = "closing_soon"

    # When a lifecycle filter is active, classify in Python and paginate
    # after filtering so the backend remains authoritative.
    if target_lifecycle is not None:
        stmt = select(Scholarship).where(*conditions).order_by(*_sort_expressions(query.sort))
        all_rows = list(session.scalars(stmt))
        filtered = [r for r in all_rows if compute_lifecycle(r) == target_lifecycle]
        total = len(filtered)
        offset = (query.page - 1) * query.limit
        page_rows = filtered[offset: offset + query.limit]
        return page_rows, total

    total = session.scalar(select(func.count()).select_from(Scholarship).where(*conditions)) or 0
    offset = (query.page - 1) * query.limit
    statement = (
        select(Scholarship)
        .where(*conditions)
        .order_by(*_sort_expressions(query.sort))
        .offset(offset)
        .limit(query.limit)
    )
    return list(session.scalars(statement)), total


def get_scholarship_by_id(session: Session, scholarship_id: int) -> Scholarship | None:
    return session.get(Scholarship, scholarship_id)
