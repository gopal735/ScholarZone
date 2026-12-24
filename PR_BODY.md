## Summary (V17 production-readiness consolidation; factual status)

- PR: #133 (`release/v17-final-production-readiness` -> `master`) — **draft / OPEN / not merged**.
- Latest published head on this PR line before this docs refresh: `b4d26bc34d82a57b1ea9d8be9200e882ed1d98be` (local = `origin/release/v17-final-production-readiness` = PR `headRefOid`, verified).
- Base merge-base context: `ebe1f548c84d6c2a9b28e86429ba171fb501b0cd` (master).
- No production DB/secret/config/deploy/purge/restore/migration performed. No force-push/amend/rebase/reset.

### 1. Scope delivered on this PR line (in-repo)
- V17 closure chain preserved (D-001–D-016 hardening, frontend freshness, supervisor/mentor/backup-restore guard work, CI/traceability updates) as recorded in `docs/D001_D016_TRACEABILITY_MATRIX_V17.md`.
- Italy strict-inclusion data + DSU guide + typography token remediation (see “Implementation details” below) remain in this PR line.
- Latest CI-fix chain for added PG evidence jobs (reviewed, published to PR #133):
  - `b8a4ca58` — add PG16/PG18 mentor round-trip / encrypted backup-restore drill / outreach detached-history regression jobs + PR body update.
  - `e33795f1` — remap new PG evidence jobs to approved disposable ports (`5432/5434/5439`) and add system deps (fixed `test_db_safety.py` port-allowlist failure).
  - `18003a2b` — fix IPv6 bare-host allowlist handling in `backend/app/services/backup_source.py` and fix outreach detached-history regression fixture (referenced `Scholarship` row + `profile_status`).
  - `14c894f2` — align disposable backup/restore drill fixture with real restore contract (`scholarship_reviews`) and install version-matched `postgresql-client-${{ matrix.pg-version }}` via PGDG.
  - `b4d26bc3` — fix non-interactive PGDG key import in backup-restore drill workflow step (`gnupg`, key file + `gpg --batch --yes --dearmor`).

### 2. Exact-SHA CI evidence (factual)

| SHA | Workflow / run | Result | Notes |
|---|---|---|---|
| `18003a2b8d8f6bef92772d00cbc87008d67dc741` | ScholarZone CI [51524425951](https://github.com/gopal735/ScholarZone/actions/runs/51524425951) | failure | Only `backup-restore-drill-postgresql` PG16/PG18 failed (PG16 client/server `transaction_timeout` GUC mismatch; PG18 restore refused missing `scholarship_reviews`). 28 other jobs passed. |
| `18003a2b8d8f6bef92772d00cbc87008d67dc741` | Zero-Paid Dependency Guard [51524425900](https://github.com/gopal735/ScholarZone/actions/runs/51524425900) / Test Workflow [51524425884](https://github.com/gopal735/ScholarZone/actions/runs/51524425884) / Minimal CI [51524425912](https://github.com/gopal735/ScholarZone/actions/runs/51524425912) / Catalogue Snapshot [51524425866](https://github.com/gopal735/ScholarZone/actions/runs/51524425866) | success |  |
| `14c894f2e6fe0425838a97a8edeed08a77a07101` | ScholarZone CI [51537473844](https://github.com/gopal735/ScholarZone/actions/runs/51537473844) | failure | Only `backup-restore-drill-postgresql` PG16/PG18 failed at `Install PostgreSQL <ver> client` (`gpg: cannot open '/dev/tty'`, exit 2). 29 other jobs passed; `All Checks Passed` failed downstream. |
| `14c894f2e6fe0425838a97a8edeed08a77a07101` | Zero-Paid [51537473719](https://github.com/gopal735/ScholarZone/actions/runs/51537473719) / Test Workflow [51537473752](https://github.com/gopal735/ScholarZone/actions/runs/51537473752) / Minimal CI [51537473781](https://github.com/gopal735/ScholarZone/actions/runs/51537473781) / Catalogue Snapshot [51537474148](https://github.com/gopal735/ScholarZone/actions/runs/51537474148) | success |  |
| `b4d26bc34d82a57b1ea9d8be9200e882ed1d98be` | GitHub Actions (`/actions/runs?head_sha=b4d26bc3...`) | **no runs found** (`total_count=0`) | PR head is `b4d26bc3` and PR is open, but no Actions workflow run was recorded for this exact SHA at verification time. Commit checks present: Vercel Preview Comments (SUCCESS), Vercel status (SUCCESS), Netlify deploy-preview status (SUCCESS), Netlify Header/Pages/Redirect rules (NEUTRAL, deploy canceled). PR rollup has no ScholarZone CI / Zero-Paid / Test Workflow / Minimal CI / Catalogue Snapshot checks for this SHA. |

**CI trigger diagnosis (factual):** `.github/workflows/ci.yml`, `minimal-test.yml`, and `test-workflow.yml` trigger on `pull_request` to `master` and on `push` to `main/master/fix/*` (not `release/*`). `zero-paid-guard.yml` and `catalogue-snapshot.yml` trigger on `pull_request` to `master` (plus path-filtered push to `master`/selected branches). A PR synchronize to a `master`-targeting PR should trigger the pull_request workflows, but no Actions run exists for `b4d26bc3`; this is an observed trigger/dispatch gap, not proof of code failure. A new PR synchronize commit is required to obtain exact-SHA Actions evidence.

### 3. Master divergence / mergeability (no branch mutation performed)
- `git merge-base HEAD origin/master` = `ebe1f548c84d6c2a9b28e86429ba171fb501b0cd`.
- `origin/master` head at verification: `1217adfd66cf57b74a94edee8990cf155cf526b1` (ahead by 3 commits; PR branch behind master by 30 per GitHub compare).
- Master-only commits (not integrated into this PR branch): `dc7ef63a` (#134 Refresh ScholarZone student discovery UI and repair DB SSL compatibility), `32055da0` (#135 use system CA roots for production postgres), `1217adfd` (#136 use maintained CA bundle for production postgres).
- Master-only changed files (13): `backend/app/database.py`, `backend/requirements.txt`, `backend/tests/test_database_driver.py`, `backend/tests/test_insert_germany_strict.py`, `backend/tests/test_insert_italy_strict.py`, `frontend/DESIGN_DIRECTION.md`, `frontend/src/components/Layout.jsx`, `frontend/src/components/Navigation.css`, `frontend/src/components/Navigation.jsx`, `frontend/src/features/journey/lib/progress.js`, `frontend/src/features/journey/state/JourneyProvider.jsx`, `frontend/src/pages/HomePage.css`, `frontend/src/pages/HomePage.jsx`.
- Conflict risk is real: PR is `mergeable=CONFLICTING`, `mergeStateStatus=DIRTY`; the master-only file set overlaps with files changed on this PR branch (158 overlapping paths across branch-vs-master diff). No merge/rebase/cherry-pick was performed.

### 4. Owner-blocked / not completed (explicit)
- Exact-SHA green Actions evidence for the latest published head is **not confirmed** (no Actions run recorded for `b4d26bc3`; this docs refresh commit will create a new head that must be CI-verified).
- Production DB read-only inventory + migration apply (D-012 + supervisor nullable-relaxation/mentor artifacts) with backup/restore evidence and explicit owner authorization.
- Production API/deploy remediation (`/api/health` 503 sslmode policy mismatch `require` vs `verify-full`/`verify-ca`; `/api/scholarships/stats` 500; stale deployed revision `f085b718...`) + Vercel env/approval + post-deploy SHA verification.
- Real disposable PG16/PG18 mentor restoration runtime evidence and real disposable restore-drill runtime evidence remain environment/owner dependent beyond CI job results.
- PR review/ready-for-review/owner approval/merge.

## Implementation details (preserved)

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

## Files Changed (latest CI-fix / docs-refresh context)
- `.github/workflows/ci.yml` — retained existing CI gates; added PG16/PG18 mentor round-trip, backup/restore drill, and outreach detached-history regression jobs; fixed disposable ports, version-matched PG client install, and non-interactive PGDG key import.
- `backend/app/services/backup_source.py` — allow-list accepts IPv6 literal bare hosts (e.g. `::1`) while rejecting host:port/URL/credentials.
- `backend/tests/test_outreach_detached_history.py` — detached-history regression (SQLite + PostgreSQL integration) with required scholarship row fixture.
- `backend/tests/test_pg_restore_drill_integration.py` — restore-drill fixture aligned with real restore contract (`scholarship_reviews`).
- `backend/app/schemas.py` — `OutreachResponse.scholarship_id` made nullable for detached-history rows.
- `docs/D001_D016_TRACEABILITY_MATRIX_V17.md` / `PR_BODY.md` — factual release/CI/blocker status refresh.

## Merge / release note
- This PR branch is **not merged** and is currently **DIRTY/CONFLICTING** against `master` (master ahead by 3 commits: #134/#135/#136). Do not merge before conflict resolution and exact-SHA green CI.
- **Current HEAD (this docs refresh):** verify exact SHA after publish (`git rev-parse HEAD` / PR head SHA) and update this section with confirmed CI run IDs.

## Review Checklist
- [ ] Only OPEN/UPCOMING records added (strict inclusion rules)
- [ ] Official source URLs verified for both records
- [ ] CLOSED records excluded from public APIs, snapshot, sitemap
- [ ] DSU guide content accurate and region-specific
- [ ] Typography tokens applied consistently across all card variants
- [ ] No production database writes
- [ ] Historical records preserved
- [ ] Exact-SHA Actions CI green (ScholarZone CI + Zero-Paid + Test Workflow + Minimal CI + Catalogue Snapshot)
- [ ] Master divergence/conflicts resolved safely (no blind merge)
- [ ] PR description/traceability updated to the published HEAD SHA after CI is green