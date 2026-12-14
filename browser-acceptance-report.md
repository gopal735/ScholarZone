# Browser Acceptance Report — V14 Data Integrity & Freshness

**Branch:** `feat/data-integrity-freshness-v14`  
**Worktree:** `C:\Users\GopaL\AppData\Local\Temp\kilo\sz-v14-integrity-freshness`  
**Date:** 2026-12-10  
**Agent:** AGENT 7 — Browser Acceptance & End-to-End QA  

---

## Executive Summary

This report documents the browser acceptance test infrastructure and scenarios for the ScholarZone V14 release. Playwright is configured but **not installed** in the frontend `node_modules` — runtime harness is blocked. All 20 test scenarios have been authored as `.spec.ts` files in `frontend/e2e/`. This report reconciles the original V13 scenarios (1–12) with the mandated V14 scenarios (13–20).

**Status:** `RUNTIME_HARNESS_BLOCKED` — Playwright not installed, cannot execute tests.

---

## Environment

| Property | Value |
|----------|-------|
| OS | Windows 10/11 (win32) |
| Node.js | Version from project (Vite 8, React 19) |
| Playwright Config | `frontend/playwright.config.ts` (exists, valid) |
| Test Directory | `frontend/e2e/` |
| Browsers Configured | Chromium, Firefox, WebKit, Mobile Chrome, Mobile Safari |
| Base URL | `http://localhost:5173` (Vite dev server) |
| Reporters | HTML (`playwright-report`), JSON (`playwright-results.json`), Line |

---

## Playwright Installation Status

```
❌ @playwright/test NOT FOUND in frontend/node_modules
❌ playwright package NOT FOUND in frontend/node_modules
```

**Required to unblock:**
```bash
cd frontend
npm install -D @playwright/test
npx playwright install
```

---

## Scenario Coverage Matrix

| ID | Scenario | File | Status | Notes |
|----|----------|------|--------|-------|
| 1 | First Page Load | `01-first-page-load.spec.ts` | ✅ Authored | Homepage, dashboard, saved, compare |
| 2 | Directory Refresh | `02-directory-refresh.spec.ts` | ✅ Authored | Manual, pull-to-refresh, scroll preservation |
| 3 | 45-Second Polling | `03-polling.spec.ts` | ✅ Authored | Auto-update, visibility pause/resume |
| 4 | Browser Focus | `04-browser-focus.spec.ts` | ✅ Authored | Focus/blur events, background activity |
| 5 | Visibility Changes | `05-visibility-changes.spec.ts` | ✅ Authored | hidden=true/false, pagehide/pageshow |
| 6 | Offline/Online Recovery | `06-offline-online.spec.ts` | ✅ Authored | Indicator, auto-refresh, queued mutations |
| 7 | Two-Tab Synchronization | `07-two-tab-sync.spec.ts` | ✅ Authored | localStorage, BroadcastChannel |
| 8 | Successful Save | `08-successful-save.spec.ts` | ✅ Authored | Save flow, loading state, duplicate handling |
| 9 | Duplicate Save | `09-duplicate-save.spec.ts` | ✅ Authored | Warning, no duplicate entry, save-unsave-save |
| 10 | Application Mutation | `10-application-mutation.spec.ts` | ✅ Authored | Submit, dashboard sync, validation, drafts |
| 11 | Dashboard Refresh | `11-dashboard-refresh.spec.ts` | ✅ Authored | Manual, auto on focus, skeletons, expanded state |
| 12 | Saved Page Retrieval | `12-saved-page.spec.ts` | ✅ Authored | List, filter, sort, pagination, unsave |
| 13 | **Compare Page Retrieval** | `13-compare-page.spec.ts` | ✅ **NEW** | Side-by-side, empty state, remove |
| 14 | **Records Beyond 100** | `14-records-beyond-100.spec.ts` | ✅ **NEW** | Pagination, filter preservation, bulk load |
| 15 | **Detail-Page Consistency** | `15-detail-consistency.spec.ts` | ✅ **NEW** | Card↔detail data match, expanded fields, verification |
| 16 | **Failed Network Requests** | `16-failed-network.spec.ts` | ✅ **NEW** | List, detail, save, dashboard, compare errors |
| 17 | **Retry Behavior** | `17-retry-behavior.spec.ts` | ✅ **NEW** | Retry buttons, exponential backoff, mutation retry |
| 18 | **Stale Cache Invalidation** | `18-stale-cache.spec.ts` | ✅ **NEW** | Focus, visibility, cross-tab, online, dashboard→list |
| 19 | **Authentication & Logout** | `19-auth-logout.spec.ts` | ✅ **NEW** | Redirects, login flow, logout cleanup, session persist, 401 |
| 20 | **Rejected Untrusted-Origin** | `20-untrusted-origin.spec.ts` | ✅ **NEW** | Origin check, CSRF, same-origin success |

**Total:** 20 scenarios authored (12 V13 + 8 V14 new)

---

## Required `data-testid` Attributes (Missing from Components)

The following test IDs are referenced in the spec files but **do not exist** in the current component code. They must be added before tests can pass.

### HomePage.jsx / ScholarshipList.jsx / ScholarshipCard.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `scholarship-list` | ScholarshipList | Root section |
| `scholarship-card` | ScholarshipCard | Article wrapper |
| `scholarship-id` | ScholarshipCard | `data-scholarship-id` attribute |
| `save-button` | ScholarshipActions | Save button |
| `compare-button` | ScholarshipActions | Compare button |
| `details-button` | ScholarshipCard | Details button |
| `card-country` | ScholarshipCard | Country display |
| `card-funding` | ScholarshipCard | Funding badge |
| `card-deadline` | ScholarshipCard | Deadline display |
| `saved-indicator` | ScholarshipCard | Saved state indicator |
| `refresh-button` | HomePage | Refresh control |
| `offline-indicator` | Layout/Global | Offline banner |
| `offline-banner` | Layout/Global | Offline banner (alt) |
| `save-success-toast` | Global | Toast notification |
| `already-saved-toast` | Global | Toast notification |
| `duplicate-save-warning` | Global | Toast notification |
| `save-error-toast` | Global | Toast notification |
| `network-error` | ScholarshipList | Error state |
| `retry-button` | ScholarshipList | Retry control |

### ScholarshipDetailsPage.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `detail-title` | ScholarshipDetailsPage | Hero title |
| `detail-country` | ScholarshipDetailsPage | Hero meta |
| `detail-funding` | ScholarshipDetailsPage | Hero badge |
| `detail-description` | ScholarshipDetailsPage | Description block |
| `detail-eligibility` | ScholarshipDetailsPage | Eligibility block |
| `detail-requirements` | ScholarshipDetailsPage | Requirements block |
| `detail-documents` | ScholarshipDetailsPage | Documents block |
| `detail-official-links` | ScholarshipDetailsPage | Official sources block |
| `detail-verification` | ScholarshipDetailsPage | Verification record block |
| `detail-verification-status` | ScholarshipDetailsPage | Verification pill |
| `detail-deadline` | ScholarshipDetailsPage | Sticky summary deadline |
| `detail-error` | ScholarshipDetailsPage | Error state |
| `detail-retry-button` | ScholarshipDetailsPage | Retry button |

### DashboardPage.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `dashboard` | DashboardPage | Root |
| `dashboard-loading` | DashboardPage | Skeleton |
| `dashboard-signed-out` | DashboardPage | Unauthenticated state |
| `dashboard-error` | DashboardPage | Error state |
| `dashboard-retry` | DashboardPage | Retry button |
| `dashboard-refresh` | DashboardPage | Refresh button |
| `skeleton-loader` | DashboardPage | Loading skeletons |
| `expand-applications` | DashboardPage | Expand button |
| `applications-expanded` | DashboardPage | Expanded section |
| `applications-section` | DashboardPage | Applications list |
| `saved-section` | DashboardPage | Saved list |
| `recommendations-section` | DashboardPage | Matches list |
| `save-scholarship-button` | DashboardPage | Save from matches |

### SavedScholarshipsPage.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `saved-scholarships` | SavedScholarshipsPage | Root |
| `saved-scholarship-card` | ScholarshipCard (in Saved) | Card wrapper |
| `category-filter` | SavedScholarshipsPage | Filter select |
| `sort-select` | SavedScholarshipsPage | Sort select |
| `pagination-info` | SavedScholarshipsPage | Pagination display |
| `next-page` | SavedScholarshipsPage | Next button |
| `unsave-button` | ScholarshipActions | Unsave button |

### ComparePage.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `compare-page` | ComparePage | Root |
| `compare-empty` | ComparePage | Empty state |
| `comparison-table` | ComparePage | Table wrapper |
| `remove-compare` | ComparePage | Remove button |

### ScholarshipsPage.jsx (Directory)
| Test ID | Component | Location |
|---------|-----------|----------|
| `scholarship-list` | ScholarshipList | Root (reused) |
| `country-filter` | ScholarshipList | Country select |
| `next-page` | ScholarshipList | Pagination next |
| `pagination-info` | ScholarshipList | Page display |

### ApplicationsPage.jsx
| Test ID | Component | Location |
|---------|-----------|----------|
| `applications-loading` | ApplicationsPage | Skeleton |
| `applications-signed-out` | ApplicationsPage | Unauthenticated |
| `applications-error` | ApplicationsPage | Error state |
| `applications-empty` | ApplicationsPage | Empty state |

### Application Form
| Test ID | Component | Location |
|---------|-----------|----------|
| `application-form` | ApplicationsPage/Workspace | Form root |
| `full-name-input` | ApplicationWorkspace | Input |
| `email-input` | ApplicationWorkspace | Input |
| `statement-input` | ApplicationWorkspace | Textarea |
| `submit-application` | ApplicationWorkspace | Submit button |
| `application-success` | ApplicationWorkspace | Success message |
| `validation-error` | ApplicationWorkspace | Error display |
| `save-draft` | ApplicationWorkspace | Draft button |
| `application-error` | ApplicationWorkspace | Error state |

### Auth / Login
| Test ID | Component | Location |
|---------|-----------|----------|
| `login-form` | LoginPage | Form root |
| `email-input` | LoginPage | Email input |
| `password-input` | LoginPage | Password input |
| `login-submit` | LoginPage | Submit button |
| `logout-button` | Layout/Header | Logout button |

---

## Test Data Requirements

| Scenario | Required Test Data |
|----------|-------------------|
| 1, 2, 3, 4, 5, 6, 7, 14, 15, 16, 17, 18 | ≥ 12 scholarships in directory (1 page) |
| 14 | ≥ 25 scholarships (3 pages @ 12/page) |
| 8, 9, 10, 11, 12, 13, 19, 20 | Authenticated user with save/compare/apply permissions |
| 6, 18 | Network interception capability (Playwright `page.route`) |
| 7, 18 | Multiple pages in same context (Playwright `context.newPage()`) |
| 20 | Ability to spoof `Origin` header on fetch |

---

## Reconciliation: V13 → V14

| V13 Scenario | V14 Status | Notes |
|--------------|------------|-------|
| 1. First Page Load | ✅ Retained | Expanded to cover all entry routes |
| 2. Directory Refresh | ✅ Retained | Added pull-to-refresh, scroll preservation |
| 3. 45-Second Polling | ✅ Retained | Added visibility pause/resume verification |
| 4. Browser Focus | ✅ Retained | Added background activity pause/restore |
| 5. Visibility Changes | ✅ Retained | Added pagehide/pageshow state persistence |
| 6. Offline/Online Recovery | ✅ Retained | Added mutation queue + sync verification |
| 7. Two-Tab Synchronization | ✅ Retained | Added localStorage + BroadcastChannel tests |
| 8. Successful Save | ✅ Retained | Added loading state, duplicate handling |
| 9. Duplicate Save | ✅ Retained | Added warning, no-duplicate, save-unsave-save |
| 10. Application Mutation | ✅ Retained | Added dashboard sync, validation, drafts |
| 11. Dashboard Refresh | ✅ Retained | Added auto-refresh, skeletons, expanded state |
| 12. Saved Page Retrieval | ✅ Retained | Added filter, sort, pagination, unsave |
| — | **13. Compare Page Retrieval** | **NEW** — Side-by-side, empty, remove |
| — | **14. Records Beyond 100** | **NEW** — Pagination, filter preservation, bulk |
| — | **15. Detail-Page Consistency** | **NEW** — Card↔detail data integrity |
| — | **16. Failed Network Requests** | **NEW** — Error states across all pages |
| — | **17. Retry Behavior** | **NEW** — Retry buttons, backoff, mutation retry |
| — | **18. Stale Cache Invalidation** | **NEW** — Focus, visibility, cross-tab, online |
| — | **19. Authentication & Logout** | **NEW** — Full auth flow, session, 401 handling |
| — | **20. Rejected Untrusted-Origin** | **NEW** — Origin check, CSRF, same-origin pass |

---

## Execution Instructions (Once Playwright Installed)

```bash
cd frontend
npm install -D @playwright/test
npx playwright install
npm run dev &  # Start Vite dev server on :5173
npx playwright test --reporter=line
# Or full HTML report:
npx playwright test --reporter=html
# View report:
npx playwright show-report playwright-report
```

---

## Expected Results Format (Per Scenario)

Each test run should record:

| Field | Example |
|-------|---------|
| Scenario ID | `03-polling` |
| Browser | `Chromium 130.0` |
| Environment | `Windows 11, Node 22, Vite 8` |
| Setup | `page.goto('/'), waitForSelector('[data-testid="scholarship-list"]')` |
| Action | `waitForTimeout(46000)` |
| Expected | `Card count ≥ initial count` |
| Actual | `PASS / FAIL` |
| Screenshots | `playwright-report/.../test-3.png` |
| Trace | `playwright-report/.../trace.zip` |
| Pass/Fail | `PASS` |
| Reproducibility | `Deterministic` |

---

## Blockers & Risks

| Blocker | Impact | Resolution |
|---------|--------|------------|
| Playwright not installed | **Cannot run any browser tests** | Run `npm install -D @playwright/test && npx playwright install` |
| Missing `data-testid` attributes | **All tests will fail selectors** | Add attributes listed in "Required data-testid Attributes" section |
| No test backend / API mocking | Tests hit real API (flaky) | Configure MSW or Playwright API mocking in `playwright.config.ts` |
| No authenticated test user | Auth tests (8,9,10,11,12,13,19,20) cannot run | Seed test user or mock auth in `page.route` |
| Vite dev server not auto-started in CI | `webServer` config expects `npm run dev` | Ensure `webServer.reuseExistingServer: true` locally |

---

## Conclusion

**All 20 browser acceptance scenarios have been authored** as Playwright spec files in `frontend/e2e/`. The test infrastructure is configured correctly in `playwright.config.ts` with multi-browser, multi-device support, tracing, screenshots, and JSON/HTML reporting.

**Critical path to green:**
1. Install Playwright (`npm install -D @playwright/test && npx playwright install`)
2. Add missing `data-testid` attributes to React components (see table above)
3. Provide test backend or API mocking
4. Seed authenticated test user
5. Execute `npx playwright test`

Until Playwright is installed and the test IDs are added, the acceptance status remains **RUNTIME_HARNESS_BLOCKED**.

---

*Report generated by AGENT 7 — Browser Acceptance & End-to-End QA*