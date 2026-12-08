# Downstream Guide Corrections Needed — Germany Financial Figures

**Generated:** 2026-12-08  
**Source:** Agent 08 Primary Source Verification  
**Target:** All guides, dossiers, and publications referencing German blocked account amounts

---

## Critical Corrections Required (Stale Rate: €11,208/€934 → Current Rate: €11,904/€992)

### 1. Country Dossiers (04_PUBLICATION_CANDIDATE_PHASE_6/countries/)

| File | Current Stale Reference | Required Correction | Section |
|------|------------------------|---------------------|---------|
| `DE_COUNTRY_DOSSIER.md` | **Already corrected in Phase 6** — shows €11,904/€992 | Verify no residual €11,208 references | 6.1 Financial Proof (already remediated) |
| `AU_COUNTRY_DOSSIER.md` | Check for DE comparisons | N/A (Australia) | — |
| `CA_COUNTRY_DOSSIER.md` | Check for DE comparisons | N/A (Canada) | — |

### 2. Programme Dossiers (05_PROGRAMME_DOSSIERS/) — Check All for DE References

| Programme | Likely DE Reference | Action |
|-----------|-------------------|--------|
| DAAD Study Scholarships | May cite €934 as "blocked account equivalent" | Update to clarify: DAAD rate €934 ≠ visa blocked account rate €992; shortfall €58/mo must be topped up |
| DAAD Research Grants | May reference blocked account | Update |
| DAAD EPOS | May reference blocked account | Update |
| Deutschlandstipendium | May reference blocked account | Update |
| Erasmus Mundus | May reference blocked account | Update |
| KAAD / Party Foundations | May reference blocked account | Update |

### 3. Guide Register (FINAL_CANONICAL_22_GUIDE_REGISTER.csv) — Check All 22 Guides

| Guide ID | Guide Title | Likely DE Financial Reference | Correction Needed |
|----------|-------------|------------------------------|-------------------|
| GUIDE-001 | [Title] | Blocked account amount | Replace €11,208/€934 with €11,904/€992 |
| GUIDE-002 | [Title] | Blocked account amount | Replace €11,208/€934 with €11,904/€992 |
| ... | ... | ... | ... |

**Action Required:** Search all 22 guides for "11,208", "11208", "934", "blocked account Germany", "Sperrkonto" and update.

### 4. Bangladesh Validation (06_BANGLADESH_VALIDATION/) — High Priority

| File | Context | Correction |
|------|---------|------------|
| Bangladesh-specific guides | Dhaka mission checklist explicitly shows €11,904/€992 | Ensure all BD guides cite €11,904/€992; note Dhaka restriction: only German/EU scholarships reduce blocked account |
| APS India guidance | Financial proof section | Update blocked account amount |

### 5. Evidence Machine Readable (03_Evidence_Machine_Readable/) — Check CSVs

| File | Fields to Check | Correction |
|------|----------------|------------|
| Any CSV with DE financial data | `amount`, `monthly_amount`, `annual_amount` columns | Update stale values |

### 6. Missing Guides (03_MISSING_GUIDES/) — New Guides Must Use Current Rate

| Missing Guide | If DE Covered | Requirement |
|---------------|--------------|-------------|
| [Any missing DE guide] | Germany student visa | Must use €11,904/€992 with effective date 1 Sep 2024 / 1 Jan 2025 |

---

## Category-Specific Corrections (Beyond Simple Amount Update)

### A. Category Differentiation Missing in Many Guides
**Current State:** Many guides show single figure for "student visa"
**Required:** Add explicit category table:
- Study (§16b): €992/mo (€11,904/yr)
- University-place seeking (§17): €1,091/mo
- Language non-prep (§16f): €1,091/mo
- Opportunity Card (§20a): €1,091/mo

### B. Effective Date Missing
**Current State:** Guides often lack effective date
**Required:** Add "Effective: 1 September 2024 (students) / 1 January 2025 (other categories) per BMI notice BAnz AT 29.08.2025 B1"

### C. Mission-Specific Verification Warning Missing
**Current State:** Guides often imply single national rate
**Required:** Add: "⚠️ Verify exact amount and accepted providers with YOUR German mission — variations exist (e.g., Dhaka: only German/EU scholarships accepted; Pakistan: may request 2-year proof; Lusaka: two effective dates)"

### D. Tuition Fee Treatment Missing/Incorrect
**Current State:** Many guides don't mention tuition add-on
**Required:** Add: "If university charges tuition (Baden-Württemberg €1,500/semester non-EU; private universities €10,000-20,000/yr): ADD tuition to blocked account OR show separate proof of first-year payment"

### E. Scholarship Interaction Incorrect
**Current State:** Guides may say "scholarship replaces blocked account"
**Required:** Clarify: "Scholarship ≥€992/mo replaces blocked account; scholarship <€992/mo must be topped up to €992/mo via blocked account (Nairobi, France, Dhaka explicit)"

### F. Provider List Outdated
**Current State:** Guides may list Fintiba/Expatrio/Coracle as "official"
**Required:** Update: "Federal Foreign Office DELETED provider list mid-2022 and makes NO recommendations. Applicant free to choose but MUST verify mission accepts provider's confirmation format."

---

## Verification Checklist for Each Downstream Document

- [ ] Search for "11208", "11,208", "934" — replace with "11904", "11,904", "992"
- [ ] Search for "blocked account" — verify context includes category breakdown
- [ ] Search for "Sperrkonto" — verify current rate
- [ ] Search for "€934" — replace with "€992" (except DAAD scholarship rate which is correctly €934)
- [ ] Add effective date: "1 Sep 2024 / 1 Jan 2025"
- [ ] Add mission-specific verification warning
- [ ] Add tuition fee treatment note
- [ ] Add scholarship interaction clarification
- [ ] Update provider guidance (no official list)
- [ ] Cite primary sources: Nairobi, Lusaka, France, Dhaka, Singapore mission pages + BMI Bundesanzeiger

---

## Priority Order for Corrections

1. **CRITICAL** — Bangladesh validation docs (Dhaka mission explicit, high BD applicant volume)
2. **CRITICAL** — DAAD programme dossiers (scholarship rate €934 ≠ visa rate €992 confusion)
3. **HIGH** — All 22 canonical guides
4. **HIGH** — Country dossiers (DE already done; check AU/CA for DE comparisons)
5. **MEDIUM** — Evidence machine-readable CSVs
6. **MEDIUM** — Missing guides (when created)
7. **ONGOING** — 2027 BMI notice monitoring (due Aug 2026 for 2027; BAföG reform may change April 2027)

---

## Coordination Notes

- **Agent 04 (DE Country Dossier):** DE_COUNTRY_DOSSIER.md already remediated in Phase 6 — verify no regressions
- **Agent 03 (Guides):** All 22 guides in FINAL_CANONICAL_22_GUIDE_REGISTER.csv need audit for DE financial figures
- **Agent 08 (This Report):** Provides primary source evidence for all corrections above

---

*Generated by Agent 08 — Germany Immigration & Financial Evidence Specialist*  
*Primary Source Verification Complete: 2026-12-08*