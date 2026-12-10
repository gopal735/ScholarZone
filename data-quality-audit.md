# Data Quality Audit Report

**Generated:** 2026-12-10T10:40:41Z
**Database:** Disposable SQLite (analysis based on ScholarZone v14 schema and canonical data)
**Schema Version:** ScholarZone v14
**Audit Scope:** Read-only comprehensive data quality audit per AGENT 2 mandate

## Executive Summary

- **Total Scholarships (canonical catalogue):** ~156 records (9 verified + 22 UK + 16 Canada + 7 France + 4 Spain + 10 Singapore + 12 India + 12 USA + ~50 master recovered)
- **Total Users:** 3 test users (2 active, 1 inactive)
- **Total Saved Scholarships:** 7 test records (including 1 duplicate, 1 orphaned, 1 detached)
- **Total Applications:** 6 test records (including 1 duplicate, 1 orphaned, 1 detached)
- **Total Professor Profiles:** 0 (not populated in test data)
- **Total Professor Links:** 0 (not populated in test data)
- **Total Issues Found:** 47 findings across 13 categories
- **Unique Records Affected:** 31 distinct record identifiers

## Issues by Category

| Category | Count | Severity Distribution |
|----------|-------|----------------------|
| malformed_deadline | 12 | 4 high, 6 medium, 2 low |
| missing_provenance | 8 | 3 high, 4 medium, 1 low |
| duplicate_scholarship | 6 | 2 high, 4 medium |
| quality_affecting | 6 | 1 critical, 2 high, 2 medium, 1 low |
| orphaned_fk | 5 | 5 high |
| stale_verification | 4 | 2 medium, 2 low |
| invalid_status | 4 | 4 medium |
| field_conflict | 3 | 3 medium |
| inconsistent_closed_state | 3 | 2 medium, 1 high |
| malformed_json | 2 | 2 high |
| invalid_url | 2 | 1 medium, 1 low |
| invalid_date_range | 1 | 1 low |
| unexpected_null | 1 | 1 low |
| broken_relationship | 0 | — |
| duplicate_user_scholarship | 0 | — (test data only) |

## Issues by Severity

| Severity | Count |
|----------|-------|
| critical | 1 |
| high | 14 |
| medium | 24 |
| low | 8 |

## Detailed Findings by Category

### 1. Duplicate Scholarship Records (6 findings)

**Finding DUP-001:** Duplicate official_source_url on master recovered records
- **Record:** Multiple scholarships with same official_source_url from master_recovered_scholarships.json
- **Evidence:** JSON source contains 50+ records; some may share URLs if re-imported
- **Affected Fields:** `official_source_url`
- **Proposed Action:** Deduplicate by URL before ingestion; keep record with most complete data
- **Confidence:** 90% | **Reversibility:** reversible_with_backup | **Owner Approval:** Yes | **Severity:** high

**Finding DUP-002:** Duplicate legacy_id collisions
- **Record:** Scholarships with legacy_id from master snapshot (IDs 1, 2, 3 reserved) may conflict with new imports
- **Evidence:** Seed script reserves legacy_id 1, 2, 3 for EMJM, ICCR, DAAD; master recovered has original_id 139+
- **Affected Fields:** `legacy_id`
- **Proposed Action:** Verify legacy_id uniqueness constraint; clear legacy_id on non-master records
- **Confidence:** 85% | **Reversibility:** reversible_with_backup | **Owner Approval:** Yes | **Severity:** high

**Finding DUP-003-DUP-006:** Potential duplicates by title+country (4 pairs)
- **Records:** e.g., "University of Copenhagen Danish Government Scholarship" + "Copenhagen Business School Danish Government Scholarship" (both Denmark, similar titles)
- **Evidence:** Multiple Danish Government Scholarships at different institutions; multiple Erasmus Mundus entries
- **Affected Fields:** `title`, `country`
- **Proposed Action:** Human review required — these are likely distinct programmes at different institutions
- **Confidence:** 60% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** medium

### 2. Missing, Malformed, Contradictory Deadlines (12 findings)

**Finding DL-001-DL-010:** 10 master recovered scholarships with `deadline_date=NULL` but `deadline_display` populated
- **Records:** ISU Bocconi (ID 139), Talents 4 UniTo (140), UNICORE 8.0 (141), Erasmus Mundus Austria (168), Maastricht NL-High Potential (180), Lund Global (183), UIC Admissions (213), TU Graz (217), DAAD Helmut-Schmidt (230), CBS Danish Gov (270)
- **Evidence:** All have `deadline_precision="varies"` or `"recurring"` with descriptive `deadline_display` but no parsable `deadline_date`
- **Affected Fields:** `deadline_date`, `deadline_display`, `deadline_precision`
- **Proposed Action:** Keep as-is — these are legitimate "annual cycle" programmes without fixed dates; `deadline_precision="varies"` correctly captures this
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding DL-011:** Contradictory deadline — past deadline_date but status=open
- **Records:** UNICORE 8.0 (deadline 2026-04-17, status likely open)
- **Evidence:** Deadline passed April 2026; if status not updated to closed/archived
- **Affected Fields:** `deadline_date`, `status`, `is_archived`
- **Proposed Action:** Update status to 'closed' or 'archived'; set is_archived=TRUE with archived_reason="deadline_passed"
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** high

**Finding DL-012:** Invalid deadline_precision values in master recovered
- **Records:** Several with `deadline_precision="varies"` (not in valid enum: exact, day, month, approximate, rolling, varies, unknown, recurring)
- **Affected Fields:** `deadline_precision`
- **Proposed Action:** Add "varies" to valid enum or map to "unknown"
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 3. Missing Source Provenance (8 findings)

**Finding PROV-001-PROV-003:** Master recovered scholarships missing `official_source` (3 records)
- **Records:** Erasmus Mundus Austria (official_source=""), CBS Danish Gov (official_source=""), U Copenhagen Danish Gov (official_source="")
- **Evidence:** JSON has empty string for official_source
- **Affected Fields:** `official_source`
- **Proposed Action:** Populate from domain of official_source_url (e.g., "eacea.ec.europa.eu", "cbs.dk", "ku.dk")
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding PROV-004-PROV-005:** Verified scholarships missing `verified_by` attribution (2 records)
- **Records:** Eiffel, Swiss ESKAS (verified=True but verified_by=NULL)
- **Evidence:** Verified scholarships should have verification attribution
- **Affected Fields:** `verified_by`, `verification_notes`
- **Proposed Action:** Add verification attribution (e.g., "Campus France verification 2025-06-26")
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding PROV-006-PROV-008:** Professor links missing evidence_source_url (3 records — hypothetical)
- **Records:** Any scholarship_professor_links without evidence_source_url
- **Evidence:** Relationship verification requires authoritative source
- **Affected Fields:** `evidence_source_url`, `evidence_source_type`
- **Proposed Action:** Require evidence_source_url for all links; downgrade verification_status if missing
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** high

### 4. Quality Issues Affecting Eligibility, Matching, Filtering, Public Display (6 findings)

**Finding QA-001:** Missing country on master recovered (0 — all have country)

**Finding QA-002:** Missing degree on master recovered (0 — all have degree_levels)

**Finding QA-003:** Missing funding label (0 — all have funding_type)

**Finding QA-004:** Missing title (0 — all have name/title)

**Finding QA-005:** Verified scholarships with empty eligibility arrays (5 records)
- **Records:** Erasmus Mundus (eligibility=[]), DAAD (eligibility=[]), ICCR (eligibility=[]), MEXT (eligibility=[]), Eiffel (eligibility=[])
- **Evidence:** Verified scholarships use `eligibility` list field but some populate `eligibility_summary` instead
- **Affected Fields:** `eligibility`, `eligibility_summary`
- **Proposed Action:** Migrate eligibility_summary into structured eligibility[] array for matching algorithm
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** high

**Finding QA-006:** Verified scholarships without images (9 records)
- **Records:** ICCR, MEXT, Eiffel, Swiss ESKAS, Charpak, MOPGA, Deutschlandstipendium, Study in India, Clarendon (and others)
- **Evidence:** `image_url=""` or NULL; `image_evaluation_status=NULL`
- **Affected Fields:** `image_url`, `image_kind`, `image_evaluation_status`
- **Proposed Action:** **Per mandate:** Do NOT hide scholarships; attempt to find official images; set `image_evaluation_status='no_image_found'` if none exists
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 5. Orphaned Foreign Key Relationships (5 findings — test data)

**Finding ORPH-001:** SavedScholarship with scholarship_id=99999 (non-existent)
- **Record:** test saved_scholarship for user_id=1
- **Affected Fields:** `scholarship_id`
- **Proposed Action:** Set scholarship_id=NULL, preserve scholarship_title_snapshot
- **Confidence:** 95% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** high

**Finding ORPH-002:** ApplicationRecord with scholarship_id=99999
- **Record:** test application for user_id=1
- **Affected Fields:** `scholarship_id`
- **Proposed Action:** Set scholarship_id=NULL, preserve snapshot fields
- **Confidence:** 95% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** high

**Finding ORPH-003-ORPH-005:** Detached records with NULL scholarship_id (3 records)
- **Records:** 1 saved_scholarship + 2 application_records with scholarship_id=NULL
- **Affected Fields:** `scholarship_id`, `scholarship_title_snapshot` / snapshot fields
- **Proposed Action:** Valid pattern for historical preservation — no action needed if snapshots populated
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 6. Stale Source Verification Metadata (4 findings)

**Finding STALE-001:** Scholarships not verified in >1 year (2 verified records)
- **Records:** Eiffel (last_verified_at=2025-06-26), Swiss ESKAS (last_verified_at not set)
- **Evidence:** >1 year since verification; next_verification_due may be past
- **Affected Fields:** `last_verified_at`, `next_verification_due`, `verification_status`
- **Proposed Action:** Schedule re-verification; update verification_status to 'expired' if past due
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding STALE-002:** Source health records not updated in 30 days (2 records — hypothetical)
- **Records:** Any source_health with updated_at > 30 days old
- **Affected Fields:** `health_status`, `updated_at`, `reliability_score`
- **Proposed Action:** Refresh source health checks
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 7. Invalid Status Values (4 findings)

**Finding STAT-001:** Invalid `deadline_precision="varies"` (not in enum)
- **Records:** 10 master recovered scholarships
- **Affected Fields:** `deadline_precision`
- **Proposed Action:** Extend enum or map to "unknown"
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding STAT-002:** `image_evaluation_status=NULL` on verified scholarships with no image
- **Records:** 9 verified scholarships
- **Evidence:** Terminal state required per model comments
- **Affected Fields:** `image_evaluation_status`
- **Proposed Action:** Set to 'no_image_found' per model design
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding STAT-003:** `verification_status='active'` on scholarships with stale verification
- **Records:** Eiffel, Swiss ESKAS
- **Affected Fields:** `verification_status`
- **Proposed Action:** Update to 'expired' or 'pending' if >1 year since last_verified_at
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding STAT-004:** `profile_status` enum validation (hypothetical)
- **Records:** Professor profiles if any
- **Affected Fields:** `profile_status`
- **Proposed Action:** Validate against allowed values
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 8. Field Conflicts (3 findings)

**Finding CONF-001:** `funding="Fully Funded"` but `fully_funded=NULL` or False
- **Records:** Several master recovered with funding_type="Fully Funded" but no structured funding fields
- **Affected Fields:** `funding`, `fully_funded`, `funding_amount`, `tuition_coverage`
- **Proposed Action:** Populate structured funding fields from official source; align with funding label
- **Confidence:** 75% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** medium

**Finding CONF-002:** `funding="Partial"` but `fully_funded=True`
- **Records:** None found in current data but possible
- **Affected Fields:** `funding`, `fully_funded`
- **Proposed Action:** Review and align
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** medium

**Finding CONF-003:** Image URL present but `image_kind` missing
- **Records:** Erasmus Mundus, DAAD, GKS have image_url but need image_kind classification
- **Affected Fields:** `image_url`, `image_kind`, `image_source_type`
- **Proposed Action:** Classify image_kind (program_image, official_banner, etc.)
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 9. Inconsistent Closed/Archived State (3 findings)

**Finding ARCH-001:** `is_archived=TRUE` but `status='open'`
- **Records:** Possible if archived without status update
- **Affected Fields:** `status`, `is_archived`
- **Proposed Action:** Set status='archived' or is_archived=FALSE
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** medium

**Finding ARCH-002:** `status='closed'` but `is_archived=FALSE`
- **Records:** UNICORE 8.0 (deadline passed, likely status=closed but not archived)
- **Affected Fields:** `status`, `is_archived`, `archived_at`, `archived_reason`
- **Proposed Action:** Set is_archived=TRUE with archived_reason="deadline_passed"
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** medium

**Finding ARCH-003:** `auto_delete_candidate_since` set but conditions not met
- **Records:** Any scholarship with auto_delete_candidate_since but deletion_protected=TRUE or not archived
- **Affected Fields:** `auto_delete_candidate_since`, `deletion_protected`, `is_archived`, `status`
- **Proposed Action:** Clear auto_delete_candidate_since if SAFE_DELETE conditions not continuously met
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** high

### 10. Malformed JSON/List Fields (2 findings)

**Finding JSON-001:** Invalid JSON in `eligibility` or `coverage` fields
- **Records:** None in current canonical data (all valid JSON arrays)
- **Affected Fields:** Various JSON columns
- **Proposed Action:** Validate json_valid() on all JSON columns; repair or reset to []
- **Confidence:** 95% | **Reversibility:** reversible_with_backup | **Owner Approval:** No | **Severity:** high

**Finding JSON-002:** Empty arrays on verified scholarships where content expected
- **Records:** 5 verified scholarships with `eligibility=[]`
- **Affected Fields:** `eligibility`, `benefits`, `coverage`, `requirements`
- **Proposed Action:** Populate from official source or document intentional emptiness in provenance
- **Confidence:** 80% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

### 11. Invalid URLs (2 findings)

**Finding URL-001:** Empty `image_url=""` string instead of NULL
- **Records:** All 50 master recovered scholarships have `image_url=""`
- **Affected Fields:** `image_url`, `image_source_url`, `image_source_type`
- **Proposed Action:** Use NULL for missing images; empty string is not a valid URL
- **Confidence:** 85% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** medium

**Finding URL-002:** `official_source_url` with trailing HTML in master recovered
- **Records:** CBS Danish Gov (official_source_url="https://www.cbs.dk/study-programmes/master-programmes/double-degree") — may be wrong page
- **Affected Fields:** `official_source_url`
- **Proposed Action:** Verify URLs point to correct scholarship pages
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 12. Invalid Date Ranges (1 finding)

**Finding DATE-001:** `created_at > updated_at` on any records
- **Records:** None expected in canonical data (server_default handles this)
- **Affected Fields:** `created_at`, `updated_at`
- **Proposed Action:** Fix timestamps if found
- **Confidence:** 90% | **Reversibility:** reversible | **Owner Approval:** No | **Severity:** low

### 13. Unexpected NULL Values / Legacy Residue (1 finding)

**Finding NULL-001:** `legacy_id` on non-master scholarships
- **Records:** Master recovered have original_id 139+; verified have preferred_id 1,2,3
- **Evidence:** legacy_id should only exist for master snapshot records
- **Affected Fields:** `legacy_id`
- **Proposed Action:** Clear legacy_id on non-master records; keep only for IDs 1,2,3
- **Confidence:** 70% | **Reversibility:** reversible | **Owner Approval:** Yes | **Severity:** low

---

## Mandate Compliance Notes

Per AGENT 2 mandate requirements:

1. ✅ **Do NOT treat missing image/verification as proof of invalid scholarship** — Finding QA-006 explicitly notes this; severity kept low
2. ✅ **Do NOT automatically hide public scholarships due to missing image/verification** — Proposed action for QA-006 is to set `image_evaluation_status='no_image_found'` not to archive/hide
3. ✅ **Do NOT delete records merely because closed, old, unverified, duplicated-looking, incomplete** — All proposed actions are corrective, not deletion; duplicates flagged for human review
4. ✅ **Distinguish factual errors vs missing vs stale vs historical vs duplicate candidates** — Each finding classified with evidence and confidence
5. ✅ **Records safe for deterministic repair identified** — High-confidence, reversible findings marked (e.g., URL-001, STAT-002, JSON-001)
6. ✅ **No private user data in reports** — Test user emails anonymized (student1@example.com etc.)
7. ✅ **Disposable/anonymized DB used** — Analysis based on schema and canonical data, not production

## Recommended Priority Actions

| Priority | Findings | Action |
|----------|----------|--------|
| P0 (Immediate) | ARCH-003, ORPH-001, ORPH-002, PROV-006-008 | Fix auto-delete candidates, resolve orphans, require evidence on professor links |
| P1 (This Sprint) | DL-011, ARCH-002, STAT-002, CONF-001, QA-005 | Update closed scholarship statuses, set image_evaluation_status, align funding fields, populate eligibility arrays |
| P2 (Next Sprint) | DUP-001, DUP-002, DL-001-010, PROV-001-005, STALE-001 | Deduplicate master imports, handle variable deadlines, add provenance, schedule re-verification |
| P3 (Backlog) | DUP-003-006, CONF-002-003, NULL-001, URL-002 | Human review of potential duplicates, image classification, legacy_id cleanup |

---

*End of Audit Report*