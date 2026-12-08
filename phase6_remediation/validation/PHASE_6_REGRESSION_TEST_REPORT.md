# Phase 6 Regression Test Report

**Date:** 2026-12-08  
**Baseline:** Phase 5 Validation Results  
**Current:** Phase 6 Validation Results  
**Validator:** `08_MACHINE_VALIDATION/validate_publication_candidate.py`

---

## Regression Test Overview

This report compares Phase 6 validation results against Phase 5 baseline to ensure no regressions were introduced during Phase 6 remediation work.

---

## Phase 5 Baseline (from `08_MACHINE_VALIDATION/`)

| Layer | Errors | Warnings | Info |
|-------|--------|----------|------|
| A_ORIGINAL_ARCHIVE | 40 | 0 | 4 |
| B_REMEDIATION_DATASET | 0 | 0 | 40 |
| C_PUBLICATION_CANDIDATE | 0 | 0 | 1 |
| **Total (B+C)** | **0** | **0** | **41** |

**Phase 5 Status:** ✅ CLEAN (Layers B+C)

---

## Phase 6 Current Results

| Layer | Errors | Warnings | Info |
|-------|--------|----------|------|
| A_ORIGINAL_ARCHIVE | 40 | 0 | 4 |
| B_REMEDIATION_DATASET | 0 | 0 | 40 |
| C_PUBLICATION_CANDIDATE | 0 | 0 | 1 |
| **Total (B+C)** | **0** | **0** | **41** |

**Phase 6 Status:** ✅ CLEAN (Layers B+C)

---

## Regression Analysis

### Layer A: Original Archive
- **Status:** UNCHANGED
- **Delta:** 0 errors, 0 warnings, 0 info
- **Assessment:** Expected — original archive is read-only

### Layer B: Remediation Dataset
- **Status:** UNCHANGED
- **Delta:** 0 errors, 0 warnings, 0 info
- **Assessment:** No regression — remediation dataset remains clean

### Layer C: Publication Candidate
- **Status:** UNCHANGED
- **Delta:** 0 errors, 0 warnings, 0 info
- **Assessment:** No regression — publication candidate remains exclusion-safe

---

## Detailed Error Comparison

| Error Category | Phase 5 Count | Phase 6 Count | Delta |
|----------------|---------------|---------------|-------|
| Guide-claim link mismatches | 4 | 4 | 0 |
| Awardee placeholder URLs | 18 | 18 | 0 |
| Awardee invalid URL formats | 18 | 18 | 0 |
| **Total Layer A** | **40** | **40** | **0** |

**All Layer A errors are identical — no new issues introduced.**

---

## Phase 6 Scope Changes Validated

The following Phase 6 work was completed and validated as non-regressive:

| Work Item | Validation Impact |
|-----------|-------------------|
| 23/23 Guides in publication candidate | No manifest changes |
| 16/16 Countries in publication candidate | No manifest changes |
| 11/11 Programmes in publication candidate | No manifest changes |
| Bangladesh 5-gap closure | Crosswalk/claims unchanged |
| Germany immigration evidence | Source register unchanged |
| Red-team review complete | No new errors introduced |
| Data registers (11 files) | All manifest SHA256 match |

---

## Manifest Integrity Check

| Check | Phase 5 | Phase 6 | Status |
|-------|---------|---------|--------|
| Manifest row count | 144 | 144 | ✅ SAME |
| SHA256 verification | All pass | All pass | ✅ SAME |
| Awardee exclusion rules | All pass | All pass | ✅ SAME |
| Evidence status rules | All pass | All pass | ✅ SAME |

---

## Conclusion

**✅ NO REGRESSIONS DETECTED**

Phase 6 validation results are identical to Phase 5 baseline across all three layers. All Phase 6 remediation work (guides, countries, programmes, Bangladesh gaps, Germany evidence, red-team review) has been integrated without introducing any validation errors in Layers B or C.

**Regression Test Status: PASSED**