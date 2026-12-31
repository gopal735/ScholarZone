# Supabase RLS Security Investigation — 2026-12-31

- **Repo:** `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- **Status:** READ-ONLY INVESTIGATION + DESIGN — **no SQL applied, no cloud changes, no RLS activated, no migration created, no commit**
- **Subject:** a candidate Supabase project reported to have **31 `public` tables with RLS disabled on all of them**. The project is **NOT confirmed to be Production** and was not queried in this session.
- **Scope:** establish what the repository says about table inventory, access paths, and Supabase exposure; classify tables; sketch least-privilege RLS options; list what still needs a human/DBA check.

> **Bottom line:** Repository evidence shows **no browser-to-Supabase data path**. The application is a Vercel-hosted Vite SPA that calls a FastAPI `/api` service, which connects **directly to PostgreSQL** with SQLAlchemy/psycopg. Auth is app-managed (`users` + opaque `user_sessions` cookie), not Supabase Auth. So `RLS disabled` is **not exploitable through the ScholarZone application as tracked in this repo**. The unresolved risk is **Supabase-specific**: if that project's PostgREST/Data API is live with `anon`/`authenticated` grants on `public`, then all 31 tables could be directly readable/writable with the project's anon key. That state is **not verifiable from the repo** and requires read-only confirmation.

---

## 1. Evidence base and limits

### 1.1 What was inspected (repo-only)

| Area | Evidence |
|---|---|
| Frontend dependencies / API usage | `frontend/package.json`; `frontend/.env.example`; `frontend/src/services/*.js`; `vercel.json` |
| Backend DB connection | `backend/app/core/config.py:72-85`; `backend/app/database.py:56-71`; `backend/app/database_readonly.py` |
| Auth model | `backend/app/models.py:674-721`; `backend/app/core/student_auth.py` |
| Tracked schema / tables | `backend/app/models.py` (29 model tables), `backend/app/models_supervisor.py` (9), `backend/app/database.py` + `backend/app/image_audit.py` (runtime-created tables), `backend/migrations/*.sql`, `backend/schema_manifest.json`, `backend/app/supervisor_ddl.py` |
| Prior inventories | `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`; `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md`; `docs/operations/production/DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md` |
| Supabase references | Repo-wide search for `supabase`, `@supabase`, `SUPABASE_*`, `createClient`, storage/realtime usage |

### 1.2 What was NOT done

- No SQL was run against Supabase, Neon, or any database.
- No Supabase project ref/URL, API key, database password, or env value was read or printed.
- No candidate-project identity check (Production vs. legacy), no live `information_schema` inventory, no ACL/grant query, no PostgREST probe, no Storage/Realtime check.
- The 31-table list below is **reconstructed from tracked schema + the 2026-12-29 Neon inventory**, not read from the candidate Supabase project.
- Supabase platform default behaviours are **not** treated as repo evidence; they are listed as assumptions to verify.

---

## 2. Architecture and access map (repo evidence)

```
Browser (Vite SPA, Vercel)
   │  same-origin /api/*  (or VITE_API_BASE_URL)
   ▼
FastAPI service (Vercel "backend" service, entrypoint api.index:app)
   │  SQLAlchemy 2.x + psycopg (v3), direct PostgreSQL connection
   │  SCHOLARZONE_DATABASE_URL (required in production)
   ▼
PostgreSQL (current production target per prior inventory: Neon, not Supabase)
```

1. **Frontend never talks to a database or Supabase.** `frontend/package.json` contains only React/Vite/test dependencies — no `@supabase/supabase-js` or any DB driver. Every data service builds its URL from `VITE_API_BASE_URL || '/api'` (e.g. `frontend/src/services/scholarshipService.js:1`, `dashboardService.js:16`, `authService.js:35`, `mentorService.js:23`). `frontend/.env.example` exposes only `VITE_API_BASE_URL`.
2. **CI actively forbids DB/Supabase env vars in frontend source.** `.github/workflows/zero-paid-guard.yml:174` greps `frontend/src` for `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_KEY`, `postgresql://`, etc. and fails if found.
3. **Vercel routes `/api/*` to the FastAPI service.** `vercel.json` defines a `backend` FastAPI service and rewrites `/api/(.*)` to it; the frontend is a separate Vite service.
4. **Backend connects directly to Postgres.** `backend/app/core/config.py:72-85` requires `SCHOLARZONE_DATABASE_URL` in production and rejects SQLite. `backend/app/database.py:56-71` rewrites `postgresql://` to `postgresql+psycopg://` and creates the SQLAlchemy engine. No Supabase client library or Supabase connection abstraction exists.
5. **Auth is app-owned, not Supabase Auth.** Passwords are PBKDF2 hashes in `users.password_hash`; login issues an opaque random token stored hashed in `user_sessions.token_hash` and sent as an httpOnly cookie (`backend/app/models.py:674-721`, `backend/app/core/student_auth.py`). There is no `auth.users` linkage and no JWT `sub` → `users.id` mapping.
6. **Production deployment was verified as Neon, not Supabase**, in the prior read-only verification (`PRODUCTION_READONLY_VERIFICATION_2026-12-29.md:56-69`) and the privilege package (`DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md:348-357`). No `SUPABASE_URL`/`SUPABASE_KEY` runtime configuration exists in this repo.
7. **Repo-wide Supabase search** found only the CI guard string, a docs sentence, and provider-hostname filtering in legacy insertion scripts. No Supabase project config, storage/realtime usage, or client code.

### 2.1 Direct PostgreSQL connection and RLS

A direct PostgreSQL connection is **not itself a bypass**. Per PostgreSQL semantics:

- The **table owner** bypasses RLS unless `ALTER TABLE ... FORCE ROW LEVEL SECURITY` is set.
- A role with the **`BYPASSRLS`** attribute (including superusers and Supabase's `service_role`) bypasses RLS.
- Any other role is subject to enabled policies.

Repo evidence that the runtime behaves as an owner/privileged role: `backend/app/image_audit.py:230-233` states "The application connects as the table owner on Neon, and a PostgreSQL owner cannot have its own privileges revoked". The same audit design relies on triggers because grants do not constrain the owner.

**Consequence:** enabling RLS with **no policies** is normally invisible to an owner-connected backend, but would hard-fail a backend running as a non-owner role without `BYPASSRLS`. `FORCE ROW LEVEL SECURITY` would break an owner-connected backend unless explicit policies for that role exist. This must be verified for the candidate Supabase project before any enablement.

---

## 3. Table inventory (reconstructed)

### 3.1 How the 31-table list was reconstructed

Tracked SQLAlchemy models contain **38 tables** (`backend/app/models.py`: 29; `backend/app/models_supervisor.py`: 9).

The prior 2026-12-29 Neon inventory recorded:

- 6 feature tables absent: `study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_supervisor_applicability` (`PRODUCTION_READONLY_VERIFICATION_2026-12-29.md:69`).
- `scholarship_evidence` and archive/evidence relations absent (`docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md:99`).

`38 − 6 − 1 = 31`, which matches the reported "31 public tables".

**So the most likely 31-table set is the 31 model tables below.** This is a reasoned reconstruction, not an enumeration of the candidate project. Additional tracked tables (31 + 10 = 41 total) are listed separately in §3.3 because they may or may not exist in that project and could change the count.

### 3.2 Likely 31 tables in the candidate project

| # | Table | Model / source | Repo access path | Sensitivity if exposed |
|---:|---|---|---|---|
| 1 | `scholarships` | `models.py:17` | Backend ORM (catalogue APIs, maintenance jobs, FKs) | Low–Medium (public catalogue; some internal fields) |
| 2 | `scholarship_verification_history` | `models.py:185` | Backend ORM (verification/retention) | Low–Medium |
| 3 | `scholarship_reviews` | `models.py:205` | Backend ORM (review workflow) | Medium |
| 4 | `scholarship_fetch_attempts` | `models.py:230` | Backend ORM (fetcher/health) | Medium (URLs, error text) |
| 5 | `approved_sources` | `models.py:253` | Backend ORM (source validation) | Low |
| 6 | `source_health` | `models.py:271` | Backend ORM (source health) | Low |
| 7 | `knowledge_nodes` | `models.py:308` | Backend ORM (research/knowledge services) | Low–Medium |
| 8 | `knowledge_edges` | `models.py:330` | Backend ORM (research/knowledge services) | Low |
| 9 | `scholarship_snapshots` | `models.py:356` | Backend ORM (snapshots/retention) | Medium |
| 10 | `discovery_candidates` | `models.py:380` | Backend ORM (discovery pipeline) | Low–Medium |
| 11 | `image_reviews` | `models.py:414` | Backend ORM (image review) | Low–Medium |
| 12 | `scholarship_restore_records` | `models.py:439` | Backend ORM (restore/retention) | Low–Medium |
| 13 | `maintenance_cursors` | `models.py:480` | Backend ORM (scheduler) | Low |
| 14 | `maintenance_runs` | `models.py:513` | Backend ORM (scheduler/logs) | Low–Medium |
| 15 | `maintenance_slots` | `models.py:591` | Backend ORM (scheduler) | Low |
| 16 | `content_fingerprints` | `models.py:641` | Backend ORM (content dedupe) | Low |
| 17 | `users` | `models.py:684` | Backend auth routers (ORM) | **High** — `email`, `password_hash` |
| 18 | `user_sessions` | `models.py:709` | Backend auth/session dependency (ORM) | **High** — `token_hash`, `user_id` |
| 19 | `student_profiles` | `models.py:734` | Backend profile/match services (ORM) | **High** — profile `payload` |
| 20 | `saved_scholarships` | `models.py:753` | Backend dashboard/saved endpoints (ORM) | **High** — `user_id` + shortlist |
| 21 | `application_records` | `models.py:802` | Backend application workspace (ORM) | **High** — free-text `notes`, application history |
| 22 | `application_checklist_items` | `models.py:859` | Backend application workspace (ORM) | Medium–High — per-application progress |
| 23 | `deleted_closed_scholarships` | `models.py:898` | Backend importer/tombstone (ORM) | Low |
| 24 | `purge_execution_ledger` | `models.py:918` | Backend purge workflow/ledger | Low–Medium (operational audit) |
| 25 | `scholarship_supervisor_coverage` | `models_supervisor.py:59` | Backend supervisor services (ORM) | Low |
| 26 | `professor_profiles` | `models_supervisor.py:102` | Backend supervisor services (ORM) | Medium (professional contact data) |
| 27 | `scholarship_professor_links` | `models_supervisor.py:162` | Backend supervisor services (ORM) | Low–Medium |
| 28 | `supervisor_source_evidence` | `models_supervisor.py:210` | Backend supervisor services (ORM) | Medium (source evidence) |
| 29 | `professor_availability` | `models_supervisor.py:249` | Backend supervisor services (ORM) | Medium |
| 30 | `contact_templates` | `models_supervisor.py:280` | Backend outreach services (ORM) | Low–Medium (email template text) |
| 31 | `professor_outreach_records` | `models_supervisor.py:314` | Backend outreach workflow (ORM) | **High** — outreach notes/emails |

### 3.3 Additional tracked tables not in the reconstructed 31

These are in tracked schema/code but the prior inventory says they were absent, or they are created outside the model set. Confirm presence with a live read-only inventory.

| Table | Source | Why not counted | Sensitivity |
|---|---|---|---|
| `scholarship_evidence` | `models.py:951`; `backend/migrations/20261124_scholarship_evidence.sql` | Prior inventory reports relation absent (`PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md:99`) | Medium (official evidence excerpts) |
| `study_plans` | `models.py:1001` | Reported missing in prior inventory | **High** (student goal/plan) |
| `study_plan_tasks` | `models.py:1021` | Reported missing | Medium–High (student tasks) |
| `mentor_conversations` | `models.py:1051` | Reported missing | **High** |
| `mentor_messages` | `models.py:1071` | Reported missing | **High** — message `content`, `discovery_payload` |
| `official_contacts` | `models_supervisor.py:367` | Reported missing | Medium–High (institutional contacts) |
| `scholarship_supervisor_applicability` | `models_supervisor.py:410` | Reported missing | Low–Medium |
| `scholarship_image_audit` | `backend/app/image_audit.py:59` | Runtime-created at startup (`database.py:727`, `1562`); not a model; "separately managed" in `schema_manifest.json:2168-2178` | Medium (forensic audit values; no credentials per code) |
| `scholarship_image_audit_context` | `backend/app/image_audit.py:60` | Runtime-created at startup; single writer-label row | Low |
| `scholarship_evidence_archive` | `backend/migrations/20261124_scholarship_evidence_archive.sql`; `models.py:991-995` | Historical/legacy, not used by runtime; presence unknown | Medium |

> **Count caveat:** if `scholarship_image_audit` / `_context` exist in the candidate, the 31 count must be reconciled with a live `information_schema.tables` query before designing per-table changes.

---

## 4. Per-table classification

Classification codes requested:

- **Server-only** — repository shows access only from the backend, with no browser/anon path.
- **Potentially client-exposed** — repository shows (or the project's active configuration would create) a direct client path.
- **Needs human confirmation** — cannot be decided from repository evidence.

| Table (all 31 from §3.2) | Application-code classification | Supabase-candidate classification | Recommended RLS posture (not applied) |
|---|---|---|---|
| `scholarships` | Server-only | Needs human confirmation | Default-deny; optional narrow read-only view only if a direct-read requirement is approved |
| `scholarship_verification_history`, `scholarship_reviews`, `scholarship_fetch_attempts`, `scholarship_snapshots`, `scholarship_restore_records`, `discovery_candidates`, `image_reviews` | Server-only | Needs human confirmation | Default-deny; no client policies |
| `approved_sources`, `source_health`, `knowledge_nodes`, `knowledge_edges`, `content_fingerprints`, `deleted_closed_scholarships` | Server-only | Needs human confirmation | Default-deny; no client policies |
| `maintenance_cursors`, `maintenance_runs`, `maintenance_slots` | Server-only | Needs human confirmation | Default-deny; no client policies |
| `purge_execution_ledger` | Server-only | Needs human confirmation | Default-deny; no client policies |
| `contact_templates`, `professor_profiles`, `professor_availability`, `scholarship_professor_links`, `supervisor_source_evidence`, `scholarship_supervisor_coverage` | Server-only | Needs human confirmation | Default-deny; no client policies |
| `professor_outreach_records` | Server-only | Needs human confirmation | Default-deny; no client policies (outreach data is sensitive) |
| `users`, `user_sessions` | Server-only | Needs human confirmation | Default-deny; **never** grant client access to credential/session tables |
| `student_profiles`, `saved_scholarships`, `application_records`, `application_checklist_items` | Server-only | Needs human confirmation | Default-deny; if a future client path is approved, owner-scoped policy requires a new auth mapping (see §7.3) |

**Result:** repository evidence establishes **0 client-exposed tables** and **0 confirmed server-only-from-Supabase tables**. Every table is server-only from the application's perspective and needs human confirmation of the candidate project's PostgREST/anon/authenticated configuration. No per-table permissive policy is justified by current evidence.

Additional tracked tables (§3.3) follow the same rule if present. The sensitive ones (`study_plans`, `study_plan_tasks`, `mentor_conversations`, `mentor_messages`, `official_contacts`, `scholarship_evidence`) must never receive permissive `anon`/`authenticated` policies.

---

## 5. Exploitability assessment

### 5.1 Through the tracked application: not demonstrated

- No frontend code imports Supabase or a database driver; all browser data flows go through the FastAPI `/api`.
- No Supabase env values are allowed in frontend source (CI guard).
- The API server connects over a direct Postgres connection; RLS is not the access-control layer for that connection (owner/`BYPASSRLS` semantics apply).
- App-level authorization is enforced in FastAPI (session cookie → `user_sessions` → `users`), not by RLS.
- No Supabase keys are present in repo configuration.

Therefore, **if the project is truly unused/legacy, RLS-disabled on its 31 tables is a latent misconfiguration, not an exploited path through ScholarZone.**

### 5.2 Through Supabase's own data API: potentially severe, unconfirmed

A Supabase project typically exposes the `public` schema through PostgREST at `/rest/v1/<table>` and uses `anon` / `authenticated` roles whose keys are intended to reach clients. **If** that Data API is enabled **and** those roles hold table privileges on `public`, then with RLS disabled:

- `anon` could `SELECT`, `INSERT`, `UPDATE`, `DELETE` tables its grants allow (Supabase's default setup typically grants table privileges to `anon`/`authenticated`, but this repo contains no evidence one way or the other).
- `TRUNCATE` and sequence use are **not** constrained by RLS — only by grants.
- The anon key is not a secret in Supabase's model; anyone who has it can call the API.

This is the scenario the owner should assume is possible until the read-only checks in §8 are done. It is **not confirmed**.

### 5.3 Assumptions

| Assumption | Status |
|---|---|
| Candidate Supabase project is not current Production | Not confirmed; prior docs say Neon is current production, but this project may still be live |
| Candidate is a stale/legacy copy | Not confirmed |
| Data API/PostgREST is reachable from the internet | Not confirmed |
| `anon` / `authenticated` hold grants on `public` tables | Not confirmed |
| API keys are still active and were not rotated | Not confirmed |
| Backend direct role is table owner or has `BYPASSRLS` | Confirmed for Neon runtime by code comment; not verified for candidate |

---

## 6. Supabase-specific concerns (repo evidence vs. required check)

| Concern | Repository finding | Required verification (read-only) |
|---|---|---|
| **PostgREST exposure** | No `supabase/` config, no Supabase client, no PostgREST config in repo. Exposure state of the candidate project is unknown. | Check Dashboard/API settings and `SELECT current_setting('pgrst.db_schemas', true)` if available; confirm whether `/rest/v1/<table>` responds. |
| **`anon` / `authenticated` grants** | No tracked SQL grants anything to Supabase roles. `backend/scripts/init_gate2_test_db.py` grants to a test role only. | Query `information_schema.role_table_grants` and `information_schema.usage_privileges` for `anon`, `authenticated`, `PUBLIC`. |
| **Service-role key** | Not used in repo. | Confirm no live key is embedded in any client bundle, CI secret, or deployment env; rotate if legacy. Remember `service_role` bypasses RLS. |
| **Storage / Realtime** | No Storage or Realtime usage found. | Check Supabase Storage buckets and Realtime publications; disable if unused. RLS on tables does not secure Storage buckets. |
| **Security-definer functions** | One tracked `SECURITY DEFINER` routine: `scholarzone_record_image_mutation()` (`backend/app/image_audit.py:136-165`) — a trigger function with `SET search_path = public`, installed at startup on `scholarships`. `scholarzone_image_mutation_guard()` is not definer. `protect_scholarship_evidence_archive()` is a trigger function (not definer). | Enumerate `pg_proc` for `prosecdef = true`, check owner, `proacl`, and `EXECUTE` grants. Trigger functions are not directly callable, but confirm no other definer routines exist. |
| **Views** | No `CREATE VIEW` in tracked app SQL. | Enumerate `information_schema.views` / `pg_views` in `public`. |
| **Default grants** | No tracked `ALTER DEFAULT PRIVILEGES ... anon/authenticated`. Supabase's own defaults are not repo evidence. | Query `pg_default_acl`; check schema `USAGE`/`CREATE` grants for `anon`/`authenticated`/`PUBLIC`. |
| **RLS state / owner** | No `CREATE POLICY` or `ENABLE ROW LEVEL SECURITY` in tracked SQL; RLS is not part of this app's schema design. | Query `pg_class.relrowsecurity`, `relforcerowsecurity`, `relowner`, and `pg_policies`. |
| **Sequences / TRUNCATE** | RLS does not restrict them. | Revoke sequence privileges and `TRUNCATE` from client roles; verify `has_sequence_privilege`. |
| **Direct Postgres bypass** | App uses SQLAlchemy/psycopg direct connection (`database.py:56-71`); owner bypass is relied upon (`image_audit.py:230-233`). | Confirm connection role, table ownership, and `rolbypassrls` for the candidate before enabling anything. |

---

## 7. Policy design options

> **All SQL below is illustrative and clearly NOT APPLIED. No migration file was created. Do not run these without owner/DBA approval, a confirmed target (not Production), and a backup.**

### 7.1 Recommended option for every table: default-deny, owner/service-role-only

Because no client exposure exists in the app, the least-privilege posture is:

1. Revoke `USAGE` on schema `public` (or at minimum all table/sequence privileges) from `anon`, `authenticated`, and `PUBLIC`.
2. Enable RLS on each server-only table with **no permissive policies** for `anon`/`authenticated`. Non-owner client roles then get zero rows / policy violations.
3. Keep the backend on its direct connection as the table owner (or a dedicated role with `BYPASSRLS` only if necessary). Do **not** apply `FORCE ROW LEVEL SECURITY` unless the backend role is given explicit owner policies or `BYPASSRLS`.
4. Disable PostgREST exposure and Storage/Realtime if unused.

```sql
-- NOT APPLIED — illustrative default-deny template (one table per block)
ALTER TABLE public.<table_name> ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.<table_name> FROM anon, authenticated, PUBLIC;
-- No CREATE POLICY for anon/authenticated => no client access.

-- Optional hardening for sequences backing the table:
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated, PUBLIC;

-- Do NOT do this blindly: it subjects the owner/backend connection to RLS.
-- ALTER TABLE public.<table_name> FORCE ROW LEVEL SECURITY;
```

### 7.2 If a direct public read of the catalogue is intentionally wanted

Only `scholarships` is plausibly public data. Even then, the application already serves it via `/api`, so this is not needed today. If approved, expose a **narrow view** rather than the full table (the table is wide and contains internal fields).

```sql
-- NOT APPLIED — illustrative, only for an approved public catalogue requirement
CREATE POLICY scholarships_public_read
  ON public.scholarships
  FOR SELECT
  TO anon, authenticated
  USING (true);
```

### 7.3 User-scoped policy sketch — currently not implementable

The app's only auth is the opaque cookie/session table; there is no Supabase JWT and `users` has no `auth.uid()` mapping. An `auth.uid()` policy would therefore match nothing unless an application change adds a mapping. **Do not apply client policies for user tables today.** If a future Supabase client path is explicitly approved, the pattern would be:

```sql
-- NOT APPLIED / NOT USABLE WITH CURRENT AUTH
-- Requires a new, reviewed mapping between a Supabase JWT subject and public.users.id,
-- plus a SECURITY DEFINER helper with a fixed search_path.
-- Example shape only:
CREATE POLICY saved_scholarships_owner_select
  ON public.saved_scholarships
  FOR SELECT
  TO authenticated
  USING (user_id = public.scholarzone_current_user_id());

CREATE POLICY saved_scholarships_owner_insert
  ON public.saved_scholarships
  FOR INSERT
  TO authenticated
  WITH CHECK (user_id = public.scholarzone_current_user_id());
```

A similar owner-scoped `USING`/`WITH CHECK` pattern would be needed for `student_profiles`, `application_records`, `application_checklist_items` (via parent `application_records.user_id`), `study_plans`, `study_plan_tasks` (via `study_plans.user_id`), `mentor_conversations`, and `mentor_messages` (via `conversation_id`/`user_id`). These are **conditional future designs**, not current requirements.

### 7.4 Tables where no permissive policy should ever be created for clients

`users`, `user_sessions`, `student_profiles`, `application_records`, `application_checklist_items`, `saved_scholarships`, `mentor_conversations`, `mentor_messages`, `study_plans`, `study_plan_tasks`, `professor_outreach_records`, `professor_profiles`, `professor_availability`, `official_contacts`, `supervisor_source_evidence`, `contact_templates`.

For these, `anon`/`authenticated` should have `SELECT`/`INSERT`/`UPDATE`/`DELETE` revoked entirely; RLS default-deny is an additional layer, not a substitute for grants.

---

## 8. Rollout and verification plan (owner/DBA — not executed)

### Phase 0 — Identify and scope (read-only)

- Confirm whether the candidate Supabase project is Production, staging, or a legacy copy (project ref, region, owner, last activity). **Do not assume.**
- Confirm which table set actually exists (31 or 31 + extras). Use a read-only connection and record results.

```sql
-- Read-only inventory (NOT APPLIED — SELECT only)
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
ORDER BY table_name;

SELECT c.relname,
       c.relrowsecurity,
       c.relforcerowsecurity,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r','p')
ORDER BY c.relname;

SELECT table_name, grantee,
       string_agg(privilege_type, ', ' ORDER BY privilege_type) AS privileges
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND grantee IN ('anon','authenticated','PUBLIC','service_role')
GROUP BY table_name, grantee
ORDER BY table_name, grantee;

SELECT schemaname, tablename, policyname, roles, cmd, qual, with_check
FROM pg_policies WHERE schemaname = 'public';
```

- Verify Data API exposure and key status through the Supabase Dashboard/API (not repo evidence): PostgREST enabled?, `public` in exposed schemas?, `anon` key active?, Storage buckets?, Realtime publications?
- Check `pg_default_acl`, `pg_proc` (SECURITY DEFINER), `information_schema.views`, sequences, and role attributes for `anon`/`authenticated`/`service_role`.
- Confirm the backend/DB role ownership and whether it has `BYPASSRLS`.

### Phase 1 — Decide

- **Preferred if legacy:** retire/rotate the Supabase project (rotate DB password and API keys, pause/delete project). No RLS change needed; do not keep it as a shadow/fallback database.
- **If retained:** proceed with Phase 2 only after owner/DBA sign-off and a verified backup/snapshot.

### Phase 2 — Apply default-deny (only after approval, NOT Production unless explicitly approved)

- In a single reviewed transaction per group: revoke grants from `anon`/`authenticated`/`PUBLIC`; enable RLS with no permissive policies for server-only tables.
- Do not use `FORCE ROW LEVEL SECURITY` until the backend role's bypass behaviour is confirmed.
- Do not create policies for user tables without an auth-mapping design (§7.3).

### Phase 3 — Verify

- Re-run the Phase 0 queries: expected RLS `true` for enabled tables; zero `anon`/`authenticated` policies unless approved; `anon` role sees no rows / gets permission errors via REST.
- Backend smoke tests against the retained project (only if it is used by a backend): health endpoint plus an authenticated `GET` of a catalogue endpoint and a user-scoped endpoint.
- Confirm `TRUNCATE` and sequence use are denied for client roles.
- Confirm the anon key no longer yields table data.

### Rollback

- RLS enablement is reversible: `ALTER TABLE ... DISABLE ROW LEVEL SECURITY;` (per table).
- Re-grant only the specific privileges that were removed, after confirming the need; do not restore broad `anon` grants.
- If the project is retired, rollback is not applicable.

---

## 9. Open questions and blockers

1. **Is the candidate Supabase project Production, staging, or legacy?** Repo evidence says current production is Neon; the candidate project is not identified in this repo.
2. **What are the exact 31 tables?** This document reconstructs them; live enumeration is required. In particular, are `scholarship_image_audit` and `scholarship_image_audit_context` present?
3. **Is the Supabase Data API (PostgREST) enabled, and is `public` an exposed schema?**
4. **Do `anon` / `authenticated` have table privileges on `public`?** (Default grants cannot be confirmed from repo.)
5. **Are any Supabase API keys still active or exposed?** Rotate if yes. `service_role` bypasses RLS.
6. **Is Storage or Realtime in use?** No repo evidence; check separately.
7. **Are there views, SECURITY DEFINER functions, triggers, or default privileges not tracked in the repo?** Only one definer routine exists in tracked code (`scholarzone_record_image_mutation`), but live catalogs must be enumerated.
8. **What role does the backend/direct connection use, and does it own the tables / have `BYPASSRLS`?** Required before enabling RLS or `FORCE`.
9. **Has the Supabase project had migrations applied beyond the reconstructed schema** (e.g. 2026-12-29 reconciliation tables)? This changes the table set.
10. **Ownership/approval:** any enablement requires an owner/DBA decision and change record; this investigation performed none.

---

## 10. References

- `frontend/package.json`, `frontend/.env.example`, `vercel.json`
- `.github/workflows/zero-paid-guard.yml:174`
- `backend/app/core/config.py:72-85`, `backend/app/database.py:56-71`, `backend/app/database.py:727`, `1562`
- `backend/app/models.py`, `backend/app/models_supervisor.py`, `backend/app/image_audit.py:59-60,136-165,230-242`
- `backend/migrations/20261229_schema_reconciliation_production.sql` and other `backend/migrations/*.sql`
- `backend/schema_manifest.json:2168-2178`
- `docs/operations/production/PRODUCTION_READONLY_VERIFICATION_2026-12-29.md:56-69`
- `docs/PRODUCTION_REMAINING_TASKS_EVIDENCE_2026-12-29.md:99-118,141-146`
- `docs/operations/production/DB_PRIVILEGE_DECISION_PACKAGE_2026-12-30.md:344-357`
- `backend/scripts/remediate_readonly_role.sql` (Neon read-only role remediation, unrelated to Supabase RLS)

### Safety statement

No production or candidate database was contacted. No SQL was executed. No Supabase project, key, role, or policy was modified. No migration file was created. No RLS was enabled. No commit was made.
