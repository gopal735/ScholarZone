## V17 Final Production Release — BLOCKED, NOT RELEASED

- **PR #133:** `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Final code SHA:** `72c50291eb9d9d4a057130db116e9f5694f54b01` (initial `c7c24ff16bf99a58f317528d0fbb223344f31103`; merge-base with `origin/master`: `1217adfd66cf57b74a94edee8990cf155cf526b1`)
- **Full report:** [`docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)
- **Report date:** 2026-12-30

### Code and CI (72c50291)
- All 10 GitHub Actions workflow runs for `72c50291`: **success** (run IDs 52825375332, 52825375353, 52825375436, 52825375340, 52825375331, 52825369709, 52825369824, 52825369774, 52825369770, 52825369794).
- PR checks: **75 pass, 3 skipping** (Netlify Header rules / Pages changed / Redirect rules), **0 pending, 0 fail**.
- Tests on required modules: **303 passed, 7 environment-gated skipped** across 12 required modules. The broader non-integration run was **not completed**.

### Why the release is blocked
- **Gate 4 not run (missing prerequisites):** `NEON_API_KEY`, `RESTORE_TEST_PGHOST`, `RESTORE_TEST_PGPORT`, `RESTORE_TEST_PGUSER`, `RESTORE_TEST_PGPASSWORD`, `DURABLE_STORAGE_PROVIDER`, `DURABLE_STORAGE_BUCKET`, `DURABLE_STORAGE_REGION`, `DURABLE_STORAGE_CREDENTIAL`, `DURABLE_STORAGE_CREDENTIAL_SECRET`; Azure conditionals `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` only if Azure is chosen. No S3/Azure credentials and no Neon API key are available; PITR is unverified. No encrypted production backup, remote checksum verification, or isolated restore evidence exists.
- **Gate 2/3/5/6 full workflow runs were not executed on master.**
- **Migration dry-run/apply was not performed.** Production still has 31 public tables, 339 scholarships, six missing scholarship columns, six missing feature tables, missing `professor_profiles.entity_type`, missing D-012 partial index and `uq_scholarships_legacy_id`. No application schema DDL/DML was applied.
- **Deployment was not promoted.** Production domain still serves `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp` / SHA `1217adfd...`. (Vercel: production branch `master`, `autoAssignCustomDomains=false`, production build skip removed; no production deploy occurred. Auto-assign off only prevents automatic promotion, not Production-target deployment creation.)
- **13-check production smoke was not run** for the new release.
- **Roles:** `scholarzone_v17_ro` and `scholarzone_v17_backup` were created; `scholarzone_readonly` remains overprivileged/unmodified; runtime credential is still `neondb_owner`; least-privilege cutover not performed.

### Safety
**NO PURGE** active; no scholarship rows deleted; `backend/migrations/20261204_evidence_fk_set_null.sql` not applied; no force-push; no direct master commit. No secret values are included in this PR body or the report.

### To unblock
Owner-provided `NEON_API_KEY`, durable S3/Azure bucket/credentials, and a restore target (or isolated Postgres service) are required; then Gate 4, merge, migration apply, promotion, and post-deploy smoke. The release cannot complete without them.
