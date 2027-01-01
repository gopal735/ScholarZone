# Legacy Database Discovery and Source Recovery — 2026-12-31

- **Repo:** `gopal735/ScholarZone`
- **Branch:** `release/v17-final-production-readiness`
- **PR:** #133 — **OPEN / DRAFT / not merged**
- **Classification:** **Production database provider/connection UNVERIFIED**
- **Scope:** evidence review and owner procedure only. No database connection, no SQL execution, no secret read or change, no deployment, no Production modification.

## 1. Conclusion

**Production database provider: UNVERIFIED.**

Live Production is DB-backed, but no authorized evidence channel identifies the actual Production database host or provider. Historical artifacts point to Neon, but the current owner correction states Production is **NOT Neon**. The historical Neon evidence is therefore recorded as historical only and is not asserted as the current Production provider. The candidate Supabase project remains rejected as the Production runtime database.

No provider is inferred from the API, deployment, project name, repository name, environment-variable names, or old documentation.

## 2. Live evidence (current Production)

- **`/api/health`:** HTTP 200, revision `1217adfd66cf57b74a94edee8990cf155cf526b1`.
- **`/api/scholarships/stats`:** total=333, countries=45, open=268, closing_soon=9, upcoming=54, verified_active=306, fully_funded=100, with_image=313, with_official_source=328.
- The stats endpoint queries the database and returns live counts, proving Production is database-backed.
- These public responses contain **no provider identity**. A 200 response or a project name cannot establish the database provider.
- The candidate Supabase project `laibgazweqtbwfvgster` has 31 tables and 0 rows, which cannot explain the 333 live scholarship rows; it remains **REJECTED**.

## 3. Historical evidence (not proof of current provider)

| Date | Source | Finding | Weight |
|---|---|---|---|
| 2026-12-24 | PR #136 description (`Use certifi CA bundle for production Neon SSL`) | Mentions production Neon SSL and Vercel's libpq certificate validation against Neon's ECDSA chain. | Historical reference only; not current authorization. |
| 2026-10-11 | Commit `3ebefe06` and `docs/DATABASE_BACKUP.md` | The host allow-list audit names a production Neon host as a denied production endpoint. | Historical reference only; that host is not asserted as current Production. |
| 2026-12-30 | GitHub Actions `DB State Check` run `52805591177` | Successful run output showed a Neon host/project/branch. The workflow uses the **repository-level** `SCHOLARZONE_DATABASE_URL` secret, not the Vercel Production secret. | Does not identify the Vercel Production runtime database. |
| — | Git history and docs | No Supabase host appears in git history. | Does not establish current provider. |
| — | Vercel project metadata | No Marketplace integrations/stores are configured. | Neither confirms nor excludes a provider. |
| — | Vercel environment metadata | Only environment variable **names** are readable (`DATABASE_URL`, `SCHOLARZONE_DATABASE_URL`, `SCHOLARZONE_ENVIRONMENT`); values are sensitive. | No host extractable. |
| — | Other providers | No host evidence for Render, Railway, RDS, Azure, Aiven, Fly.io, Heroku, or DigitalOcean. | Absence of evidence is not proof of any provider. |

**Current owner correction:** Production is **NOT Neon**. In light of that correction, the Neon artifacts above cannot be treated as current Production provider evidence. Final classification remains **UNVERIFIED**.

## 4. Evidence channels exhausted

The following channels were reviewed and did not yield an authorized, current Production database host:

- All local and remote refs, branches, and tags.
- Full Git history and commit contents.
- Repository documentation and runbooks.
- GitHub Actions workflow history and sanitized run metadata.
- Vercel project, deployment, and integration metadata.
- Vercel environment-variable names (values are sensitive and unreadable).
- Local environment files, process environment, and user environment variables (absent or unset).
- Current live API reads (`/api/health`, `/api/scholarships/stats`).

**Limitations:**

- Sensitive Vercel environment values cannot be read or extracted by non-owner tooling.
- The owner's provider console was inaccessible in this session.
- No database connection was made, by design.
- Provider console access requires the owner; it cannot be replaced by inference.

## 5. Existing application routes exposing legitimate data

Public routes that already expose legitimate, non-diagnostic data:

- `GET /api/health`
- `GET /api/scholarships`
- `GET /api/scholarships/stats`
- `GET /api/scholarships/{scholarship_id}`

No new diagnostic endpoints were added, no temporary deployment was created, and no production configuration was changed. None of these routes returns database host, provider, credentials, or connection metadata.

## 6. Owner-controlled source recovery procedure

Production must not be modified during discovery or recovery preparation.

1. **Owner retrieves the Production database URL** from the Vercel dashboard (Production environment setting) or directly from the provider console.
2. **Keep the value out of chat, issues, PRs, logs, and repository files.** Move it through a protected local secret store or a GitHub environment secret. Never paste the URL into a conversation.
3. **Identify the provider** from the hostname and the corresponding provider console. Record only non-secret identity facts (provider name, host category, database name) in an evidence record.
4. **Authorize a dedicated read-only role** for the source database. Do not reuse the application's read-write credentials for export.
5. **Run the complete encrypted source export** using `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1` and the procedure in [`SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md). Use PostgreSQL 17+ client tools, export the full schema and data, encrypt the dump, and record hashes/checksums and a manifest.
6. **Do not substitute a partial API export** for a database export. The public API routes do not expose all tables, relationships, or exact production state.
7. **Do not modify Production.** No writes, migrations, role changes, or configuration changes are part of discovery or export.

After the export is verified and the provider is confirmed, update the release report and run the read-only production dry-run and D-012 preflight.

## 7. Supabase readiness status summary

| Item | Status |
|---|---|
| Schema parity | **NOT RUN** — no source/target credentials; candidate target not Production |
| Security SQL | **NOT APPLIED** — roles not created, RLS not enabled, PostgREST/grants audit pending |
| App compatibility code | **TESTED** (code prepared; live latency unverified) |
| PostgreSQL 17 CI | **ADDED** — disposable reconciliation matrix now runs PostgreSQL 16 and 17 |
| Backup tooling | **NOT EXECUTED** against any database |
| Backup / PITR | Supabase organization is **Free** plan; no native automatic backup or PITR is claimed |

Related documents:

- [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](../release/SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md)
- [`SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md`](SUPABASE_MIGRATION_RUNBOOK_2026-12-31.md)
- [`SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md`](SUPABASE_BACKUP_PITR_EVALUATION_2026-12-31.md)
- [`SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md`](SUPABASE_RLS_SECURITY_INVESTIGATION_2026-12-31.md)
- [`V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](../release/V17_FINAL_PRODUCTION_RELEASE_REPORT.md)

## 8. Safety statement

- This document records discovery and procedure only.
- No database connection was opened; no SQL was executed or applied.
- No Production, Vercel, Supabase, or secret configuration was changed.
- No secret values are recorded here.
- **PR #133 remains OPEN and DRAFT.**
