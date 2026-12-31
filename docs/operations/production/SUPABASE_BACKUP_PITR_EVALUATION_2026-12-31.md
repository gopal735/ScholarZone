# Supabase Backup and PITR Evaluation — 2026-12-31

**Status: BLOCKED — actual Production provider is UNVERIFIED; candidate Supabase project is REJECTED**

## Summary

- The actual Production database provider and connection are currently **UNVERIFIED**. No provider is asserted as the Production runtime database.
- Candidate Supabase project `laibgazweqtbwfvgster` is **REJECTED** as the Production runtime database. The live Production API returns **333 scholarship rows**, while the candidate contains **0 rows** (and 31 tables). It is therefore not the database behind the live application.
- The candidate project's plan and enabled features are unknown, so Supabase backup and PITR coverage for that project is **unverified**.

## Provider handling if a Supabase PostgreSQL project is later confirmed

- Use `DATABASE_PROVIDER=postgres` and the generic PostgreSQL identity. Do not use Neon-specific secrets or `NEON_API_KEY`.
- Gate 4 is already provider-neutral and remains fail-closed for `postgres`: `get_pitr_status` returns `UNVERIFIED`.
- The production workflow no longer wires `NEON_API_KEY`.

## Documented Supabase backup and PITR facts

| Plan | Automatic backups | PITR |
|---|---|---|
| Free | None | None |
| Pro | Daily backups, 7-day retention | Paid add-on; 7-day retention option |
| Team | Daily backups, 14-day retention | Paid add-on; 14-day retention option |
| Enterprise | Daily backups, up to 30-day retention | Paid add-on; 28-day retention option |

PITR is a paid add-on available on Pro, Team, and Enterprise plans with 7-, 14-, or 28-day retention options respectively. Because the candidate project's plan and features are unknown, Supabase backup/PITR is not verified.

## Required Gate 4 evidence for the confirmed provider

Before Gate 4 can pass, the confirmed Production provider must have:

1. An isolated restore target.
2. An encrypted `pg_dump` plus a pinned GPG fingerprint.
3. Durable storage with independent checksum verification.
4. Restore validation against the isolated target.
5. Authoritative provider-native PITR/backup evidence.

**Gate 4 remains blocked until this evidence exists.**

## Actions taken

No SQL or production actions were taken.
