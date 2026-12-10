# Branch Disposition Report — V14 Data Integrity & Freshness

**Generated:** 2026-12-10  
**Base Commit (origin/master):** `ebe1f548c84d6c2a9b28e86429ba171fb501b0cd`  
**Worktree:** `C:\Users\GopaL\AppData\Local\Temp\kilo\sz-v14-integrity-freshness` (branch `feat/data-integrity-freshness-v14`)

---

## 1. Remote Branch Enumeration (Primary Checkout)

**Total remote branches tracked:** 127 (including `origin/HEAD -> origin/master`)

### Branch Categories by Prefix

| Prefix | Count | Examples |
|--------|-------|----------|
| `audit/` | 1 | `audit/storage-only` |
| `forensics/` | 1 | `forensics/pg-audit-catalog-readonly` |
| `feat/` | 42 | `feat/backup-integrity-v3`, `feat/catalogue-filter-completion`, `feat/closed-scholarship-permanent-deletion`, `feat/dream-ai-mentor-2-on-master`, `feat/dream-ai-mentor-2-production-chat`, `feat/supervisor-intelligence-foundation`, `feat/mentor-dream-ai-backend-finalize`, `feat/purge-all-closed-deletion-safeguards`, `feat/ai-mentor-catalogue-discovery`, ... |
| `fix/` | 46 | `fix/scholarship-directory-data-driven-filters`, `fix/preflight-gate-repair`, `fix/public-catalogue-non-closed-visibility`, `fix/closed-audit-schema-compat`, `fix/production-expired-cycle-purge`, ... |
| `feature/` | 2 | `feature/gap-fill-integrated`, `feature/global-scholarship-discovery` |
| `integrate/` | 8 | `integrate/ci-tuition-p0-*` |
| `release/` | 8 | `release/live-scholarzone-2026-11-06`, `release/clean-port`, ... |
| `pr/` | 3 | `pr/mentor-final`, `pr/purge-final`, `pr/supervisor-final` |
| `rc/` | 3 | `rc/mentor-evidence-record-scope`, `rc/mentor-hardening`, `rc/revision-provenance` |
| `chore/` | 2 | `chore/global-mission-recovery-20261207`, `chore/remove-verification-campaign` |
| `diagnose/` | 1 | `diagnose/scholarship-ordering` |
| `docs/` | 2 | `docs/portfolio-presentation`, `docs/security-release-reconciliation` |
| `phase3/` | 1 | `phase3/catalogue-accuracy-2026-10-11` |
| `research/` | 2 | `research-library/phase-6-full-remediation`, `research/live-verification-campaign-2026-10-12` |
| `security/` | 1 | `security/public-visibility-release` |
| `seo/` | 1 | `seo/google-indexing-release` |
| `supervisor/` | 2 | `supervisor-engineering-foundation`, `supervisor-engineering-foundation-v2` |
| `test/` | 3 | `test/application-workspace-utc-normalisation`, `test/official-source-url-list-exposure`, `test/outreach-status-validation` |
| `wave4/` | 1 | `wave4/consolidation-integration` |
| `cp-*` | 12 | `cp-01-purge` through `cp-12-v61-engineering` |
| Other | 7 | `free-first-architecture`, `gh-pages`, `grounded-mentor`, `integration-parts-9-14-15-16`, `italy-scholarship-expansion`, `ui-refinement`, `visibility-hardening`, `zero-paid-architecture` |

---

## 2. Target Branch Analysis

### 2.1 `audit/storage-only` — **UNSAFE / STALE**

| Property | Value |
|----------|-------|
| **Head SHA** | `5a40e47b` |
| **Base Branch** | Diverged from master ~100+ commits ago |
| **Status vs Master** | **STALE** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **UNSAFE** — 7 critical bugs confirmed (see §3) |

**Purpose:** Read-only audit of "storage-only" scholarship rows (in DB but not in public universe).

**Files of Interest:**
- `backend/scripts/storage_only_audit.py`
- `backend/scripts/scoped_image_repair.py`
- `.github/workflows/db-state-check.yml`

---

### 2.2 `forensics/pg-audit-catalog-readonly` — **REUSABLE IDEA (read-only techniques only)**

| Property | Value |
|----------|-------|
| **Head SHA** | `3407a87a` |
| **Base Branch** | Diverged from master ~80+ commits ago (includes `c405b49b` merge from master) |
| **Status vs Master** | **STALE** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **REUSABLE IDEA** — read-only forensic techniques only; **do not import deletion logic** |

**Purpose:** Read-only PostgreSQL catalog dump for audit-boundary forensics.

**Key Reusable Techniques:**
1. **AUTOCOMMIT isolation level** — `engine.connect().execution_options(isolation_level="AUTOCOMMIT")` ensures one failed catalog query doesn't hide later sections
2. **Direct pg_catalog/information_schema queries** — trigger inventory, function bodies, ownership, grants, role membership
3. **Read-only DSN wrapper** — `run_closed_audit_readonly.py` appends `default_transaction_read_only=on` to DSN for database-enforced read-only
4. **AST-based read-only guard** — `closed_record_audit.py` parses its own source to prove no mutating constructs exist
5. **Evidence model queries** — orphan audit rows, writer_context distribution, mutation history per record

**Files of Interest:**
- `backend/scripts/pg_forensic_dump.py` — comprehensive read-only catalog dump
- `backend/scripts/run_closed_audit_readonly.py` — read-only DSN wrapper
- `backend/scripts/closed_record_audit.py` — closed record audit with AST guard
- `backend/scripts/image_state_audit.py`, `probe_audit_boundary.py`, `public_trust_audit.py`

---

### 2.3 PR #91: `fix/scholarship-directory-data-driven-filters` — **NEEDS REVIEW / CONFLICTING WITH PR #96**

| Property | Value |
|----------|-------|
| **Head SHA** | `6dfaa98f` |
| **Base Branch** | Diverged from master; includes merge `6aaa12a1` from master |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **CONFLICTING** with PR #96 (see §4) |

**Files Changed (vs master):**
```
.github/workflows/ci.yml
backend/app/repositories/scholarships.py
backend/app/schemas.py
backend/app/services/scholarships.py
backend/app/services/taxonomy.py
backend/scripts/init_country_alias_test_db.py
backend/tests/conftest.py
backend/tests/test_image_coverage_runner.py
backend/tests/test_postgres_country_aliases.py
backend/tests/test_scholarships.py
backend/tests/test_test_isolation_boundary.py
frontend/src/components/ScholarshipList.jsx
frontend/src/components/ScholarshipList.test.jsx
frontend/src/services/scholarshipService.js
frontend/src/services/staticScholarshipService.js
frontend/src/utils/countryTaxonomy.js
frontend/src/utils/filterFacets.js
frontend/src/utils/scholarshipPresentation.js
```

---

### 2.4 PR #96: `feat/catalogue-filter-completion` — **MERGED**

| Property | Value |
|----------|-------|
| **Head SHA** | `32f8f0fa` |
| **Merge Commit** | `e248552f` (in master history) |
| **Status vs Master** | **MERGED** — ancestor of `ebe1f548` |
| **Classification** | **MERGED** |

**Files Changed (vs master at merge base):**
```
backend/app/repositories/scholarships.py
backend/app/routers/scholarships.py
backend/app/schemas.py
backend/tests/test_scholarships.py
backend/tests/test_supervisor_discovery.py
frontend/src/components/ScholarshipList.jsx
frontend/src/components/ScholarshipList.test.jsx
frontend/src/services/scholarshipService.test.js
frontend/src/services/staticScholarshipService.js
frontend/src/services/staticScholarshipService.test.js
frontend/src/utils/lifecycle.js
```

---

### 2.5 PR #42: `feat/backup-integrity-v3` — **NEEDS REVIEW / REUSABLE FOR SAFETY PATTERNS**

| Property | Value |
|----------|-------|
| **Head SHA** | `b1788291` |
| **Base Branch** | Diverged from master ~120+ commits ago |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **REUSABLE IDEA** — backup/restore safety patterns are prerequisite for controlled remediation |

**Key Safety Patterns (Reusable):**
1. **Credential isolation** — `PGPASSFILE` with 0600 temp file; URL never in argv
2. **Round-trip encryption verification** — decrypt ciphertext and compare byte-for-byte before discarding plaintext
3. **Restore verification gate** — production backups **require** `--verify-restore-into` non-production target; artifact marked `restore_verified: false` otherwise
4. **Transfer budget enforcement** — projected monthly MiB (dump × runs × 2) vs configured budget; **not overridable by caller**
5. **Host allow-list** — shared between backup and restore; production endpoints refused even if allow-listed
6. **Empty target verification** — restore target must have zero existing relations
7. **Manifest integrity** — ciphertext SHA-256, plaintext SHA-256, KDF params, projected transfer, allow-list snapshot

**Files of Interest:**
- `backend/scripts/pg_backup.py` — encrypted backup with round-trip verification
- `backend/scripts/pg_restore.py` — restore with digest check and public-visibility verification
- `backend/app/services/backup_source.py` — source validation, allow-list, production refusal
- `backend/app/services/backup_crypto.py` — encryption backends (age, OpenSSL)
- `.github/workflows/database-backup.yml`, `.github/workflows/restore-drill.yml`

---

### 2.6 PR #107: `feat/closed-scholarship-permanent-deletion` — **MERGED**

| Property | Value |
|----------|-------|
| **Head SHA** | `51103740` |
| **Merge Commit** | `00f0d842` (in master history) |
| **Status vs Master** | **MERGED** — ancestor of `ebe1f548` |
| **Classification** | **MERGED** — **document separately; do not import deletion logic** |

**Note:** This PR implements permanent deletion workflow for CLOSED scholarships. Per mandate, purge/deletion workstreams are documented separately and deletion logic must not be imported into V14 integrity/freshness work.

---

### 2.7 PR #113: `feat/dream-ai-mentor-2-on-master` — **MERGED**

| Property | Value |
|----------|-------|
| **Head SHA** | `d703de09` |
| **Merge Commit** | `9022ccb5` (in master history) |
| **Status vs Master** | **MERGED** — ancestor of `ebe1f548` |
| **Classification** | **MERGED** |

---

### 2.8 PR #114: `feat/dream-ai-mentor-2-production-chat` — **MERGED**

| Property | Value |
|----------|-------|
| **Head SHA** | `18f9e6b3` |
| **Merge Commit** | `95eb05ea` (in master history) |
| **Status vs Master** | **MERGED** — ancestor of `ebe1f548` |
| **Classification** | **MERGED** |

---

### 2.9 PR #121: `feat/supervisor-intelligence-foundation` — **OPEN / STALE**

| Property | Value |
|----------|-------|
| **Head SHA** | `fe851f17` |
| **Base Branch** | Diverged from master; shares recent commits with PR #120, PR #119, PR #116 |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **STALE** — superseded by merged PR #111 (Supervisor production-ready at `a8ba61c0`) |

**Note:** Shares identical recent commits (`fe851f17`, `0dce1f7a`, `f03907be`, `ff9fc6ac`, `bae5d7f7`) with:
- `feat/mentor-dream-ai-backend-finalize` (PR #120)
- `feat/purge-all-closed-deletion-safeguards` (PR #119)
- `fix/preflight-gate-repair` (PR #116, **MERGED** at `730c9e8d`)

---

### 2.10 PR #120: `feat/mentor-dream-ai-backend-finalize` — **OPEN / STALE**

| Property | Value |
|----------|-------|
| **Head SHA** | `fe851f17` |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **STALE** — superseded by merged PR #113, PR #114, PR #109, PR #102 |

---

### 2.11 PR #119: `feat/purge-all-closed-deletion-safeguards` — **OPEN / STALE / DOCUMENT SEPARATELY**

| Property | Value |
|----------|-------|
| **Head SHA** | `fe851f17` |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **STALE** — **document separately; do not import deletion logic** |

**Note:** Shares codebase with PR #121, PR #120. Purge/deletion safeguards are a separate workstream.

---

### 2.12 PR #112: `feat/ai-mentor-catalogue-discovery` — **OPEN / NEEDS REVIEW**

| Property | Value |
|----------|-------|
| **Head SHA** | `8375c43b` |
| **Base Branch** | Diverged from master ~80+ commits ago |
| **Status vs Master** | **OPEN** — not merged, not ancestor of `ebe1f548` |
| **Classification** | **NEEDS REVIEW** — active development, CodeRabbit findings addressed |

**Recent Commits:**
- `8375c43b` test(mentor): strengthen public discovery regression coverage
- `30751360` fix(mentor): include EU (multiple) in EU country predicate
- `97d38e80` fix(mentor): address CodeRabbit discovery findings
- `da2aaf45` fix(mentor): bound public discovery concurrency
- `e4aa0e5d` test(mentor): close PR 110 review regressions

---

### 2.13 PR #116: `fix/preflight-gate-repair` — **MERGED**

| Property | Value |
|----------|-------|
| **Head SHA** | `74fd2413` |
| **Merge Commit** | `730c9e8d` (in master history) |
| **Status vs Master** | **MERGED** — ancestor of `ebe1f548` |
| **Classification** | **MERGED** |

**Note:** Branch tip (`74fd2413`) continues past merge commit; shares commits with PR #121, #120, #119.

---

## 3. `audit/storage-only` — 7 Previously Reported Issues: **ALL CONFIRMED**

### Issue 1: `storage_only_audit.py` overwrites same mapping while iterating ✅ **CONFIRMED**

**Location:** `backend/scripts/storage_only_audit.py`, lines 109-114

```python
for table, col, _ in REFERENCES:
    if table not in existing_tables or col not in {
            x["name"] for x in sa_inspect(engine).get_columns(table)}:
        continue
    mapping = dict(session.execute(text(
        f"SELECT {col}, COUNT(*) FROM {table} GROUP BY {col}")).all())
```

**Problem:** `mapping` variable is reassigned in each loop iteration. Only the last table's reference counts are retained. All prior tables' counts are lost.

---

### Issue 2: Tests table names against mapping keyed by numeric IDs ✅ **CONFIRMED**

**Location:** `backend/scripts/storage_only_audit.py`, line 155

```python
refs = {t: mapping.get(sid, 0) for t, _c, _k in REFERENCES if t in mapping}
```

**Problem:** `mapping` is keyed by `scholarship_id` (numeric), but `if t in mapping` checks if the **table name** (string) exists as a key. This condition is always false (or accidentally true if a scholarship_id equals a table name string), so `refs` is always empty.

---

### Issue 3: Reference counts omitted, records misclassified ✅ **CONFIRMED**

**Consequence of Issues 1 & 2:** All `refs` dicts are empty → `classify()` receives empty `refs` → records with historical evidence (`scholarship_verification_history`, `scholarship_reviews`, `scholarship_snapshots`, `image_reviews`) are misclassified as `NEEDS_MANUAL_REVIEW` or `KEEP_ACTIVE_INTERNAL` instead of `KEEP_REFERENCED`/`KEEP_HISTORICAL`.

---

### Issue 4: Outdated public visibility logic ✅ **CONFIRMED**

**`audit/storage-only` CLAUSES (lines 30-37):**
```python
CLAUSES = [
    ("quarantined", "verification_status = 'quarantined'"),
    ("archived", "is_archived = TRUE"),
    ("not_verified", "is_verified is not TRUE"),           # ← REMOVED in master
    ("no_image", "image_url IS NULL"),                     # ← REMOVED in master
    ("image_unverified", "image_verified_at IS NULL"),     # ← REMOVED in master
    ("wikimedia_only_image", "image_source_type = 'wikimedia'"),  # ← REMOVED in master
]
```

**Master `public_visibility_conditions()` (backend/app/repositories/scholarships.py):**
```python
conditions = [
    Scholarship.verification_status != "quarantined",
    Scholarship.is_archived.is_(False),
    Scholarship.status != "closed",                         # ← MISSING from audit
]
```

**Master explicitly documents:**
- `is_verified` is "legacy bookkeeping and must not be used as a visibility gate"
- `image_verified_at` / missing images: "Missing images do not make a scholarship illegitimate"
- `image_source_type == "wikimedia"`: "It is not an official image but the scholarship itself is still legitimate"
- `status == "closed"` **IS** a visibility gate (excluded from public catalogue)

---

### Issue 5: Old logic doesn't match current master visibility conditions ✅ **CONFIRMED**

**Direct consequence of Issue 4.** The audit classifies records as "storage-only" using obsolete predicates. Records with `status=closed` are **not** flagged as hidden (but master excludes them). Records with `is_verified=False` or missing images are flagged as hidden (but master includes them).

---

### Issue 6: `db-state-check.yml` interpolates user input into script path, exposes DB secret ✅ **CONFIRMED**

**Location:** `.github/workflows/db-state-check.yml`, lines 22-23

```yaml
run: |
  cd backend
  python "scripts/${{ inputs.script }}"
env:
  SCHOLARZONE_DATABASE_URL: ${{ secrets.SCHOLARZONE_DATABASE_URL }}
```

**Problems:**
1. **Path traversal** — `${{ inputs.script }}` is user-controlled (workflow_dispatch input). No validation against directory traversal (`../../etc/passwd`).
2. **Secret exposure** — `SCHOLARZONE_DATABASE_URL` secret is injected into the environment of a user-specified script. A malicious script could exfiltrate the credential.

---

### Issue 7: `scoped_image_repair.py` has hardcoded IDs and `--apply` path ✅ **CONFIRMED**

**Location:** `backend/scripts/scoped_image_repair.py`, line 51

```python
TARGET_IDS = [33, 45, 65, 66, 67, 201, 304, 350, 361, 419, 445, 549, 563, 613, 622]
```

**Problem:** Hardcoded scholarship IDs — not configurable, not discoverable, not auditable.

**`--apply` path (lines 134-135):**
```python
runner = ImageCoverageRunner(
    get_session_factory(),
    dry_run=not args.apply,
    plan_only=not args.apply,
    ...
)
```

When `--apply` is passed, `dry_run=False` and `plan_only=False` → **actual database writes occur**. Combined with hardcoded IDs, this is an unsafe mutation path.

---

## 4. PR #91 vs PR #96 Overlap Analysis

### Overlapping Files (6 files)

| File | PR #91 | PR #96 | Conflict Risk |
|------|--------|--------|---------------|
| `backend/app/repositories/scholarships.py` | ✅ | ✅ | **HIGH** — both modify visibility/filter logic |
| `backend/app/schemas.py` | ✅ | ✅ | **HIGH** — both modify query/filter schemas |
| `backend/tests/test_scholarships.py` | ✅ | ✅ | **MEDIUM** — test overlap |
| `frontend/src/components/ScholarshipList.jsx` | ✅ | ✅ | **HIGH** — UI filter components |
| `frontend/src/components/ScholarshipList.test.jsx` | ✅ | ✅ | **MEDIUM** — test overlap |
| `frontend/src/services/staticScholarshipService.js` | ✅ | ✅ | **HIGH** — static filter logic |

### Unique to PR #91 (10 files)
- `.github/workflows/ci.yml`
- `backend/app/services/scholarships.py`
- `backend/app/services/taxonomy.py`
- `backend/scripts/init_country_alias_test_db.py`
- `backend/tests/conftest.py`
- `backend/tests/test_image_coverage_runner.py`
- `backend/tests/test_postgres_country_aliases.py`
- `backend/tests/test_test_isolation_boundary.py`
- `frontend/src/services/scholarshipService.js`
- `frontend/src/utils/countryTaxonomy.js`, `filterFacets.js`, `scholarshipPresentation.js`

### Unique to PR #96 (4 files)
- `backend/app/routers/scholarships.py`
- `backend/tests/test_supervisor_discovery.py`
- `frontend/src/services/scholarshipService.test.js`
- `frontend/src/services/staticScholarshipService.test.js`
- `frontend/src/utils/lifecycle.js`

### Determination

**PR #96 is MERGED** (at `e248552f`). **PR #91 is OPEN and CONFLICTS** with PR #96 on 6 core files including the scholarship repository, schemas, and frontend filter components.

**Cannot merge both.** PR #91 must be rebased onto post-PR#96 master and re-evaluated, or its unique contributions (country alias, taxonomy fixes) must be cherry-picked separately.

---

## 5. PR #42 (backup-integrity-v3) Safety Review

**Verdict: REUSABLE SAFETY PATTERNS — Prerequisite for controlled remediation**

The backup/restore implementation in PR #42 establishes the **minimum safety baseline** required before any controlled data remediation (including V14 freshness/integrity work):

| Safety Property | Implementation | Reusable for V14 |
|-----------------|----------------|------------------|
| Credential isolation | `PGPASSFILE` 0600 temp file; URL never in argv/process table | ✅ Yes |
| Encryption verification | Round-trip decrypt + byte compare before plaintext discard | ✅ Yes |
| Restore verification gate | Production backup **requires** non-production restore target; manifest records `restore_verified` | ✅ Yes |
| Transfer budget enforcement | Projected MiB (dump × runs × 2) vs repo-configured budget; **not caller-overridable** | ✅ Yes |
| Host allow-list | Shared backup/restore; production endpoints refused even if allow-listed | ✅ Yes |
| Empty target verification | Restore target must have 0 existing relations | ✅ Yes |
| Manifest integrity | Ciphertext/plaintext SHA-256, KDF params, allow-list snapshot, authorization mode | ✅ Yes |
| Authorization mode | `manual` (human) vs `scheduled` (cron); production only allowed in `manual` | ✅ Yes |

**Gap for V14:** PR #42 is **not merged** (HEAD `b1788291` not in master). The safety patterns exist only on this branch. V14 work should either:
1. Depend on PR #42 being merged first, OR
2. Re-implement equivalent safety guards in V14 scope.

---

## 6. Other Relevant Branches

| Branch | Head SHA | Status | Classification | Notes |
|--------|----------|--------|----------------|-------|
| `fix/public-catalogue-non-closed-visibility` | (not checked) | OPEN | **NEEDS REVIEW** | Directly relevant to visibility logic |
| `fix/closed-audit-schema-compat` | (merged at `803b41f3`) | MERGED | MERGED | Closed record audit alignment |
| `fix/production-expired-cycle-purge` | (merged at `76e80387`) | MERGED | MERGED | Purge preflight (PR #67) |
| `fix/preflight-remediation-67` | (merged at `d67f6592`) | MERGED | MERGED | Production purge preflight |
| `feat/database-first-live-catalogue` | (merged at `87bf6066`) | MERGED | MERGED | PR #115 — backend-authoritative lifecycle |
| `feat/rag-retrieval-foundation` | (merged at `e26f1daf`) | MERGED | MERGED | PR #104 — DB-grounded retrieval |
| `fix/master-reliability-remediation` | (merged at `8f2a582d`) | MERGED | MERGED | PR #99 |
| `fix/filter-ai-reliability` | (merged at `a85ad05c`) | MERGED | MERGED | PR #100 |
| `fix/final-integration` | (merged at `fff6bd0a`) | MERGED | MERGED | PR #98 |
| `fix/scholarzone-global-dedup-closure` | (not checked) | OPEN | NEEDS REVIEW | Deduplication relevant |
| `security/public-visibility-release` | (not checked) | OPEN | NEEDS REVIEW | Visibility hardening |
| `visibility-hardening` | (not checked) | OPEN | NEEDS REVIEW | Visibility hardening |

---

## 7. Purge/Deletion Workstreams — **DOCUMENTED SEPARATELY**

Per mandate, the following branches represent **separate deletion workstreams** and their logic must **not be imported** into V14 integrity/freshness work:

| Branch | PR | Head SHA | Status | Classification |
|--------|----|----------|--------|----------------|
| `feat/closed-scholarship-permanent-deletion` | #107 | `51103740` | MERGED | **MERGED — DOCUMENT SEPARATELY** |
| `feat/purge-all-closed-deletion-safeguards` | #119 | `fe851f17` | OPEN | **STALE — DOCUMENT SEPARATELY** |
| `fix/production-expired-cycle-purge` | #67 | (merged) | MERGED | **MERGED — DOCUMENT SEPARATELY** |
| `fix/preflight-remediation-67` | #71 | (merged) | MERGED | **MERGED — DOCUMENT SEPARATELY** |
| `fix/purge-preflight-final-closure` | — | (not checked) | OPEN | **NEEDS REVIEW — DOCUMENT SEPARATELY** |
| `fix/no-backup-purge-redesign` | — | (not checked) | OPEN | **NEEDS REVIEW — DOCUMENT SEPARATELY** |
| `cp-01-purge` through `cp-12-v61-engineering` | — | (not checked) | Various | **CHECKPOINT BRANCHES — DOCUMENT SEPARATELY** |

**Rationale:** Deletion/purge logic operates under different safety contracts (irreversible, requires backup verification, authorization gates). V14 focuses on **integrity** (correctness of existing data) and **freshness** (cache/staleness governance), not disposal.

---

## 8. Summary Classification Table

| Branch / PR | Head SHA | Status | Classification | Action for V14 |
|-------------|----------|--------|----------------|----------------|
| `audit/storage-only` | `5a40e47b` | OPEN | **UNSAFE / STALE** | **Do not use** — 7 critical bugs; rewrite from scratch using master's visibility logic |
| `forensics/pg-audit-catalog-readonly` | `3407a87a` | OPEN | **REUSABLE IDEA** | **Adopt read-only techniques**: AUTOCOMMIT, pg_catalog queries, read-only DSN, AST guard |
| PR #91 `fix/scholarship-directory-data-driven-filters` | `6dfaa98f` | OPEN | **CONFLICTING** | **Cannot merge with PR #96** — rebase or cherry-pick unique fixes (country alias, taxonomy) |
| PR #96 `feat/catalogue-filter-completion` | `32f8f0fa` | MERGED | **MERGED** | Already in master — baseline for V14 filter work |
| PR #42 `feat/backup-integrity-v3` | `b1788291` | OPEN | **REUSABLE IDEA** | **Prerequisite safety patterns** — depend on merge or re-implement guards |
| PR #107 `feat/closed-scholarship-permanent-deletion` | `51103740` | MERGED | **MERGED** | **Document separately** — deletion workstream |
| PR #113 `feat/dream-ai-mentor-2-on-master` | `d703de09` | MERGED | **MERGED** | In master |
| PR #114 `feat/dream-ai-mentor-2-production-chat` | `18f9e6b3` | MERGED | **MERGED** | In master |
| PR #121 `feat/supervisor-intelligence-foundation` | `fe851f17` | OPEN | **STALE** | Superseded by PR #111 (merged) |
| PR #120 `feat/mentor-dream-ai-backend-finalize` | `fe851f17` | OPEN | **STALE** | Superseded by PR #113, #114, #109, #102 |
| PR #119 `feat/purge-all-closed-deletion-safeguards` | `fe851f17` | OPEN | **STALE** | **Document separately** — deletion workstream |
| PR #112 `feat/ai-mentor-catalogue-discovery` | `8375c43b` | OPEN | **NEEDS REVIEW** | Active; CodeRabbit findings addressed |
| PR #116 `fix/preflight-gate-repair` | `74fd2413` | MERGED | **MERGED** | In master (merge commit `730c9e8d`) |

---

## 9. Recommendations for V14

### Immediate (Blockers)
1. **Do not use `audit/storage-only`** — rewrite storage audit using master's `public_visibility_conditions()` and fixed reference counting.
2. **Adopt `forensics/pg-audit-catalog-readonly` read-only patterns** — AUTOCOMMIT isolation, read-only DSN wrapper, AST guard for any new audit scripts.
3. **Resolve PR #91 vs PR #96 conflict** — PR #96 is merged; PR #91 must rebase or be decomposed.

### Prerequisites
4. **Backup/restore safety (PR #42)** — Either merge PR #42 first, or re-implement its safety guards (credential isolation, round-trip verification, restore gate, transfer budget) in V14 scope before any remediation that could require rollback.

### Freshness/Integrity Scope
5. **Freshness governance** — Leverage `freshness_governance.py`, `staleness` services, `maintenance_run_log` from master.
6. **Integrity verification** — Use `integrity_check.py`, `verify_state.py`, `capture_state.py` patterns from master.
7. **Visibility consistency** — Master's `public_visibility_conditions()` + `detail_visibility_conditions()` are the single source of truth.

### Deletion/Purge (Separate)
8. **All purge/deletion branches** — Document in separate workstream; do not import into V14.

---

## 10. Verification Evidence

All findings based on direct inspection of:
- `git show origin/<branch>:<path>` for source code
- `git log --oneline origin/master -300` for merge history
- `git diff origin/master...origin/<branch> --name-only` for file overlap analysis
- Commit SHAs verified against `ebe1f548c84d6c2a9b28e86429ba171fb501b0cd` (origin/master HEAD)

**No files were modified.** This is a read-only investigation report.