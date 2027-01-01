# Task 4 — Real Production Backup & Restore Evidence (Template)

**Status:** NOT EXECUTED (template only). **NO PROD MUTATION / NO PURGE.**

## Metadata
- Date (UTC):
- Operator:
- Workflow: `.github/workflows/production-purge-preflight.yml` (gate4) / PR107 preflight (specify)
- Run URL/ID:
- Commit SHA/ref:
- Environment: `production-backup` (+ any RO env used)

## Safety
- [ ] Real production backup source used (not synthetic CI fixture).
- [ ] Restore target is isolated non-production; identity verified and redacted.
- [ ] No production DB mutation/purge performed.
- [ ] No secrets/DSNs/passwords/tokens/keys recorded.

## Required Evidence
| Item | Value (redacted) |
|---|---|
| Backup artifact ref/object key |  |
| SHA-256 checksum |  |
| GPG recipient |  |
| GPG fingerprint verified |  |
| Encryption verified |  |
| Restore target identity (non-prod) |  |
| `restore_test_passed` |  |
| Schema verification |  |
| Row/count verification |  |
| Target/scope verification |  |
| FK/migration/readiness verification |  |
| PITR status/source |  |
| Durable storage evidence |  |
| Retention note |  |

## Result
- Overall: PASS / BLOCKED / FAIL
- Notes:
- Owner action required:
