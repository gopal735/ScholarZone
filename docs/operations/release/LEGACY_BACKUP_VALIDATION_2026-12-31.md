# Legacy Encrypted Backup Validation — 2026-12-31

**STATUS: BACKUP VALIDATED — RESTORE REHEARSALS PASSED ON PG18 AND PG17.8; ISOLATED MIGRATION REHEARSAL PASSED; PRODUCTION APPLY NOT APPROVED / NOT APPLIED; SUPABASE TARGET PARITY BLOCKED**

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Branch:** `release/v17-final-production-readiness`
- **Release PR:** #133 — `release/v17-final-production-readiness` -> `master` — **OPEN / DRAFT / not merged**
- **Scope:** local validation of the encrypted legacy database backup and restore rehearsal on temporary local PostgreSQL instances only. No Production/Vercel/Supabase data or configuration was changed; no SQL was applied to any target; no secret values or decrypted data are recorded here.
- **Related:** [`SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md`](SUPABASE_V17_MIGRATION_READINESS_2026-12-31.md), [`V17_FINAL_PRODUCTION_RELEASE_REPORT.md`](V17_FINAL_PRODUCTION_RELEASE_REPORT.md), [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md), [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md)

## 1. Encrypted backup integrity

| Item | Verified value |
|---|---|
| Encrypted local file | Exists; **1,850,943 bytes** |
| Ciphertext SHA-256 | `f6749f07d99c6a94595c090c6cde8da4fb11e24393b62b8f1f6017ec88840c98` |
| Plaintext size | **1,850,514 bytes** |
| Plaintext SHA-256 | `7683cc365da1c0a9585f7d55710e29034b8120fc6559e26b8123ef7aee1dd20b` |
| Manifest format | `scholarzone-backup-v1` |
| Private key | Local, **119 bytes**, ACL restricted |
| Artifact expiration | **Not specified** in the manifest |
| GitHub artifact ID | **18331469398** |
| GitHub artifact size | **1,853,484 bytes** |
| GitHub artifact created | **2026-12-31T13:09:03Z** |
| GitHub artifact expires | **2027-03-31T13:08:20Z** |

- The local encrypted copy and the private key are stored **outside the repository**; no key material or decrypted data is recorded in this document.
- The GitHub Actions artifact (`18331469398`) is time-limited: it **expires 2027-03-31T13:08:20Z**. A **second authorized secure storage copy is required before expiry** to preserve backup durability. **No external copy has been made** because destination, custodian, access list, retention, and restore-test approvals are pending; see [`LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md`](LEGACY_BACKUP_PRESERVATION_PLAN_2026-12-31.md). Until then, the local encrypted copy and private key remain the primary retained copy.

## 2. Tooling used

- `pg_dump` **18.7**.
- `pg_restore` **18.7** and **17.8** were used.
- A portable **PostgreSQL 17.8** server was installed temporarily for the PG17 rehearsal.
- **No Docker** was used.

## 3. PG18 restore validation

Restore completed with **exit 0**.

| Object / metric | Result |
|---|---|
| Tables | **31** |
| Rows | **5,127** |
| Scholarships | **339** |
| Indexes | **149** |
| Constraints | **84** |
| Sequences | **29** |
| Functions | **2** |
| Triggers | **3** |
| Procedural language | `plpgsql` |
| Constraint types | **31 PK / 27 FK / 24 unique / 2 check** |
| Database size | **21,534,399 bytes (~21 MB)** |

## 4. 339 vs 333 scholarship reconciliation — EXPLAINED

| Category | Count |
|---|---|
| Total scholarships | **339** |
| Public-visible | **333** |
| Archived | **6** |
| Quarantined | **1** |
| Closed | **0** |
| Country-policy-excluded | **0** |
| Excluded union | **6** (5 archived-only + 1 archived+quarantined) |

**Reconciliation: 339 − 6 = 333 public-visible.**

Public statuses for the 333 public rows: **268 open**, **54 upcoming**, **9 closing-soon**, **2 active/other**.

Public ID-list MD5: `adc5e54877bb982c3834c402f27298dd`.

## 5. Live API verification

- `GET /api/scholarships/stats` returned **HTTP 200** with `total = 333`, consistent with the reconciled public count.
- The scholarship **list endpoint** and **detail endpoint** were tested and returned **HTTP 500** across parameter variants, so live public IDs could **not** be compared against the restored public ID list.
- A stale sitemap is **not authoritative** and showed only **316** intersection against the 333 public IDs; it is **not** presented as a pass.
- The list/detail HTTP 500 behavior is an application issue to investigate separately and is not attributed to the backup or restore.

## 6. PG17 restore rehearsal — PASSED

Restore completed with **exit 0** and **zero unsupported SQL, warnings, or errors**.

| Object / metric | Result |
|---|---|
| Tables | **31** |
| Rows | **5,127** |
| Scholarships | **339** |
| Indexes | **149** |
| Constraints | **84** (31 PK / 27 FK / 24 unique / 2 check) |
| Sequences | **29** |
| Functions | **2** |
| Triggers | **3** |
| Database size | **21,141,171 bytes (~20 MB)** |

- **No collation, type, or extension issues** were observed.
- **No target upgrade was performed.**

## 6a. Isolated PG17.8 migration rehearsal — PASSED

`backend/migrations/20261229_schema_reconciliation_production.sql` (SHA-256 `dcc1d348635497b0693b5bdc906611b49d6174afdfb62d3c49e7637ee9bcb97d`) was applied **unmodified** in a **single transaction** on the disposable PG17.8 restore: **exit 0, no errors**. No Production or target database was touched.

| Metric | Before | After | Delta |
|---|---:|---:|---:|
| Tables | 31 | 37 | +6 |
| Total rows | 5,127 | 5,127 | 0 |
| Scholarships | 339 | 339 | 0 |
| Indexes | 149 | 172 | +23 |
| Constraints | 84 | 103 | +19 |
| Sequences | 29 | 35 | +6 (original 29 values unchanged) |
| Invalid/not-ready indexes | 0 | 0 | 0 |
| Database size (bytes) | 21,141,171 | 21,583,539 | +442,368 |

- Added tables: `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_supervisor_applicability` (all present and empty).
- Added columns: `scholarships.legacy_id`, `departments`, `eligible_fields`, `eligible_programmes`, `academic_provenance`, `funding_details`; `professor_profiles.entity_type`; `saved_scholarships.scholarship_title_snapshot`.
- D-012: partial unique index `uq_saved_scholarships_user_scholarship_active` present/valid; obsolete `uq_saved_scholarships_user_scholarship` absent; `scholarship_id` nullable on `saved_scholarships`, `application_records`, `professor_outreach_records`; **0 duplicate active shortlist groups**.
- `uq_scholarships_legacy_id`: present, unique, valid, non-partial.
- `post_migration_verify.py`: **exit 0**, `ok: true`; contract checks passed.
- Official `migrate_schema.py --dry-run` on the pre-migration isolated DB: **exit 0**, **26 planned statements**, nothing applied.
- ORM `select(Scholarship)`: pre-migration **FAIL** (SQLSTATE `42703`), post-migration **PASS**.
- **Production apply: NOT APPROVED / NOT APPLIED.** Full package: [`PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md`](PRODUCTION_SCHEMA_MIGRATION_REHEARSAL_APPROVAL_2026-12-31.md).

## 7. Supabase target schema parity — BLOCKED

- **NOT RUN / UNVERIFIED** due to the absence of authorized Supabase target credentials.
- A prepared parity tool exists (`backend/scripts/supabase_schema_parity.py`).
- **Schema parity with the Supabase target is not claimed.**

## 8. Security SQL — REVIEWED / NOT APPLIED

- The prepared target-only hardening SQL (`backend/scripts/supabase/20261231_supabase_security_hardening.sql`) was reviewed **statically**.
- **Still NOT APPLIED:** no roles were created and no RLS changes were made.
- Review scope covered the **31-table preflight**, role separation, default-deny/privilege revokes, per-table runtime-only policies, **no `auth.uid()`** dependency, and Data API defaults.
- Target security remains pending a **live catalog review**.

## 9. Supabase Free-plan capacity — ASSESSED

| Item | Assessment |
|---|---|
| Restored source database | **~21 MB** |
| Supabase Free database limit | **500 MB** |
| Current utilization | **~4%** (large size headroom) |
| Free included egress | **5 GB** |
| Free inactivity behavior | Project pauses after **one week of inactivity** |
| Native automatic backups / PITR | **None** on Free |
| Egress/traffic behavior | **Not measured** |
| Paid plan / PITR | **Not added** |

- The Free plan is technically sized for the current data volume, but it is **not approved** for the backup/PITR requirements.

## 10. Application readiness — PARTIAL

- Application configuration uses generic PostgreSQL with SQLAlchemy/psycopg, SSL `verify-full`, port **6543** `NullPool` + `prepare_threshold=None`, and small pool limits.
- Tests previously passed.
- Supabase target connectivity/latency and end-to-end smoke for auth, saved items, applications, Mentor, and Supervisor were **not verified** due to the absence of target credentials.
- No frontend database secrets were added.

## 11. Remaining owner actions

1. Authorize Supabase target credentials and run the prepared schema-parity tool against the target.
2. Perform a live read-only target catalog review, then review/apply the prepared security SQL and verify with `verify_supabase_security.sql`.
3. Measure target egress/traffic and connectivity/latency; run the auth/saved/applications/Mentor/Supervisor end-to-end smoke on the target.
4. Decide whether a paid plan with native backups/PITR is required for the Supabase target.
5. Investigate the live API list/detail HTTP 500 responses separately.
6. Approve a second secure backup copy destination/custodian/access list/retention/restore test before artifact expiry (`2027-03-31T13:08:20Z`); no external copy has been made.
7. Authorize Production schema apply only after owner sign-off, verified Production backup, isolated restore target, final dry-run, and gate status per the rehearsal approval package; **Production apply is not approved**.

## 12. No-production-change confirmation

- **No Production, Vercel, or Supabase data or configuration was changed.**
- **No SQL was applied** to the Supabase target or Production; the migration rehearsal ran only on a disposable local PG17.8 cluster.
- Restore validation was performed only against temporary local PostgreSQL instances from the encrypted local backup.
- No keys or decrypted data are recorded in this document.
- **PR #133 remains OPEN and DRAFT.**

## 13. Latest verification pass — 2027-01-01 (head `3b36ef40`)

- The historical encrypted backup remains intact; the local copy and private key remain outside the repository; GitHub artifact `18331469398` expires `2027-03-31T13:08:20Z`; the second approved secure copy is **NOT MADE**; no external upload occurred.
- No Production backup, backup restore, dry-run, migration apply, or live API smoke test was performed because the verified Production database credential was unavailable. The backup, restore, and rehearsal evidence in this document is historical and separate; it is not current Production verification.
- No Production, Vercel, or Supabase data or configuration was changed. **PR #133 remains OPEN and DRAFT.**
