# Canada IRCC Proof-of-Funds Verification Report

**Verification Date:** 2026-12-08  
**Primary Source:** https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/study-permit/get-documents/financial-support.html  
**Page Last Modified:** 2026-08-28  
**Access Method:** Browser automation (Playwright)  

---

## Executive Summary

The IRCC proof-of-funds requirements for study permits have been freshly verified from the official Government of Canada website. The page contains two distinct tables based on application date, plus separate requirements for Quebec. All Phase 5 evidence targets are **confirmed**.

---

## 1. Applications On or After September 1, 2026 (All Provinces/Territories Except Quebec)

| Number of Family Members (including applicant) | Amount Required Per Year (CAD) |
|------------------------------------------------|--------------------------------|
| 1 | $23,448 |
| 2 | $29,192 |
| 3 | $35,888 |
| 4 | $43,572 |
| 5 | $49,419 |
| 6 | $55,736 |
| 7 | $62,054 |
| Each additional family member (beyond 7) | $6,318 |

**Effective Date:** Applications submitted **on or after September 1, 2026**  
**Category:** Living expenses only — **excludes tuition and transportation costs**  
**Source Location:** Accordion "If you apply on or after September 1, 2026" → Table "All provinces and territories except Quebec"  
**Verification Status:** ✅ CONFIRMED (matches Phase 5 target: CAD 23,448 for single applicant)

---

## 2. Applications Between January 1, 2025 and August 31, 2026 (All Provinces/Territories Except Quebec)

| Number of Family Members (including applicant) | Amount Required Per Year (CAD) |
|------------------------------------------------|--------------------------------|
| 1 | $22,895 |
| 2 | $28,502 |
| 3 | $35,040 |
| 4 | $42,543 |
| 5 | $48,252 |
| 6 | $54,420 |
| 7 | $60,589 |
| Each additional family member (beyond 7) | $6,170 |

**Effective Date:** Applications submitted **January 1, 2025 – August 31, 2026 (inclusive)**  
**Category:** Living expenses only — **excludes tuition and transportation costs**  
**Source Location:** Accordion "If you apply between January 1, 2025, and August 31, 2026 (inclusively)" → Table "All provinces and territories except Quebec"  
**Verification Status:** ✅ CONFIRMED (matches Phase 5 target: CAD 22,895 for single applicant)

---

## 3. Key Rules and Exceptions (IRCC)

| Rule | Detail | Source Location |
|------|--------|-----------------|
| **Tuition separation** | Amounts "do not include tuition and transportation costs" | Paragraph under "How much money you need for living expenses" |
| **First-year requirement** | Must show funds for first year of studies | "How to show you meet the financial capacity requirements" |
| **Multi-year programs** | Must also "tell us how you plan to pay for the full duration" | Same section |
| **Funds availability** | IRCC assesses "amount of funds you have and their source" and confirms "funds available throughout full duration" | Same section |
| **Acceptable documents** | Expandable section "Common documents that can be used to show proof of funds" | Accordion below rules |

---

## 4. Quebec Requirements (Separate Regime)

**Source:** https://www.quebec.ca/en/education/study-quebec/required-conditions/costs-studies  
**Page Last Update:** January 1, 2026  
**Accessed:** 2026-12-08 via browser automation  
**Authority:** Ministère de l'Immigration, de la Francisation et de l'Intégration (MIFI)  

### Quebec Basic Needs Amounts (Effective January 1, 2026)

| Number of Persons | Amount Required Per Year (CAD) |
|-------------------|--------------------------------|
| 1 | $24,617 |
| 2 | $34,814 |
| 3 | $42,638 |
| 4 | $49,234 |
| 5 | $55,045 |
| 6 | $60,299 |
| Each additional person (beyond 6) | $5,254 |

**Coverage:** Basic needs only — food, housing (incl. installation), clothing, transport, health/hospitalization insurance, other necessities  
**Explicitly Separate:** Tuition fees and transportation costs are listed as separate categories  
**CAQ Requirement:** Applicants must obtain Quebec Acceptance Certificate (CAQ) demonstrating financial capacity per MIFI rules  
**Verification Status:** ✅ CONFIRMED — Quebec has materially different (higher) amounts than rest of Canada

---

## 5. Comparison: Phase 5 Targets vs. Fresh Verification

| Metric | Phase 5 Target | Fresh Verification (2026-12-08) | Status |
|--------|----------------|----------------------------------|--------|
| Single applicant (Jan 1 2025 – Aug 31 2026) | CAD 22,895 | CAD 22,895 | ✅ Match |
| Single applicant (Sep 1 2026 onward) | CAD 23,448 | CAD 23,448 | ✅ Match |
| Page modified date | 2026-08-28 | 2026-08-28 | ✅ Match |
| Tuition excluded | Yes | Yes | ✅ Match |
| Transportation excluded | Yes | Yes | ✅ Match |
| Quebec separate | Yes | Yes | ✅ Match |

---

## 6. Limitations and Notes

1. **No newer updates beyond 2026-08-28** — The page modification date confirms no changes since Phase 5 fetch attempt.
2. **Phase 5 timeout resolved** — Browser automation successfully retrieved content that timed out via `webfetch`.
3. **Quebec amounts effective 2026-01-01** — May differ for applications before this date; earlier Quebec tables not captured.
4. **Family member definition** — "Including the applicant" per table headers; accompanying family members only.
5. **Currency** — All amounts in Canadian dollars (CAD).
6. **Annual updates** — Page states "These amounts are updated each year"; next update expected ~2027.

---

## 7. Unresolved Questions

| Question | Priority | Notes |
|----------|----------|-------|
| Quebec amounts for applications before 2026-01-01? | Medium | Historical Quebec tables not on current page |
| Exact definition of "family member" for IRCC purposes? | Low | Spouse/common-law partner + dependent children presumed |
| Proof-of-funds document specifics for 2026-2027 cycle? | Low | Accordion "Common documents" not expanded in snapshot |
| Whether Sep 1 2026 increase applies to in-Canada extensions? | Medium | Page focuses on initial study permit applications |

---

*Report generated by Agent 09 (Canada/UK Temporal Immigration Specialist) on 2026-12-08.*