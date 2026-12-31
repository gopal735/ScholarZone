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
