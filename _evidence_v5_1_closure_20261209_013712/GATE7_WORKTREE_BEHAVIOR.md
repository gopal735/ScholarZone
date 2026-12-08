# Gate 7: Git Safety - Developer Worktree Behavior

## Overview

Gate 7 includes worktree isolation checks to distinguish between:
- **CI detached checkout** (ephemeral, no `.git` file)
- **Developer worktree** (has `.git` file pointing to main repo)
- **Main repository** (has `.git` directory)

## Expected Behavior in Developer Worktrees

When running in a Git worktree (created via `git worktree add` or Agent Manager):

### Worktree Detection (`check_worktree_isolation`)
- Returns `worktree_isolated = True` when `.git` is a **file** (not directory)
- Extracts worktree path from `.git` file content (`gitdir: /path/to/main/.git/worktrees/name`)
- This is **expected and correct** - developer worktrees ARE isolated environments

### Nested Repository Detection (`find_nested_repos`)
- Scans for `.git` directories/files recursively
- **Known issue**: In worktree setups, each worktree has a `.git` file
- This may report the worktree's own `.git` file as a "nested repository"
- **Expected**: The worktree's own `.git` file should be excluded from nested repo detection

## Current Behavior (as of 2026-12-09)

| Scenario | `worktree_isolated` | `nested_repos` | Gate 7 Status |
|----------|---------------------|----------------|---------------|
| CI (detached checkout) | False | [] | PASS |
| Main repo | False | [] | PASS |
| Developer worktree | True | [".git"] (false positive) | May WARN |

## Recommendations

1. **For CI/CD**: Gate 7 should pass cleanly in CI (detached checkout, no worktree)
2. **For Developer Worktrees**: 
   - `worktree_isolated = True` is correct and expected
   - `nested_repos` false positive for own `.git` file is known
   - Consider filtering out `.git` files that are worktree pointers
3. **For Production Dispatch**: Only run Gate 7 in CI environment, not in developer worktrees

## Workaround for Developer Worktrees

If Gate 7 must run in a developer worktree:
- The `worktree_isolated = True` result is **not a failure**
- The nested repo detection for the worktree's own `.git` file is a **known false positive**
- These should be documented and not block development workflows

## Fix Needed

Update `find_nested_repos` to exclude:
- `.git` files that are worktree pointers (contain `gitdir:`)
- The main repo's `.git` directory when running from a worktree

```python
def find_nested_repos(repo_root: Path) -> List[str]:
    nested = []
    for git_dir in repo_root.rglob(".git"):
        # Skip worktree .git files (they contain "gitdir: ")
        if git_dir.is_file():
            try:
                content = git_dir.read_text().strip()
                if content.startswith("gitdir:"):
                    continue  # This is a worktree pointer, not a nested repo
            except Exception:
                pass
        # Skip main repo's .git directory if we're in a worktree
        if git_dir.is_dir() and git_dir != repo_root / ".git":
            nested.append(str(git_dir.relative_to(repo_root)))
    return nested
```

---

**Documentation Version:** 1.0
**Date:** 2026-12-09
**Related:** TBR-012