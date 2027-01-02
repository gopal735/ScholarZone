"""Read-only Production data-quality monitor for the public scholarship catalogue.

The monitor opens the database through ``app.database_readonly`` (which requires
only ``SCHOLARZONE_DATABASE_URL_RO`` and enforces read-only transactions) and
returns a JSON report. It never commits, never writes a row, and never prints a
connection string, credential, title or URL.

Violations are reported with a count and bounded sample IDs. Every rule reuses
the application's canonical implementation instead of restating it:
``public_visibility_conditions``, ``catalogue_counts``,
``normalize_list_column``, ``compute_lifecycle``, ``fully_funded_is_permitted``
and ``public_verified_from_status``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import func, or_, select  # noqa: E402

from app.database_readonly import get_readonly_session  # noqa: E402
from app.models import (  # noqa: E402
    Scholarship,
    ScholarshipReview,
    ScholarshipVerificationHistory,
)
from app.repositories.scholarships import (  # noqa: E402
    list_scholarships,
    public_visibility_conditions,
)
from app.schemas import (  # noqa: E402
    FullyFundedFilter,
    ScholarshipQuery,
    ScholarshipStatus,
)
from app.services.counting.catalogue import (  # noqa: E402
    build_catalogue_partitions,
    catalogue_counts,
    catalogue_summary,
)
from app.services.image_evaluation_status import ImageEvaluationStatus  # noqa: E402
from app.services.lifecycle_classification import compute_lifecycle  # noqa: E402
from app.services.list_columns import (  # noqa: E402
    LIST_COLUMNS,
    ListColumnShapeError,
    normalize_list_column,
)
from app.services.taxonomy import as_bool, fully_funded_is_permitted  # noqa: E402
from app.verification_contract import (  # noqa: E402
    UNCERTAIN_VERIFICATION_STATUS,
    public_verified_from_status,
)

SAMPLE_LIMIT = 25
SEVERITY_CRITICAL = "critical"
SEVERITY_HIGH = "high"

_ALLOWED_LIFECYCLE_STATES = frozenset(member.value for member in ScholarshipStatus)


def _sample(ids) -> list[int]:
    return sorted({int(value) for value in ids})[:SAMPLE_LIMIT]


def _check(name: str, severity: str, count: int, sample_ids, description: str) -> dict:
    return {
        "name": name,
        "severity": severity,
        "passed": int(count) == 0,
        "count": int(count),
        "sample_ids": _sample(sample_ids),
        "description": description,
    }


def _public_ids(session) -> set[int]:
    return set(
        session.scalars(
            select(Scholarship.id).where(*public_visibility_conditions())
        ).all()
    )


def _duplicate_ids(session) -> list[dict]:
    ids = session.scalars(
        select(Scholarship.id)
        .group_by(Scholarship.id)
        .having(func.count(Scholarship.id) > 1)
    ).all()
    count = int(
        session.scalar(
            select(func.count()).select_from(
                select(Scholarship.id)
                .group_by(Scholarship.id)
                .having(func.count(Scholarship.id) > 1)
                .subquery()
            )
        )
        or 0
    )
    return [
        _check(
            "duplicate_ids",
            SEVERITY_CRITICAL,
            count,
            ids,
            "scholarships.id must be unique.",
        )
    ]


def _duplicate_official_source_urls(session) -> dict:
    groups = session.scalars(
        select(Scholarship.official_source_url)
        .where(
            Scholarship.official_source_url.isnot(None),
            func.trim(Scholarship.official_source_url) != "",
        )
        .group_by(Scholarship.official_source_url)
        .having(func.count(Scholarship.id) > 1)
    ).all()
    ids: list[int] = []
    if groups:
        ids = list(
            session.scalars(
                select(Scholarship.id)
                .where(Scholarship.official_source_url.in_(groups))
                .order_by(Scholarship.id)
            ).all()
        )
    return _check(
        "duplicate_official_source_urls",
        SEVERITY_HIGH,
        len(ids),
        ids,
        "Public provenance URLs must identify one record per official_source_url.",
    )


def _duplicate_legacy_ids(session) -> dict:
    duplicate_values = session.scalars(
        select(Scholarship.legacy_id)
        .where(Scholarship.legacy_id.isnot(None))
        .group_by(Scholarship.legacy_id)
        .having(func.count(Scholarship.id) > 1)
    ).all()
    ids: list[int] = []
    if duplicate_values:
        ids = list(
            session.scalars(
                select(Scholarship.id)
                .where(Scholarship.legacy_id.in_(duplicate_values))
                .order_by(Scholarship.id)
            ).all()
        )
    return _check(
        "duplicate_legacy_ids",
        SEVERITY_HIGH,
        len(ids),
        ids,
        "Legacy identifiers must not collide across records.",
    )


def _orphan_children(session, model, label: str) -> dict:
    orphan_ids = session.scalars(
        select(model.id)
        .outerjoin(Scholarship, model.scholarship_id == Scholarship.id)
        .where(Scholarship.id.is_(None))
        .order_by(model.id)
    ).all()
    return _check(
        label,
        SEVERITY_HIGH,
        len(orphan_ids),
        orphan_ids,
        "Child rows must reference an existing scholarship.",
    )


def _invalid_lifecycle_states(session) -> dict:
    rows = session.execute(
        select(Scholarship.id, Scholarship.status).order_by(Scholarship.id)
    ).all()
    invalid = [
        sid
        for sid, status in rows
        if not isinstance(status, str) or status not in _ALLOWED_LIFECYCLE_STATES
    ]
    return _check(
        "invalid_lifecycle_states",
        SEVERITY_CRITICAL,
        len(invalid),
        invalid,
        "Stored status must be a canonical ScholarshipStatus value.",
    )


def _verification_flag_contradictions(session) -> dict:
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.verification_status,
            Scholarship.is_verified,
        ).order_by(Scholarship.id)
    ).all()
    contradictions = [
        sid
        for sid, status, legacy_flag in rows
        if status == UNCERTAIN_VERIFICATION_STATUS
        and bool(legacy_flag)
        and not public_verified_from_status(status)
    ]
    return _check(
        "verification_status_flag_contradiction",
        SEVERITY_CRITICAL,
        len(contradictions),
        contradictions,
        "A needs_review record must not carry a legacy verified flag.",
    )


def _public_missing_official_source(session, public_ids: set[int]) -> dict:
    if not public_ids:
        return _check(
            "public_missing_official_source",
            SEVERITY_CRITICAL,
            0,
            [],
            "Every public record must have an official source URL and provider.",
        )
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.official_source_url,
            Scholarship.official_source,
        )
        .where(Scholarship.id.in_(public_ids))
        .order_by(Scholarship.id)
    ).all()
    missing = [
        sid
        for sid, source_url, source_label in rows
        if not (isinstance(source_url, str) and source_url.strip())
        or not (isinstance(source_label, str) and source_label.strip())
    ]
    return _check(
        "public_missing_official_source",
        SEVERITY_CRITICAL,
        len(missing),
        missing,
        "Every public record must have an official source URL and provider.",
    )


def _malformed_list_columns(session, public_ids: set[int]) -> dict:
    malformed_ids: set[int] = set()
    if public_ids:
        rows = session.scalars(
            select(Scholarship)
            .where(Scholarship.id.in_(public_ids))
            .order_by(Scholarship.id)
        ).all()
        for row in rows:
            for column in LIST_COLUMNS:
                stored = getattr(row, column, None)
                if stored is None:
                    continue
                try:
                    _, changed = normalize_list_column(stored, field=column)
                except ListColumnShapeError:
                    malformed_ids.add(row.id)
                    continue
                if changed:
                    malformed_ids.add(row.id)
    return _check(
        "malformed_list_columns",
        SEVERITY_CRITICAL,
        len(malformed_ids),
        malformed_ids,
        "Public list[str] columns must already hold a JSON list of strings.",
    )


def _visibility_accounting_consistency(session, public_ids: set[int]) -> dict:
    counts = catalogue_counts(session)
    summary = catalogue_summary(counts)
    partitions = build_catalogue_partitions(counts)
    lifecycle_partition = next(
        (p for p in partitions if p.name == "lifecycle_status"), None
    )
    problems: list[str] = []
    if counts.get("public_total", 0) != len(public_ids):
        problems.append("public_total_differs_from_visibility_predicate")
    for key, value in summary.items():
        if key != "total" and value > summary.get("total", 0):
            problems.append(f"{key}_exceeds_total")
    if lifecycle_partition is None:
        problems.append("missing_lifecycle_partition")
    elif lifecycle_partition.bucket_total != counts.get("public_total", 0):
        problems.append("lifecycle_partition_does_not_reconcile")
    return _check(
        "visibility_accounting_consistency",
        SEVERITY_CRITICAL,
        len(problems),
        [],
        "Stats totals and lifecycle partitions must reconcile to the public predicate.",
    )


def _fully_funded_stats_filter_consistency(session) -> dict:
    counts = catalogue_counts(session)
    totals: dict[str, int] = {}
    for filter_value in (
        FullyFundedFilter.TRUE,
        FullyFundedFilter.FALSE,
        FullyFundedFilter.UNKNOWN,
    ):
        _, total = list_scholarships(
            session,
            ScholarshipQuery(fully_funded=filter_value, page=1, limit=1),
        )
        totals[filter_value.value] = int(total)
    problems: list[str] = []
    stats_value = int(counts.get("fully_funded", 0))
    if totals["true"] != stats_value:
        problems.append("fully_funded_stats_differs_from_true_filter")
    if stats_value > int(counts.get("public_total", 0)):
        problems.append("fully_funded_exceeds_public_total")
    if sum(totals.values()) != int(counts.get("public_total", 0)):
        problems.append("fully_funded_filters_do_not_partition_public_total")
    return _check(
        "fully_funded_stats_filter_consistency",
        SEVERITY_CRITICAL,
        len(problems),
        [],
        "The stats fully_funded figure must equal the fully_funded=true filter and "
        "the true/false/unknown filters must partition the public universe.",
    )


def _lifecycle_status_contradictions(session, reference_date: date) -> dict:
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.status,
            Scholarship.is_archived,
            Scholarship.deadline_date,
            Scholarship.deadline_display,
            Scholarship.deadline_precision,
            Scholarship.application_period,
        ).order_by(Scholarship.id)
    ).mappings().all()
    contradictions: list[int] = []
    for row in rows:
        stored_status = (row["status"] or "").strip().lower()
        lifecycle_input = {
            "status": row["status"],
            "is_archived": row["is_archived"],
            "deadline_date": row["deadline_date"],
            "deadline_display": row["deadline_display"],
            "deadline": row["deadline_display"],
            "deadline_precision": row["deadline_precision"],
            "application_period": row["application_period"],
        }
        computed = compute_lifecycle(lifecycle_input, reference_date)
        if stored_status in {"open", "opening", "upcoming", "closing-soon"} and computed == "closed":
            contradictions.append(row["id"])
        elif stored_status == "closed" and computed != "closed":
            contradictions.append(row["id"])
    return _check(
        "lifecycle_status_contradiction",
        SEVERITY_HIGH,
        len(contradictions),
        contradictions,
        "The stored lifecycle status must agree with the canonical lifecycle computation.",
    )


def _funding_flag_invariant(session) -> dict:
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.fully_funded,
            Scholarship.tuition_coverage,
        ).order_by(Scholarship.id)
    ).all()
    violations = [
        sid
        for sid, fully_funded, tuition_coverage in rows
        if as_bool(fully_funded) is True
        and not fully_funded_is_permitted(fully_funded, tuition_coverage)
    ]
    return _check(
        "funding_flag_invariant",
        SEVERITY_HIGH,
        len(violations),
        violations,
        "fully_funded may only be true when tuition_coverage is affirmatively true.",
    )


def _session_id_source_urls(session) -> dict:
    condition = or_(
        func.lower(Scholarship.official_source_url).like("%jsessionid%"),
        func.lower(Scholarship.official_source_url).like("%phpsessid%"),
    )
    rows = session.execute(
        select(Scholarship.id)
        .where(Scholarship.official_source_url.isnot(None), condition)
        .order_by(Scholarship.id)
    ).scalars().all()
    return _check(
        "session_id_source_urls",
        SEVERITY_HIGH,
        len(rows),
        rows,
        "Official source URLs must not contain session identifiers.",
    )


def _image_provenance_contract(session) -> dict:
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.image_url,
            Scholarship.image_verified_at,
            Scholarship.image_source_url,
            Scholarship.image_source_type,
            Scholarship.image_kind,
            Scholarship.image_evaluation_status,
        ).order_by(Scholarship.id)
    ).mappings().all()
    violations: set[int] = set()
    verified_status = ImageEvaluationStatus.VERIFIED.value
    for row in rows:
        has_image = bool(row["image_url"])
        if not has_image and row["image_verified_at"] is not None:
            violations.add(row["id"])
        if not has_image and str(row["image_evaluation_status"] or "").lower() == verified_status:
            violations.add(row["id"])
        if has_image and (
            not row["image_source_url"]
            or not row["image_source_type"]
            or not row["image_kind"]
        ):
            violations.add(row["id"])
    return _check(
        "image_provenance_contract",
        SEVERITY_HIGH,
        len(violations),
        violations,
        "Stored images must carry provenance and a verified image must exist.",
    )


def run_checks(session, *, reference_date: date | None = None) -> dict:
    reference_date = reference_date or datetime.now(timezone.utc).date()
    public_ids = _public_ids(session)

    checks = [
        *_duplicate_ids(session),
        _duplicate_official_source_urls(session),
        _duplicate_legacy_ids(session),
        _orphan_children(session, ScholarshipReview, "orphan_scholarship_reviews"),
        _orphan_children(
            session,
            ScholarshipVerificationHistory,
            "orphan_verification_history",
        ),
        _invalid_lifecycle_states(session),
        _verification_flag_contradictions(session),
        _public_missing_official_source(session, public_ids),
        _malformed_list_columns(session, public_ids),
        _visibility_accounting_consistency(session, public_ids),
        _fully_funded_stats_filter_consistency(session),
        _lifecycle_status_contradictions(session, reference_date),
        _funding_flag_invariant(session),
        _session_id_source_urls(session),
        _image_provenance_contract(session),
    ]

    failed = [check for check in checks if not check["passed"]]
    return {
        "schema_version": 1,
        "monitor": "production-data-quality-monitor",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reference_date": reference_date.isoformat(),
        "read_only": True,
        "passed": not failed,
        "severity": SEVERITY_CRITICAL if failed else "info",
        "total_checks": len(checks),
        "failed_checks": [check["name"] for check in failed],
        "counts": {check["name"]: check["count"] for check in checks},
        "checks": checks,
    }


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        default="production_data_quality_report.json",
        help="Path for the JSON report artifact.",
    )
    args = parser.parse_args(argv)
    report_path = Path(args.report)
    session = None
    try:
        session = get_readonly_session()
        report = run_checks(session)
        _write_report(report_path, report)
        for check in report["checks"]:
            print(f"  {check['name']:42} passed={check['passed']} count={check['count']}")
        print(f"DATA QUALITY MONITOR passed={report['passed']} failed={len(report['failed_checks'])}")
        return 0 if report["passed"] else 1
    except Exception as exc:  # noqa: BLE001
        error_report = {
            "schema_version": 1,
            "monitor": "production-data-quality-monitor",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "passed": False,
            "severity": SEVERITY_CRITICAL,
            "failed_checks": ["monitor_execution"],
            "checks": [
                {
                    "name": "monitor_execution",
                    "severity": SEVERITY_CRITICAL,
                    "passed": False,
                    "count": 1,
                    "sample_ids": [],
                    "description": f"Monitor failed during execution ({type(exc).__name__}).",
                }
            ],
        }
        try:
            _write_report(report_path, error_report)
        except OSError:
            pass
        print(f"ERROR: {type(exc).__name__}", file=sys.stderr)
        return 2
    finally:
        if session is not None:
            try:
                session.rollback()
            finally:
                session.close()


if __name__ == "__main__":
    raise SystemExit(main())
