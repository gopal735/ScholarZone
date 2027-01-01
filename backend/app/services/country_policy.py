"""Central country exclusion policy for public scholarship visibility.

Single source of truth for country-based exclusion. All public surfaces
(API list/detail/stats/facets/search, ingestion, snapshot, sitemap, mentor
discovery) must use this module.

Policy (product decision): exclude Kazakhstan, Romania, Greece, Saudi Arabia,
United Arab Emirates, Israel from all public scholarship experiences.
Russia is explicitly preserved/allowed.

This module is data/policy only; it does not delete DB records.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from sqlalchemy import and_, func, not_, or_
from sqlalchemy.sql.elements import ColumnElement

EXCLUDED_COUNTRIES_CANONICAL: frozenset[str] = frozenset(
    {
        "Kazakhstan",
        "Romania",
        "Greece",
        "Saudi Arabia",
        "United Arab Emirates",
        "Israel",
    }
)

# Explicit aliases -> canonical name. Aliases are normalized the same way as
# inputs (NFKC, casefold, whitespace collapsed, punctuation trimmed).
_COUNTRY_ALIASES: dict[str, str] = {
    "kazakhstan": "Kazakhstan",
    "romania": "Romania",
    "greece": "Greece",
    "israel": "Israel",
    "saudi arabia": "Saudi Arabia",
    "ksa": "Saudi Arabia",
    "kingdom of saudi arabia": "Saudi Arabia",
    "united arab emirates": "United Arab Emirates",
    "uae": "United Arab Emirates",
    "emirates": "United Arab Emirates",
    "u a e": "United Arab Emirates",
    "u.a.e": "United Arab Emirates",
    "u.a.e.": "United Arab Emirates",
}

# Explicitly preserved (must never be excluded by this policy).
PRESERVED_COUNTRIES: frozenset[str] = frozenset({"Russia", "Russian Federation"})

_WS_RE = re.compile(r"\s+")


def normalize_country_name(value: object) -> str:
    """Normalize a country value for matching.

    - None/non-str -> ""
    - Unicode NFKC
    - casefold
    - collapse whitespace
    - normalize common punctuation/NBSP variants used in country aliases
    - strip leading/trailing punctuation/whitespace

    The result is used for alias lookup. It is intentionally conservative:
    punctuation that appears in known alias forms (dots/commas/colons/parens/
    brackets/quotes/question/exclamation) is normalized to spaces, while
    hyphens/underscores are preserved except at edges so we do not invent
    matches for unrelated strings.
    """
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = text.replace("\u00a0", " ")
    text = _WS_RE.sub(" ", text).strip()
    # Normalize punctuation that appears in known aliases / dirty inputs.
    for ch in (".", ",", ";", ":", "(", ")", "[", "]", "{", "}", '"', "'"):
        text = text.replace(ch, " ")
    text = _WS_RE.sub(" ", text).strip()
    # Strip common surrounding punctuation without destroying internal letters.
    text = text.strip(" \t\n\r\f\v-–—_,.;:()[]{}\"'")
    text = _WS_RE.sub(" ", text).strip()
    return text


def canonical_country_name(value: object) -> Optional[str]:
    """Return canonical excluded-country name for a value, else None."""
    norm = normalize_country_name(value)
    if not norm:
        return None
    canon = _COUNTRY_ALIASES.get(norm)
    if canon in EXCLUDED_COUNTRIES_CANONICAL:
        return canon
    # Defensive direct canonical match.
    for name in EXCLUDED_COUNTRIES_CANONICAL:
        if norm == normalize_country_name(name):
            return name
    return None


def is_excluded_country(value: object) -> bool:
    """True only for excluded countries/aliases. Russia/unknown/null => False."""
    norm = normalize_country_name(value)
    if not norm:
        return False
    # Explicit Russia preservation (never excluded by this module).
    if norm in {"russia", "russian federation"}:
        return False
    return canonical_country_name(value) is not None


def is_country_publicly_allowed(value: object) -> bool:
    """Public visibility policy: excluded countries are not allowed.

    Unknown/null countries are NOT excluded by this country policy (they remain
    governed by existing visibility rules).
    """
    return not is_excluded_country(value)


def get_excluded_countries() -> tuple[str, ...]:
    """Canonical excluded country names (stable order)."""
    return tuple(sorted(EXCLUDED_COUNTRIES_CANONICAL))


def get_excluded_country_aliases() -> tuple[str, ...]:
    """Normalized aliases that map to excluded countries (stable order)."""
    return tuple(sorted(_COUNTRY_ALIASES.keys()))


def _sql_normalized_country(column):
    """Best-effort portable SQL normalization for country matching.

    Handles casefolding (via lower), surrounding whitespace, NBSP, common
    punctuation used in aliases (dots/spaces around UAE), and collapsed
    internal whitespace for the common double-space case. This is intentionally
    conservative: it improves parity with Python normalization without using
    engine-specific regex functions.
    """
    value = func.lower(func.trim(column))
    # Normalize NBSP to regular space.
    value = func.replace(value, "\u00a0", " ")
    # Collapse common repeated whitespace (two passes cover up to 4+ spaces).
    value = func.replace(value, "  ", " ")
    value = func.replace(value, "  ", " ")
    # Remove punctuation that appears in known aliases/dirty inputs.
    # NOTE: do not replace '-' or '_' globally; Python normalization only strips
    # them at edges, and replacing globally would create SQL/Python parity drift.
    for ch in (".", ",", ";", ":", "(", ")", "[", "]", "{", "}", '"', "'"):
        value = func.replace(value, ch, " ")
    value = func.replace(value, "  ", " ")
    value = func.replace(value, "  ", " ")
    value = func.trim(value)
    return value


def excluded_country_sql_condition(column) -> ColumnElement[bool]:
    """SQL condition that is TRUE when row is NOT excluded by country policy.

    - NULL/empty country: allowed by this policy (returns TRUE).
    - Excluded country/alias (case/whitespace-insensitive): returns FALSE.
    - All other countries including Russia/unknown: returns TRUE.

    Uses portable SQL functions only (lower/trim/replace) so it works in both
    SQLite and PostgreSQL. The column is compared in two forms:
    1) lower(trim(column)) for clean canonical values.
    2) a conservatively normalized form for common dirty variants (extra spaces,
       NBSP, punctuation around aliases such as U.A.E./(Romania)).
    """
    excluded_norms = tuple(sorted({normalize_country_name(a) for a in _COUNTRY_ALIASES.keys()} | {normalize_country_name(c) for c in EXCLUDED_COUNTRIES_CANONICAL}))
    raw = func.lower(func.trim(column))
    normalized = _sql_normalized_country(column)
    # Allow NULL/empty as "not excluded by country policy".
    not_excluded = or_(
        column.is_(None),
        func.trim(column) == "",
        and_(not_(raw.in_(excluded_norms)), not_(normalized.in_(excluded_norms))),
    )
    return not_excluded


def excluded_country_sql_predicate(column) -> ColumnElement[bool]:
    """Alias for excluded_country_sql_condition (readability at call sites)."""
    return excluded_country_sql_condition(column)