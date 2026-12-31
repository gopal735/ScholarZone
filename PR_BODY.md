## V17 Final Production Release — BLOCKED, NOT RELEASED

- **PR #133:** `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Status:** blocked; actual Production database provider/connection is **UNVERIFIED**
- **Full report:** [`docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](docs/operations/release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)
- **RLS investigation:** [`docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](docs/operations/production/SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md)
- **Backup/PITR evaluation:** [`docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](docs/operations/production/SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md)

### Current Production verification
- Vercel project `scholarzone-fwzj`, production deployment `dpl_CikEvWP25uB2d1PcZhiwtTaC8TZp`, live site `scholarzone-fwzj.vercel.app`.
- `/api/health` returns 200 at revision `1217adfd66cf57b74a94edee8990cf155cf526b1`.
- `/api/scholarships/stats` returns total=333, countries=45, open=268, closing_soon=9, upcoming=54, verified_active=306, fully_funded=100, with_image=313, with_official_source=328. This endpoint queries the database.
- Vercel Production env names include `DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, and `SCHOLARZONE_ENVIRONMENT` (all sensitive); no `SUPABASE_*` env names. The database host is not readable/extractable because values are sensitive.
- Candidate Supabase project `laibgazweqtbwfvgster` has 31 tables and 0 rows versus 333 live scholarship rows, so it is **REJECTED** as the Production runtime database. **Actual Production provider remains UNVERIFIED.**

### Code and tests
- Provider-aware Gate 2/3/4 refactor `04da21f6`; schema verification workflow `a969c47c`; implicit-Neon cleanup and GitHub environment cleanup `530072d`.
- Provider defaults are empty/fail-closed; the production workflow no longer binds `EXPECTED_NEON_*` or `NEON_API_KEY`; Gate 4 PITR has no required Neon path for non-Neon providers and remains fail-closed for generic `postgres` (`get_pitr_status` returns `UNVERIFIED`).
- Targeted preflight: 109 passed, 5 skipped (live-DB tests skipped).
- Disposable PostgreSQL 16 reconciliation tests: 27 passed, 1 warning (run IDs `52923717357`, `52923722703`).

### Dry-run blocker
- Production and production-readonly URLs resolved to invalid/placeholder host `127.0.0.1`.
- Master `apply=false` runs `52924574473` and `52925050699`, plus release-branch run `52930722659`, failed at host validation. Temporary read-only branch access was removed.
- No dry-run plan or D-012 result was produced; **no migration was applied**.
- Environment cleanup removed incorrect expected host/identifier/provider and Neon-specific secrets. `production` has no secrets left; `production-readonly` retains only its invalid URL secret; `production-backup` retains backup URL and GPG material. No secret values are included.

### RLS and backup status
- Candidate RLS-disabled advisory is not exploitable through the tracked app, but Supabase PostgREST exposure and grants are unverified; no SQL was applied. See the RLS investigation linked above.
- Supabase backup/PITR for the candidate is unverified; the candidate is rejected. Gate 4 remains blocked pending a confirmed provider, isolated restore target, encrypted `pg_dump` with pinned GPG fingerprint, durable storage with independent checksum verification, restore validation, and authoritative provider-native PITR/backup evidence. See the backup/PITR evaluation linked above.

### Remaining blockers
Prove the actual Production DB host/provider through owner-authorized verification; replace the invalid `127.0.0.1` URL only after verification; confirm the provider's plan/backup/PITR; provide encrypted backup and isolated restore evidence; then run the read-only Production dry-run and D-012 preflight. **PR #133 remains OPEN and DRAFT.** No release, migration, promotion, or post-deploy smoke was performed.
