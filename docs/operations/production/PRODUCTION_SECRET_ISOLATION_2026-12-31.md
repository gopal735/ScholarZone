# Production Secret Isolation — 2026-12-31

**STATUS: MAPPING ENFORCED IN CODE/CI — OWNER MUST PROVISION NEW ENVIRONMENT-SCOPED SECRETS**

Repository-level `SCHOLARZONE_DATABASE_URL` belongs to the historical Neon project and must never be used as a current Production credential. Current Production workflows now use only new environment-scoped secret names and fail closed before any database connection when the mapping is missing or unsafe.

## Required environment-scoped secrets

| GitHub environment | New secret name | Workflow variable |
|---|---|---|
| `production` | `PRODUCTION_MIGRATION_DATABASE_URL` | `SCHOLARZONE_DATABASE_URL` |
| `production` | `PRODUCTION_MIGRATION_EXPECTED_DB_IDENTIFIER` | `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` |
| `production` | `PRODUCTION_MIGRATION_EXPECTED_DB_HOST` | `SCHOLARZONE_EXPECTED_DB_HOST` |
| `production-readonly` | `PRODUCTION_READONLY_DATABASE_URL` | `SCHOLARZONE_DATABASE_URL` / `SCHOLARZONE_DATABASE_URL_RO` |
| `production-readonly` | `PRODUCTION_READONLY_EXPECTED_DB_NAME` | `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` / `EXPECTED_DATABASE_NAME` |
| `production-readonly` | `PRODUCTION_READONLY_EXPECTED_DB_HOST` | `SCHOLARZONE_EXPECTED_DB_HOST` / `EXPECTED_DATABASE_HOST` |
| `production-readonly` | `PRODUCTION_READONLY_DATABASE_PROVIDER` | `DATABASE_PROVIDER` |

Backup attestation secrets (`SCHOLARZONE_BACKUP_VERIFIED`, `SCHOLARZONE_RESTORE_TEST_DATE`, `SCHOLARZONE_BACKUP_EVIDENCE_REF`) and Gate 4 backup secrets remain unchanged.

## Guard behavior

`backend/scripts/require_production_db_mapping.py` runs before database work in the migration workflow, the read-only reconciliation workflow, and Purge Preflight Gates 2, 3, 5, and 6.

- `--kind migration` requires the migration URL, expected identifier, and expected host.
- `--kind readonly` requires the read-only URL, expected database name, expected host, and a provider in the allowed list (`neon`, `postgres`).
- Both modes require a PostgreSQL URL, a non-loopback host, a case-insensitive/trailing-dot-normalized host match, and reject the known historical Neon host `ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech`.
- Errors name variables or conditions only; secret values and full URLs are never printed.

## Owner action

1. Retrieve the current Production database connection details and provider identity from the owner-controlled provider/Vercel source.
2. Provision the new secrets above in the protected GitHub environments (`production` for migration, `production-readonly` for read-only verification); never use repository-level secrets and never paste values into chat or git.
3. Confirm the expected host/identifier match and the provider value before dispatching any Production dry-run or migration workflow.
4. Do not replace these with historical Neon credentials.

## Historical storage separation

The historical Neon project, its repository-level `SCHOLARZONE_DATABASE_URL`, and historical encrypted-backup/probe workflows remain separate historical storage. They are not current Production and are not modified by this isolation. No Production configuration, secret values, or databases were changed by this change.

## Verification pass — 2027-01-01 (head `3b36ef40`)

- **Production database identity remains UNVERIFIED.** Vercel Production environment values are marked sensitive; authorized API/CLI reads return empty. The deployed backend at revision `1217adfd` reads only `SCHOLARZONE_DATABASE_URL` (not `DATABASE_URL`).
- No Production credential was available; no historical Neon credential was used as a fallback.
- New environment-scoped secret names and guardrails are in place per commit `3b36ef40` (`backend/scripts/require_production_db_mapping.py` and the workflow updates).
- No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. Historical backup, rehearsal pass, and isolated PG17 evidence are separate and are not current Production verification.
- **PR #133 remains OPEN, DRAFT, and unmerged.** No code, secret, cloud, or database change was made in this pass.

## Purge execution disablement — 2027-01-01

Destructive purge is prohibited. The purge execution workflows are retained in the repository but their jobs are fail-closed with `if: ${{ false }}` and a comment stating that re-enabling requires a separate reviewed change. No workflow file was deleted.

| Workflow | Status |
|---|---|
| `closed-scholarship-purge-execute.yml` | All jobs disabled (`if: ${{ false }}`) |
| `purge-ui-closed-scholarships.yml` | Job disabled (`if: ${{ false }}`) |
| `closed-scholarship-purge-preflight.yml` | All jobs disabled (`if: ${{ false }}`) |

The read-only `production-purge-preflight.yml` gates workflow is not a destructive path and is unchanged apart from its existing environment-scoped secret mapping.

### Remaining workflows referencing the repository-level `SCHOLARZONE_DATABASE_URL`

These legacy workflows still reference the repository-level secret. They are not current Production release workflows and were fail-closed with `if: ${{ false }}` because they target the historical Neon credential; no new environment-scoped secret mapping was assigned to them:

- `closed-record-audit.yml` — legacy read-only closed-record audit, also labeled `SCHOLARZONE_ENVIRONMENT: production`.
- `image-audit-check.yml` — legacy image mutation audit check with schema DDL steps.
- `controlled-image-repair.yml` — legacy one-off image repair operation.
- `db-state-check.yml` — legacy ad-hoc DB state script runner.

Historical storage workflows remain unchanged and separate by design:

- `legacy-free-db-encrypted-backup.yml`
- `legacy-free-db-readonly-probe.yml`

Follow-up: if any of the legacy audit/repair workflows is still required, it must be migrated to the `production-readonly` (or an appropriately scoped) protected environment and the new environment-scoped secret names in a separate reviewed change. Until then it remains fail-closed.
