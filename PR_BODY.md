## Summary

This PR implements the Italy Scholarship Expansion with three coordinated deliverables:

### 1. Italy Scholarship Research & Data (Strict Inclusion Rules)
- **Only 2 records added** after verifying 30+ CLOSED 2026/27 calls against official sources
- **Valle d'Aosta Regional DSU (VDA1 & VDA2)** — OPEN (deadline: 4 Dec 2026, 12:00 CET)
  - Official source: https://www.regione.vda.it/istruzione/dirittostudio/borse_universita_valdostane/default_i.aspx
  - Verified via Playwright browser automation
- **PoliTo PhD 42nd Cycle, 3rd Session** — UPCOMING (opens 14 Jan 2027, closes 15 Feb 2027, 14:00 CET)
  - Official source: https://www.polito.it/en/education/phd-programmes/admissions-to-phd-programmes/admissions/call-for-applications
  - Verified via Playwright browser automation
- All other Italian scholarships (MAECI, Invest Your Talent, regional DSU calls, university merit) classified CLOSED or applicant-restricted/unannounced — excluded from public catalogue. Record 135 (Politecnico di Milano merit) was corrected to CLOSED effective status because its 15 Dec 2025 deadline had passed; the historical record is preserved.

### 2. Complete DSU Knowledge System (`/scholarships/italy-dsu`)
- 13-section guide covering all 20 Italian regions
- Regional agency directory with 2026/27 status, ISEE limits, universities
- ISEE / ISEE Parificato / ISPE calculation for international students
- In sede / Pendolare / Fuori sede classification
- Benefits breakdown (cash, accommodation, meals, tuition, tax, mobility)
- Application process, ranking, payments, renewal, revocation
- DSU vs MAECI vs University Merit comparison
- Admission → DSU → Visa timeline
- International applicant checklist
- Critical warnings (regional differences, Trentino exclusion, eligible≠winner)
- 20 official agency URLs + national portals
- Navigation link from all Italy scholarship detail pages

### 3. Global Scholarship Card Typography Remediation
- 38 new typography tokens in `tokens.css` for consistent card rendering
- Complete migration of `ScholarshipCard.css` to token system
- Consistent Newsreader (display) / Inter (body) font families
- Consistent weights, line heights, tracking, colors across all variants:
  - Directory, search, filtered, featured, related, saved, compare, mobile
- No page-specific overrides; all through shared tokens

### 4. V17 Production Readiness — Engineering Closure
This PR also delivers V17 engineering-closure items with the existing CI gates retained.

**CI/CD (additive; existing gates preserved)**:
- Retained existing ScholarZone CI workflow/gates (backend tests, frontend lint/tests/e2e smoke, schema-compat, PG migration/preflight/integration matrices, Gate 2 PG16/PG18, windows-e2e, deadline/closed-deletion PG integration, actionlint, and existing artifact/log uploads).
- Added PG16/PG18 matrix evidence jobs: mentor `discovery_payload` round-trip (`tests/test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip`), encrypted backup/restore drill (`tests/test_pg_restore_drill_integration.py::test_disposable_pg_restore_drill_backup_restore_round_trip`), and outreach detached-history NULL-`scholarship_id` PostgreSQL regression (`backend/tests/test_outreach_detached_history.py`, integration case).
- Added `final-gate` aggregator requiring all retained + added jobs to succeed (`if: always()`, explicit `needs.<job>.result` checks; no dynamic shell interpolation).
- Test evidence preserved via CI artifacts (`actions/upload-artifact@v4`, `if: always()`) for the added PG jobs and existing artifact-uploading jobs.

**Mentor Structured Restoration (Evidence)**:
- `backend/app/database.py` already creates `mentor_conversations.discovery_payload` (JSONB on PostgreSQL) on fresh DB and upgrades missing columns on existing DBs.
- Migration artifacts: `backend/migrations/20261222_mentor_conversations_discovery_payload.sql` (PG) and `_sqlite.sql`.
- PostgreSQL round-trip test: `tests/test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip` — stores structured discovery payload as dict, reads back as dict with correct nested structure. Exercised in CI on disposable PostgreSQL 16 and 18.

**Encrypted Backup/Restore Drill (Evidence)**:
- `tests/test_pg_restore_drill_integration.py` — full encrypted backup/restore round-trip on disposable PostgreSQL. Verifies: application checksum, manifest metadata (`restore_verified=true`), row counts for scholarships/users/applications, FK integrity, migration version, representative query. Negative cases: wrong passphrase rejection, corrupted backup rejection, non-empty target refusal.
- Exercised in CI on disposable PostgreSQL 16 and 18; per-run logs uploaded as CI artifacts.

**Outreach Detached-History Regression (Evidence)**:
- `backend/tests/test_outreach_detached_history.py` — regression: multiple detached `professor_outreach_records` rows with `scholarship_id IS NULL` are preserved for the same (user_id, professor_id) on SQLite and disposable PostgreSQL (integration). Active non-NULL `(user_id, scholarship_id, professor_id)` duplicates remain rejected. API list returns detached + active history. `POST /outreach` still requires `scholarship_id` (422 when missing), preventing ambiguous new NULL rows.
- `backend/app/schemas.py` `OutreachResponse.scholarship_id` is nullable so detached-history rows serialize correctly.

**No production database was touched.** No production migration was applied. No secrets were committed.

### Technical Quality
- All 27 importer tests pass; 44 scholarship/visibility tests pass
- All 620 frontend tests pass
- Production build successful
- Snapshot/API/ledger/sitemap parity verified (773 DB records, 772 public snapshot records, 774 sitemap URLs including static URLs)
- Historical records preserved (no deletions)
- No production database writes or deployments

## Testing
```bash
# Backend (from backend/)
python -m pytest tests/test_insert_italy_strict.py
# 27 passed

python -m pytest tests/test_scholarships.py tests/test_public_detail_visibility.py
# 44 passed

python -m pytest tests/test_mentor_restoration.py -v
# SQLite + PG integration tests pass

python -m pytest tests/test_pg_restore_drill_integration.py -v
# SQLite + PG integration tests pass

python -m pytest tests/test_outreach_detached_history.py -v
# SQLite + PG integration tests pass

python -m pytest -m "not integration" -q
# All unit tests pass

# Frontend (from frontend/)
npm test
# 620 passed

npm run lint
# clean

npm run build
# success
```

## Files Changed (V17 closure batch)
- `.github/workflows/ci.yml` — retained existing CI gates; added PG16/PG18 mentor round-trip, backup/restore drill, and outreach detached-history regression jobs; added artifact uploads and a correct `final-gate` aggregator
- `backend/app/schemas.py` — `OutreachResponse.scholarship_id` made nullable for detached-history rows
- `backend/tests/test_outreach_detached_history.py` — outreach detached-history regression (SQLite + PostgreSQL integration)

## Files Changed (Italy Implementation)
- `backend/scripts/insert_italy_strict.py` — Idempotent insertion script
- `backend/research_output/italy_strict_candidates.json` — 2 verified records
- `frontend/src/App.jsx` — DSU guide route
- `frontend/src/pages/ItalyDsuGuidePage.jsx/.css` — 13-section DSU guide
- `frontend/src/pages/ScholarshipDetailsPage.jsx/.css` — Italy DSU guide link
- `frontend/src/components/ScholarshipCard.css` — Token migration
- `frontend/src/styles/tokens.css` — 38 typography tokens
- `frontend/src/seoContract.test.js` — Sitemap parity test
- `frontend/public/scholarships-snapshot.json` — Regenerated (2 records)
- `frontend/public/sitemap.xml` — Regenerated (4 URLs)

## Files Changed (V17 Engineering Closure - this batch)
- `.github/workflows/ci.yml` — restored existing CI baseline; added PG16/PG18 mentor round-trip, backup/restore drill, and outreach detached-history regression jobs; added artifact uploads and a correct `final-gate` aggregator
- `backend/app/schemas.py` — `OutreachResponse.scholarship_id` made nullable for detached-history rows
- `backend/tests/test_outreach_detached_history.py` — outreach detached-history regression (SQLite + PostgreSQL integration)

## Merge Note
This branch includes a normal merge of `origin/master@6a9f38c0` (PR #101) to stay synchronized with the latest master. The merge brings AuthContext and UnifiedAIPage improvements from PR #101.

**Current HEAD (at PR body edit time):** verify exact SHA after publish (`git rev-parse HEAD` / PR head SHA). Do not treat this text as the final CI SHA.

## Review Checklist
- [ ] Only OPEN/UPCOMING records added (strict inclusion rules)
- [ ] Official source URLs verified for both records
- [ ] CLOSED records excluded from public APIs, snapshot, sitemap
- [ ] DSU guide content accurate and region-specific
- [ ] Typography tokens applied consistently across all card variants
- [ ] No production database writes
- [ ] Historical records preserved
- [ ] CI workflow passes (existing retained gates + added PG16/PG18 mentor/restore-drill/outreach jobs)
- [ ] PR description/traceability updated to the published HEAD SHA after CI is green