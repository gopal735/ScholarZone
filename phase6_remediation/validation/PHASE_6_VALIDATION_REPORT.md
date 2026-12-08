# Phase 6 Publication Candidate Validation Report

**Date:** 2026-12-08  
**Validator:** `08_MACHINE_VALIDATION/validate_publication_candidate.py`  
**Candidate:** `04_PUBLICATION_CANDIDATE_PHASE_6/`  
**Runs:** 2 (deterministic verification)

---

## Executive Summary

| Layer | Errors | Warnings | Info | Status |
|-------|--------|----------|------|--------|
| A_ORIGINAL_ARCHIVE | 40 | 0 | 4 | Expected (historical) |
| B_REMEDIATION_DATASET | 0 | 0 | 40 | **PASS** |
| C_PUBLICATION_CANDIDATE | 0 | 0 | 1 | **PASS** |
| **Total (B+C)** | **0** | **0** | **41** | **CLEAN** |

**Publication Candidate Status: ✅ ACCEPTED**  
Layers B and C have zero critical errors. Layer A errors are historical and expected.

---

## Layer A: Original Archive (Historical)

**40 Errors, 0 Warnings, 4 Info**

### Claim/Guide Link Issues (4 errors)
- Guide `11_RESEARCH_PROPOSAL_AND_SUPERVISOR_FIT_GUIDE` references unknown claim ID: `CLM-H.8-001`
- Cross-guide claim `CLM-D.6-001` not in claim register
- Cross-guide claim `CLM-H.5-001` not in claim register
- Cross-guide claim `CLM-H.8-001` not in claim register

### Awardee Case Sample Issues (36 errors)
- 18 placeholder URLs detected (e.g., `chevening.org/scholar-stories/awardee-001`)
- 18 invalid URL formats (missing `http://` or `https://` scheme)
- Affected lines: 2–21 in `30_AWARDEE_CASE_SAMPLE.csv`

**Assessment:** These are known historical issues in the original archive. They do not affect the publication candidate.

---

## Layer B: Remediation Dataset (V2 Corrected Artifacts)

**0 Errors, 0 Warnings, 40 Info**

### Validated Artifacts
- `REMEDIATION_CLAIM_REGISTER_V2.csv` — Valid CSV (88 rows)
- `REMEDIATION_CLAIM_REGISTER_V2.json` — Valid JSON, claim set matches CSV
- `UPDATED_CRITICAL_SOURCE_REGISTER_FINAL.csv` — Valid CSV (35 rows)
- `REMEDIATION_CLAIM_SOURCE_CROSSWALK_V2.csv` — Valid CSV, all cross-references resolve
- `32_GUIDE_CLAIMS_LINKS_V2.json` — Valid JSON, all guide-claim links resolve
- `REMEDIATION_AWARDEE_DATA_V2.csv` — Valid CSV (20 rows), V2 schema, excluded cases handled correctly
- Required remediation artifacts (11 files) — All exist
- Metadata registers (`FINAL_GUIDE_REGISTER_V2.csv`, `FINAL_COUNTRY_DOSSIER_REGISTER_V2.csv`, `FINAL_PROGRAMME_DOSSIER_REGISTER_V2.csv`) — All exist and non-empty
- `PUBLICATION_CANDIDATE_MANIFEST.csv` — Valid CSV (144 rows), all SHA256 hashes match, all publication/exclusion rules satisfied

**Assessment:** Remediation dataset is clean and publication-ready.

---

## Layer C: Publication Candidate Manifest

**0 Errors, 0 Warnings, 1 Info**

### Validated Rules
- All awardee cases (`AWARDEE-*`) correctly marked `EXCLUDED_FROM_PUBLICATION`
- All awardee cases correctly marked `NO_CASE_LEVEL_PUBLIC_EVIDENCE`
- No original placeholder awardee CSV (`30_AWARDEE_CASE_SAMPLE.csv`) referenced in manifest
- All manifest entries have valid remediation files with matching SHA256
- No publishable entries with unsupported evidence status

**Assessment:** Publication candidate manifest is exclusion-safe and clean.

---

## Deterministic Verification

| Run | Timestamp | Total Errors | B Errors | C Errors | Result |
|-----|-----------|--------------|----------|----------|--------|
| 1 | 2026-12-08T00:37:37 | 40 | 0 | 0 | PASS |
| 2 | 2026-12-08T00:37:37 | 40 | 0 | 0 | PASS |

**Comparison:** IDENTICAL — Deterministic verification passed.

---

## Artifacts Validated in Phase 6 Publication Candidate

| Category | Count | Status |
|----------|-------|--------|
| Guides | 23/23 | ✅ |
| Countries | 16/16 | ✅ |
| Programmes | 11/11 | ✅ |
| Awardee Verification | Complete | ✅ |
| Bangladesh Gap Closure | 5/5 | ✅ |
| Germany Immigration Evidence | Complete | ✅ |
| Red-team Review | Complete | ✅ |
| Data Registers | 11 files | ✅ |

---

## Conclusion

The Phase 6 publication candidate **passes validation** with zero critical errors in Layers B (Remediation Dataset) and C (Publication Candidate). Layer A errors are historical and documented.

**Recommendation:** Proceed to publication readiness (Phase 9).