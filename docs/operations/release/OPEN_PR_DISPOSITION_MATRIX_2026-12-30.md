# Open PR Disposition Matrix (2026-12-30)

**Scope:** Local, read-only disposition record for the 43 open PRs audited on 2026-12-30. No GitHub PR, branch, label, or other remote state was modified. No close, merge, or reopen action was performed or is implied.

**Repo / workspace:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
**Release PR (governance anchor):** #133 `release/v17-final-production-readiness` -> `master` — https://github.com/gopal735/ScholarZone/pull/133 (draft; not merged)
**Open PR count (audit evidence):** 43
**Open PR count (read-only re-check, 2026-12-30):** 43 — numbers `1, 3, 4, 6, 21, 25, 26, 28, 29, 31, 42, 57, 79, 81, 82, 83, 84, 88, 91, 92, 96, 97, 106, 108, 110, 112, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133`

**Authority:** ALL close/merge/archive decisions are **owner-only**. The dispositions below are recommendations from the audit; nothing in this document is an automatic close or merge instruction.

## 1. PR #133 governance status

| Field | Observation |
|---|---|
| State | Draft; not merged |
| Human reviews | 0 |
| Unresolved review threads | 0 |
| CI | Green (per audit evidence) |
| PR body SHA references | Stale / inconsistent relative to the current head; body must be refreshed with verified head SHA and CI evidence before human review |
| Open PRs in repo at audit time | 43 |
| Role | Governance anchor / release line; not a close candidate |

## 2. Disposition matrix (all 43 open PRs)

### 2.1 Summary

| Disposition | Count | PRs |
|---|---:|---|
| SUPERSEDED / CLOSE CANDIDATE | 17 | #118, #129, #128, #127, #117, #42, #25, #29, #31, #88, #96, #97, #119, #120, #121, #123, #124 |
| MERGE-LATER / NEEDS-CAREFUL-CANONICALIZATION | 3 | #126, #122, #132 |
| NEEDS-PATCH-CHERRY-PICK | 5 | #106, #110, #112, #131, #132 |
| UNCLEAR / OWNER DECISION | 4 | #130, #79, #108, #125 |
| STALE ARCHIVE CANDIDATES | 14 | #1, #3, #4, #6, #21, #26, #28, #57, #81, #82, #83, #84, #91, #92 |
| GOVERNANCE ANCHOR (release PR) | 1 | #133 |

**Uniqueness note:** #132 is listed under both MERGE-LATER and NEEDS-PATCH-CHERRY-PICK (see section 2.4); it is one PR, not two. #108 and #125 were not classified in the prior audit evidence; they are included here because they are part of the 43 open PRs (read-only metadata re-check only, no disposition inferred).

### 2.2 SUPERSEDED / CLOSE CANDIDATE (owner decision required)

| PR | Finding / Evidence | Disposition |
|---|---|---|
| #118 | 100% contained in #133 | Superseded — close candidate (owner-only) |
| #129 | 99% contained in #133 | Superseded — close candidate (owner-only) |
| #128 | 93% contained in #133 | Superseded — close candidate (owner-only) |
| #127 | 87% contained in #133 | Superseded — close candidate (owner-only) |
| #117 | 78% contained in #133 | Superseded — close candidate (owner-only) |
| #42 | 98% contained in #133 | Superseded — close candidate (owner-only) |
| #25 | Already in master | Superseded — close candidate (owner-only) |
| #29 | Already in master | Superseded — close candidate (owner-only) |
| #31 | Already in master | Superseded — close candidate (owner-only) |
| #88 | Already in master | Superseded — close candidate (owner-only) |
| #96 | Already in master | Superseded — close candidate (owner-only) |
| #97 | Already in master | Superseded — close candidate (owner-only) |
| #119 | Identical head duplicate | Superseded — close candidate (owner-only) |
| #120 | Identical head duplicate | Superseded — close candidate (owner-only) |
| #121 | Identical head duplicate | Superseded — close candidate (owner-only) |
| #123 | Identical head duplicate | Superseded — close candidate (owner-only) |
| #124 | Identical head duplicate | Superseded — close candidate (owner-only) |

### 2.3 MERGE-LATER / NEEDS-CAREFUL-CANONICALIZATION (owner decision required)

| PR | Finding / Evidence | Disposition |
|---|---|---|
| #126 | Canonical supervisor follow-up | Merge later only after canonicalization review (owner-only) |
| #122 | Potential canonical purge/supervisor superset | Merge later only after careful canonicalization review (owner-only) |
| #132 | Tombstone/evidence registry; also possible follow-up; overlaps with NEEDS-PATCH-CHERRY-PICK | Merge later only after canonical review (owner-only) |

### 2.4 NEEDS-PATCH-CHERRY-PICK (owner decision required)

| PR | Finding / Evidence | Disposition |
|---|---|---|
| #106 | Needs patch / cherry-pick | Patch/cherry-pick candidate (owner-only) |
| #110 | Needs patch / cherry-pick | Patch/cherry-pick candidate (owner-only) |
| #112 | Needs patch / cherry-pick | Patch/cherry-pick candidate (owner-only) |
| #131 | Needs patch / cherry-pick | Patch/cherry-pick candidate (owner-only) |
| #132 | Also listed under MERGE-LATER (tombstone/evidence registry; possible follow-up) | Patch/cherry-pick or merge-later follow-up (owner-only) |

### 2.5 UNCLEAR / OWNER DECISION

| PR | Finding / Evidence | Disposition |
|---|---|---|
| #130 | Journey decommission vs superseded | Unclear — owner decision required |
| #79 | Owner decision | Unclear — owner decision required |
| #108 | Not classified in prior audit evidence. Read-only metadata (2026-12-30): open, non-draft, `ai-mentor-discovery-routing-remediation` -> `master`, updated 2026-11-22. | Unclear — owner triage required (no new finding inferred) |
| #125 | Not classified in prior audit evidence. Read-only metadata (2026-12-30): open, non-draft, `supervisor-engineering-foundation` -> `master`, updated 2026-12-03. | Unclear — owner triage required (no new finding inferred) |

### 2.6 STALE ARCHIVE CANDIDATES (owner decision required)

| PR | Disposition |
|---|---|
| #1 | Stale archive candidate (owner-only) |
| #3 | Stale archive candidate (owner-only) |
| #4 | Stale archive candidate (owner-only) |
| #6 | Stale archive candidate (owner-only) |
| #21 | Stale archive candidate (owner-only) |
| #26 | Stale archive candidate (owner-only) |
| #28 | Stale archive candidate (owner-only) |
| #57 | Stale archive candidate (owner-only) |
| #81 | Stale archive candidate (owner-only) |
| #82 | Stale archive candidate (owner-only) |
| #83 | Stale archive candidate (owner-only) |
| #84 | Stale archive candidate (owner-only) |
| #91 | Stale archive candidate (owner-only) |
| #92 | Stale archive candidate (owner-only) |

### 2.7 GOVERNANCE ANCHOR

| PR | Finding / Evidence | Disposition |
|---|---|---|
| #133 | Draft release PR; CI green; 0 human reviews; 0 unresolved threads; stale/inconsistent PR body SHA references | Keep open; owner human review before any merge (owner-only) |

## 3. Recommended cleanup order (owner-executed; recommendations only)

1. **PR #133 human review first.** Refresh the PR body with the verified current head SHA and CI evidence; re-check CI on the current head; confirm review threads remain resolved; keep the draft state until the owner explicitly approves.
2. **Close superseded / already-in-master PRs** after owner spot-check: #118, #129, #128, #127, #117, #42 (superseded in #133); #25, #29, #31, #88, #96, #97 (already in master); #119, #120, #121, #123, #124 (identical head duplicates).
3. **Archive stale candidates**: #1, #3, #4, #6, #21, #26, #28, #57, #81, #82, #83, #84, #91, #92.
4. **Owner triage of unclear items**: #130, #79, #108, #125.
5. **Canonicalization / merge-later**: #126, #122, #132 (careful canonical review).
6. **Patch/cherry-pick**: #106, #110, #112, #131, #132 (follow-up where #132 is handled as a canonical merge-later item instead).

## 4. Human-review checklist for PR #133

- [ ] Current head SHA confirmed and matches PR `headRefOid` (local = origin).
- [ ] PR body refreshed: all SHA references consistent with the current head; stale/old evidence references removed or annotated.
- [ ] CI status confirmed green on the current head (not only an earlier SHA).
- [ ] Draft state and mergeability/conflict state confirmed.
- [ ] Diff vs `master` reviewed for scope, secrets, and unintended files.
- [ ] Human reviewer assigned; review comments/unresolved threads confirmed at 0 at review time.
- [ ] Explicit owner approval recorded before un-drafting or merging.
- [ ] No cleanup of other PRs is performed unless the owner has approved each close/merge/archive decision.

## 5. Authority statement

**All close, merge, archive, and label decisions are owner-only.** This document is a local evidence record produced from a read-only audit. No PR was closed, merged, reopened, relabeled, or otherwise modified on GitHub; no branch was changed; no commit or push was performed; and no remote state was altered in producing this document.
