# Legacy Backup Preservation Plan — 2026-12-31

**STATUS: SECOND SECURE COPY NOT MADE — DESTINATION AND ACCESS NOT APPROVED**

- **Local path:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Remote repository:** `gopal735/ScholarZone`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Scope:** documentation only. No backup was copied to a new destination, no key was moved, and no Production, Vercel, or Supabase configuration was changed.
- **Related:** [`LEGACY_BACKUP_VALIDATION_2026-12-31.md`](LEGACY_BACKUP_VALIDATION_2026-12-31.md), [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md)

## 1. Current artifact and retention exposure

| Item | Value |
|---|---|
| GitHub Actions artifact ID | **18331469398** |
| Artifact size | **1,853,484 bytes** |
| Artifact created (UTC) | **2026-12-31T13:09:03Z** |
| **Artifact expires (UTC)** | **2027-03-31T13:08:20Z** |
| Local encrypted backup | Exists **outside the repository**; ciphertext **1,850,943 bytes** |
| Local ciphertext SHA-256 | `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98` |
| Local private key | Stored **outside the repository**; never uploaded with the backup |
| Plaintext | **Not retained**; verification plaintext was deleted after restore validation |
| Encryption format | `scholarzone-backup-v1` (`X25519-HKDF-SHA256-AES-256-GCM-CHUNKED`) |
| Manifest format | `scholarzone-backup-v1` |

- The local encrypted copy and private key remain the primary retained copy.
- **A second secure copy is required before the artifact expires on 2027-03-31T13:08:20Z.** If both the GitHub artifact and the local host are lost, the backup and any ability to restore it may be lost.
- **NO external second copy has been made.** The destination, custodian, access list, retention period, and restore-test arrangement are **not approved**, so no data was copied elsewhere.

## 2. Required owner approvals (before any copy)

The owner must approve and record all of the following before a second copy is created:

1. **Destination** — the approved storage location/provider (for example, an owner-controlled encrypted remote store or approved archive). The destination must support encryption at rest and access controls, and must not be a public or shared repository.
2. **Custodian** — the named person/role responsible for the second copy and its encryption material.
3. **Access list** — the named individuals/roles permitted to read or restore the copy; least privilege, no broad org access.
4. **Retention** — how long the second copy is retained, review/rotation cadence, and the deletion procedure after retention.
5. **Restore test** — who performs an independent restore verification from the second copy, on which isolated target, and the acceptance criteria (restore exit 0, checksum match, expected table/row counts).
6. **Key handling** — confirmation that the private key is stored separately from the backup copy and is never uploaded or shared with the backup.

Until these approvals are recorded, no external copy is to be created.

## 3. Safe copy procedure (only after approvals)

Copy **ONLY** the following three artifacts:

1. The **encrypted ciphertext** backup file (no plaintext).
2. The sidecar **`.sha256`** checksum file.
3. The **manifest** file.

Do **NOT** copy:
- Plaintext dumps or any decrypted data.
- Private keys or key material (store the key separately; **never upload it with the backup**).
- Credentials, connection strings, or secret files.

Steps:

1. Copy the ciphertext, `.sha256`, and manifest to the approved destination.
2. Verify every copied file with `Get-FileHash` against the expected SHA-256 before recording completion:
   - Ciphertext must equal `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98`.
   - Example:
     ```powershell
     Get-FileHash -Algorithm SHA256 -LiteralPath "<copied-ciphertext-path>"
     ```
3. Record the destination (path/URI), verified checksum, file size, copy date/time (UTC), and operator in the approved access-controlled record.
4. Store the **private key separately** from the backup copy in an approved secret store; never upload it alongside the backup.
5. Keep the original local encrypted copy and the existing artifact until the second copy passes its independent restore test.
6. Schedule the **independent restore test** from the second copy on an isolated target; record restore exit code and object/row counts (expected baseline: 31 tables, 5,127 rows, 339 scholarships, 149 indexes, 84 constraints, 29 sequences).
7. Do not place the ciphertext, manifest, key, or plaintext in the repository, PR, chat, or issue comments.

## 4. Safety and evidence rules

- **No plaintext** is to be written, copied, or recorded for the preservation copy.
- **No private key** is to be uploaded with the backup or stored in the same location.
- No Production, Vercel, or Supabase data or configuration is to be changed during preservation work.
- Backup preservation is **pending owner approval**; this plan performs no copy and contains no secret material.
- **PR #133 remains OPEN, DRAFT, and unmerged.**

## 5. Latest verification pass — 2027-01-01 (head `3b36ef40`)

- Historical encrypted backup remains intact; local copy and private key remain outside the repository.
- GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`.
- Second approved secure copy: **NOT MADE**. No external upload occurred.
- No Production backup, restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable.
- **PR #133 remains OPEN, DRAFT, and unmerged.**
