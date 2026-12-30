## Summary (V17 production-readiness consolidation; factual status)

- PR: #133 (`release/v17-final-production-readiness` -> `master`) — **draft / OPEN / not merged**.
- Latest pushed head (docs-only after CI-evidenced head): `d215b447` ("docs: add production tasks 3-6 execution-readiness packet") on same PR line; local `HEAD` = `origin/release/v17-final-production-readiness` = PR `headRefOid` after push (verified).
- Latest CI-evidenced head: `8f72c4567370be88837096681fb1ba5c2f92ad24` ("docs: record fba202fc CI-green evidence for PR 133"). **CI GREEN (8/8 GitHub Actions runs completed success, no in-progress/no failed).** Push ScholarZone CI run 52538386235 initially had a cancelled `Frontend E2E Smoke` job (timeout) and was rerun via `gh run rerun 52538386235 --repo gopal735/ScholarZone --failed`; final conclusion is `success`.
- Historical green CI evidence retained: `fba202fc919702c12091375fc70379a9c8c3bdf4` (8/8 success), `37ba96e37cec556d9df052363f79819251394abd` (8/8 success), `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` (8/8 success), plus earlier recorded heads (`52d8d127`, `0978f7d7`).
- Merge reconciliation: `19539b8d7050c20605c4a82b445fa1c80112f3b9` merged `origin/master` `1217adfd66cf57b74a94edee8990cf155cf526b1` (includes #134 #135 #136) into this release branch (parent2 = 1217adfd). Master reconciliation is in-branch/pushed.
- PR mergeability (GitHub, verified): `mergeable=MERGEABLE`, `mergeStateStatus=CLEAN`, `reviewDecision=` (empty), draft=true. Not merged. Review/ready-for-review/merge remain owner actions.
- **No production DB/secret/config/deploy/purge/restore/migration performed.** No force-push/amend/rebase/reset.

### 1. Scope delivered on this PR line (in-repo)
- V17 closure chain preserved (D-001–D-016 hardening, frontend freshness, supervisor/mentor/backup-restore guard work, CI/traceability updates) as recorded in `docs/D001_D016_TRACEABILITY_MATRIX_V17.md`.
- Italy strict-inclusion data + DSU guide + typography token remediation (see "Implementation details" below) remain in this PR line.
- Prior CI-fix chain for added PG evidence jobs (reviewed, published to PR #133): `b8a4ca58`, `e33795f1`, `18003a2b`, `14c894f2`, `b4d26bc3` (see historical evidence section).
- Reconciliation/hardening commits on current line:
  - `19539b8d` — merged `origin/master` (includes #134 Refresh ScholarZone student discovery UI and repair DB SSL compatibility, #135 use system CA roots for production postgres, #136 use maintained CA bundle for production postgres) into release branch.
  - `3300197e` — hardened production deploy smoke (`.github/workflows/deploy.yml`): read-only smoke checks for `/scholarships?limit=1...`, `/scholarships/{id}`, `/v2/countries` consistency, `/scholarships/{id}/supervisor-summary` (detects `schema_not_ready` without failing smoke), and `/auth/session` unauthenticated liveness probe (not authenticated dashboard/apps/mentor smoke); artifacts uploaded.
  - `0978f7d7` — aligned restore-drill fixture with scholarship visibility columns required by `pg_restore` `PUBLIC_VISIBILITY` verification (`backend/tests/test_pg_restore_drill_integration.py` includes `status/is_archived/verification_status`).
  - `41003ad0` — added v17 production migration/deploy runbook (`docs/V17_PRODUCTION_MIGRATION_AND_DEPLOY_RUNBOOK.md`).
  - `52d8d127` — removed stale maintenance dispatch cron configuration (`vercel.json` cron to removed `/api/internal/maintenance/dispatch` removed); updated isolation test and stale README/DEPLOYMENT_GUIDE/ZERO_PAID_ARCHITECTURE_REPORT/main.py comment. No public HTTP maintenance endpoint added.
  - `b4e6e973` — docs refresh for PR 133 release evidence status.
  - `d215b447` — docs-only execution-readiness packet/templates for owner-blocked Tasks 3-6 (`docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md`, templates, evidence doc refresh). No prod access.

### 2. Exact-SHA CI evidence (factual, latest CI-evidenced head `8f72c456`)

**Scope:** GitHub Actions runs for `headSha=8f72c4567370be88837096681fb1ba5c2f92ad24` (queried via `gh run list --repo gopal735/ScholarZone --commit 8f72c4567370be88837096681fb1ba5c2f92ad24 --limit 20 --json ...` and `gh pr checks 133 --repo gopal735/ScholarZone --json name,bucket,state,link`). All 8 workflow runs found for this SHA are `status=completed`, `conclusion=success`.

| SHA | Event | Workflow | Run ID / URL | Status | Conclusion |
|---|---|---|---|---:|---:|
| `8f72c456` | pull_request | Zero-Paid Dependency Guard | [52538392872](https://github.com/gopal735/ScholarZone/actions/runs/52538392872) | completed | success |
| `8f72c456` | pull_request | Minimal CI Test | [52538392794](https://github.com/gopal735/ScholarZone/actions/runs/52538392794) | completed | success |
| `8f72c456` | pull_request | Test Workflow | [52538392827](https://github.com/gopal735/ScholarZone/actions/runs/52538392827) | completed | success |
| `8f72c456` | pull_request | Catalogue Snapshot Generation | [52538392666](https://github.com/gopal735/ScholarZone/actions/runs/52538392666) | completed | success |
| `8f72c456` | pull_request | ScholarZone CI | [52538392700](https://github.com/gopal735/ScholarZone/actions/runs/52538392700) | completed | success |
| `8f72c456` | push | Test Workflow | [52538386221](https://github.com/gopal735/ScholarZone/actions/runs/52538386221) | completed | success |
| `8f72c456` | push | Minimal CI Test | [52538386211](https://github.com/gopal735/ScholarZone/actions/runs/52538386211) | completed | success |
| `8f72c456` | push | ScholarZone CI | [52538386235](https://github.com/gopal735/ScholarZone/actions/runs/52538386235) | completed | success |

**Rerun note:** push ScholarZone CI run [52538386235](https://github.com/gopal735/ScholarZone/actions/runs/52538386235) initially had a cancelled `Frontend E2E Smoke` job (timeout). Failed jobs were rerun with `gh run rerun 52538386235 --repo gopal735/ScholarZone --failed`; final run conclusion is `success`.

**PR checks summary (gh pr checks 133, 8f72c456):** 74 checks total, 72 pass, 2 skipping (Netlify header/redirect rules), 0 fail, 0 pending/cancelled at verification time.

**Historical CI evidence (not current head):**

| SHA | Workflow / run | Result | Notes |
|---|---|---|---|
| `fba202fc919702c12091375fc70379a9c8c3bdf4` | ScholarZone CI push [52533581956](https://github.com/gopal735/ScholarZone/actions/runs/52533581956) / ScholarZone CI PR [52533591488](https://github.com/gopal735/ScholarZone/actions/runs/52533591488) / Test Workflow push [52533582043](https://github.com/gopal735/ScholarZone/actions/runs/52533582043) / Test Workflow PR [52533591497](https://github.com/gopal735/ScholarZone/actions/runs/52533591497) / Minimal CI push [52533582012](https://github.com/gopal735/ScholarZone/actions/runs/52533582012) / Minimal CI PR [52533591377](https://github.com/gopal735/ScholarZone/actions/runs/52533591377) / Zero-Paid PR [52533591384](https://github.com/gopal735/ScholarZone/actions/runs/52533591384) / Catalogue Snapshot PR [52533591402](https://github.com/gopal735/ScholarZone/actions/runs/52533591402) | **success** | Prior docs-only head; all 8 runs completed success. |
| `37ba96e37cec556d9df052363f79819251394abd` | ScholarZone CI push [52529729859](https://github.com/gopal735/ScholarZone/actions/runs/52529729859) / ScholarZone CI PR [52529735699](https://github.com/gopal735/ScholarZone/actions/runs/52529735699) / Test Workflow push [52529729684](https://github.com/gopal735/ScholarZone/actions/runs/52529729684) / Test Workflow PR [52529735511](https://github.com/gopal735/ScholarZone/actions/runs/52529735511) / Minimal CI push [52529729807](https://github.com/gopal735/ScholarZone/actions/runs/52529729807) / Minimal CI PR [52529735491](https://github.com/gopal735/ScholarZone/actions/runs/52529735491) / Zero-Paid PR [52529735817](https://github.com/gopal735/ScholarZone/actions/runs/52529735817) / Catalogue Snapshot PR [52529735750](https://github.com/gopal735/ScholarZone/actions/runs/52529735750) | **success** | Prior docs-only head; all 8 runs completed success. |
| `b4e6e97368d8834c0c6a2e6ef8926dc088b803cb` | ScholarZone CI push [51736485302](https://github.com/gopal735/ScholarZone/actions/runs/51736485302) / ScholarZone CI PR [51736492438](https://github.com/gopal735/ScholarZone/actions/runs/51736492438) / Test Workflow push [51736485475](https://github.com/gopal735/ScholarZone/actions/runs/51736485475) / Test Workflow PR [51736492566](https://github.com/gopal735/ScholarZone/actions/runs/51736492566) / Minimal CI push [51736485373](https://github.com/gopal735/ScholarZone/actions/runs/51736485373) / Minimal CI PR [51736492568](https://github.com/gopal735/ScholarZone/actions/runs/51736492568) / Zero-Paid PR [51736492505](https://github.com/gopal735/ScholarZone/actions/runs/51736492505) / Catalogue Snapshot PR [51736492502](https://github.com/gopal735/ScholarZone/actions/runs/51736492502) | **success** | Prior docs-refresh head; all 8 runs completed success. |
| `52d8d1271fb3ca4bff05676072f760fda563160c` | ScholarZone CI push [51735254633](https://github.com/gopal735/ScholarZone/actions/runs/51735254633) / ScholarZone CI PR [51735257971](https://github.com/gopal735/ScholarZone/actions/runs/51735257971) / Test Workflow push [51735254535](https://github.com/gopal735/ScholarZone/actions/runs/51735254535) / Test Workflow PR [51735257911](https://github.com/gopal735/ScholarZone/actions/runs/51735257911) / Minimal CI push [51735254467](https://github.com/gopal735/ScholarZone/actions/runs/51735254467) / Minimal CI PR [51735257901](https://github.com/gopal735/ScholarZone/actions/runs/51735257901) / Zero-Paid push [51735254468](https://github.com/gopal735/ScholarZone/actions/runs/51735254468) / Zero-Paid PR [51735257854](https://github.com/gopal735/ScholarZone/actions/runs/51735257854) / Catalogue Snapshot push [51735254559](https://github.com/gopal735/ScholarZone/actions/runs/51735254559) / Catalogue Snapshot PR [51735258069](https://github.com/gopal735/ScholarZone/actions/runs/51735258069) | **success** | Historical exact-SHA green evidence. |
| `0978f7d7565d5ccbcbfd3bdcee470fb340b38783` | ScholarZone CI PR [51646009120](https://github.com/gopal735/ScholarZone/actions/runs/51646009120) / ScholarZone CI push [51646001981](https://github.com/gopal735/ScholarZone/actions/runs/51646001981) / Zero-Paid PR [51646009131](https://github.com/gopal735/ScholarZone/actions/runs/51646009131) / Zero-Paid push [51646001967](https://github.com/gopal735/ScholarZone/actions/runs/51646001967) / Test Workflow PR [51646009187](https://github.com/gopal735/ScholarZone/actions/runs/51646009187) / Test Workflow push [51646001943](https://github.com/gopal735/ScholarZone/actions/runs/51646001943) / Minimal CI PR [51646009069](https://github.com/gopal735/ScholarZone/actions/runs/51646009069) / Minimal CI push [51646001964](https://github.com/gopal735/ScholarZone/actions/runs/51646001964) / Catalogue Snapshot PR [51646009041](https://github.com/gopal735/ScholarZone/actions/runs/51646009041) / Catalogue Snapshot push [51646001975](https://github.com/gopal735/ScholarZone/actions/runs/51646001975) | **success** | Historical exact-SHA green evidence. |

**Historical CI-fix chain (preserved, not current head):**

| SHA | Workflow / run | Result | Notes |
|---|---|---|---|
| `18003a2b8d8f6bef92772d00cbc87008d67dc741` | ScholarZone CI [51524425951](https://github.com/gopal735/ScholarZone/actions/runs/51524425951) | failure | Only `backup-restore-drill-postgresql` PG16/PG18 failed (PG16 client/server `transaction_timeout` GUC mismatch; PG18 restore refused missing `scholarship_reviews`). 28 other jobs passed. |
| `18003a2b` | Zero-Paid [51524425900](https://github.com/gopal735/ScholarZone/actions/runs/51524425900) / Test Workflow [51524425884](https://github.com/gopal735/ScholarZone/actions/runs/51524425884) / Minimal CI [51524425912](https://github.com/gopal735/ScholarZone/actions/runs/51524425912) / Catalogue Snapshot [51524425866](https://github.com/gopal735/ScholarZone/actions/runs/51524425866) | success |  |
| `14c894f2e6fe0425838a97a8edeed08a77a07101` | ScholarZone CI [51537473844](https://github.com/gopal735/ScholarZone/actions/runs/51537473844) | failure | Only `backup-restore-drill-postgresql` PG16/PG18 failed at `Install PostgreSQL <ver> client` (`gpg: cannot open '/dev/tty'`, exit 2). 29 other jobs passed; `All Checks Passed` failed downstream. |
| `14c894f2` | Zero-Paid [51537473719](https://github.com/gopal735/ScholarZone/actions/runs/51537473719) / Test Workflow [51537473752](https://github.com/gopal735/ScholarZone/actions/runs/51537473752) / Minimal CI [51537473781](https://github.com/gopal735/ScholarZone/actions/runs/51537473781) / Catalogue Snapshot [51537474148](https://github.com/gopal735/ScholarZone/actions/runs/51537474148) | success |  |
| `b4d26bc34d82a57b1ea9d8be9200e882ed1d98be` | GitHub Actions (`/actions/runs?head_sha=b4d26bc3...`) | **no runs found** (`total_count=0`) at prior verification | Trigger/dispatch gap observed (no Actions run recorded for that exact SHA). Subsequent commits have Actions evidence. |

**CI note:** `.github/workflows/ci.yml`, `minimal-test.yml`, and `test-workflow.yml` trigger on `pull_request` to `main/master/fix/deep-scholarship-data-and-card-restoration/fix/production-expired-cycle-purge` and on `push` to those branches (not `release/*` push except PR context). `zero-paid-guard.yml` and `catalogue-snapshot.yml` trigger on `pull_request` to `master` (+ path-filtered push to `master`/selected branches). PR #133 targets master, so PR workflows run for PR heads; push-only runs may be absent for `release/*` branch names depending on workflow trigger. Use PR-run IDs as primary evidence for release-branch heads.

### 3. Master divergence / mergeability (resolved in-branch)
- Merge-base before reconciliation: `ebe1f548c84d6c2a9b28e86429ba171fb501b0cd`.
- `origin/master` head reconciled: `1217adfd66cf57b74a94edee8990cf155cf526b1` (master-only commits were `dc7ef63a` #134, `32055da0` #135, `1217adfd` #136).
- Reconciliation commit: `19539b8d7050c20605c4a82b445fa1c80112f3b9` (parent2 = `1217adfd`), pushed on this PR branch.
- Current PR mergeability (GitHub, verified 2026-12-29): `mergeable=MERGEABLE`, `mergeStateStatus=CLEAN`, `reviewDecision=` empty, draft=true. No conflict markers; no further in-branch conflict-resolution merge performed.

### 4. Owner-blocked / not completed (explicit)
- Production DB read-only inventory + migration apply (D-012 + supervisor nullable-relaxation/mentor artifacts) with backup/restore evidence and explicit owner authorization. **Not done.** Execution-ready packet/template added: `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md`.
- Production API/deploy remediation (`/api/scholarships?limit=1&page=1` and `/api/scholarships/1` returning 500 while `/api/health` and `/api/scholarships/stats` return 200; deployed revision `1217adfd66cf57b74a94edee8990cf155cf526b1`) + Vercel env/approval + post-deploy SHA verification. **Not done.**
- Real disposable PG16/PG18 mentor restoration runtime evidence and real disposable restore-drill runtime evidence remain environment/owner dependent beyond CI job results. **Not done outside CI.**
- Credential rotation verification (old Resend/verification secret) and Supabase project rotation remain owner actions. **Not done.**
- Purge execution remains blocked pending inventory/backup/restore/fresh-post-migration-deploy verification and explicit owner approval. **Blocked / not done. NO PURGE EXECUTED.**
- PR review/ready-for-review/owner approval/merge. **Owner action required.**

## Implementation details (preserved)

### V17 Production Readiness — Engineering Closure
This PR delivers V17 engineering-closure items with the existing CI gates retained.

**CI/CD (additive; existing gates preserved)**:
- Retained existing ScholarZone CI workflow/gates (backend tests, frontend lint/tests/e2e smoke, schema-compat, PG migration/preflight/integration matrices, Gate 2 PG16/PG18, windows-e2e, deadline/closed-deletion PG integration, actionlint, and existing artifact/log uploads).
- Added PG16/PG18 matrix evidence jobs: mentor `discovery_payload` round-trip (`tests/test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip`), encrypted backup/restore drill (`tests/test_pg_restore_drill_integration.py::test_disposable_pg_restore_drill_backup_restore_round_trip`), and outreach detached-history NULL-`scholarship_id` PostgreSQL regression (`backend/tests/test_outreach_detached_history.py`, integration case).
- Added `final-gate` aggregator requiring all retained + added jobs to succeed (`if: always()`, explicit `needs.<job>.result` checks; no dynamic shell interpolation).
- Test evidence preserved via CI artifacts (`actions/upload-artifact@v4`, `if: always()`) for the added PG jobs and existing artifact-uploading jobs.
- Deploy smoke hardening (`3300197e`): `.github/workflows/deploy.yml` adds read-only smoke checks for `/scholarships?limit=1...`, `/scholarships/{id}`, `/v2/countries` consistency, `/scholarships/{id}/supervisor-summary` (`schema_not_ready` detected, not treated as pass), and `/auth/session` unauthenticated liveness probe; artifacts uploaded.

**Mentor Structured Restoration (Evidence)**:
- `backend/app/database.py` creates `mentor_conversations.discovery_payload` (JSONB on PostgreSQL) on fresh DB and upgrades missing columns on existing DBs.
- Migration artifacts: `backend/migrations/20261222_mentor_conversations_discovery_payload.sql` (PG) and `_sqlite.sql`.
- PostgreSQL round-trip test: `tests/test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip` — stores structured discovery payload as dict, reads back as dict with correct nested structure. Exercised in CI on disposable PostgreSQL 16 and 18.

**Encrypted Backup/Restore Drill (Evidence)**:
- `tests/test_pg_restore_drill_integration.py` — full encrypted backup/restore round-trip on disposable PostgreSQL. Verifies: application checksum, manifest metadata (`restore_verified=true`), row counts for scholarships/users/applications, FK integrity, migration version, representative query. Negative cases: wrong passphrase rejection, corrupted backup rejection, non-empty target refusal.
- Restore-drill fixture aligned with real restore contract (`status/is_archived/verification_status` for `PUBLIC_VISIBILITY` verification) in `0978f7d7`.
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
- `.github/workflows/deploy.yml` — deploy smoke hardening (read-only endpoint checks, schema_not_ready detection, unauthenticated auth-liveness probe, artifacts).
- `backend/app/services/backup_source.py` — allow-list accepts IPv6 literal bare hosts (e.g. `::1`) while rejecting host:port/URL/credentials.
- `backend/tests/test_outreach_detached_history.py` — detached-history regression (SQLite + PostgreSQL integration) with required scholarship row fixture.
- `backend/tests/test_pg_restore_drill_integration.py` — restore-drill fixture aligned with real restore contract (`scholarship_reviews`, visibility columns).
- `backend/app/schemas.py` — `OutreachResponse.scholarship_id` made nullable for detached-history rows.
- `vercel.json` / `README.md` / `DEPLOYMENT_GUIDE.md` / `ZERO_PAID_ARCHITECTURE_REPORT.md` / `backend/app/main.py` / `backend/tests/test_supabase_free_tier_isolation.py` — removed stale maintenance dispatch cron/public-endpoint contradiction (no public HTTP maintenance endpoint added).
- `docs/D001_D016_TRACEABILITY_MATRIX_V17.md` / `docs/V17_PRODUCTION_MIGRATION_AND_DEPLOY_RUNBOOK.md` / `PR_BODY.md` — factual release/CI/blocker/runbook status refresh.
- `docs/operations/production/PRODUCTION_TASKS_3_6_EXECUTION_PACKET.md` + `docs/operations/production/templates/*` + `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md` — owner-run execution-readiness artifacts for Tasks 3-6 (no prod access).

## Merge / release note
- This PR branch is **not merged**. Master reconciliation (`19539b8d`, includes #134/#135/#136) is in-branch/pushed. PR is currently `mergeable=MERGEABLE`, `mergeStateStatus=CLEAN` (GitHub, verified 2026-12-29), draft=true, not approved.
- **Latest CI-evidenced head:** `8f72c4567370be88837096681fb1ba5c2f92ad24` ("docs: record fba202fc CI-green evidence for PR 133"). All 8 GitHub Actions runs completed success; push ScholarZone CI run 52538386235 required failed-job rerun after cancelled Frontend E2E Smoke timeout, final conclusion success.
- **Latest pushed docs head on PR line:** `d215b4474e9f8bfcb3f655daeb6b58cd1f1eec17` ("docs: add production tasks 3-6 execution-readiness packet") — docs-only, no production access/actions.
- Prior verified green heads retained: `fba202fc` (8/8), `37ba96e3` (8/8), `b4e6e973` (8/8), `52d8d127` and `0978f7d7` historical.

## Review Checklist
- [ ] Only OPEN/UPCOMING records added (strict inclusion rules)
- [ ] Official source URLs verified for both records
- [ ] CLOSED records excluded from public APIs, snapshot, sitemap
- [ ] DSU guide content accurate and region-specific
- [ ] Typography tokens applied consistently across all card variants
- [ ] No production database writes
- [ ] Historical records preserved
- [x] Master divergence/conflicts resolved safely in-branch (`19539b8d` reconciles #134/#135/#136; no blind merge)
- [x] Exact-SHA CI green for latest CI-evidenced head (`8f72c456`: 8/8 GitHub Actions runs completed success; rerun note recorded for push run 52538386235)
- [x] Prior green heads retained (`fba202fc`, `37ba96e3`, `b4e6e973`)
- [x] PR description/body updated with factual CI evidence for `8f72c456` and docs packet head
- [ ] Production migration/deploy/health/smoke verification complete (owner-blocked)
- [ ] PR review/ready-for-review/owner approval/merge
