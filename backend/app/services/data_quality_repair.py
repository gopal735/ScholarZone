"""Deterministic, auditable Production data-quality repairs.

Every transform in this module is pure and idempotent: planning a repair never
mutates the row, applying the same plan twice is a no-op, and only transforms
that are provably lossless are attempted. No scholarship facts are invented or
rewritten.

The repair contract is deliberately narrow:

* mojibake repair only when ``text.encode("latin-1").decode("utf-8")`` succeeds
  and strictly changes the value;
* literal spaces percent-encoded in URL columns only for valid http/https URLs;
* Python traceback entries removed from list columns without replacement content;
* the legacy ``is_verified`` flag reconciled to ``False`` only for
  ``needs_review`` records;
* five authoritative provider labels backfilled only for the named verified
  records and only when the stored source URL already matches the authoritative
  URL;
* missing or non-canonical lifecycle statuses replaced by the existing
  ``compute_lifecycle`` classifier output, mapped to the canonical stored
  enum values (e.g. ``closing_soon`` becomes ``closing-soon``);
* missing ``image_kind`` values derived only from the existing image fields;
* stale image metadata cleared from rows that have no ``image_url`` so a
  no-image row never claims a verified image.

Reports emitted by this module carry per-category counts and row IDs only -
never titles, URLs, descriptions, or any other scholarship content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

from app.schemas import ScholarshipStatus
from app.services.lifecycle_classification import compute_lifecycle
from app.verification_contract import (
    UNCERTAIN_VERIFICATION_STATUS,
    public_verified_from_status,
)

CATEGORY_MOJIBAKE = "mojibake"
CATEGORY_URL_SPACES = "url_space_encoding"
CATEGORY_TRACEBACK = "traceback_entry_removal"
CATEGORY_VERIFICATION_FLAG = "verification_flag_reconciliation"
CATEGORY_PROVIDER_LABEL = "official_source_label_fill"
CATEGORY_STATUS_NORMALIZATION = "status_lifecycle_normalization"
CATEGORY_IMAGE_KIND = "image_kind_backfill"
CATEGORY_IMAGE_METADATA_CLEANUP = "stale_image_metadata_cleanup"

CATEGORY_ORDER = (
    CATEGORY_MOJIBAKE,
    CATEGORY_URL_SPACES,
    CATEGORY_TRACEBACK,
    CATEGORY_VERIFICATION_FLAG,
    CATEGORY_PROVIDER_LABEL,
    CATEGORY_STATUS_NORMALIZATION,
    CATEGORY_IMAGE_KIND,
    CATEGORY_IMAGE_METADATA_CLEANUP,
)

VALID_SCHOLARSHIP_STATUSES = frozenset(
    member.value for member in ScholarshipStatus
)

STRING_COLUMNS = (
    "title",
    "country",
    "degree",
    "funding",
    "description",
    "official_source",
    "eligibility_summary",
    "selection_notes",
    "notes",
    "english_requirement",
    "application_period",
    "duration",
    "region",
)

LIST_COLUMNS = (
    "requirements",
    "eligibility",
    "benefits",
    "coverage",
    "documents",
    "application_method",
    "departments",
    "eligible_fields",
    "eligible_programmes",
)

URL_COLUMNS = (
    "official_source_url",
    "official_updates_url",
    "application_link",
    "image_url",
    "image_source_url",
)

IMAGE_METADATA_COLUMNS = (
    "image_verified_at",
    "image_source_url",
    "image_source_type",
    "image_kind",
    "image_alt_text",
    "image_evaluation_status",
    "image_evaluated_at",
)

TRACEBACK_MARKER = "Traceback (most recent call last)"

AUTHORITATIVE_PROVIDER_LABELS: dict[int, tuple[str, str]] = {
    31: (
        "Nuffic / Study in NL",
        "https://www.studyinnl.org/finances/ots-scholarships",
    ),
    34: (
        "Taiwan Ministry of Education",
        "https://taiwanscholarship.moe.gov.tw/web/pages.aspx?p=7",
    ),
    36: (
        "Italian Ministry of Foreign Affairs (MAECI)",
        "https://www.esteri.it/en/opportunita/borse-di-studio",
    ),
    41: (
        "Spanish Agency for International Development Cooperation (AECID)",
        "https://www.aecid.es/es/becas-para-ciudadanos-de-paises-de-america-latina-africa-y-asia",
    ),
    492: (
        "Study in Norway (HK-dir)",
        "https://studyinnorway.no/study-opportunities/academic-esports-bachelors-programme",
    ),
}


@dataclass(frozen=True)
class RepairPlan:
    """The exact field updates planned for one scholarship row."""

    scholarship_id: int
    updates: dict[str, object] = field(default_factory=dict)
    categories: frozenset[str] = field(default_factory=frozenset)

    @property
    def changed(self) -> bool:
        return bool(self.updates)


def repair_mojibake_text(value: str) -> tuple[str, bool]:
    """Undo one layer of Latin-1/UTF-8 mojibake when it is provably valid.

    The transform is attempted only once. A value is returned unchanged when
    encoding or decoding fails, or when the round trip produces the same text.
    """
    if not isinstance(value, str):
        return value, False
    try:
        decoded = value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value, False
    if decoded == value:
        return value, False
    return decoded, True


def repair_url_spaces(value: str) -> tuple[str, bool]:
    """Percent-encode literal spaces in a valid http/https URL."""
    if not isinstance(value, str) or " " not in value:
        return value, False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return value, False
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return value, False
    repaired = value.replace(" ", "%20")
    if repaired == value:
        return value, False
    return repaired, True


def is_traceback_entry(value: object) -> bool:
    return isinstance(value, str) and TRACEBACK_MARKER in value


def _missing_label(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _lifecycle_status(row: object, reference_date: date | None) -> str:
    inputs = {
        "status": getattr(row, "status", None),
        "is_archived": getattr(row, "is_archived", None),
        "deadline_date": getattr(row, "deadline_date", None),
        "deadline_display": getattr(row, "deadline_display", None),
        "deadline_precision": getattr(row, "deadline_precision", None),
        "application_period": getattr(row, "application_period", None),
    }
    return compute_lifecycle(inputs, reference_date)


def _canonical_lifecycle_status(value: object) -> object:
    """Map classifier output onto the canonical stored enum values."""
    if not isinstance(value, str) or value in VALID_SCHOLARSHIP_STATUSES:
        return value
    hyphenated = value.replace("_", "-")
    if hyphenated in VALID_SCHOLARSHIP_STATUSES:
        return hyphenated
    return value


def _image_kind_from_fields(row: object) -> str:
    parts: list[str] = []
    for column in ("image_url", "image_alt_text", "image_source_url"):
        value = getattr(row, column, None)
        if isinstance(value, str):
            parts.append(value.lower())
    haystack = " ".join(parts)
    if any(marker in haystack for marker in ("logo", "icon", "favicon")):
        return "official_logo"
    return "official_media"


def plan_row_repairs(
    row: object, reference_date: date | None = None
) -> RepairPlan:
    """Compute every applicable repair for one row without mutating it."""
    raw_id = getattr(row, "id", None)
    if not isinstance(raw_id, int):
        return RepairPlan(scholarship_id=-1)
    scholarship_id = raw_id
    updates: dict[str, object] = {}
    categories: set[str] = set()

    for column in LIST_COLUMNS:
        value = getattr(row, column, None)
        if not isinstance(value, list):
            continue
        traceback_removed = False
        mojibake_changed = False
        repaired_items: list[object] = []
        for item in value:
            if is_traceback_entry(item):
                traceback_removed = True
                continue
            if isinstance(item, str):
                repaired, changed = repair_mojibake_text(item)
                if changed:
                    mojibake_changed = True
                    repaired_items.append(repaired)
                    continue
            repaired_items.append(item)
        if traceback_removed:
            categories.add(CATEGORY_TRACEBACK)
        if mojibake_changed:
            categories.add(CATEGORY_MOJIBAKE)
        if traceback_removed or mojibake_changed:
            updates[column] = repaired_items

    for column in STRING_COLUMNS:
        value = getattr(row, column, None)
        if not isinstance(value, str):
            continue
        repaired, changed = repair_mojibake_text(value)
        if changed:
            updates[column] = repaired
            categories.add(CATEGORY_MOJIBAKE)

    for column in URL_COLUMNS:
        value = getattr(row, column, None)
        if not isinstance(value, str):
            continue
        repaired, changed = repair_url_spaces(value)
        if changed:
            updates[column] = repaired
            categories.add(CATEGORY_URL_SPACES)

    verification_status = getattr(row, "verification_status", None)
    if verification_status == UNCERTAIN_VERIFICATION_STATUS and bool(
        getattr(row, "is_verified", False)
    ):
        updates["is_verified"] = False
        categories.add(CATEGORY_VERIFICATION_FLAG)

    provider_entry = AUTHORITATIVE_PROVIDER_LABELS.get(scholarship_id)
    if provider_entry is not None and public_verified_from_status(verification_status):
        label, expected_url = provider_entry
        current_label = getattr(row, "official_source", None)
        current_url = getattr(row, "official_source_url", None)
        if _missing_label(current_label) and current_url == expected_url:
            updates["official_source"] = label
            categories.add(CATEGORY_PROVIDER_LABEL)

    current_status = getattr(row, "status", None)
    if not isinstance(current_status, str) or (
        current_status not in VALID_SCHOLARSHIP_STATUSES
    ):
        computed_status = _canonical_lifecycle_status(
            _lifecycle_status(row, reference_date)
        )
        if computed_status != current_status:
            updates["status"] = computed_status
            categories.add(CATEGORY_STATUS_NORMALIZATION)

    current_kind = getattr(row, "image_kind", None)
    image_url = getattr(row, "image_url", None)
    has_image = isinstance(image_url, str) and bool(image_url.strip())
    if has_image and _missing_label(current_kind):
        updates["image_kind"] = _image_kind_from_fields(row)
        categories.add(CATEGORY_IMAGE_KIND)

    if not has_image:
        for column in IMAGE_METADATA_COLUMNS:
            if not hasattr(row, column):
                continue
            if getattr(row, column) is not None:
                updates[column] = None
                categories.add(CATEGORY_IMAGE_METADATA_CLEANUP)

    return RepairPlan(
        scholarship_id=scholarship_id,
        updates=updates,
        categories=frozenset(categories),
    )


def plan_repairs(
    rows: list[object] | tuple[object, ...],
    reference_date: date | None = None,
) -> list[RepairPlan]:
    """Plan repairs for all rows, returning only rows that would change."""
    plans = [plan_row_repairs(row, reference_date) for row in rows]
    changed = [plan for plan in plans if plan.changed]
    changed.sort(key=lambda plan: plan.scholarship_id)
    return changed


def apply_plan(row: object, plan: RepairPlan) -> None:
    """Apply a previously computed plan to a row."""
    for column, value in plan.updates.items():
        setattr(row, column, value)


def build_report(
    plans: list[RepairPlan],
    *,
    mode: str,
    applied: bool,
    committed: bool,
    generated_at: datetime | None = None,
) -> dict:
    """Build a sanitized report containing counts and IDs only."""
    ids_by_category: dict[str, set[int]] = {name: set() for name in CATEGORY_ORDER}
    changed_ids: set[int] = set()
    for plan in plans:
        if not plan.changed or plan.scholarship_id < 0:
            continue
        changed_ids.add(plan.scholarship_id)
        for category in plan.categories:
            if category in ids_by_category:
                ids_by_category[category].add(plan.scholarship_id)

    categories = {
        name: {
            "count": len(ids_by_category[name]),
            "ids": sorted(ids_by_category[name]),
        }
        for name in CATEGORY_ORDER
    }
    timestamp = generated_at or datetime.now(timezone.utc)
    return {
        "schema_version": 1,
        "tool": "production-data-quality-repair",
        "generated_at": timestamp.isoformat(),
        "mode": mode,
        "applied": bool(applied),
        "committed": bool(committed),
        "changed_rows": len(changed_ids),
        "categories": categories,
    }


def build_error_report(
    *,
    mode: str,
    error_type: str,
    generated_at: datetime | None = None,
) -> dict:
    """Build a sanitized failure report without echoing row content."""
    timestamp = generated_at or datetime.now(timezone.utc)
    return {
        "schema_version": 1,
        "tool": "production-data-quality-repair",
        "generated_at": timestamp.isoformat(),
        "mode": mode,
        "applied": False,
        "committed": False,
        "failed": True,
        "error_type": error_type,
        "changed_rows": 0,
        "categories": {
            name: {"count": 0, "ids": []} for name in CATEGORY_ORDER
        },
    }
