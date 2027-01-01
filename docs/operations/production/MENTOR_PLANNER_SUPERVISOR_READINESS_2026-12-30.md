# Mentor / Study Planner / Supervisor Readiness (Work Order A6)

- Date: 2026-12-30
- Scope: local engineering verification for AI Mentor, Study Planner, Supervisor discovery, and detached-history schema.
- Repository: `C:\Users\GopaL\Desktop\Projects folder\ScholarZone-v17-final-release`
- Status: **ENGINEERING DEFECT FIXED IN THIS RELEASE. LOCAL VERIFICATION ONLY. Production schema tables are still missing and no production verification was performed.**
- `ProfessorProfile.entity_type` defect (section 3, gap 1) is fixed in this release across the model, PostgreSQL/SQLite DDL, reconciliation migrations, startup upgrade, schema manifest, and tests. Production verification still requires the reconciliation migration to be applied after owner-gated backup/restore and deployment; the fix is not evidence about production.
- No production DB access, migration apply, deploy, role change, backup/restore, cleanup, or purge was executed. No production deploy or backup workflow was run.

## 1. Explicit production status

Prior owner-approved read-only inventory (`PRODUCTION_READONLY_VERIFICATION_2026-12-29.md`) recorded that the production database is missing:

- Mentor: `mentor_conversations`, `mentor_messages`
- Study Planner: `study_plans`, `study_plan_tasks`
- Supervisor: `official_contacts`, `scholarship_supervisor_applicability`

Existing supervisor tables (`professor_profiles`, `scholarship_professor_links`, `supervisor_source_evidence`, `scholarship_supervisor_coverage`, `professor_outreach_records`) had 0 rows; `contact_templates` had 3 rows.

D-012 orphaned-history schema (`saved_scholarships` / `application_records` / `professor_outreach_records` nullable `scholarship_id`, partial active unique index) is also not applied in production.

**Production verification of these features has NOT been performed and cannot be considered ready until the reconciliation migration is applied and verified.**

## 2. Verified local engineering coverage

### AI Mentor

| Area | Implementation reference | Tests / evidence |
|---|---|---|
| Conversation/message persistence, ownership, ordering, request throttling | `backend/app/models.py:1050-1116`, `backend/app/services/mentor/conversation_service.py`, `backend/app/routers/mentor_conversations.py` | `test_mentor_conversations_integration.py`, `test_mentor_restoration.py` (ownership, listing, message access) |
| `discovery_payload` snapshot persistence and public redaction | `mentor_conversations.py::_discovery_to_snapshot_payload`, `_public_discovery_payload`; `models.py` JSON/JSONB `discovery_payload` | `test_mentor_restoration.py::test_structured_restoration_messages_strip_snapshot_and_discovery_pages_restore`, `::test_historical_discovery_unavailable_for_legacy_or_malformed_payloads` |
| SSE, replay, fallback, citations | `backend/app/routers/mentor_conversations.py::stream_msg`, `backend/app/sse.py` | `test_mentor_sse.py` (6 tests), `test_mentor_conversations_integration.py` (streaming provider integration) |
| Retry / attempt isolation / cancel | `conversation_service.py::claim_retry_attempt`, `complete_assistant_message`, `fail_assistant_message`, `cancel_assistant_message`; retry endpoint in router | `test_mentor_conversations_integration.py`, `test_mentor_sse.py` |
| Grounded catalogue discovery + public visibility | `backend/app/services/mentor/discovery.py`, `repositories/scholarships.py::public_visibility_conditions` | `test_mentor_discovery.py` (6 tests) |
| Intent/normalization guards | `services/mentor/intents.py`, `guards.py` | `test_mentor_intent_regression.py`, `test_mentor_normalization.py`, `test_mentor.py` |
| PG round-trip path (CI) | `.github/workflows/ci.yml` job `mentor-roundtrip-postgresql` (PG 16/18) | `test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip` (skipped locally: `psql not on PATH`) |

### Study Planner

| Area | Implementation reference | Tests / evidence |
|---|---|---|
| Wire schemas (`extra=forbid`, bounded task count, version required) | `backend/app/schemas_study_planner.py` | `test_study_planner.py` |
| Persistence, soft delete, optimistic concurrency, task completion/reopen | `backend/app/services/study_planner/service.py` | `test_study_planner.py` |
| Cross-user isolation, auth requirement | `services/study_planner/service.py` (`user_id` scoping), `routers/study_planner.py` | `test_study_planner.py::test_cross_user_isolation`, `::test_unauthenticated_returns_401` |
| Runtime schema readiness fail-closed (tables + required columns -> 503) | `backend/app/study_planner_readiness.py` | `test_study_planner_readiness.py` (10 tests) |
| Permanent deletion detachment from scholarships (PG) | `tests/test_study_planner_deletion_postgresql.py`; wired in CI `closed-deletion-postgresql` (expects 4 passed, 0 skipped) | Not run locally (requires disposable PG) |

### Supervisor discovery

| Area | Implementation reference | Tests / evidence |
|---|---|---|
| Feature tables, DDL parity (PostgreSQL + SQLite), migration + schema manifest coverage | `backend/app/models_supervisor.py`, `backend/app/supervisor_ddl.py`, `backend/migrate_schema.py`, `backend/schema_manifest.json` | `test_supervisor_applicability_ddl.py` (3 tests) |
| Source evidence, verified-only publication, official contact status filtering | `services/supervisor_public.py`, `services/supervisor_status.py`, `models_supervisor.py` | `test_supervisor_discovery.py` (public listing, unverified hidden, stale hidden, verified contact appears, source/evidence provenance) |
| Outreach lifecycle, contact status transitions, ownership, idempotency | `services/supervisor_email.py`, `routers/outreach.py`, `models_supervisor.py` | `test_supervisor_outreach.py` (76 tests) |
| Personhood / borrowed-role evidence / persistence boundary | `services/supervisor_person.py`, `supervisor_gating.py` | `test_supervisor_borrowed_role_evidence.py`, `test_supervisor_inline_role_evidence.py`, `test_supervisor_personhood_gate.py`, `test_supervisor_person_policy.py`, `test_supervisor_persistence_boundary.py` |
| OPEN / UPCOMING global lifecycle filtering | `services/supervisor_public.py::global_supervisor_search` (`lifecycle` filter), `routers/supervisors_global.py::search_supervisors` | **Fixed in this release** (`entity_type` column + tests) — see section 3, gap 1 |

### Detached-history schema

| Area | Implementation reference | Tests / evidence |
|---|---|---|
| Nullable `scholarship_id` + snapshot fields on applications, saved shortlist, outreach records | `backend/app/models.py` (`ApplicationRecord`, `SavedScholarship`), `backend/app/models_supervisor.py::ProfessorOutreachRecord` | `test_detached_history_schema.py` (2 tests) |
| Multiple NULL detached outreach rows allowed | full unique constraint semantics (NULL-distinct) | `test_outreach_detached_history.py` (PostgreSQL test; CI `outreach-detached-history-postgresql` PG 16/18) |

## 3. Gaps found and resolution status

1. **RESOLVED in this release: `ProfessorProfile.entity_type` missing ORM column (was a pre-production blocker).**
   Previously `backend/app/services/supervisor_public.py` filtered on `ProfessorProfile.entity_type == "REAL_PERSON_FACULTY"` while `entity_type` was absent from `ProfessorProfile` and the schema, causing `AttributeError: type object 'ProfessorProfile' has no attribute 'entity_type'` on the global supervisor search path.
   Fix delivered in this release:
   - Model: `ProfessorProfile.entity_type` (`VARCHAR(32)`, non-null, default `REAL_PERSON_FACULTY`) in `backend/app/models_supervisor.py`.
   - DDL: `entity_type` added to `professor_profiles` in `backend/app/supervisor_ddl.py` for both PostgreSQL and SQLite.
   - Migrations: additive `ADD COLUMN IF NOT EXISTS` in `backend/migrations/20261229_schema_reconciliation_production.sql` and the SQLite counterpart `backend/migrations/20261229_schema_reconciliation_production_sqlite.sql`.
   - Startup upgrade: PostgreSQL and SQLite startup paths add `entity_type` idempotently in `backend/app/database.py`.
   - Manifest: `entity_type` declared in `backend/schema_manifest.json`.
   - Tests: `backend/tests/test_supervisor_applicability_ddl.py`, `backend/tests/test_schema_reconciliation_migration.py`, and `backend/tests/test_supervisor_discovery.py::test_professor_profile_entity_type_filters_global_supervisor_search` (16 passed on the targeted 2026-12-30 re-run).
   **Production status:** production verification of global supervisor search remains pending until the reconciliation migration is applied and the release is deployed.

2. **No local PostgreSQL run in this session.**
   `test_mentor_restoration.py::test_disposable_postgres_mentor_discovery_payload_round_trip` was skipped (`psql not on PATH`); `TEST_POSTGRESQL_URL` was not configured locally. `test_study_planner_deletion_postgresql.py` and `test_outreach_detached_history.py` PostgreSQL tests likewise require a disposable `TEST_POSTGRESQL_URL` and were not executed locally.

3. **Legacy/malformed discovery snapshots and detached history are covered for SQLite; production must still be verified post-migration** (section 5).

## 4. Local test results (2026-12-30)

All commands used `backend/.venv` Python 3.13.1 / pytest 8.4.2 with `PYTHONPATH=backend`.

| Test files | Outcome |
|---|---|
| `tests/test_mentor_conversations_integration.py`, `test_mentor_restoration.py`, `test_mentor_sse.py`, `test_mentor_discovery.py` | **17 passed, 1 skipped** (PG test skipped: `psql not on PATH`) |
| `tests/test_study_planner.py`, `test_study_planner_readiness.py` | **16 passed** (1 warning) |
| `tests/test_detached_history_schema.py`, `test_supervisor_applicability_ddl.py` | **5 passed** |
| `tests/test_supervisor_discovery.py`, `test_supervisor_persistence_boundary.py` | **96 passed** |
| `tests/test_supervisor_outreach.py` | **76 passed** (46 existing Starlette deprecation warnings) |
| `tests/test_rag_retrieval.py` | **16 passed** |
| Paid-dependency guards (`-k no_paid_dependency` across `test_final_hardening.py`, `test_autonomous_maintenance.py`) | **2 passed** |
| `tests/test_final_hardening.py::no_paid_dependency` + `tests/test_autonomous_maintenance.py::no_paid_dependency` | **2 passed** |
| Targeted `entity_type` fix re-run: `test_supervisor_applicability_ddl.py`, `test_schema_reconciliation_migration.py`, `test_readonly_role_remediation_artifact.py`, `test_supervisor_discovery.py::test_professor_profile_entity_type_filters_global_supervisor_search` | **16 passed** (1 warning) |

Totals: **210 passed, 1 skipped** for the A6-targeted suites (plus 18 passing checks for RAG + paid-dependency guards); **16 passed** on the targeted `entity_type` fix verification re-run.

## 5. What still requires production execution (after migration/deploy)

1. Apply and verify `backend/migrations/20261229_schema_reconciliation_production.sql` (owner-gated, after backup/restore evidence). Confirm presence of:
   - `mentor_conversations`, `mentor_messages` (+ `discovery_payload` column, `attempt_id`, indexes)
   - `study_plans`, `study_plan_tasks` (+ FK columns)
   - `official_contacts`, `scholarship_supervisor_applicability`
   - D-012 nullable `scholarship_id` + partial unique index `uq_saved_scholarships_user_scholarship_active`
2. Post-deploy read-only smoke checks:
   - `GET /api/mentor/readiness` -> `database: true`, `conversation_persistence: true` (and provider state reported honestly).
   - Authenticated Mentor conversation create/list/message/history/retry flow with an isolated test identity.
   - Authenticated Study Planner create/list/update/delete and task completion with an isolated test identity.
   - Supervisor public listing + global search (the `entity_type` schema fix ships with the reconciliation migration) and lifecycle OPEN/UPCOMING filter checks.
3. Capture PostgreSQL evidence from CI jobs (`mentor-roundtrip-postgresql`, `closed-deletion-postgresql` Study Planner block, `outreach-detached-history-postgresql`, `postgresql-migration-test`) on the release commit, and compare to the deployed revision.
4. Verify detached history remains readable after a closed scholarship becomes hidden (`scholarship_id NULL` + snapshot fields).

## 6. Isolated authenticated test identity (no production user data)

For any authenticated Mentor/Planner verification after deploy:

- Use a dedicated disposable identity created for verification (e.g. `a6-verify-<run-id>@example.invalid`), never a real student account or existing production user.
- Perform all Mentor/Planner CRUD only against that identity's records; delete/clean up only records created by that identity.
- Use the normal session login with the same-origin `Origin` header required by the CSRF guards.
- Never use `SCHOLARZONE_DATABASE_URL` for tests. PostgreSQL tests must use `TEST_POSTGRESQL_URL` (or `TEST_DATABASE_URL`) and pass `app.test_db_safety.validate_disposable_postgres_url` / `verify_disposable_db_identity`; destructive tests require `SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB=1` and the expected disposable port/marker.
- No mutating production smoke steps are part of this work order.

## 7. PostgreSQL persistence evidence: available vs missing

| Evidence | Status |
|---|---|
| CI workflows defined for PG 16/18: mentor `discovery_payload` round-trip, Study Planner deletion detachment (4 tests), outreach detached-history NULL uniqueness, schema compat, migration integration, deadline integration, backup/restore drill | Available in `.github/workflows/ci.yml` (required by `final-gate`) |
| Local disposable PostgreSQL execution of these suites | **Missing in this session** (no `TEST_POSTGRESQL_URL` / `psql` available locally) |
| Production post-migration table/column/index verification | **Missing — blocked** (production schema tables absent; migration not applied) |
| Production Mentor persistence / Planner CRUD / Supervisor search evidence | **Missing — blocked** |

## 8. Free-first / no-paid-vector contract verification

- `backend/app/services/mentor/provider.py` documents the provider seam as disabled by default; no provider credential is required and facts always come from deterministic canonical composition.
- `backend/app/services/ai_gateway/factory.py` enables only when `SCHOLARZONE_AI_PROVIDER_KEY` is explicitly set; otherwise `DisabledProvider` is used.
- `backend/app/services/rag/retrieval.py` explicitly states: retrieval-only, no persistent index, no embeddings, no vector search. Current retrieval is lexical/token ranking over the catalogue.
- `backend/requirements.txt` contains no `openai`, `anthropic`, `google-genai`, `replicate`, or `cohere` dependency, asserted by `test_final_hardening.py` / `test_autonomous_maintenance.py` (`2 passed` locally).
- `.github/workflows/zero-paid-guard.yml` rejects paid/vector dependencies in frontend/backend manifests (`pinecone-client`, `weaviate-client`, `qdrant-client`, `chromadb`, `langchain`, etc.).

No paid vector database, embedding service, or paid AI SDK is required by the verified Mentor, Planner, or Supervisor paths.
