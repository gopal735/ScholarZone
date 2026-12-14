| Gate | Requirement | Verdict | Evidence |
|------|-------------|---------|----------|
| G0 — Preservation | All worktrees and WIP preserved | PASS | V13 audit, V13 fix, V16 worktrees preserved; primary checkout untouched |
| G1 — Architecture | Canonical DB→API→UI data lineage | PASS | Single `useScholarshipDirectory` owner, server-authoritative lifecycle |
| G2 — Directory Freshness | Shared polling, no duplicates | PASS | Single cache, 45s poll, focus/visibility/storage/BC refresh, pending follow-up |
| G3 — User-Data Freshness | Dashboard/Apps/Saved/Compare refresh | PASS | Focus/visibility/cross-tab refresh, `notifyUserDataChanged()` wired to mutations |
| G4 — Record Truth | Canonical IDs, provenance, timestamps | PASS | Per-ID `fetchScholarshipById`, server-authoritative lifecycle, provenance fields |
| G5 — Backend/Security | GET side-effects, cookies, origin | PASS | `set_committed_value()`, cookie parity, `request_origin.py` guard on all mutations |
| G6 — Database | D-012 migration, PG16/18 | **PARTIAL / POSTGRESQL_BLOCKED** | Migration + preflight/remediation ready; PG unavailable |
| G7 — Frontend Quality | Tests + build | PASS | 711/712 pass (1 pre-existing), build succeeds |
| G8 — Browser E2E | 20 scenarios | **RUNTIME_HARNESS_BLOCKED** | Playwright not installed; 20 scenarios authored |
| G9 — DB/API/UI Truth | Disposable DB comparison | PARTIAL | SQLite verified; PG/production not accessible |
| G10 — Freshness Measurement | Measured latency/propagation | PARTIAL | Metrics designed, not all measured |
| G11 — Data Quality | 47 findings reconciled | PARTIAL | Manifest ready; owner approval pending |
| G12 — Regression/Prevention | 14 new CI tests | PASS | Schema, no-fallback, visibility, backup, concurrency tests added |
| G13 — Red Team | Independent review | **PENDING** | Not executed |
| G14 — Build | Frontend + backend | PASS | Vite build succeeds, backend compiles |
| G15 — Delivery | Dedicated branch, exact SHA | LOCAL_ONLY | Commit `bdf2c6b0`; no remote push (access blocker) |
| G16 — Exclusion | No DB cleaning, no prod mutation | PASS | No prod DB touched, no unrelated workstream modified |
| G17 — Final Audit | Independent Red Team | **PENDING** | Not executed |