# Production Connection Secret Mapping — 2026-12-31

**STATUS: PRODUCTION CONNECTION PATH NOT PROVEN**

This record corrects the earlier interpretation of the failed Production dry-run runs and records the verified GitHub environment/secret mapping as of 2026-12-31. No secret values are included.

## Verified mapping

| Location | Verified state | What it points to |
|---|---|---|
| Repository-level `SCHOLARZONE_DATABASE_URL` | Present | Historical Neon project (the same historical Neon endpoint used by prior diagnostics). **Not** a proven live Vercel Production database path. |
| GitHub `production` environment | No secrets now | Falls back to the repository-level Neon `SCHOLARZONE_DATABASE_URL`. |
| GitHub `production-readonly` environment | URL secret only; expected-identity secrets absent | Unverified URL; no `SCHOLARZONE_EXPECTED_DB_HOST` / `SCHOLARZONE_EXPECTED_DB_IDENTIFIER` to validate it. |
| Vercel Production database | Not readable | `DATABASE_URL` and `SCHOLARZONE_DATABASE_URL` are sensitive; host/provider identity is unverified. |

During the GitHub environment cleanup, the incorrect expected host/identifier/provider secrets and Neon-specific secrets were removed. `production` currently has no environment secrets; `production-readonly` retains only its URL secret.

## Failure evidence correction

The previous documentation described `127.0.0.1` as an invalid/placeholder **URL hostname**. That is not what the evidence shows:

- The failed dry-run jobs (`52924574473`, `52925050699`, `52930722659`) **did connect** to PostgreSQL.
- `127.0.0.1` came from PostgreSQL `SELECT inet_server_addr()` — the server-reported address on a **pooler connection** — not from the URL hostname.
- `SCHOLARZONE_EXPECTED_DB_HOST` resolved to the historical Neon endpoint IPs.
- The URL hostname remained masked/unverified in the available evidence. It must not be described as a confirmed `127.0.0.1` placeholder.

The identity verifier now treats a loopback `inet_server_addr()` as acceptable only when the connection URL host exactly matches `SCHOLARZONE_EXPECTED_DB_HOST` (case-insensitive, trailing dot normalized), and records `host_match_method=pooler_proxy_connection_host` with a warning. Any other mismatch still fails closed.

## Exact gap

There is currently **no proven GitHub secret path to the live Vercel Production database**. Repository-level secrets point to historical Neon, which the owner has stated is **not** current Production. `production` and `production-readonly` do not hold a verified Production URL plus matching identity secrets. The actual Production host/provider remains **UNVERIFIED**, and no Production dry-run or D-012 preflight has succeeded.

## Owner action

1. From the owner-controlled Vercel project/provider console, retrieve the actual Production database connection details and provider identity.
2. Configure the valid Production migration and read-only connection secrets, with matching `SCHOLARZONE_EXPECTED_DB_HOST` and `SCHOLARZONE_EXPECTED_DB_IDENTIFIER`, in the appropriate protected GitHub environment (`production` for migration or `production-readonly` for read-only verification) — never in an unprotected environment and never pasted into chat or committed to git.
3. Run the read-only Production dry-run and D-012 preflight only after the secret path is verified.
4. **Never accept the historical Neon project as current Production.** No Production migration, release promotion, or provider change is authorized by this document.
