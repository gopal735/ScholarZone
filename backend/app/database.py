"""SQLAlchemy engine and session lifecycle utilities."""

import logging
import os
from collections.abc import Generator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, inspect, text, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from .core.config import get_settings
# Imported for its side effect: this registers the supervisor tables with
# Base.metadata so create_all creates them on a fresh database.
from . import models_supervisor  # noqa: F401
from .supervisor_ddl import REQUIRED_NEW_TABLES, create_table_statements, index_statements
from .image_audit import audit_trigger_is_installed, create_image_audit_schema

_PRODUCTION_DB_PATH = (Path(__file__).resolve().parents[2] / "scholarzone.db").as_posix()


def _enforce_test_isolation(database_url: str) -> None:
    """Prevent tests from accidentally connecting to the production SQLite database.

    When SCHOLARZONE_ENVIRONMENT=test, any attempt to use the production
    SQLite file (backend/scholarzone.db) is a fatal error. Tests MUST use
    an isolated database (temp file or in-memory).
    """
    settings = get_settings()
    if settings.environment != "test":
        return
    if database_url.startswith("sqlite"):
        normalized = database_url.replace("sqlite:///", "")
        if normalized.startswith("./"):
            normalized = normalized[2:]
        if Path(normalized).as_posix() == _PRODUCTION_DB_PATH:
            raise RuntimeError(
                "SAFETY VIOLATION: Tests must not use the production SQLite database. "
                "Set SCHOLARZONE_DATABASE_URL to a temp file or use sqlite:///:memory:."
            )


def _positive_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise RuntimeError(f"Invalid {name}={raw!r}: must be a positive integer.") from None
    if value <= 0:
        raise RuntimeError(f"Invalid {name}={raw!r}: must be a positive integer.")
    return value


def _uses_shared_transaction_pooler(database_url: str) -> bool:
    """Supabase's shared transaction pooler listens on port 6543.

    Shared transaction pooling does not support prepared statements, and each
    transaction may land on a different backend connection, so server-side
    session state and connection pools must not be reused across requests.
    Provider identity is deliberately not inferred from the hostname; the
    port alone selects this safe mode.
    """
    try:
        url = make_url(database_url)
    except Exception:
        return False
    return url.get_backend_name() == "postgresql" and url.port == 6543


def engine_for(database_url: str) -> Engine:
    """Build an engine for an arbitrary database URL, with the same
    normalisation the application uses.

    The repository standardised on psycopg (v3), and SQLAlchemy 2.0 resolves
    a bare `postgresql://` to the psycopg2 dialect - which is not
    installed. Every engine in this codebase is therefore built through
    this one function rather than by calling `create_engine` directly, so
    a tool that connects to a database it was handed (the restore
    verification in the backup tooling) resolves the same driver, applies
    the same timeout and TLS policy, and pools the same way as the
    application.
    """
    # SQLAlchemy 2.0 defaults postgresql:// to the psycopg2 driver.
    # The installed driver is psycopg (v3), so rewrite the URL scheme
    # to postgresql+psycopg:// when no explicit driver is specified.
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    if database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = 10
        database_url = _enforce_ssl_policy(database_url, get_settings().environment)
        root_cert = _system_root_cert(database_url, get_settings().environment)
        if root_cert:
            connect_args["sslrootcert"] = root_cert
    engine_kwargs: dict = {"connect_args": connect_args, "pool_pre_ping": True}
    if database_url.startswith("postgresql"):
        if _uses_shared_transaction_pooler(database_url):
            engine_kwargs["poolclass"] = NullPool
            connect_args["prepare_threshold"] = None
        else:
            engine_kwargs["pool_size"] = _positive_int_env(
                "SCHOLARZONE_DB_POOL_SIZE", 2
            )
            engine_kwargs["max_overflow"] = _positive_int_env(
                "SCHOLARZONE_DB_MAX_OVERFLOW", 1
            )
            engine_kwargs["pool_recycle"] = _positive_int_env(
                "SCHOLARZONE_DB_POOL_RECYCLE", 300
            )
            engine_kwargs["pool_timeout"] = 10
    return create_engine(database_url, **engine_kwargs)


@lru_cache
def get_engine() -> Engine:
    database_url = get_settings().database_url
    _enforce_test_isolation(database_url)
    return engine_for(database_url)


def _enforce_ssl_policy(database_url, environment):
    if not database_url.startswith("postgresql"):
        return database_url
    is_test = (environment or "").strip().lower() == "test"
    lower = database_url.lower()
    if lower.count("sslmode=") > 1:
        raise RuntimeError("SAFETY VIOLATION: multiple sslmode parameters in database URL.")
    if is_test:
        if "sslmode=" not in lower:
            database_url += ("&" if "?" in database_url else "?") + "sslmode=require"
        return database_url

    import re as _re
    if "sslmode=" not in lower:
        database_url += ("&" if "?" in database_url else "?") + "sslmode=verify-full"
        lower = database_url.lower()
    else:
        m = _re.search(r"sslmode=([^&]+)", lower)
        mode = (m.group(1) if m else "").strip()
        if mode in ("require", "disable", "prefer", "allow"):
            # Provider URLs often request encryption without verifying the
            # server identity. Upgrade them to strict hostname verification.
            database_url = _re.sub(
                r"(?i)([?&]sslmode=)[^&]*",
                r"\1verify-full",
                database_url,
                count=1,
            )
        elif mode not in ("verify-full", "verify-ca"):
            raise RuntimeError("SAFETY VIOLATION: unsupported production database sslmode: " + mode)

    return database_url


def _system_root_cert(database_url, environment):
    """Use a maintained CA bundle when production URLs omit sslrootcert.

    Serverless runtimes can lack libpq's default ~/.postgresql/root.crt and
    may not ship a complete OpenSSL system store. certifi provides a maintained
    public CA bundle. Explicit URL settings remain authoritative.
    """
    if not database_url.startswith("postgresql"):
        return None
    if (environment or "").strip().lower() == "test":
        return None
    lower = database_url.lower()
    if lower.count("sslrootcert=") > 1:
        raise RuntimeError("SAFETY VIOLATION: multiple sslrootcert parameters in database URL.")
    if "sslrootcert=" in lower:
        return None
    import certifi
    return certifi.where()


def _create_migration_engine(database_url: str) -> Engine:
    """
    Create a migration engine with explicit SQLite transaction behavior.
    
    SQLite's default implicit transaction only wraps DML; explicit BEGIN IMMEDIATE
    is required for DDL statements (ALTER TABLE, CREATE INDEX, etc.) to be
    rolled back on error. This creates a dedicated engine with isolation_level=None
    and an engine-specific event listener that emits BEGIN IMMEDIATE.
    
    For in-memory databases (:memory:), returns the standard engine because
    each connection to :memory: creates a separate database instance.
    """
    # Apply the same URL transformations as get_engine()
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
    
    if not database_url.startswith("sqlite"):
        # For PostgreSQL, use the standard engine configuration
        connect_args = {"connect_timeout": 10}
        database_url = _enforce_ssl_policy(database_url, get_settings().environment)
        root_cert = _system_root_cert(database_url, get_settings().environment)
        if root_cert:
            connect_args["sslrootcert"] = root_cert
        engine_kwargs: dict = {"connect_args": connect_args, "pool_pre_ping": True, "pool_timeout": 10}
        return create_engine(database_url, **engine_kwargs)
    
    # For in-memory SQLite, each connection is a separate database.
    # The migration engine must be the same as the main engine to share the database.
    if database_url in ("sqlite:///:memory:", "sqlite:///:memory:"):
        connect_args = {"check_same_thread": False}
        return create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
    
    connect_args = {"check_same_thread": False}
    engine_kwargs: dict = {"connect_args": connect_args, "pool_pre_ping": True, "isolation_level": None}
    
    engine = create_engine(database_url, **engine_kwargs)
    
    # Install engine-specific event listener to emit BEGIN IMMEDIATE
    # This is scoped to this engine only, avoiding conflicts with other connections
    @event.listens_for(engine, "begin")
    def _do_begin_immediate(conn):
        # Execute BEGIN IMMEDIATE to start a real transaction that supports DDL rollback
        # Use exec_driver_sql to bypass SQLAlchemy's transaction state
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    
    return engine


def _get_migration_engine() -> Engine:
    """
    Get an engine configured for migrations with explicit SQLite transaction behavior.
    
    SQLite's default implicit transaction only wraps DML; explicit BEGIN IMMEDIATE
    is required for DDL statements (ALTER TABLE, CREATE INDEX, etc.) to be
    rolled back on error. This creates a dedicated engine with isolation_level=None
    and an engine-specific event listener that emits BEGIN IMMEDIATE.
    
    For in-memory databases (:memory:), returns the standard engine because
    each connection to :memory: creates a separate database instance.
    """
    database_url = get_settings().database_url
    _enforce_test_isolation(database_url)
    return _create_migration_engine(database_url)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def init_database() -> None:
    # Importing here prevents metadata/model import cycles during app setup.
    from .models import Base

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    # ``maintenance_slots`` itself is a new table and therefore created by
    # create_all above. ``maintenance_runs`` already exists in every deployed
    # database, and create_all neither alters it nor creates indexes on a table
    # it did not create, so the new slot column and its index need explicit,
    # idempotent DDL.
    _upgrade_maintenance_slot_schema(engine)
    if engine.dialect.name == "sqlite":
        # For in-memory SQLite, each connection is a separate database.
        # Use the same engine for migrations to share the database.
        database_url = get_settings().database_url
        if database_url in ("sqlite:///:memory:", "sqlite:///:memory:"):
            migration_engine = engine
            _upgrade_sqlite_schema(migration_engine)
            _upgrade_saved_scholarships_schema(migration_engine)
        else:
            # Use migration engine with explicit transaction behavior for DDL rollback
            migration_engine = _get_migration_engine()
            try:
                _upgrade_sqlite_schema(migration_engine)
                _upgrade_saved_scholarships_schema(migration_engine)
            finally:
                migration_engine.dispose()
    elif engine.dialect.name == "postgresql":
        _upgrade_postgresql_schema(engine)
        _upgrade_application_outreach_nullable(engine)
        _upgrade_saved_scholarships_schema(engine)
        _validate_postgresql_schema(engine)


def _upgrade_maintenance_slot_schema(engine: Engine) -> None:
    """Add the logical-slot identity to the existing maintenance_runs table.

    ``maintenance_runs`` predates logical slots: it records executions, and a
    slot that came due and never ran leaves no row at all. The link back to the
    slot is therefore a new nullable column rather than a new table, so no
    historic row is invalidated and no backfill is required or wanted - a run
    with no slot simply predates the concept.

    Both statements are guarded and idempotent, so this runs on every startup
    and a second run is a no-op. Nothing here drops or recreates the table: an
    existing database keeps its rows.
    """
    inspector = inspect(engine)
    if not inspector.has_table("maintenance_runs"):
        return

    columns = {column["name"] for column in inspector.get_columns("maintenance_runs")}
    # SQLite has no ``ALTER TABLE ... ADD COLUMN IF NOT EXISTS``, so the guard is
    # the inspection on both dialects and the clause is belt-and-braces on
    # PostgreSQL, matching how the ``scholarships`` additions above are applied.
    add_if_absent = "ADD COLUMN IF NOT EXISTS" if engine.dialect.name == "postgresql" else "ADD COLUMN"

    # Two reasons a run exists, recorded beside the slot. The slot says which
    # schedule this belonged to; these say what caused it at all and how it
    # arrived. Both must be added by the same upgrade that adds the slot, or an
    # already-deployed database gains a column the model expects is present and
    # every read of the table fails.
    additive_columns = (
        ("slot_id", "VARCHAR(64)"),
        ("logical_source", "VARCHAR(32)"),
        ("transport_event", "VARCHAR(64)"),
    )

    with engine.begin() as connection:
        for name, ddl_type in additive_columns:
            if name in columns:
                continue
            connection.execute(
                text(f"ALTER TABLE maintenance_runs {add_if_absent} {name} {ddl_type}")
            )
        # create_all only emits the indexes of the tables it creates, so on an
        # already-deployed database this index would silently never appear.
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_maintenance_runs_slot_id "
                "ON maintenance_runs (slot_id)"
            )
        )


def _upgrade_postgresql_schema(engine: Engine) -> None:
    """Apply idempotent schema changes required by newer models on PostgreSQL.

    Uses PostgreSQL-specific DDL with IF NOT EXISTS guards so this is safe
    to run on every application startup without dropping tables or modifying
    existing data.
    """
    with engine.begin() as connection:
        # Supervisor discovery tables. create_all makes these on a fresh
        # database; these guarded statements are the idempotent path for one
        # that already exists. Sourced from app.supervisor_ddl so this file and
        # the production migration script cannot describe different schemas.
        for _statement in create_table_statements("postgresql"):
            connection.execute(text(_statement))
        connection.execute(text(
            "ALTER TABLE professor_profiles ADD COLUMN IF NOT EXISTS "
            "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
        ))
        for _statement in index_statements():
            connection.execute(text(_statement))

        columns = {column["name"] for column in inspect(connection).get_columns("scholarships")}
        additions = {
            # Backward-compatible URL slugs for legacy links. Added as a plain
            # nullable INTEGER; the canonical unique index is created below so
            # the object name matches migrate_schema.py / validation
            # (uq_scholarships_legacy_id) instead of an auto-named constraint.
            "legacy_id": "INTEGER",
            "image_url": "VARCHAR(2048)",
            "image_source_url": "VARCHAR(2048)",
            "image_source_type": "VARCHAR(32)",
            "image_kind": "VARCHAR(32)",
            "image_verified_at": "TIMESTAMPTZ",
            "image_alt_text": "VARCHAR(512)",
            "image_evaluation_status": "VARCHAR(32)",
            "image_evaluated_at": "TIMESTAMPTZ",
            # Archiving. NOT NULL with a default, so existing rows are
            # immediately, correctly un-archived rather than NULL, which would
            # make ``is_archived.is_(False)`` exclude the whole table.
            "is_archived": "BOOLEAN NOT NULL DEFAULT FALSE",
            "archived_at": "TIMESTAMPTZ",
            "archived_reason": "VARCHAR(120)",
            # Award economics, separated from the short ``funding`` label. See
            # the model for why a stipend must not read as full funding.
            "funding_amount": "NUMERIC(12, 2)",
            "funding_currency": "VARCHAR(8)",
            "funding_period": "VARCHAR(64)",
            # Tri-state, not a boolean: many programmes simply do not say.
            # A false here would be a claim the awarding body never made.
            "tuition_coverage": "BOOLEAN",
            "living_cost_coverage": "BOOLEAN",
            "travel_coverage": "BOOLEAN",
            # Tri-state: True = confirmed fully funded, False = confirmed not fully funded,
            # None = unknown/not confirmed. No default, so existing rows read as unknown.
            "fully_funded": "BOOLEAN",
            # Structured funding details per programme/track (JSON array)
            "funding_details": "JSON",
            # Structured detail, split by origin so published rules and derived
            # guidance are never stored as the same kind of fact.
            "official_details": "JSON",
            "applicant_utility": "JSON",
            "programme_verification": "JSON",
            # Automatic garbage collection of closed records. The candidate clock
            # is persisted because "held every condition continuously for the
            # grace period" is not derivable from any column already on the row.
            "auto_delete_candidate_since": "TIMESTAMPTZ",
            # Operator override, checked before every other condition.
            "deletion_protected": "BOOLEAN NOT NULL DEFAULT FALSE",
            # Academic eligibility - structured fields for departments, fields, programmes
            "departments": "JSON",
            "eligible_fields": "JSON",
            "eligible_programmes": "JSON",
            "academic_provenance": "JSON",
        }
        for name, definition in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE scholarships ADD COLUMN IF NOT EXISTS {name} {definition}"))

        # Canonical unique index for legacy_id. A previous inline UNIQUE
        # constraint was auto-named by PostgreSQL and left the validated
        # uq_scholarships_legacy_id object missing; create the canonical name
        # and then drop any redundant non-canonical unique constraint.
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id "
            "ON scholarships (legacy_id)"
        ))
        legacy_unique_constraints = connection.execute(text("""
            SELECT c.conname
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE t.relname = 'scholarships'
              AND n.nspname = current_schema()
              AND c.contype = 'u'
              AND c.conname <> 'uq_scholarships_legacy_id'
              AND (
                    SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                    FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
              ) = ARRAY['legacy_id']::text[]
        """)).scalars().all()
        for _constraint_name in legacy_unique_constraints:
            _safe_name = _constraint_name.replace('"', '""')
            connection.execute(text(
                f'ALTER TABLE scholarships DROP CONSTRAINT IF EXISTS "{_safe_name}"'
            ))

        # Migration: fully_funded column constraint change (NOT NULL DEFAULT FALSE -> nullable)
        # Only run if column exists with old constraint
        if "fully_funded" in columns:
            # Check if NOT NULL constraint exists
            has_not_null = connection.execute(text("""
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'scholarships' 
                AND column_name = 'fully_funded'
                AND is_nullable = 'NO'
            """)).scalar()
            if has_not_null:
                connection.execute(text("ALTER TABLE scholarships ALTER COLUMN fully_funded DROP NOT NULL"))
            
            # Check if DEFAULT exists
            has_default = connection.execute(text("""
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'scholarships' 
                AND column_name = 'fully_funded'
                AND column_default IS NOT NULL
            """)).scalar()
            if has_default:
                connection.execute(text("ALTER TABLE scholarships ALTER COLUMN fully_funded DROP DEFAULT"))

        # deadline_display was varchar(255), which is shorter than the deadline
        # wording some official pages publish. Seven researched programmes were
        # rejected outright because their deadline sentence did not fit, and the
        # only way to keep them was to drop the sentence. Widen the column
        # instead of the data. region is widened for the same reason: it holds a
        # list of eligible countries, not a single word.
        deadline_type = connection.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'scholarships' AND column_name = 'deadline_display'"
            )
        ).scalar()
        if deadline_type and deadline_type.lower() in ("character varying", "varchar"):
            connection.execute(
                text("ALTER TABLE scholarships ALTER COLUMN deadline_display TYPE TEXT")
            )
        region_type = connection.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'scholarships' AND column_name = 'region'"
            )
        ).scalar()
        if region_type and region_type.lower() in ("character varying", "varchar"):
            connection.execute(
                text("ALTER TABLE scholarships ALTER COLUMN region TYPE TEXT")
            )

        # create_all only creates indexes for a table it creates. On a database
        # that already has the table, a newly declared index is never applied,
        # so the archive filter would run unindexed against every public listing.
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_scholarships_is_archived "
            "ON scholarships (is_archived)"
        ))

        if not inspect(connection).has_table("image_reviews"):
            connection.execute(text("""
                CREATE TABLE IF NOT EXISTS image_reviews (
                    id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id),
                    image_url VARCHAR(2048) NOT NULL,
                    image_kind VARCHAR(32) NOT NULL,
                    source_page VARCHAR(2048),
                    source_type VARCHAR(32),
                    relevance_evidence TEXT,
                    licensing_status VARCHAR(32),
                    licensing_evidence TEXT,
                    confidence VARCHAR(32) NOT NULL,
                    reason_for_review VARCHAR(255),
                    decision VARCHAR(16) NOT NULL DEFAULT 'pending',
                    reviewed_by VARCHAR(120),
                    reviewed_at TIMESTAMPTZ,
                    reviewer_note TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """))

        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_scholarship_decision ON image_reviews (scholarship_id, decision)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_created_at ON image_reviews (created_at)"))

        # Study planner (Dream AI Mentor 2.0) tables. create_all makes these on a
        # fresh database; these guarded statements are the idempotent path for one
        # that already exists, so a production database gains them on startup.
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS study_plans (
                id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title VARCHAR(255) NOT NULL,
                goal TEXT,
                scholarship_id INTEGER REFERENCES scholarships(id),
                status VARCHAR(16) NOT NULL DEFAULT 'active',
                version INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_study_plans_user_updated ON study_plans (user_id, updated_at)"))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS study_plan_tasks (
                id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
                title VARCHAR(255) NOT NULL,
                description TEXT,
                priority VARCHAR(16) NOT NULL DEFAULT 'medium',
                due_date DATE,
                status VARCHAR(16) NOT NULL DEFAULT 'open',
                related_scholarship_id INTEGER REFERENCES scholarships(id),
                rationale TEXT,
                position INTEGER NOT NULL DEFAULT 0,
                version INTEGER NOT NULL DEFAULT 1,
                completed_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_study_plan_tasks_plan_position UNIQUE (plan_id, position)
            )
        """))
        connection.execute(text("ALTER TABLE study_plan_tasks ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_study_plan_tasks_plan_status ON study_plan_tasks (plan_id, status)"))
        # Normalize the legacy singular constraint name to the canonical
        # plural name used by models.py / supervisor_ddl.py.
        connection.execute(text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE t.relname = 'study_plan_tasks'
                      AND n.nspname = current_schema()
                      AND c.conname = 'uq_study_plan_task_plan_position'
                ) AND NOT EXISTS (
                    SELECT 1 FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE t.relname = 'study_plan_tasks'
                      AND n.nspname = current_schema()
                      AND c.conname = 'uq_study_plan_tasks_plan_position'
                ) THEN
                    ALTER TABLE study_plan_tasks
                        RENAME CONSTRAINT uq_study_plan_task_plan_position
                        TO uq_study_plan_tasks_plan_position;
                END IF;
            END $$;
        """))

        # Dream AI Mentor 2.0 conversation persistence tables.
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS mentor_conversations (
                id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title VARCHAR(255) NOT NULL DEFAULT 'New conversation',
                status VARCHAR(16) NOT NULL DEFAULT 'active',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_message_at TIMESTAMPTZ
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_conversations_user_updated ON mentor_conversations (user_id, updated_at)"))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS mentor_messages (
                id INTEGER PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
                conversation_id INTEGER NOT NULL REFERENCES mentor_conversations(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id),
                role VARCHAR(16) NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                sequence_number INTEGER NOT NULL DEFAULT 0,
                request_id VARCHAR(64),
                source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL,
                provider VARCHAR(64),
                model VARCHAR(128),
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                error VARCHAR(64),
                attempt_id VARCHAR(64),
                discovery_payload JSONB,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                completed_at TIMESTAMPTZ,
                CONSTRAINT uq_mentor_messages_conv_role_request UNIQUE (conversation_id, role, request_id)
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq ON mentor_messages (conversation_id, sequence_number)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created ON mentor_messages (user_id, created_at)"))

        # Upgrade existing Mentor 2 message tables with source linkage.
        connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user ON mentor_messages (source_user_message_id)"))
        connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS attempt_id VARCHAR(64)"))
        connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN IF NOT EXISTS discovery_payload JSONB"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt ON mentor_messages (attempt_id)"))

        # Idempotent legacy constraint migration for request_id uniqueness.
        # PostgreSQL-only: catalog introspection via pg_constraint / pg_index.
        # No silent exception swallowing: a failure here must abort the
        # migration transaction and propagate to the caller.
        # No silent exception swallowing: a failure here must abort the
        # migration transaction and propagate to the caller.
        if connection.dialect.name == "postgresql":
            # Serialize concurrent startup migrations with a transaction-level
            # advisory lock.
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('scholarzone_mentor_messages_migration_v1'))"))
            # Resolve the actual relation identity via search_path so DDL and
            # catalog queries target the same table even with a customized
            # search_path. (Do not assume current_schema() alone.)
            _schema = connection.execute(text(
                "SELECT n.nspname FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.oid = 'mentor_messages'::regclass"
            )).scalar()
            if _schema is None:
                # Fall back to current_schema only if regclass resolution fails.
                _schema = connection.execute(text("SELECT current_schema()")).scalar()

            # Drop obsolete global UNIQUE constraints whose key columns are
            # exactly [request_id].
            _legacy_constraints = connection.execute(text("""
                SELECT c.conname
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE t.relname = 'mentor_messages'
                  AND n.nspname = :schema
                  AND c.contype = 'u'
                  AND (
                        SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                        FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
                  ) = ARRAY['request_id']::text[]
            """), {"schema": _schema}).fetchall()
            for (_cname,) in _legacy_constraints:
                _qname = _cname.replace('"', '""')
                connection.execute(text(
                    f'ALTER TABLE "{_schema}"."mentor_messages" '
                    f'DROP CONSTRAINT IF EXISTS "{_qname}"'
                ))

            # Drop obsolete standalone unique indexes whose actual unique key is
            # exactly [request_id], excluding partial, expression, invalid, and
            # not-ready indexes. INCLUDE columns are not counted as key columns.
            _legacy_indexes = connection.execute(text("""
                SELECT idx.relname
                FROM pg_index i
                JOIN pg_class tbl ON tbl.oid = i.indrelid
                JOIN pg_namespace n ON n.oid = tbl.relnamespace
                JOIN pg_class idx ON idx.oid = i.indexrelid
                WHERE tbl.relname = 'mentor_messages'
                  AND n.nspname = :schema
                  AND i.indisunique = TRUE
                  AND i.indisvalid = TRUE
                  AND i.indisready = TRUE
                  AND i.indpred IS NULL
                  AND i.indexprs IS NULL
                  AND NOT EXISTS (
                        SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid
                  )
                  AND (
                        SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                        FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                        JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = k.attnum
                        WHERE k.attnum <> 0
                          AND k.ord <= i.indnkeyatts
                  ) = ARRAY['request_id']::text[]
            """), {"schema": _schema}).fetchall()
            for (_iname,) in _legacy_indexes:
                _qname = _iname.replace('"', '""')
                connection.execute(text(
                    f'DROP INDEX IF EXISTS "{_schema}"."{_qname}"'
                ))

            # Ensure the intended composite uniqueness exists (any constraint or
            # valid unique index). Never create a duplicate.
            _composite_exists = connection.execute(text("""
                SELECT 1
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE t.relname = 'mentor_messages'
                  AND n.nspname = :schema
                  AND c.contype = 'u'
                  AND (
                        SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                        FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
                        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
                  ) = ARRAY['conversation_id','role','request_id']::text[]
                UNION ALL
                SELECT 1
                FROM pg_index i
                JOIN pg_class tbl ON tbl.oid = i.indrelid
                JOIN pg_namespace n ON n.oid = tbl.relnamespace
                WHERE tbl.relname = 'mentor_messages'
                  AND n.nspname = :schema
                  AND i.indisunique = TRUE
                  AND i.indisvalid = TRUE
                  AND i.indisready = TRUE
                  AND i.indpred IS NULL
                  AND i.indexprs IS NULL
                  AND (
                        SELECT COALESCE(array_agg(a.attname ORDER BY k.ord)::text[], ARRAY[]::text[])
                        FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                        JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = k.attnum
                        WHERE k.attnum <> 0
                          AND k.ord <= i.indnkeyatts
                  ) = ARRAY['conversation_id','role','request_id']::text[]
                LIMIT 1
            """), {"schema": _schema}).fetchone()
            if not _composite_exists:
                connection.execute(text(
                    f'ALTER TABLE "{_schema}"."mentor_messages" '
                    'ADD CONSTRAINT uq_mentor_messages_conv_role_request '
                    'UNIQUE (conversation_id, role, request_id)'
                ))

        # Durable, database-level attribution for image mutations. The image
        # regression on scholarships 14/130/554 reverted with no history row
        # and no recorded maintenance run, which left no trace of the writer.
        # A trigger cannot be bypassed by raw SQL, a one-off script or any
        # actor that never runs application code, so it is installed here in
        # the same idempotent startup migration as everything else.
        create_image_audit_schema(connection)

        # PR #107 P0: Gate 6 evidence retention (trigger + FK re-point).
        _upgrade_gate6_evidence_retention(connection)


def _assert_no_active_saved_scholarship_duplicates(connection) -> None:
    """Fail closed when active duplicate saved rows exist.

    D-012 requires a read-only inventory / owner-approved remediation before any
    deduplication. Startup must never silently delete user data.
    """
    rows = connection.execute(
        text(
            """
            SELECT user_id, scholarship_id, COUNT(*) AS duplicate_count
            FROM saved_scholarships
            WHERE scholarship_id IS NOT NULL
            GROUP BY user_id, scholarship_id
            HAVING COUNT(*) > 1
            ORDER BY duplicate_count DESC, user_id ASC, scholarship_id ASC
            LIMIT 20
            """
        )
    ).mappings().all()
    if rows:
        sample = ", ".join(
            f"(user_id={row['user_id']}, scholarship_id={row['scholarship_id']}, count={row['duplicate_count']})"
            for row in rows[:5]
        )
        raise RuntimeError(
            "D-012 migration blocked: duplicate active saved_scholarships rows exist; "
            "run a read-only inventory and owner-approved remediation before creating "
            f"uq_saved_scholarships_user_scholarship_active. Sample duplicates: {sample}"
        )


def _upgrade_saved_scholarships_schema(engine: Engine) -> None:
    """Upgrade saved_scholarships for detached history + D-012 idempotency.

    Safety contract (D-012): do not auto-delete duplicates at startup. If active
    duplicates exist, fail with a clear diagnostic so an explicit, reviewed
    remediation/manifest can be performed before index creation.
    """
    index_name = "uq_saved_scholarships_user_scholarship_active"
    index_sql = (
        "CREATE UNIQUE INDEX IF NOT EXISTS "
        f"{index_name} ON saved_scholarships (user_id, scholarship_id) "
        "WHERE scholarship_id IS NOT NULL"
    )

    with engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("saved_scholarships"):
            return

        cols = {c["name"] for c in inspector.get_columns("saved_scholarships")}
        if "scholarship_title_snapshot" not in cols:
            add = "ADD COLUMN IF NOT EXISTS" if engine.dialect.name == "postgresql" else "ADD COLUMN"
            connection.execute(text(f"ALTER TABLE saved_scholarships {add} scholarship_title_snapshot VARCHAR(500)"))

        # Re-inspect indexes after possible previous partial runs.
        inspector = inspect(connection)
        existing = {idx.get("name") for idx in inspector.get_indexes("saved_scholarships")}
        if index_name in existing:
            return

        # Read-only duplicate inventory guard: no silent deletion/merge at startup.
        _assert_no_active_saved_scholarship_duplicates(connection)

        connection.execute(text(index_sql))


def _upgrade_application_outreach_nullable(engine: Engine) -> None:
    """Make application/outreach/saved scholarship_id nullable for history preservation."""
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table in ("application_records", "professor_outreach_records", "saved_scholarships"):
            if not inspector.has_table(table):
                continue
            cols = {c["name"]: c for c in inspector.get_columns(table)}
            if "scholarship_id" in cols and not cols["scholarship_id"].get("nullable", True):
                connection.execute(text(f"ALTER TABLE {table} ALTER COLUMN scholarship_id DROP NOT NULL"))


def _validate_postgresql_schema(engine: Engine) -> None:
    """Validate required PostgreSQL schema objects exist after startup migration.

    This is a read-only safety check. It does not modify data or schema.
    """
    logger = logging.getLogger(__name__)
    inspector = inspect(engine)

    image_kind_ok = any(
        column["name"] == "image_kind" for column in inspector.get_columns("scholarships")
    )
    image_reviews_ok = inspector.has_table("image_reviews")
    image_audit_ok = inspector.has_table("scholarship_image_audit")

    # A trigger that silently fails to install is worse than none: it would let
    # an image mutation go unrecorded while everyone believed it was audited.
    # An audit table with no trigger behind it is exactly that failure, so it is
    # treated as an invalid schema rather than logged and ignored.
    trigger_ok = True
    if image_audit_ok:
        try:
            trigger_ok = bool(audit_trigger_is_installed(engine))
        except Exception:
            logger.exception("[SCHEMA VALIDATION] image audit trigger check failed")
            trigger_ok = False

    try:
        image_review_indexes = {index["name"] for index in inspector.get_indexes("image_reviews")}
    except Exception:
        image_review_indexes = set()

    idx_decision_ok = "ix_image_reviews_scholarship_decision" in image_review_indexes
    idx_created_ok = "ix_image_reviews_created_at" in image_review_indexes
    indexes_ok = idx_decision_ok and idx_created_ok

    # The supervisor-discovery tables, checked by name rather than assumed: a
    # missing table otherwise surfaces as a 500 on the first public supervisor
    # request instead of as a named startup failure.
    missing_supervisor_tables = [
        _table for _table in REQUIRED_NEW_TABLES if not inspector.has_table(_table)
    ]
    supervisor_tables_ok = not missing_supervisor_tables

    # Study planner tables (Dream AI Mentor 2.0).
    study_plans_ok = inspector.has_table("study_plans")
    study_plan_tasks_ok = inspector.has_table("study_plan_tasks")

    # Dream AI Mentor 2.0 conversation persistence tables.
    mentor_conversations_ok = inspector.has_table("mentor_conversations")
    mentor_messages_ok = inspector.has_table("mentor_messages")
    missing_mentor_message_columns: list[str] = []
    if mentor_messages_ok:
        mentor_message_cols = {column["name"] for column in inspector.get_columns("mentor_messages")}
        required_mentor_message_cols = {"source_user_message_id", "attempt_id", "discovery_payload"}
        missing_mentor_message_columns = [
            f"mentor_messages.{column_name}"
            for column_name in sorted(required_mentor_message_cols - mentor_message_cols)
        ]

    logger.info("[SCHEMA VALIDATION] image_kind: %s", "OK" if image_kind_ok else "MISSING")
    logger.info("[SCHEMA VALIDATION] image_reviews: %s", "OK" if image_reviews_ok else "MISSING")
    logger.info("[SCHEMA VALIDATION] indexes: %s", "OK" if indexes_ok else "MISSING")
    logger.info(
        "[SCHEMA VALIDATION] supervisor tables: %s",
        "OK" if supervisor_tables_ok else "MISSING " + ", ".join(missing_supervisor_tables),
    )
    logger.info("[SCHEMA VALIDATION] image_audit table: %s", "OK" if image_audit_ok else "MISSING")
    logger.info("[SCHEMA VALIDATION] image_audit trigger: %s", "OK" if trigger_ok else "MISSING")

    # The audit is deliberately NOT part of the startup-fatal set below.
    # Refusing to boot because a forensic trigger is missing would turn an
    # observability gap into an outage. It is logged, verified explicitly after
    # deployment, and the app stays up.
    if not image_audit_ok or not trigger_ok:
        logger.critical(
            "[SCHEMA VALIDATION] image audit incomplete (table=%s trigger=%s). "
            "Image mutations are not currently attributable.",
            image_audit_ok, trigger_ok,
        )

    if not (
        image_kind_ok
        and image_reviews_ok
        and indexes_ok
        and supervisor_tables_ok
        and study_plans_ok
        and study_plan_tasks_ok
        and mentor_conversations_ok
        and mentor_messages_ok
        and not missing_mentor_message_columns
    ):
        missing = []
        if not image_kind_ok:
            missing.append("scholarships.image_kind")
        if not image_reviews_ok:
            missing.append("image_reviews")
        if not idx_decision_ok:
            missing.append("ix_image_reviews_scholarship_decision")
        if not idx_created_ok:
            missing.append("ix_image_reviews_created_at")
        missing.extend(missing_supervisor_tables)
        if not study_plans_ok:
            missing.append("study_plans")
        if not study_plan_tasks_ok:
            missing.append("study_plan_tasks")
        if not mentor_conversations_ok:
            missing.append("mentor_conversations")
        if not mentor_messages_ok:
            missing.append("mentor_messages")
        missing.extend(missing_mentor_message_columns)
        raise RuntimeError(
            "[SCHEMA VALIDATION] STATUS: INVALID - Missing: " + ", ".join(missing)
        )

    logger.info("[SCHEMA VALIDATION] STATUS: VALID")


def _migrate_fully_funded_to_nullable_sqlite(connection) -> None:
    """
    Properly migrate fully_funded column from NOT NULL to nullable in SQLite.
    Preserves the EXACT original schema including:
    - All columns with their exact definitions
    - All table-level constraints (PRIMARY KEY, UNIQUE, CHECK, FOREIGN KEY)
    - All indexes (explicit and implicit)
    - All triggers
    - AUTOINCREMENT behavior and sqlite_sequence high-water mark
    - Child table foreign key references
    Only changes: fully_funded column nullability (NOT NULL -> nullable) AND remove DEFAULT FALSE
    
    NOTE: This function runs inside an active transaction (from engine.begin()).
    SQLite's PRAGMA foreign_keys cannot be changed inside an active transaction -
    it only affects new connections after the current transaction commits.
    The migration works by recreating the table with the modified schema,
    which preserves FK enforcement for subsequent connections.
    """
    # 1. Check if migration is already done (idempotency)
    pragma_result = connection.execute(text("PRAGMA table_info(scholarships)")).fetchall()
    for row in pragma_result:
        if row[1] == "fully_funded" and row[3] == 0:
            # Already nullable, nothing to do
            return

    # 2. Get the exact original CREATE TABLE SQL
    create_table_result = connection.execute(text("""
        SELECT sql FROM sqlite_master 
        WHERE type = 'table' AND name = 'scholarships'
    """)).fetchone()
    
    if not create_table_result or not create_table_result[0]:
        raise RuntimeError("Could not find scholarships table definition")
    
    original_create_sql = create_table_result[0]
    
    # 3. Modify the CREATE TABLE SQL to make fully_funded nullable AND remove DEFAULT FALSE
    # The original has: "fully_funded <type> NOT NULL DEFAULT FALSE" or similar
    # We need to remove both NOT NULL and DEFAULT FALSE from fully_funded column only
    import re
    
    # Find the fully_funded column definition and remove NOT NULL and DEFAULT FALSE
    # Pattern matches: fully_funded <type> NOT NULL DEFAULT FALSE (followed by comma, ), CONSTRAINT, etc.)
    modified_create_sql = re.sub(
        r'(fully_funded\s+\w+\s+)NOT NULL\s+DEFAULT\s+FALSE\s*(?=\s*(?:,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK))',
        r'\1',
        original_create_sql,
        flags=re.IGNORECASE
    )
    
    # Also handle case where NOT NULL and DEFAULT are separate (order may vary)
    if "fully_funded" in modified_create_sql:
        ff_section = modified_create_sql[modified_create_sql.lower().find("fully_funded"):]
        end_pos = len(ff_section)
        for marker in [',', ')', 'CONSTRAINT']:
            pos = ff_section.upper().find(marker)
            if pos != -1 and pos < end_pos:
                end_pos = pos
        ff_section = ff_section[:end_pos]
        if "NOT NULL" in ff_section.upper() or "DEFAULT FALSE" in ff_section.upper():
            # Try removing NOT NULL only
            modified_create_sql = re.sub(
                r'(fully_funded\s+\w+\s+)NOT NULL\s*(?=\s*(?:DEFAULT|,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK))',
                r'\1',
                modified_create_sql,
                flags=re.IGNORECASE
            )
            # Then remove DEFAULT FALSE
            modified_create_sql = re.sub(
                r'(fully_funded\s+\w+(?:\s+\w+)*\s+)DEFAULT\s+FALSE\s*(?=\s*(?:,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK))',
                r'\1',
                modified_create_sql,
                flags=re.IGNORECASE
            )
    
    # Final verification
    if "fully_funded" in modified_create_sql:
        ff_section = modified_create_sql[modified_create_sql.lower().find("fully_funded"):]
        end_pos = len(ff_section)
        for marker in [',', ')', 'CONSTRAINT']:
            pos = ff_section.upper().find(marker)
            if pos != -1 and pos < end_pos:
                end_pos = pos
        ff_section = ff_section[:end_pos]
        if "NOT NULL" in ff_section.upper():
            raise RuntimeError(f"Failed to remove NOT NULL from fully_funded column. Column def: {ff_section}")
        if "DEFAULT FALSE" in ff_section.upper():
            raise RuntimeError(f"Failed to remove DEFAULT FALSE from fully_funded column. Column def: {ff_section}")
    
    # 4. Get all indexes on the scholarships table
    indexes = connection.execute(text("""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'index' AND tbl_name = 'scholarships' AND sql IS NOT NULL
    """)).fetchall()
    
    # 5. Get all triggers on the scholarships table
    triggers = connection.execute(text("""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'trigger' AND tbl_name = 'scholarships'
    """)).fetchall()
    
    # 6. Get the current sqlite_sequence value (high-water mark)
    _seq_tbl = connection.execute(
        text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'")
    ).fetchone()
    if _seq_tbl:
        seq_row = connection.execute(
            text('SELECT seq FROM sqlite_sequence WHERE name = :name'),
            {"name": "scholarships"}
        ).fetchone()
        current_seq = seq_row[0] if seq_row else None
    else:
        current_seq = None
    
    # 7. Get child tables that reference scholarships (to verify they still work)
    child_tables = connection.execute(text("""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'table' AND sql LIKE '%REFERENCES scholarships%'
    """)).fetchall()
    
    # NOTE: Do NOT use PRAGMA foreign_keys = OFF/ON here.
    # This function runs inside an active transaction from engine.begin().
    # SQLite's PRAGMA foreign_keys setting cannot be changed inside a transaction
    # - it only takes effect on new connections after the current transaction commits.
    # The table recreation approach naturally preserves FK enforcement for new connections.
    
    # 8. Create new table with modified schema
    new_table_sql = modified_create_sql.replace("CREATE TABLE scholarships", "CREATE TABLE scholarships_new")
    connection.execute(text(new_table_sql))
    
    # 9. Copy all data with explicit column list
    # Get column names from PRAGMA table_info
    table_info = connection.execute(text("PRAGMA table_info(scholarships)")).fetchall()
    column_names = [col[1] for col in table_info]
    columns_list = ", ".join(column_names)
    connection.execute(text(f'INSERT INTO scholarships_new ({columns_list}) SELECT {columns_list} FROM scholarships'))
    
    # 10. Verify data integrity
    old_count = connection.execute(text("SELECT COUNT(*) FROM scholarships")).scalar()
    new_count = connection.execute(text("SELECT COUNT(*) FROM scholarships_new")).scalar()
    if old_count != new_count:
        raise RuntimeError(f"Data copy failed: old={old_count}, new={new_count}")
    
    # 11. Verify foreign key integrity on new table
    fk_check = connection.execute(text("PRAGMA foreign_key_check(scholarships_new)")).fetchall()
    if fk_check:
        raise RuntimeError(f"Foreign key check failed after copy: {fk_check}")
    
    # 12. Drop old table
    connection.execute(text("DROP TABLE scholarships"))
    
    # 13. Rename new table
    connection.execute(text("ALTER TABLE scholarships_new RENAME TO scholarships"))
    
    # 14. Restore sqlite_sequence high-water mark
    if current_seq is not None:
        connection.execute(text('UPDATE sqlite_sequence SET seq = :seq WHERE name = "scholarships"'), {"seq": current_seq})
    
    # 15. Recreate all indexes
    for name, sql in indexes:
        if sql:
            connection.execute(text(sql))
    
    # 16. Recreate all triggers
    for name, sql in triggers:
        if sql:
            connection.execute(text(sql))
    
    # 16b. Verify foreign key integrity after migration (on this connection)
    fk_check = connection.execute(text("PRAGMA foreign_key_check(scholarships)")).fetchall()
    if fk_check:
        raise RuntimeError(f"Foreign key check failed after migration: {fk_check}")
    
    # 17. Verify NOT NULL constraint is removed for fully_funded
    pragma_result = connection.execute(text("PRAGMA table_info(scholarships)")).fetchall()
    for row in pragma_result:
        if row[1] == "fully_funded" and row[3] == 1:
            raise RuntimeError("Migration failed: fully_funded still has NOT NULL constraint")
    
    # 18. Verify DEFAULT is removed for fully_funded
    pragma_result = connection.execute(text("PRAGMA table_info(scholarships)")).fetchall()
    for row in pragma_result:
        if row[1] == "fully_funded" and row[4] is not None and "FALSE" in str(row[4]).upper():
            raise RuntimeError(f"Migration failed: fully_funded still has DEFAULT FALSE: {row[4]}")
    
    # 19. Verify child table references still work
    for table_name, _ in child_tables:
        fk_check = connection.execute(text(f'PRAGMA foreign_key_check("{table_name}")')).fetchall()
        if fk_check:
            raise RuntimeError(f"Child table {table_name} foreign key check failed: {fk_check}")


def _extract_column_definition(sql: str, column_name: str) -> tuple[str, int]:
    """Extract a column definition from CREATE TABLE SQL, handling nested parentheses.
    
    Returns (column_definition, end_position_in_sql).
    """
    # Find the column name (case-insensitive)
    lower_sql = sql.lower()
    lower_col = column_name.lower()
    start = lower_sql.find(lower_col)
    if start == -1:
        return "", -1
    
    # Parse from the column name forward, tracking parenthesis depth
    depth = 0
    i = start
    in_col_def = True
    while i < len(sql) and in_col_def:
        ch = sql[i]
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif depth == 0 and ch == ',':
            # End of column definition at top level
            in_col_def = False
            break
        elif depth == 0 and i + 11 <= len(sql) and sql[i:i+11].upper() == 'CONSTRAINT':
            # End of column definitions, start of table constraints
            in_col_def = False
            break
        i += 1
    
    # Find the actual end of the column definition (before comma or CONSTRAINT)
    end = i
    while end > start and sql[end-1].isspace():
        end -= 1
    
    return sql[start:end], end


def _migrate_column_to_nullable_sqlite(connection, table_name: str, column_name: str) -> None:
    """Migrate a column to nullable in SQLite by rebuilding the table.
    
    Preserves all indexes, triggers, constraints, foreign keys, and data.
    """
    import re
    
    # 1. Check if migration is already done (idempotency)
    pragma_result = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    for row in pragma_result:
        if row[1] == column_name and row[3] == 0:
            # Already nullable, nothing to do
            return

    # 2. Get the exact original CREATE TABLE SQL
    create_table_result = connection.execute(text(f"""
        SELECT sql FROM sqlite_master 
        WHERE type = 'table' AND name = '{table_name}'
    """)).fetchone()
    
    if not create_table_result or not create_table_result[0]:
        raise RuntimeError(f"Could not find {table_name} table definition")
    
    original_create_sql = create_table_result[0]
    
    # 3. Modify the CREATE TABLE SQL to make the column nullable AND remove DEFAULT
    modified_create_sql = re.sub(
        rf'({column_name}\s+\w+\s+)NOT NULL\s+DEFAULT\s+FALSE\s*(?=\s*(?:,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK|REFERENCES))',
        r'\1',
        original_create_sql,
        flags=re.IGNORECASE
    )
    
    # Also handle case where NOT NULL and DEFAULT are separate
    if column_name in modified_create_sql:
        col_def, _ = _extract_column_definition(modified_create_sql, column_name)
        if "NOT NULL" in col_def.upper() or "DEFAULT FALSE" in col_def.upper():
            # Remove NOT NULL (handles case followed by REFERENCES, comma, or constraint)
            modified_create_sql = re.sub(
                rf'({column_name}\s+\w+\s+)NOT NULL\s*(?=\s*(?:DEFAULT|,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK|REFERENCES))',
                r'\1',
                modified_create_sql,
                flags=re.IGNORECASE
            )
            # Remove DEFAULT FALSE
            modified_create_sql = re.sub(
                rf'({column_name}\s+\w+(?:\s+\w+)*\s+)DEFAULT\s+FALSE\s*(?=\s*(?:,|\)|CONSTRAINT|PRIMARY KEY|UNIQUE|CHECK|REFERENCES))',
                r'\1',
                modified_create_sql,
                flags=re.IGNORECASE
            )
    
    # Final verification using proper column definition extraction
    if column_name in modified_create_sql:
        col_def, _ = _extract_column_definition(modified_create_sql, column_name)
        if "NOT NULL" in col_def.upper():
            raise RuntimeError(f"Failed to remove NOT NULL from {table_name}.{column_name} column. Column def: {col_def}")
        if "DEFAULT FALSE" in col_def.upper():
            raise RuntimeError(f"Failed to remove DEFAULT FALSE from {table_name}.{column_name} column. Column def: {col_def}")
    
    # 4. Get all indexes on the table
    indexes = connection.execute(text(f"""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'index' AND tbl_name = '{table_name}' AND sql IS NOT NULL
    """)).fetchall()
    
    # 5. Get all triggers on the table
    triggers = connection.execute(text(f"""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'trigger' AND tbl_name = '{table_name}'
    """)).fetchall()
    
# 6. Get the current sqlite_sequence value (high-water mark)
    _seq_tbl = connection.execute(
        text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'")
    ).fetchone()
    if _seq_tbl:
        seq_row = connection.execute(
            text('SELECT seq FROM sqlite_sequence WHERE name = :name'),
            {"name": table_name}
        ).fetchone()
        current_seq = seq_row[0] if seq_row else None
    else:
        current_seq = None
    
    # 7. Get child tables that reference this table
    child_tables = connection.execute(text(f"""
        SELECT name, sql FROM sqlite_master 
        WHERE type = 'table' AND sql LIKE '%REFERENCES {table_name}%'
    """)).fetchall()
    
    # 8. Create new table with modified schema
    new_table_sql = modified_create_sql.replace(f"CREATE TABLE {table_name}", f"CREATE TABLE {table_name}_new")
    connection.execute(text(new_table_sql))
    
    # 9. Copy all data with explicit column list
    table_info = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    column_names = [col[1] for col in table_info]
    columns_list = ", ".join(column_names)
    connection.execute(text(f'INSERT INTO {table_name}_new ({columns_list}) SELECT {columns_list} FROM {table_name}'))
    
    # 10. Verify data integrity
    old_count = connection.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
    new_count = connection.execute(text(f"SELECT COUNT(*) FROM {table_name}_new")).scalar()
    if old_count != new_count:
        raise RuntimeError(f"Data copy failed for {table_name}: old={old_count}, new={new_count}")
    
    # 11. Verify foreign key integrity on new table
    fk_check = connection.execute(text(f"PRAGMA foreign_key_check({table_name}_new)")).fetchall()
    if fk_check:
        raise RuntimeError(f"Foreign key check failed after copy for {table_name}: {fk_check}")
    
    # 12. Drop old table
    connection.execute(text(f"DROP TABLE {table_name}"))
    
    # 13. Rename new table
    connection.execute(text(f"ALTER TABLE {table_name}_new RENAME TO {table_name}"))
    
    # 14. Restore sqlite_sequence high-water mark
    if current_seq is not None:
        connection.execute(
            text('UPDATE sqlite_sequence SET seq = :seq WHERE name = :name'),
            {"seq": current_seq, "name": table_name}
        )
    
    # 15. Recreate all indexes
    for name, sql in indexes:
        if sql:
            connection.execute(text(sql))
    
    # 16. Recreate all triggers
    for name, sql in triggers:
        if sql:
            connection.execute(text(sql))
    
    # 16b. Verify foreign key integrity after migration
    fk_check = connection.execute(text(f"PRAGMA foreign_key_check({table_name})")).fetchall()
    if fk_check:
        raise RuntimeError(f"Foreign key check failed after migration for {table_name}: {fk_check}")
    
    # 17. Verify NOT NULL constraint is removed
    pragma_result = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    for row in pragma_result:
        if row[1] == column_name and row[3] == 1:
            raise RuntimeError(f"Migration failed: {table_name}.{column_name} still has NOT NULL constraint")
    
    # 18. Verify DEFAULT is removed
    pragma_result = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    for row in pragma_result:
        if row[1] == column_name and row[4] is not None and "FALSE" in str(row[4]).upper():
            raise RuntimeError(f"Migration failed: {table_name}.{column_name} still has DEFAULT FALSE: {row[4]}")
    
    # 19. Verify child table references still work
    for child_table_name, _ in child_tables:
        fk_check = connection.execute(text(f'PRAGMA foreign_key_check("{child_table_name}")')).fetchall()
        if fk_check:
            raise RuntimeError(f"Child table {child_table_name} foreign key check failed: {fk_check}")


def _upgrade_sqlite_schema(engine: Engine) -> None:
    """Keep the lightweight local database compatible as fields are added.

    Production PostgreSQL deployments should use a reviewed migration workflow.
    The statements below are static and only target a developer's SQLite database.
    """
    # Slot schema is applied once for both dialects by ``init_database()`` via
    # ``_upgrade_maintenance_slot_schema``. It is deliberately not repeated here:
    # that helper opens its own transaction, and nesting ``engine.begin()``
    # inside ``engine.begin()`` would check out a second connection and can
    # deadlock against the first on SQLite.

    columns = {column["name"] for column in inspect(engine).get_columns("scholarships")}
    additions = {
            # Backward-compatible URL slugs for legacy links.
            # SQLite doesn't support adding UNIQUE column via ALTER TABLE,
            # so we add it as a regular column first, then create unique index.
            "legacy_id": "INTEGER",
            "status": "VARCHAR(20) NOT NULL DEFAULT 'open'",
            "last_verified_at": "DATE",
            "last_verified_date": "DATE",
            "region": "VARCHAR(255)",
            "duration": "TEXT",
            "application_period": "TEXT",
            "official_source": "VARCHAR(255)",
            "official_source_url": "VARCHAR(2048)",
            "catalogue_url": "VARCHAR(2048)",
            "official_updates_url": "VARCHAR(2048)",
            "application_link": "VARCHAR(2048)",
            "image_url": "VARCHAR(2048)",
            "image_source_url": "VARCHAR(2048)",
            "image_source_type": "VARCHAR(32)",
            "image_kind": "VARCHAR(32)",
            "image_verified_at": "DATETIME",
            "image_alt_text": "VARCHAR(512)",
            "image_evaluation_status": "VARCHAR(32)",
            "image_evaluated_at": "DATETIME",
            "eligibility": "JSON NOT NULL DEFAULT '[]'",
            "eligibility_summary": "TEXT",
            "benefits": "JSON NOT NULL DEFAULT '[]'",
            "coverage": "JSON NOT NULL DEFAULT '[]'",
            "requirements": "JSON NOT NULL DEFAULT '[]'",
            "documents": "JSON NOT NULL DEFAULT '[]'",
            "english_requirement": "TEXT",
            "application_method": "JSON NOT NULL DEFAULT '[]'",
            "selection_notes": "TEXT",
            "program_type": "VARCHAR(255)",
            "best_fit": "TEXT",
            "notes": "TEXT",
            "verification_status": "TEXT NOT NULL DEFAULT 'active'",
            "next_verification_due": "DATE",
            "verified_by": "VARCHAR(120)",
            "verification_notes": "TEXT",
            # Mirrors of the PostgreSQL additions above. ``is_archived`` was the
            # load-bearing omission: ``public_visibility_conditions`` filters on
            # ``is_archived.is_(False)``, so its absence made every public list,
            # stats and detail query raise OperationalError on SQLite. NOT NULL with
            # a default, so existing rows read as correctly un-archived rather than
            # NULL, which the predicate would exclude.
            "is_archived": "BOOLEAN NOT NULL DEFAULT FALSE",
            "archived_at": "DATETIME",
            "archived_reason": "VARCHAR(120)",
            # Award economics, separated from the short ``funding`` label. See the
            # model for why a stipend must not read as full funding.
            "funding_amount": "NUMERIC(12, 2)",
            "funding_currency": "VARCHAR(8)",
            "funding_period": "VARCHAR(64)",
            # Tri-state, not a boolean: many programmes simply do not say.
            "tuition_coverage": "BOOLEAN",
            "living_cost_coverage": "BOOLEAN",
            "travel_coverage": "BOOLEAN",
            # Tri-state: True = confirmed fully funded, False = confirmed not fully funded,
            # None = unknown/not confirmed. No default, so existing rows read as unknown.
            "fully_funded": "BOOLEAN",
            # Structured funding details per programme/track (JSON array)
            "funding_details": "JSON",
            # Structured detail, split by origin so published rules and derived
            # guidance are never stored as the same kind of fact.
            "official_details": "JSON",
            "applicant_utility": "JSON",
            "programme_verification": "JSON",
            # Automatic garbage collection of closed records; see the model.
            "auto_delete_candidate_since": "DATETIME",
            "deletion_protected": "BOOLEAN NOT NULL DEFAULT FALSE",
            # Academic eligibility - structured fields for departments, fields, programmes
            "departments": "JSON NOT NULL DEFAULT '[]'",
            "eligible_fields": "JSON NOT NULL DEFAULT '[]'",
            "eligible_programmes": "JSON NOT NULL DEFAULT '[]'",
            "academic_provenance": "JSON",
        }

    with engine.begin() as connection:
        for name, definition in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE scholarships ADD COLUMN {name} {definition}"))

        # Migration: fully_funded column constraint change (NOT NULL DEFAULT FALSE -> nullable)
        # SQLite doesn't support ALTER COLUMN directly, so we check if column exists with old constraint
        if "fully_funded" in columns:
            # Check if column has NOT NULL constraint
            pragma_result = connection.execute(text("PRAGMA table_info(scholarships)")).fetchall()
            for row in pragma_result:
                if row[1] == "fully_funded" and row[3] == 1:  # notnull = 1
                    # Need to rebuild table to remove NOT NULL constraint
                    # Preserve all indexes, triggers, constraints, foreign keys
                    _migrate_fully_funded_to_nullable_sqlite(connection)
                    break

        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_scholarships_status ON scholarships (status)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_scholarships_status_deadline ON scholarships (status, deadline_date)"))
        # The collector scans for closed, archived, unprotected rows. Without this
        # the scan is a full table read every cycle.
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_scholarships_auto_delete "
                "ON scholarships (status, is_archived, deletion_protected)"
            )
        )
        # Canonical unique index for legacy_id (added as a non-unique column
        # first, then unique index). Name matches migrate_schema.py validation.
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_scholarships_legacy_id "
            "ON scholarships (legacy_id)"
        ))
        # Remove the obsolete pre-canonical SQLite index name if present.
        connection.execute(text("DROP INDEX IF EXISTS ux_scholarships_legacy_id"))

        _create_content_fingerprints_table(connection)
        _upgrade_discovery_candidates_table(connection)
        _create_image_reviews_table(connection)
        # Study planner (Dream AI Mentor 2.0) tables.
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS study_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title VARCHAR(255) NOT NULL,
                goal TEXT,
                scholarship_id INTEGER REFERENCES scholarships(id),
                status VARCHAR(16) NOT NULL DEFAULT 'active',
                version INTEGER NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_study_plans_user_updated ON study_plans (user_id, updated_at)"))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS study_plan_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
                title VARCHAR(255) NOT NULL,
                description TEXT,
                priority VARCHAR(16) NOT NULL DEFAULT 'medium',
                due_date DATE,
                status VARCHAR(16) NOT NULL DEFAULT 'open',
                related_scholarship_id INTEGER REFERENCES scholarships(id),
                rationale TEXT,
                position INTEGER NOT NULL DEFAULT 0,
                version INTEGER NOT NULL DEFAULT 1,
                completed_at DATETIME,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_study_plan_tasks_plan_position UNIQUE (plan_id, position)
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_study_plan_tasks_plan_status ON study_plan_tasks (plan_id, status)"))

        # Dream AI Mentor 2.0 conversation persistence tables.
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS mentor_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title VARCHAR(255) NOT NULL DEFAULT 'New conversation',
                status VARCHAR(16) NOT NULL DEFAULT 'active',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_message_at DATETIME
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_conversations_user_updated ON mentor_conversations (user_id, updated_at)"))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS mentor_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES mentor_conversations(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id),
                role VARCHAR(16) NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                sequence_number INTEGER NOT NULL DEFAULT 0,
                request_id VARCHAR(64),
                source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL,
                provider VARCHAR(64),
                model VARCHAR(128),
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                error VARCHAR(64),
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at DATETIME,
                discovery_payload TEXT,
                attempt_id VARCHAR(64),
                CONSTRAINT uq_mentor_messages_conv_role_request UNIQUE (conversation_id, role, request_id)
            )
        """))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_conversation_seq ON mentor_messages (conversation_id, sequence_number)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_user_created ON mentor_messages (user_id, created_at)"))

        _mentor_cols = {c["name"] for c in inspect(connection).get_columns("mentor_messages")} if inspect(connection).has_table("mentor_messages") else set()
        if inspect(connection).has_table("mentor_messages") and "source_user_message_id" not in _mentor_cols:
            connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN source_user_message_id INTEGER REFERENCES mentor_messages(id) ON DELETE SET NULL"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_source_user ON mentor_messages (source_user_message_id)"))
        # Structured discovery payload (nullable) for history restoration.
        _mentor_cols_dp = {c["name"] for c in inspect(connection).get_columns("mentor_messages")} if inspect(connection).has_table("mentor_messages") else set()
        if inspect(connection).has_table("mentor_messages") and "attempt_id" not in _mentor_cols_dp:
            try:
                connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN attempt_id VARCHAR(64)"))
            except OperationalError:
                _cols_now = {c["name"] for c in inspect(connection).get_columns("mentor_messages")}
                if "attempt_id" not in _cols_now:
                    raise
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_mentor_messages_attempt ON mentor_messages (attempt_id)"))
        _mentor_cols_dp2 = {c["name"] for c in inspect(connection).get_columns("mentor_messages")} if inspect(connection).has_table("mentor_messages") else set()
        if inspect(connection).has_table("mentor_messages") and "discovery_payload" not in _mentor_cols_dp2:
            try:
                connection.execute(text("ALTER TABLE mentor_messages ADD COLUMN discovery_payload TEXT"))
            except OperationalError:
                _cols_now = {c["name"] for c in inspect(connection).get_columns("mentor_messages")}
                if "discovery_payload" not in _cols_now:
                    raise
        if inspect(connection).has_table("mentor_messages"):
            _cols_after = {c["name"] for c in inspect(connection).get_columns("mentor_messages")}
            if "discovery_payload" not in _cols_after:
                raise RuntimeError("mentor_messages.discovery_payload column missing after migration")
        for _stmt in (
            "ALTER TABLE study_plans ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE study_plan_tasks ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
        ):
            try:
                connection.execute(text(_stmt))
            except Exception:
                pass
        _create_supervisor_tables(connection)
        # Same audit instrumentation as PostgreSQL, so a local or test database
        # exercises the identical trigger semantics rather than a stub.
        create_image_audit_schema(connection)

        # Make application/outreach/saved scholarship_id nullable for history preservation
        inspector = inspect(connection)
        for table in ("application_records", "professor_outreach_records", "saved_scholarships"):
            if inspector.has_table(table):
                cols = {c["name"]: c for c in inspector.get_columns(table)}
                if "scholarship_id" in cols and cols["scholarship_id"].get("notnull", 1) == 1:
                    _migrate_column_to_nullable_sqlite(connection, table, "scholarship_id")

    schema = inspect(engine)
    unique_source_constraints = (
        list(schema.get_unique_constraints("scholarships"))
        + [index for index in schema.get_indexes("scholarships") if index.get("unique")]
    )
    has_unique_source_url = any(
        constraint.get("column_names") == ["official_source_url"]
        for constraint in unique_source_constraints
    )
    if not has_unique_source_url:
        with engine.begin() as connection:
            duplicate_source_urls = connection.execute(
                text(
                    "SELECT official_source_url FROM scholarships "
                    "WHERE official_source_url IS NOT NULL "
                    "GROUP BY official_source_url HAVING COUNT(*) > 1"
                )
            ).scalars().all()
            if duplicate_source_urls:
                raise RuntimeError(
                    "Cannot enforce official_source_url uniqueness while duplicate values exist: "
                    + ", ".join(duplicate_source_urls)
                )
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_scholarships_official_source_url "
                    "ON scholarships (official_source_url)"
                )
            )


def _create_content_fingerprints_table(connection) -> None:
    """Create the content_fingerprints table if it doesn't exist."""
    connection.execute(text("""
        CREATE TABLE IF NOT EXISTS content_fingerprints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_url VARCHAR(2048) NOT NULL,
            normalized_content_hash VARCHAR(64) NOT NULL,
            content_length INTEGER NOT NULL DEFAULT 0,
            etag VARCHAR(255),
            last_modified VARCHAR(255),
            algorithm_version VARCHAR(16) NOT NULL DEFAULT 'v1',
            generated_at DATETIME NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_fingerprints_source_url ON content_fingerprints (source_url)"))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_fingerprints_source_hash ON content_fingerprints (source_url, normalized_content_hash)"))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_fingerprints_generated ON content_fingerprints (source_url, generated_at)"))


def _upgrade_discovery_candidates_table(connection) -> None:
    """Add missing columns to discovery_candidates table if needed."""
    columns = {column["name"] for column in inspect(connection).get_columns("discovery_candidates")}
    additions = {
        "retry_count": "INTEGER NOT NULL DEFAULT 0",
        "last_error": "VARCHAR(255)",
        "fetched_at": "DATETIME",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    }
    for name, definition in additions.items():
        if name not in columns:
            connection.execute(text(f"ALTER TABLE discovery_candidates ADD COLUMN {name} {definition}"))


def _create_image_reviews_table(connection) -> None:
    """Create the image_reviews table if it doesn't exist."""
    connection.execute(text("""
        CREATE TABLE IF NOT EXISTS image_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scholarship_id INTEGER NOT NULL,
            image_url VARCHAR(2048) NOT NULL,
            image_kind VARCHAR(32) NOT NULL,
            source_page VARCHAR(2048),
            source_type VARCHAR(32),
            relevance_evidence TEXT,
            licensing_status VARCHAR(32),
            licensing_evidence TEXT,
            confidence VARCHAR(32) NOT NULL,
            reason_for_review VARCHAR(255),
            decision VARCHAR(16) NOT NULL DEFAULT 'pending',
            reviewed_by VARCHAR(120),
            reviewed_at DATETIME,
            reviewer_note TEXT,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (scholarship_id) REFERENCES scholarships (id)
        )
    """))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_scholarship_decision ON image_reviews (scholarship_id, decision)"))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_image_reviews_created_at ON image_reviews (created_at)"))


def _create_supervisor_tables(connection) -> None:
    """Create the supervisor discovery tables on SQLite.

    Same guarded statements as the PostgreSQL path, sourced from one module so
    the two dialects cannot describe different schemas. create_all has usually
    already made these on a fresh database; this covers an existing local file.
    """
    for _statement in create_table_statements("sqlite"):
        connection.execute(text(_statement))
    professor_profile_columns = {
        column["name"] for column in inspect(connection).get_columns("professor_profiles")
    }
    if "entity_type" not in professor_profile_columns:
        connection.execute(text(
            "ALTER TABLE professor_profiles ADD COLUMN "
            "entity_type VARCHAR(32) NOT NULL DEFAULT 'REAL_PERSON_FACULTY'"
        ))
    for _statement in index_statements():
        connection.execute(text(_statement))


def close_database() -> None:
    get_engine().dispose()
    # Prevent stale engine/session-factory reuse across app/test lifecycles.
    get_engine.cache_clear()
    get_session_factory.cache_clear()


def reset_database_connections() -> None:
    """Clear cached database connections for isolated tests only."""
    close_database()
    get_session_factory.cache_clear()
    get_engine.cache_clear()


def _upgrade_gate6_evidence_retention(connection) -> None:
    if inspect(connection).has_table("scholarship_evidence") and inspect(connection).has_table("scholarships"):
        fk_name = connection.execute(text(
            "SELECT con.conname FROM pg_constraint con "
            "JOIN pg_class c ON c.oid = con.conrelid "
            "WHERE con.contype = 'f' AND con.conrelid = 'scholarship_evidence'::regclass "
            "AND con.confrelid = 'scholarships'::regclass ORDER BY con.conname LIMIT 1"
        )).scalar()
        if fk_name is not None:
            confdel = connection.execute(text(
                "SELECT confdeltype FROM pg_constraint WHERE conname = :n "
                "AND conrelid = 'scholarship_evidence'::regclass"
            ), {"n": fk_name}).scalar()
            if confdel != "a":
                connection.execute(text('ALTER TABLE scholarship_evidence DROP CONSTRAINT "' + fk_name + '"'))
                connection.execute(text(
                    "ALTER TABLE scholarship_evidence ADD CONSTRAINT fk_scholarship_evidence_scholarship_id "
                    "FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE NO ACTION"
                ))
        else:
            connection.execute(text(
                "ALTER TABLE scholarship_evidence ADD CONSTRAINT fk_scholarship_evidence_scholarship_id "
                "FOREIGN KEY (scholarship_id) REFERENCES scholarships(id) ON DELETE NO ACTION"
            ))

    if inspect(connection).has_table("scholarship_evidence_archive"):
        connection.execute(text("""
            CREATE OR REPLACE FUNCTION protect_scholarship_evidence_archive() RETURNS trigger AS $protect$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'scholarship_evidence_archive is immutable: retained historical evidence cannot be deleted';
                END IF;
                IF (OLD.original_evidence_id IS DISTINCT FROM NEW.original_evidence_id
                    OR OLD.original_scholarship_id IS DISTINCT FROM NEW.original_scholarship_id
                    OR OLD.scholarship_legacy_id IS DISTINCT FROM NEW.scholarship_legacy_id
                    OR OLD.application_cycle IS DISTINCT FROM NEW.application_cycle
                    OR OLD.official_domain IS DISTINCT FROM NEW.official_domain
                    OR OLD.official_url IS DISTINCT FROM NEW.official_url
                    OR OLD.source_title IS DISTINCT FROM NEW.source_title
                    OR OLD.deadline IS DISTINCT FROM NEW.deadline
                    OR OLD.deadline_precision IS DISTINCT FROM NEW.deadline_precision
                    OR OLD.supporting_excerpt IS DISTINCT FROM NEW.supporting_excerpt
                    OR OLD.excerpt_hash IS DISTINCT FROM NEW.excerpt_hash
                    OR OLD.retrieval_date IS DISTINCT FROM NEW.retrieval_date
                    OR OLD.reviewer IS DISTINCT FROM NEW.reviewer
                    OR OLD.decision IS DISTINCT FROM NEW.decision
                    OR OLD.provenance IS DISTINCT FROM NEW.provenance
                    OR OLD.content_hash IS DISTINCT FROM NEW.content_hash) THEN
                    RAISE EXCEPTION 'scholarship_evidence_archive is immutable: retained historical evidence cannot be updated';
                END IF;
                RETURN NEW;
            END;
            $protect$ LANGUAGE plpgsql;
        """))
        connection.execute(text(
            "DROP TRIGGER IF EXISTS trg_scholarship_evidence_archive_immutable "
            "ON scholarship_evidence_archive"
        ))
        connection.execute(text(
            "CREATE TRIGGER trg_scholarship_evidence_archive_immutable "
            "BEFORE UPDATE OR DELETE ON scholarship_evidence_archive "
            "FOR EACH ROW EXECUTE FUNCTION protect_scholarship_evidence_archive()"
        ))
