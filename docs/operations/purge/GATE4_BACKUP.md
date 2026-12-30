# GATE 4: Production Backup & Verification

## Canonical path
Gate 4 is executed by the **Production Purge Preflight Gates** workflow:

- Workflow: `.github/workflows/production-purge-preflight.yml`
- Job: `gate4-backup` (environment: `production-backup`)
- Wrapper: `.github/scripts/gate4_backup.py`
- Implementation: `backend/app/services/purge_preflight/gate4_backup.py`

The wrapper only configures Python's import path and calls the implementation's
`main()`. The implementation creates a consistent snapshot backup, encrypts it
with GPG, verifies the checksum, uploads it to durable storage, and restores the
durable copy into a disposable database.

> `.github/workflows/database-backup.yml` is a **secondary** backup workflow
> built on `backend/scripts/pg_backup.py`. It is not the Gate 4 evidence path.
> `.github/workflows/restore-drill.yml` is **synthetic procedure evidence**
> (seeded throwaway databases exercising the canonical backup/restore scripts);
> a green drill is not evidence about production data.

## Required Gate 4 secrets
The `gate4-backup` job reads the following GitHub Secrets:

- `SCHOLARZONE_DATABASE_URL_BACKUP` - least-privilege backup role connection
- `GPG_RECIPIENT` - GPG key ID or email used for encryption
- `GPG_EXPECTED_FINGERPRINT` - pinned 40-character GPG fingerprint
- `GPG_PUBLIC_KEY` - armored public key imported into an ephemeral keyring
- `GPG_PRIVATE_KEY` - armored private key imported into the same keyring
- `EXPECTED_NEON_PROJECT_ID` - expected Neon project identity
- `EXPECTED_NEON_BRANCH_ID` - expected Neon branch identity
- `EXPECTED_NEON_BRANCH_NAME` - expected Neon branch name
- `EXPECTED_DATABASE_NAME` - expected database name
- `EXPECTED_DATABASE_HOST` - expected database host
- `RESTORE_TEST_PGHOST` - disposable restore database host
- `RESTORE_TEST_PGPORT` - disposable restore database port
- `RESTORE_TEST_PGUSER` - disposable restore database user
- `RESTORE_TEST_PGPASSWORD` - disposable restore database password
- `DURABLE_STORAGE_PROVIDER` - durable storage provider (`s3` or `azure`)
- `DURABLE_STORAGE_BUCKET` - S3 bucket or Azure container name
- `DURABLE_STORAGE_REGION` - S3 region (required for `s3`; GCS is unsupported)
- `DURABLE_STORAGE_CREDENTIAL` - S3 access key ID or Azure storage account name
- `DURABLE_STORAGE_CREDENTIAL_SECRET` - S3 secret access key (S3 only)
- `NEON_API_KEY` - authoritative Neon PITR verification
- `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` - Azure OIDC
  login for the `azure` durable storage provider

The workflow also imports `GPG_PUBLIC_KEY` and `GPG_PRIVATE_KEY` into an
isolated `GNUPGHOME` (mode 700) and verifies the imported key matches
`GPG_EXPECTED_FINGERPRINT`. No credential or private key is logged.

## Durable storage requirements
Gate 4 passes only when the encrypted backup is uploaded to durable storage and
then downloaded, checksum-verified, decrypted, restored, and reconciled from
that durable copy.

| Provider | Status | Requirements |
| --- | --- | --- |
| `s3` | Supported | `DURABLE_STORAGE_BUCKET`, `DURABLE_STORAGE_REGION`, `DURABLE_STORAGE_CREDENTIAL` (access key id), `DURABLE_STORAGE_CREDENTIAL_SECRET` (secret access key) |
| `azure` | Supported | `DURABLE_STORAGE_BUCKET` (container), `DURABLE_STORAGE_CREDENTIAL` (account name), OIDC login via `azure/login` (`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`); no client secret is supported |
| `gcs` | **Unsupported** | Gate 4 explicitly rejects `gcs`. The workflow does not materialize a service-account credential file, so the job fails with a clear error rather than pretending to upload. Use `s3` or `azure`. |

The object prefix defaults to `purge-preflight-backups/`.

## Backup and verification steps
1. Verify the GPG fingerprint and key lifecycle (test mode uses synthetic keys
   only when `SCHOLARZONE_TEST_MODE=true`).
2. Verify Neon PITR is enabled with at least 7 days retention (mandatory).
3. Export one snapshot and run `pg_dump` in custom format.
4. Confirm the dump lists the `scholarships` table.
5. Encrypt with GPG using the verified recipient.
6. Compute and verify the SHA-256 checksum, then publish the `.sha256` file to
   the workspace root beside `gate4_result.json` so the artifact upload matches
   it deterministically.
7. Restore into a disposable database, verify schema, row counts, target IDs,
   constraints, and table-count parity.
8. Delete the plaintext dump.
9. Upload the encrypted `.gpg` and `.sha256` files to durable storage.
10. Restore from the durable storage copy, independently verifying the
    pre-computed checksums, and repeat the data verification.

Gate 4 passes only when all checks succeed.

## Artifacts
Uploaded to GitHub Actions under `gate4-backup-result` (30-day retention):

- `gate4_result.json` - structured evidence for the gate
- `*.sha256` - checksum of the encrypted backup (copied to the workspace root
  by `publish_checksum_artifact()`)

The encrypted backup and its checksum are stored in the configured durable
storage provider, not uploaded to GitHub Actions. Never uploaded:

- Raw `.dump` files
- Decrypted files
- Private keys or passphrases

## PITR verification
PITR is verified during the gate, not left as a manual step. The gate queries
the Neon API (`NEON_API_KEY`) for project `history_retention_seconds`, confirms
the configured branch belongs to the project, and falls back to `neon.pitr_*`
settings only when the API is unavailable. A missing or insufficient retention
window fails Gate 4.

## Secondary backup workflow
`.github/workflows/database-backup.yml` produces an encrypted, round-trip
verified artifact through `backend/scripts/pg_backup.py`. It is secondary to
canonical Gate 4 and is documented separately in `docs/DATABASE_BACKUP.md`.

Its GitHub configuration is:

- Secrets:
  - `SZ_BACKUP_PASSPHRASE` - encryption passphrase
  - `SZ_BACKUP_SOURCE_URL` - source connection string
  - `SZ_BACKUP_RESTORE_URI` - optional non-production empty restore target;
    a GitHub Secret and passed to the script by environment variable name
    (`--verify-restore-into-env`), never as a command-line argument or log line
- Repository variables:
  - `SZ_BACKUP_ALLOWED_HOSTS` - comma-separated default-deny host allow-list
  - `SZ_BACKUP_PRODUCTION_AUTHORIZATION` - required for an authorized manual
    production backup
  - `SZ_BACKUP_MAX_MONTHLY_MIB` - monthly transfer budget (default 512 MiB)

If any required secret or the allow-list is missing, the workflow **fails**
with an explicit error. It never reports a skipped backup as a green run.
