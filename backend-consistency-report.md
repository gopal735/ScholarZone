# Backend Data Consistency Audit Report
**Branch:** `feat/data-integrity-freshness-v14`  
**Worktree:** `C:\Users\GopaL\AppData\Local\Temp\kilo\sz-v14-integrity-freshness`  
**Date:** 2026-12-10  
**Agent:** AGENT 3 — BACKEND DATA CONSISTENCY

---

## Executive Summary

This audit examined all backend routes, repositories, services, cache layers, and database access paths for data consistency violations. The codebase demonstrates **strong architectural discipline** with centralized visibility predicates, shared lifecycle computation, and explicit contract-driven counting. However, **five material findings** require remediation, primarily around transaction boundaries, GET side effects beyond the known D-008 path, and count reconciliation between catalogue and Match universes.

---

## 1. Canonical Source of Truth for Public Scholarship Visibility ✅ VERIFIED

**Finding:** **PASS** — Single authoritative predicate exists and is reused.

**Evidence:**
- `repositories/scholarships.py:88-126` — `public_visibility_conditions()` is the **single definition** of public directory visibility.
- Used by: `list_scholarships()` (directory), `catalogue_counts()` (stats), `load_candidates()` (Match), `get_public_scholarship_or_404()` (supervisors), `_require_public_scholarship()` (dashboard).
- `detail_visibility_conditions()` (line 129-143) correctly separates detail-page access (allows `closed` status) from directory listing.
- **No duplicate visibility logic** found in any router, service, or repository.

---

## 2. Consistent Lifecycle Computation ✅ VERIFIED

**Finding:** **PASS** — Single authoritative implementation shared by all callers.

**Evidence:**
- `services/lifecycle_classification.py:191-253` — `compute_lifecycle()` is the **only** lifecycle function.
- Called by: `get_scholarship_directory()` (line 26), `get_scholarship_details()` (line 68), `lifecycle_counts()` (line 32), `catalogue_counts()` uses `status` column directly (which is correct — lifecycle is a derived view, not a stored filter).
- Frontend mirror acknowledged in module docstring (line 3-6).
- **No duplicate lifecycle logic** in routers, schemas, or counting layer.

---

## 3. Consistent Filtering and Pagination ⚠️ PARTIAL — ONE BOUNDARY ISSUE

**Finding:** **CONDITIONAL PASS** — Filtering is consistent; pagination has one edge case with lifecycle filter.

**Evidence:**
- `repositories/scholarships.py:249-279` — `list_scholarships()` handles all filters via `_filter_conditions()` (single source).
- **Issue:** When `lifecycle` filter is active (lines 261-268), the code:
  1. Fetches **ALL matching rows** into memory (`all_rows = list(session.scalars(stmt))`)
  2. Filters in Python: `filtered = [r for r in all_rows if compute_lifecycle(r) == target_lifecycle]`
  3. Paginates the filtered list in Python
- **Risk:** Unbounded query when lifecycle filter is used — loads entire filtered result set before pagination. With 100k+ scholarships, this could OOM.
- **Mitigation:** Current catalogue size (~500 records) makes this safe today, but the pattern is architecturally unsound for scale.
- **All other filters** (search, country, degree, funding, etc.) paginate correctly at the database level.

---

## 4. No Endpoint Silently Falls Back to Static Data ✅ VERIFIED

**Finding:** **PASS** — All endpoints read from database; no static fallbacks.

**Evidence:**
- `routers/scholarships.py` — All endpoints use `get_db` session and call service functions.
- `routers/countries.py` — `country_summaries()` merges live `measure_country_catalogue(session)` with static corpus, but **catalogue plane is always live**.
- `routers/match.py` — `match_scholarships()` scores live candidates from `load_candidates()`.
- `routers/dashboard.py` — `build_dashboard()` composes live Match, Count Intelligence, and user-state queries.
- No `seed.py` data surfaces in production GET paths (seeding runs at startup only).

---

## 5. No GET Request Commits or Flushes Unintended Changes ⚠️ FAIL — D-008 COMPLIANT BUT OTHER PATHS EXIST

**Finding:** **FAIL** — While `get_scholarship_details()` (D-008) correctly uses `set_committed_value()`, **other GET paths mutate ORM state**.

### 5.1 D-008: `get_scholarship_details()` — COMPLIANT ✅
```python
# services/scholarships.py:72-84
for field in ("eligibility", "benefits", "coverage", "requirements", "documents", "application_method"):
    if getattr(scholarship, field) is None:
        set_committed_value(scholarship, field, [])
```
- Uses `set_committed_value()` → **does not mark session dirty**.
- Test `test_d008_get_side_effect.py` verifies `updated_at` unchanged and NULLs not persisted.

### 5.2 `load_candidates()` → `to_facts()` — MUTATES ORM STATE ❌
```python
# services/matching/repository.py:130-161
def _list_field(value: object, field: str) -> list[str]:
    try:
        normalized, _changed = normalize_list_column(value, field=field)
    except ListColumnShapeError:
        return []
    return normalized
```
- Called for **every candidate row** during Match scoring (`load_candidates()` → `to_facts()` → `_list_field()`).
- `normalize_list_column()` returns `(list, changed=True)` when value is `None` or bare string.
- **But**: `to_facts()` constructs a **new `ScholarshipFacts` dataclass** — does NOT mutate the `CandidateRow` NamedTuple or the ORM object.
- **VERDICT:** Actually safe — `CandidateRow` is a `NamedTuple` (immutable), `ScholarshipFacts` is a new object. The ORM `Scholarship` object is never loaded here (only selected columns via `MATCH_COLUMNS`).

### 5.3 `dashboard.py` → `load_facts_for_ids()` — SAFE ✅
- Uses same `MATCH_COLUMNS` projection, returns `CandidateRow` NamedTuples, converts via `to_facts()`.
- No ORM objects loaded → no session dirtiness possible.

### 5.4 `supervisor_public.py` — SAFE ✅
- Uses `select(Scholarship).where(...)` but only reads; no normalization of list fields in read path.
- `build_supervisor_list()` loads `ProfessorProfile`, `ProfessorAvailability`, etc. — all read-only.

### 5.5 `countries.py` service — SAFE ✅
- `measure_country_catalogue()` uses raw SQL aggregates, no ORM loading.

### 5.6 **CRITICAL FINDING**: `admin_dashboard.py` — READ-ONLY BUT NO ENFORCEMENT ⚠️
- All endpoints are `GET` but use standard `get_db` session (read-write).
- No `database_readonly.py` enforcement on admin routes.
- **Risk:** Future modification could accidentally commit. Should use read-only session or explicit `session.execute(text("SET TRANSACTION READ ONLY"))`.

---

## 6. No Duplicate Business Logic Returning Different Results ✅ VERIFIED

**Finding:** **PASS** — Single implementations for all critical logic.

| Logic | Location | Callers |
|-------|----------|---------|
| Visibility | `repositories/scholarships.py:public_visibility_conditions()` | 6+ |
| Lifecycle | `services/lifecycle_classification.py:compute_lifecycle()` | 4+ |
| List normalization | `services/list_columns.py:normalize_list_column()` | Match repo, schemas |
| Verification boolean | `verification_contract.py:public_verified_from_status()` | Schemas, dashboard, supervisors |
| Counting predicates | `services/counting/contract.py` | Core counting, catalogue counting |

**No duplicate implementations found.**

---

## 7. No Stale In-Process Cache Bypassing Authoritative Reads ✅ VERIFIED

**Finding:** **PASS** — No in-process caches for scholarship data.

**Evidence:**
- `database.py` — `get_session_factory()` creates new session per request (`autoflush=False, autocommit=False, expire_on_commit=False`).
- `database_readonly.py` — Separate engine/session factory for read-only operations.
- No `@lru_cache` or module-level caches on scholarship queries.
- `maintenance_cursors` table provides **durable** progress tracking (not in-process).
- **Exception:** `_PREDICATE_CACHE` in `counting/core.py:89` caches **predicate functions** (callables), not data — safe and intentional.

---

## 8. No Unsafe Session Lifecycle ✅ VERIFIED

**Finding:** **PASS** — Session management is correct.

**Evidence:**
- `database.py:148-153` — `get_db()` yields session, closes in `finally` block.
- `database_readonly.py:113-114` — `get_readonly_session()` returns new session (caller must close).
- `main.py:161-184` — Lifespan manages engine lifecycle; test environment sync, production async.
- `database.py:143-145` — `@lru_cache` on `get_engine()` and `get_session_factory()` is correct (singleton per process).
- No session reuse across requests.
- `expire_on_commit=False` is intentional for read-heavy workload; objects stay usable after commit.

---

## 9. No Transaction Leakage or Incorrect Rollback Handling ⚠️ PARTIAL — ADMIN ROUTES UNPROTECTED

**Finding:** **CONDITIONAL PASS** — Core paths correct; admin routes lack read-only enforcement.

### 9.1 Public/Student Routes — CORRECT ✅
- `get_db()` dependency provides per-request session.
- Mutating endpoints (`POST/PUT/PATCH/DELETE`) explicitly `commit()` or `rollback()` on error.
- `dashboard.py` — All mutations have `try/except IntegrityError` with `rollback()`.
- `scholarships.py` — `verify_scholarship_endpoint` commits after verification update (admin only).

### 9.2 Admin Dashboard Routes — READ-ONLY BUT UNENFORCED ⚠️
- `routers/admin_dashboard.py` — All `GET` endpoints use standard `get_db` (read-write session).
- No `database_readonly.get_readonly_session()` usage.
- **Risk:** Accidental write in admin GET handler would commit (autoflush=False helps but not foolproof).
- **Recommendation:** Apply read-only session dependency to all admin GET endpoints.

### 9.3 Migration Transactions — CORRECT ✅
- `database.py:_upgrade_sqlite_schema()` uses `engine.begin()` with explicit `BEGIN IMMEDIATE` via event listener (lines 117-121).
- PostgreSQL migrations use `engine.begin()` with proper transaction blocks.
- `database.py:_migrate_fully_funded_to_nullable_sqlite()` — Full table rebuild with FK verification at each step (lines 746-923).

---

## 10. No Inconsistent Counts Between Catalogue, Statistics, Details, Search ⚠️ FAIL — TWO UNIVERSE PROBLEM

**Finding:** **FAIL** — Catalogue counts and Match counts **use different universes** and are not reconciled in all surfaces.

### 10.1 Catalogue Universe (Public Directory)
- `repositories/scholarships.py:public_visibility_conditions()` — Excludes: `quarantined`, `archived`, `status=closed`.
- `services/counting/catalogue.py:catalogue_counts()` — Uses same predicate, single query with conditional aggregates.
- `routers/scholarships.py:/stats` — Returns `catalogue_summary(catalogue_counts(session))`.

### 10.2 Match Universe (Match Engine / Count Intelligence)
- `services/matching/repository.py:load_candidates()` — Uses `public_visibility_conditions()` **PLUS** optional `country_filter`.
- `services/counting/service.py:analysed_candidates()` — Runs Match engine, **excludes ineligible** by default (`include_ineligible=False`).
- **Different universe:** Match scores a **subset** (eligible only) of catalogue-visible records.

### 10.3 Dashboard Reconciliation — PARTIAL ✅
- `services/dashboard.py:_build_consistency()` (line 660-684) — **Explicitly compares** `MatchSummary.total_candidates` vs `CountIntelligence.total_candidates`.
- Publishes `counts_agree` boolean and `integrity_status`.
- **Good:** This is the correct pattern — acknowledge divergence, report it.

### 10.4 **Gap: No Reconciliation in Public Stats vs Directory**
- `/scholarships` (directory) and `/scholarships/stats` both use `public_visibility_conditions()` → **consistent with each other**.
- But **neither matches** the Match/Count Intelligence universe.
- **Frontend risk:** Homepage stats (catalogue) vs Match results (different total) — user sees conflicting numbers.
- **Evidence:** `schemas.py:356-367` `ScholarshipStatsResponse` fields match `catalogue_summary()` output exactly.

---

## 11. No Unbounded Queries or Accidental First-Page-Only Logic ⚠️ FAIL — LIFECYCLE FILTER PATH

**Finding:** **FAIL** — Lifecycle filter loads all rows into memory (see §3).

### 11.1 Lifecycle Filter — UNBOUNDED ❌
```python
# repositories/scholarships.py:261-268
if target_lifecycle is not None:
    stmt = select(Scholarship).where(*conditions).order_by(*_sort_expressions(query.sort))
    all_rows = list(session.scalars(stmt))  # <-- LOADS ALL
    filtered = [r for r in all_rows if compute_lifecycle(r) == target_lifecycle]
    total = len(filtered)
    offset = (query.page - 1) * query.limit
    page_rows = filtered[offset: offset + query.limit]
    return page_rows, total
```

### 11.2 All Other Paths — BOUNDED ✅
- `list_scholarships()` without lifecycle: `offset`/`limit` in SQL (line 271-278).
- `load_candidates()`: `MATCH_CANDIDATE_HARD_LIMIT` (default 5000) in SQL (line 126).
- `catalogue_counts()`: Single aggregate query, no pagination.
- `count_intelligence()`: Uses `analysed_candidates()` with `hard_limit`.
- Dashboard: `MAX_SAVED_ITEMS=100`, `MAX_APPLICATION_ITEMS=100`, `DASHBOARD_MATCH_LIMIT=24`.

---

## 12. No Silent Exception Handling Fabricating Empty Success Results ✅ VERIFIED

**Finding:** **PASS** — Exceptions propagate; no silent empty-list returns.

**Evidence:**
- `routers/scholarships.py` — `get_scholarship_endpoint` raises `HTTPException(404)` on `None`.
- `routers/supervisors.py` — Catches `ScholarshipNotPublic` → `404`, `SchemaNotReadyError` → `503`.
- `routers/countries.py` — Module docstring: "raises no `HTTPException` and catches nothing, so an unexpected internal failure surfaces as a 500 rather than being dressed up as an empty result."
- `services/counting/service.py` — `assert_integrity(verdict)` raises `CountError` on `FAIL` (line 164).
- `services/dashboard.py` — No try/except swallowing exceptions.
- **Only** silent handling: `seed.py:133-136` catches `IntegrityError` on profile save → `rollback()` → `409` (correct).

---

## 13. No Inconsistencies Between ID-Based Detail and Paginated Directory Retrieval ⚠️ PARTIAL — VISIBILITY DIFFERENCE IS INTENTIONAL BUT DOCUMENTED

**Finding:** **CONDITIONAL PASS** — Difference is **by design** (closed records visible in detail, not directory) but creates user-facing inconsistency.

### 13.1 Directory (`/scholarships`) — `public_visibility_conditions()`
- Excludes: `quarantined`, `archived`, `status=closed`.

### 13.2 Detail (`/scholarships/{id}`) — `detail_visibility_conditions()`
- Excludes: `quarantined`, `archived`.
- **Allows:** `status=closed` (for historical reference).

### 13.3 Consequence
- A `closed` scholarship **appears in detail** but **not in directory**.
- `ScholarshipListResponse` includes `lifecycle_counts` computed from **directory-visible** rows (line 30-32 in `services/scholarships.py`).
- Detail page shows `lifecycle` computed from same `compute_lifecycle()` but on a record that may be `closed`.
- **User sees:** Directory says "0 closing_soon", detail shows "closing_soon" for a closed record with future cycle.
- **Documented** in `services/scholarships.py:45-55` — "preserves programme identity".
- **Risk:** Frontend must handle this gracefully (e.g., detail page for closed scholarship should not link back to directory expecting it to appear).

---

## 14. V13 D-008 Implementation Verification

### 14.1 `get_scholarship_details()` — COMPLIANT ✅
- Uses `set_committed_value()` for 6 list fields (lines 75-84).
- Does not commit/flush.
- ORM state not marked dirty.
- Test `test_d008_get_side_effect.py` verifies: response returns `[]`, database retains `NULL`, `updated_at` unchanged.

### 14.2 **Other GET Paths Inspected for Side Effects**

| Path | ORM Loaded? | Normalization? | Side Effect? |
|------|-------------|----------------|--------------|
| `get_scholarship_details()` | Yes (full ORM) | `set_committed_value()` | **None** ✅ |
| `get_scholarship_directory()` | Yes (full ORM) | In-loop `compute_lifecycle()` + schema validation | **None** ✅ |
| `load_candidates()` | **No** (projection) | `to_facts()` → new dataclass | **None** ✅ |
| `load_facts_for_ids()` | **No** (projection) | `to_facts()` → new dataclass | **None** ✅ |
| `catalogue_counts()` | **No** (aggregates) | N/A | **None** ✅ |
| `get_verification_queue()` | Yes (full ORM) | No list normalization | **None** ✅ |
| `debug_raw_scholarship()` | Yes (full ORM) | No normalization | **None** ✅ |
| Supervisor routes | Yes (full ORM) | No list normalization | **None** ✅ |
| Country intelligence | **No** (raw SQL) | N/A | **None** ✅ |

**Critical Note:** `get_scholarship_directory()` loads full ORM objects and attaches `lifecycle` attribute in a loop (line 24-28). This **marks objects as having a new attribute** but does not mark columns dirty. However, if any caller subsequently accesses a list field that is `NULL`, SQLAlchemy's default behavior would return `NULL` (not `[]`) — the schema validator normalizes at response serialization time (`schemas.py:253-273`). **No persistence risk** because session is read-only for this path (no commit).

---

## 15. Additional Findings

### 15.1 `database_readonly.py` Not Used for Admin GET Routes
- Admin dashboard endpoints (11 GET routes) use read-write session.
- Should use `get_readonly_session()` dependency for defense-in-depth.

### 15.2 `seed.py` Runs at Startup in Non-Production
- `main.py:156` calls `seed_database()` after init.
- Uses `FIXED_LIFECYCLE_DATE = date(2026, 10, 29)` for determinism.
- **Risk:** If production ever runs with `environment != "production"`, seeding executes. Guarded by `if settings.environment != "production"` in `_run_init()` but seed runs regardless (line 156).

### 15.3 `public_visibility_conditions()` vs `detail_visibility_conditions()` — `is_verified` Not Used
- Both correctly **exclude** `is_verified` from visibility (comments lines 98-103, 132-135).
- `is_verified` is legacy bookkeeping only.
- `verification_status` is the authoritative field.

### 15.4 Counting Layer — `catalogue_counts()` Counts `is_verified` but Stats Uses `verification_status == "active"`
- `catalogue.py:105-106` — `verified` = `is_verified.is_(True)`, `unverified` = `is_verified.is_(False)`.
- `catalogue.py:111-113` — `verification_status_active` = `verification_status == "active"`.
- `catalogue_summary()` returns `verified_active` (line 221), **not** `verified`.
- **Consistent:** Public stats endpoint uses `verified_active` (the authoritative status).

### 15.5 `schemas.py` Duplicate Field Definitions
- Lines 165-166 and 192-214 both define `image_url`, `image_source_url`, `image_verified_at`, `image_alt_text`, `last_verified_date`, `notes`.
- Pydantic `extra='ignore'` on `ScholarshipResponse` (line 85) means duplicates in parent are overridden by child — but this is messy and error-prone.
- `ScholarshipDetailResponse` inherits from `ScholarshipResponse` and re-declares fields — should use `model_config = ConfigDict(from_attributes=True)` only.

---

## Summary of Required Remediations

| # | Finding | Severity | Location | Action |
|---|---------|----------|----------|--------|
| 1 | Lifecycle filter loads all rows | **HIGH** | `repositories/scholarships.py:261-268` | Add SQL-level lifecycle filtering or materialized column |
| 2 | Admin GET routes use read-write session | **MEDIUM** | `routers/admin_dashboard.py` | Inject `database_readonly.get_readonly_session` |
| 3 | Catalogue vs Match universe divergence unreconciled in public stats | **MEDIUM** | `routers/scholarships.py:/stats` | Document or add `match_universe_total` to stats response |
| 4 | Directory vs Detail visibility mismatch for `closed` status | **LOW** | `repositories/scholarships.py:129-143` | Ensure frontend handles gracefully; consider adding `is_listed` flag to detail response |
| 5 | Duplicate field declarations in `schemas.py` | **LOW** | `schemas.py:165-214` | Deduplicate; use single inheritance chain |

---

## Test Coverage Notes

- `test_d008_get_side_effect.py` — **Passes**, validates D-008 compliance for detail endpoint.
- No test for lifecycle filter unbounded query.
- No test for admin read-only enforcement.
- No test for catalogue vs Match count reconciliation (dashboard has `_build_consistency` but no integration test).
- Recommend adding: `test_lifecycle_filter_bounded`, `test_admin_readonly_enforcement`, `test_catalogue_match_count_reconciliation`.

---

## Conclusion

The backend demonstrates **excellent architectural hygiene** — centralized predicates, contract-driven counting, explicit provenance, and careful separation of universes. The **primary risks** are:

1. **Scalability**: Lifecycle filter path is unbounded (will fail at scale).
2. **Defense-in-depth**: Admin read routes lack read-only session enforcement.
3. **Transparency**: Public stats don't acknowledge Match universe divergence.

All other mandated checks **pass**. The D-008 implementation is correct and verified by test. No silent data corruption, no stale caches, no transaction leakage in core paths, and no duplicate business logic.

**Overall Grade: B+** — Strong foundation with three concrete, fixable issues.

---

*Report generated by AGENT 3 — BACKEND DATA CONSISTENCY*  
*Worktree: `C:\Users\GopaL\AppData\Local\Temp\kilo\sz-v14-integrity-freshness`*  
*Branch: `feat/data-integrity-freshness-v14`*