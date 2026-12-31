## V17 Final Production Release — BLOCKED, NOT RELEASED

- **PR #133:** `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Current PR head:** `a969c47c6da575b2e38c061ab073729a9594f62a` (documentation-only commit follows)
- **Current code commit:** `04da21f6a386143af9d78a9236935c88af025e6b` (provider-aware Gates 2/3/4 refactor)
- **Verification workflow commit:** `a969c47c6da575b2e38c061ab073729a9594f62a`
- **Initial SHA:** `c7c24ff16bf99a58f317528d0fbb223344f31103`; **previous code SHA:** `72c50291eb9d9d4a057130db116e9f5694f54b01`; **merge-base with `origin/master`:** `1217adfd66cf57b74a94edee8990cf155cf526b1`
- **Full report:** [`docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)
- **Report date:** 2026-12-31

### Code and CI
- **Provider-aware Gate 2/3/4 refactor `04da21f6`:** `DATABASE_PROVIDER` required for runtime gates; Neon-specific expectations scoped to `provider=neon`; generic PostgreSQL identity support; Gate 3 identity verification; provider-dispatched Gate 4 PITR; targeted tests as reported **103 passed / 9 skipped**.
- **Verification workflow `a969c47c`:** disposable PostgreSQL 16 reconciliation tests pass on push and PR runs (**27 passed, 1 warning**; run IDs `52923717357` and `52923722703`); the workflow's production-readonly dry-run job was initially blocked by branch protection.
- **PR #133 checks for current head `a969c47c`:** **75 pass, 2 skipped, 3 neutral, 0 pending, 0 fail** (80 total). Skipped: Production Read-Only Dry Run (push + PR runs). Neutral: Netlify Header rules, Pages changed, Redirect rules.
- **Previous head `72c50291`:** all 10 GitHub Actions workflow runs succeeded (run IDs 52825375332, 52825375353, 52825375436, 52825375340, 52825375331, 52825369709, 52825369824, 52825369774, 52825369770, 52825369794); PR checks **75 pass, 3 skipping**, 0 pending, 0 fail; required modules **303 passed, 7 environment-gated skipped**; broader non-integration run not completed.

### Production dry-run attempts
- Master `Student Dashboard Schema` apply=false run `52924574473` failed because the production environment lacked expected DB identity.
- After adding those environment secrets, run `52925050699` failed with DB host mismatch: the configured production URL host was `127.0.0.1`, not the expected Neon host.
- Temporary release-branch access to the `production-readonly` environment was added and run `52930722659` was dispatched; the production-readonly URL also resolved to `127.0.0.1`, so the read-only dry-run failed and the D-012 preflight was skipped. The temporary branch policy was removed and the environment restored.
- Conclusion: the production schema dry-run and D-012 production preflight remain unexecuted until a valid production/read-only database URL is configured. **No migration was applied.**

### Why the release is blocked
- **Gate 4 has not run.** Missing prerequisites: `NEON_API_KEY`, durable storage (`DURABLE_STORAGE_*`, plus Azure conditionals if chosen), and a restore target (`RESTORE_TEST_PG*`). No S3/Azure credentials and no Neon API key are available; PITR is unverified. No encrypted production backup, remote checksum verification, or isolated restore evidence exists.
- **Gate 2/3/5/6 full workflow runs were not executed on master.**
- **Production schema dry-run and migration apply were not performed.** Production still has 31 public tables, 339 scholarships, six missing scholarship columns, six missing feature tables, missing `professor_profiles.entity_type`, missing D-012 partial index and `uq_scholarships_legacy_id`. No application schema DDL/DML was applied.
- **Deployment was not promoted.** Production domain still serves `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp` / SHA `1217adfd...`. (Vercel: production branch `master`, `autoAssignCustomDomains=false`, production build skip removed; no production deploy occurred. Auto-assign off only prevents automatic promotion, not Production-target deployment creation.)
- **13-check production smoke was not run** for the new release.
- **Roles:** `scholarzone_v17_ro` and `scholarzone_v17_backup` were created; `scholarzone_readonly` remains overprivileged/unmodified; runtime credential is still `neondb_owner`; least-privilege cutover not performed.

### Safety
**NO PURGE** active; no scholarship rows deleted; `backend/migrations/20261204_evidence_fk_set_null.sql` not applied; no migration applied; no force-push; no direct master commit. No secret values are included in this PR body or the report.

### To unblock
Owner-provided `NEON_API_KEY`, durable S3/Azure bucket/credentials, a restore target (or isolated Postgres service), and a valid production/read-only database URL (not `127.0.0.1`) are required; then production schema dry-run + D-012 preflight, Gate 4, merge, migration apply, promotion, and post-deploy smoke. The release cannot complete without them.
