# Supabase V17 Migration Runbook - 2026-12-31

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Tooling:** `scripts/supabase/Invoke-ScholarZoneV17SupabaseMigration.ps1`
- **Status:** TOOLING AND DOCUMENTATION ONLY. No database connection was made, no credentials were read, no production or cloud setting was changed, no backup was taken, and nothing was committed.

## 1. Purpose and hard boundaries

This runbook describes how the owner migrates data from a source PostgreSQL/Supabase database into an **existing, schema-compatible** target Supabase database using:

1. a complete, encrypted source export (`ExportSource`);
2. an encrypted pre-write backup of the target (`BackupTarget`);
3. a data-only restore into the existing target schema (`RestoreDataOnly`);
4. a public-table row-count comparison (`VerifyCounts`).

Hard rules enforced by the script:

- Connection settings are accepted **only** from process environment variables. The defaults are `SCHOLARZONE_SOURCE_DATABASE_URL` and `SCHOLARZONE_TARGET_DATABASE_URL`. Command-line DSN arguments are not supported.
- Connection strings, usernames, passwords, tokens, and query parameters are never printed, logged, or written to manifests/reports. Child `pg_dump`, `pg_restore`, and `psql` processes receive `PGHOST`/`PGPORT`/`PGDATABASE`/`PGUSER`/`PGPASSWORD`/`PGSSLMODE`/`PGOPTIONS` environment variables, not a DSN on the command line.
- Prior `PG*` and DSN environment variables are restored in a `finally` block. The DSN variables are removed from the script process after being cached so child processes do not inherit them.
- Backups, manifests, temporary dumps, and reports are refused inside the repository. The default working directory is `%TEMP%\scholarzone-v17-supabase-migration`.
- Source dumps and all verification queries use `PGOPTIONS='-c default_transaction_read_only=on'`.
- There is **no** `--clean`, `DROP`, `TRUNCATE`, or schema-replacement mode. The tool never drops objects and never touches `supabase_migrations` data during restore.
- `pg_dump`, `pg_restore`, and `psql` must be PostgreSQL **17 or newer**; older clients are refused. Install the PostgreSQL 17 client tools and put them on `PATH` before running any mode.
- `RestoreDataOnly` fails closed unless the owner supplies all of: `-ConfirmOwnerAuthorized`, `-ExpectedTargetHost`, a verified schema-parity report, a target backup manifest, and the restore manifest.

This tool does not connect to any database system in `Plan` mode and does not create, alter, or drop schema objects at any time.

## 2. Owner prerequisites

### 2.1 PostgreSQL client tools

Install the PostgreSQL 17 (or newer) client binaries (`pg_dump`, `pg_restore`, `psql`) and GnuPG 2.x (`gpg`) on the Windows machine that will run the migration. Verify from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 -Mode Plan
```

`Plan` prints only a sanitized component summary: tool versions/compatibility, whether each URL variable is set and syntactically valid, work-directory safety, fingerprint format, and expected-host/parity checks. It prints `READY` or `NOT READY` and exits non-zero when required components are missing or unsupported.

### 2.2 Connection URL environment variables (owner terminal only)

Do **not** paste credentials into chat, issues, pull requests, documentation, scripts, or shell history. In your own interactive PowerShell session, load each URL from your password manager or type it securely. The following pattern avoids putting the literal URL in command history:

```powershell
function Set-LocalSecretEnvVar {
    param([string]$Name, [string]$Prompt)
    $secure = Read-Host -AsSecureString $Prompt
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        [Environment]::SetEnvironmentVariable($Name, [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr), 'Process')
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        Remove-Variable secure, bstr -ErrorAction SilentlyContinue
    }
}

Set-LocalSecretEnvVar -Name 'SCHOLARZONE_SOURCE_DATABASE_URL' -Prompt 'Source PostgreSQL URL'
Set-LocalSecretEnvVar -Name 'SCHOLARZONE_TARGET_DATABASE_URL' -Prompt 'Target PostgreSQL URL'
```

Notes:

- Use URL form `postgresql://<user>:<url-encoded-password>@<host>:<port>/<database>?sslmode=require`. Percent-encode reserved characters in the password. Never use the Supabase `anon` or `service_role` API keys as database credentials.
- Prefer the direct database connection for `pg_dump`/`pg_restore`. Transaction/session poolers can reject dump/restore settings. If a pooler URL is used, the owner must confirm it supports the dump/restore session semantics required below.
- The script defaults `PGSSLMODE` to `require` when the URL has no `sslmode` parameter; only valid libpq `sslmode` values are accepted.
- Clear the variables when finished:

```powershell
Remove-Item Env:SCHOLARZONE_SOURCE_DATABASE_URL, Env:SCHOLARZONE_TARGET_DATABASE_URL -ErrorAction SilentlyContinue
```

Custom variable names are supported with `-SourceUrlEnvVar` / `-TargetUrlEnvVar`; the values still come only from environment variables. Names starting with `PG` are rejected to avoid colliding with libpq variables.

### 2.3 GPG recipient key

Create or import an owner-controlled GPG keypair on the machine (or use a hardware-backed key exposed through `gpg`). Backups are encrypted to the **public** key and can only be decrypted with the matching private key. Record the full 40-character fingerprint:

```powershell
gpg --list-secret-keys --keyid-format LONG
```

Pass only the fingerprint to the script via `-GpgRecipientFingerprint`. The script rejects anything that is not 40 hexadecimal characters. Protect the private key with a strong passphrase and keep a recovery copy in an owner-approved secure location. Losing the private key makes every encrypted backup unrecoverable.

### 2.4 Production authorization

Before running `BackupTarget`, `RestoreDataOnly`, or `VerifyCounts` against the production target, the owner must:

- confirm the target project identity and that it is the intended database;
- record the change authorization outside this repository;
- confirm the target Supabase organization plan and billing position.

## 3. Preflight and schema-parity gate

The target schema must already exist and match the source schema before any data restore. This is a reviewed owner action performed outside this script (for example using read-only catalog queries or an isolated schema comparison). Do not use `RestoreDataOnly` to create or replace schema objects.

A schema-parity report is a local JSON file with this shape:

```json
{
  "report": "scholarzone-v17-schema-parity",
  "verified": true,
  "target_host": "<sanitized target hostname>",
  "checked_at": "2026-12-31T10:00:00Z",
  "missing_in_target": [],
  "extra_in_target": [],
  "column_mismatches": []
}
```

`RestoreDataOnly` validates the report and refuses to continue unless:

- `verified` is exactly `true`;
- `target_host` matches `-ExpectedTargetHost` (case-insensitive, hostname only);
- `checked_at` is a valid ISO-8601 timestamp within the last 24 hours and not in the future;
- `missing_in_target`, `extra_in_target`, and `column_mismatches` are present and empty.

The report must be reviewed and signed off by the owner. It must not contain credentials.

## 4. Migration procedure

Run all commands from the repository root in the same PowerShell session where the two URL environment variables are loaded.

### Step 0 - Plan (no database connection)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 -Mode Plan -ExpectedTargetHost '<target-host>'
```

Confirm `Result: READY`. Resolve any missing tool, invalid URL, unsupported version, or unsafe work directory before continuing.

### Step 1 - Export the source (complete schema + data)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 `
  -Mode ExportSource `
  -GpgRecipientFingerprint '<40-hex-fingerprint>'
```

This runs `pg_dump --format=custom --no-owner --no-privileges` against the source with a read-only `PGOPTIONS`, hashes the plaintext, encrypts it with GPG to the pinned fingerprint, hashes the ciphertext, writes a manifest JSON, and deletes/overwrites the plaintext dump in `finally`. The manifest contains no connection string, username, password, or query parameters (only a SHA-256 of the hostname for matching).

### Step 2 - Back up the target before any target write

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 `
  -Mode BackupTarget `
  -GpgRecipientFingerprint '<40-hex-fingerprint>'
```

Same encrypted custom-format dump, checksums, manifest, and plaintext cleanup, taken from the target. Keep this manifest path; `RestoreDataOnly` requires it as evidence that a pre-write backup exists. Backups are never uploaded or printed.

### Step 3 - Restore data only into the existing schema

Only after the owner has approved the change and the schema-parity report is verified:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 `
  -Mode RestoreDataOnly `
  -ConfirmOwnerAuthorized `
  -ExpectedTargetHost '<target-host>' `
  -GpgRecipientFingerprint '<40-hex-fingerprint>' `
  -SchemaParityReportPath '<path-to-reviewed-parity-report.json>' `
  -TargetBackupManifestPath '<path-to-target-backup-manifest.json>' `
  -RestoreManifestPath '<path-to-source-export-manifest.json>'
```

What the script does, in order, failing closed at every step:

1. Verifies the explicit authorization switch and all required parameters.
2. Parses the target URL and verifies its host matches `-ExpectedTargetHost`.
3. Validates the schema-parity report (verified, host match, fresh, no differences).
4. Validates the target backup manifest: kind `target-backup`, checksum of its ciphertext, host hash match, valid timestamp.
5. Validates the restore manifest (kind `source-export` or `target-backup`), pinned recipient fingerprint, ciphertext checksum.
6. Decrypts into a temporary file under the work directory, verifies the plaintext SHA-256 against the manifest, and only then proceeds.
7. Runs `pg_restore --data-only --single-transaction --exit-on-error --no-owner --no-privileges --exclude-schema=supabase_migrations` using `PG*` environment variables.
8. Removes the temporary plaintext in `finally`.

Because the restore is data-only with `--single-transaction --exit-on-error`, any failure (including row conflicts) aborts and rolls back the whole restore. The script never uses `--clean`, never drops or truncates tables, and excludes `supabase_migrations` data so existing migration history is preserved. If the source export contains data for other schemas that do not exist or are not in parity on the target, `pg_restore` will fail and the transaction will roll back.

### Step 4 - Verify public table row counts

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\supabase\Invoke-ScholarZoneV17SupabaseMigration.ps1 `
  -Mode VerifyCounts
```

The script queries `pg_tables` and `count(*)` for every `public` table on both source and target with a read-only `PGOPTIONS`, then writes a local JSON report (default under the work directory, or `-CountsReportPath` outside the repository). The report contains only table names and counts. It returns non-zero if any count differs or any table exists on only one side.

## 5. Backup encryption, restore, and verification details

- **Format:** `pg_dump --format=custom` with `--no-owner --no-privileges`; complete schema and data for the source export; no exclusions.
- **Encryption:** GPG public-key encryption to a pinned 40-hex recipient fingerprint (`--trust-model always --recipient <fingerprint>`). Backups stay encrypted at rest and are never uploaded by this tool.
- **Integrity:** independent SHA-256 values for plaintext and ciphertext are recorded in the manifest alongside byte counts. Encryption and restore both refuse to continue if a checksum or manifest field is missing or mismatched.
- **Plaintext handling:** plaintext dumps exist only temporarily inside the work directory, are overwritten with zero bytes where possible, and are deleted in `finally`. Restore verifies the decrypted plaintext hash before the first database write.
- **Manifest contents:** version, kind, UTC timestamp, archive format, `pg_dump` version/major, flags, schema scope, GPG fingerprint, ciphertext filename/checksum/bytes, plaintext checksum/bytes, and a SHA-256 hash of the sanitized host. No usernames, passwords, DSNs, tokens, or query parameters.
- **Verification:** `VerifyCounts` compares `public` table row counts. `supabase_migrations` and other schemas are not modified or compared by that mode.

Store encrypted artifacts and manifests in owner-approved durable storage outside the repository. This tooling has no upload capability.

## 6. RPO/RTO and Supabase Free plan limitations

The target Supabase organization is on the **Free** plan:

- **Automatic backups:** none.
- **Point-in-time recovery (PITR):** none.
- **RPO (recovery point objective):** the age of the most recent successful encrypted backup that the owner has copied to durable storage outside this machine. If the owner has not run `BackupTarget`/`ExportSource` and retained the artifacts, RPO is effectively unbounded.
- **RTO (recovery time objective):** the manual time required to provision/repair the target, retrieve the encrypted backup and private key, run the restore procedure, and complete verification. It is not guaranteed by any provider feature.
- **Plan upgrade:** do not upgrade the Supabase plan or purchase PITR/backup add-ons without explicit budget approval. Until then, the owner must schedule and retain manual encrypted backups, and periodically test a restore into an isolated non-production target.

## 7. Fail-closed behavior

The script refuses to proceed, with generic sanitized errors, when any of the following occur:

- a required tool is missing or a PostgreSQL client is older than major 17;
- a required URL environment variable is missing or syntactically invalid;
- a DSN, query parameter, or credential would have to be echoed (not supported by design);
- the work directory or any output/report path resolves inside the repository;
- the GPG fingerprint is missing or not 40 hex characters;
- the target host does not match `-ExpectedTargetHost`;
- the schema-parity report is missing, stale, unverified, host-mismatched, or lists differences;
- the target backup manifest is missing, wrong kind, checksum-mismatched, or host-mismatched;
- the restore manifest or its ciphertext checksum is missing or invalid;
- `gpg` decryption fails or decrypted plaintext checksum does not match the manifest;
- `pg_dump`, `pg_restore`, or `psql` exits non-zero (for example a failed single-transaction restore);
- `VerifyCounts` finds any count mismatch, source-only table, or target-only table.

## 8. Rollback outline

- A failed `RestoreDataOnly` is already rolled back by `--single-transaction`.
- For a completed restore that must be reverted, the owner must obtain a fresh authorization, take another target backup, confirm schema parity, and either restore the pre-write `target-backup` manifest through the same `RestoreDataOnly` review process (it accepts `target-backup` manifests) or use an owner-reviewed manual `pg_restore` with the same `--data-only --single-transaction --exit-on-error --no-owner --no-privileges --exclude-schema=supabase_migrations` flags.
- Never drop tables, truncate data, or remove `supabase_migrations` records as part of rollback.

## 9. Validation performed for this deliverable

- Windows PowerShell 5.1 parser validation was run against `Invoke-ScholarZoneV17SupabaseMigration.ps1` (no parse errors).
- `Plan` mode was exercised locally without any database tools, and with temporary fake tool shims, to confirm it reports only sanitized component status and never prints DSNs, usernames, passwords, or query parameters.
- Error paths (missing authorization switch, missing parity report, host mismatch, unsafe work directory, missing tools) were exercised with dummy credentials in a temporary environment and inspected to confirm no secret values appeared in stdout or stderr.
- No live database connection, no cloud or secret change, no backup was created, and no commit was made.
