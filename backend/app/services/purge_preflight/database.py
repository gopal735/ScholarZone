"""
Database access layer for Purge Preflight Gates.

Provides connection management and query helpers with:
- Dependency injection for connections
- Read-only enforcement
- No import-time connections
- Proper resource cleanup
"""

import contextlib
from typing import Generator, Optional, Any
from dataclasses import dataclass

import psycopg2
from psycopg2.extensions import connection as PgConnection
from psycopg2.extras import RealDictCursor

from .config import DatabaseConfig


@dataclass(frozen=True)
class DatabaseIdentity:
    """Verified database identity information."""
    database_name: str
    server_version: str
    current_user: str
    server_address: str
    server_port: int
    neon_project_id: Optional[str]
    neon_branch_id: Optional[str]
    neon_branch_name: Optional[str]
    is_read_only: bool
    in_transaction: bool
    connection_host: Optional[str] = None
    provider: str = "neon"
    is_in_recovery: bool = False


def normalize_database_host(value: Optional[str]) -> str:
    """Normalize a host name for exact identity comparison."""
    return (value or "").strip().lower().rstrip(".")


@dataclass(frozen=True)
class ForeignKeyInfo:
    """Foreign key metadata from information_schema."""
    constraint_name: str
    table_schema: str
    table_name: str
    column_names: list[str]  # Supports composite FKs
    referenced_table_schema: str
    referenced_table_name: str
    referenced_column_names: list[str]  # Supports composite FKs
    on_delete_action: str
    on_update_action: str
    is_cascade: bool
    is_composite: bool


@dataclass(frozen=True)
class ReferenceCount:
    """Reference count for a target ID in a referencing table."""
    table_name: str
    column_name: str
    target_id: int
    count: int


def _ensure_sslmode(url: str, test: bool = False) -> str:
    """Ensure a production PostgreSQL URL authenticates the server certificate."""
    if not url or not url.startswith("postgres"):
        return url
    lower = url.lower()
    if lower.count("sslmode=") > 1:
        raise RuntimeError("multiple sslmode parameters in database URL")
    import re
    # Exact hostname comparison (robust URL parsing, no prefix matching).
    mhost = re.search(r"@([^:/?]+)", url)
    host = (mhost.group(1) if mhost else "").lower().strip("[]")
    is_local = host in ("localhost", "127.0.0.1", "::1")

    if "sslmode=" not in lower:
        if test or is_local:
            # Explicit disposable test connector OR local disposable instance:
            # allow plaintext so CI/dev PG without TLS can be used.
            return url
        url += ("&" if "?" in url else "?") + "sslmode=verify-full"
        return url
    # For remote (production) hosts, reject weak modes.
    if not (test or is_local):
        m = re.search(r"sslmode=([^&]+)", lower)
        mode = (m.group(1) if m else "").strip()
        if mode in ("require", "disable", "prefer", "allow"):
            raise RuntimeError(
                "production database sslmode must be verify-full or verify-ca, got: " + mode
            )
    return url


class DatabaseAccessor:
    """
    Database accessor with dependency-injected connections.

    All methods accept an existing connection - no internal connection
    creation. This ensures testability and explicit lifecycle management.
    """

    def __init__(self, config: DatabaseConfig):
        self.config = config

    @contextlib.contextmanager
    def connect_readonly(self) -> Generator[PgConnection, None, None]:
        """Create a read-only connection to production."""
        conn = psycopg2.connect(_ensure_sslmode(self.config.readonly_url), cursor_factory=RealDictCursor)
        try:
            conn.autocommit = True
            conn.set_session(readonly=True)
            yield conn
        finally:
            conn.close()

    @contextlib.contextmanager
    def connect_backup(self) -> Generator[PgConnection, None, None]:
        """Create a backup-role connection to production."""
        conn = psycopg2.connect(_ensure_sslmode(self.config.backup_url), cursor_factory=RealDictCursor)
        try:
            conn.autocommit = True
            # Backup role may need write access for pg_dump but we only read
            conn.set_session(readonly=True)
            yield conn
        finally:
            conn.close()

    @contextlib.contextmanager
    def connect_readonly_snapshot(self) -> Generator[PgConnection, None, None]:
        """Read-only REPEATABLE READ snapshot connection for one Gate decision."""
        import psycopg2.extensions
        conn = psycopg2.connect(_ensure_sslmode(self.config.readonly_url), cursor_factory=RealDictCursor)
        try:
            conn.autocommit = False
            conn.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_REPEATABLE_READ)
            conn.set_session(readonly=True)
            yield conn
            conn.rollback()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

    @contextlib.contextmanager
    def connect_test(self) -> Generator[PgConnection, None, None]:
        """Create a connection to disposable test database (Gate 1 only).

        Gate 1 uses tuple-style cursor access (row[0]), so we must NOT use RealDictCursor.
        """
        if not self.config.test_url:
            raise RuntimeError("TEST_DATABASE_URL not configured - required for Gate 1")
        conn = psycopg2.connect(_ensure_sslmode(self.config.test_url, test=True))
        try:
            conn.autocommit = False  # Explicit transaction control for Gate 1
            yield conn
        finally:
            conn.close()

    def verify_identity(self, conn: PgConnection) -> DatabaseIdentity:
        """Verify and return database identity information."""
        provider = (self.config.provider or "neon").strip().lower()
        if provider not in ("neon", "postgres"):
            raise ValueError(f"Unsupported database provider: {self.config.provider!r}")

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Portable PostgreSQL identity (always queried)
            cur.execute("""
                SELECT
                    current_database() as db_name,
                    version() as server_version,
                    current_user as current_user,
                    inet_server_addr() as server_addr,
                    inet_server_port() as server_port,
                    pg_is_in_recovery() as is_in_recovery
            """)
            row = cur.fetchone()

            neon_project_id = None
            neon_branch_id = None
            neon_branch_name = None
            if provider == "neon":
                cur.execute("""
                    SELECT
                        current_setting('neon.project_id', true) as neon_project_id,
                        current_setting('neon.branch_id', true) as neon_branch_id,
                        current_setting('neon.branch_name', true) as neon_branch_name
                """)
                neon_row = cur.fetchone()
                neon_project_id = neon_row["neon_project_id"] or None
                neon_branch_id = neon_row["neon_branch_id"] or None
                neon_branch_name = neon_row["neon_branch_name"] or None

            # Check read-only status
            cur.execute("SHOW default_transaction_read_only")
            ro_result = cur.fetchone()
            is_read_only = ro_result["default_transaction_read_only"] == "on" if ro_result else False

            # Check transaction state
            cur.execute("SELECT pg_backend_pid()")
            cur.execute("SELECT txid_current_if_assigned()")
            txid_result = cur.fetchone()
            in_transaction = txid_result["txid_current_if_assigned"] is not None

            return DatabaseIdentity(
                database_name=row["db_name"],
                server_version=row["server_version"],
                current_user=row["current_user"],
                server_address=row["server_addr"] or "unknown",
                server_port=row["server_port"] or 5432,
                connection_host=getattr(conn, "info", None) and getattr(conn.info, "host", None),
                neon_project_id=neon_project_id,
                neon_branch_id=neon_branch_id,
                neon_branch_name=neon_branch_name,
                is_read_only=is_read_only,
                in_transaction=in_transaction,
                provider=provider,
                is_in_recovery=bool(row["is_in_recovery"]),
            )

    def validate_identity(self, identity: DatabaseIdentity) -> list[str]:
        """
        Validate database identity against expected values.

        Returns:
            List of validation errors (empty if valid).
        """
        errors = []
        provider = (self.config.provider or "").strip().lower()
        if provider not in ("neon", "postgres"):
            return [f"Unsupported database provider: {self.config.provider!r}"]

        if identity.database_name != self.config.expected_database_name:
            errors.append(
                f"Database name mismatch: expected '{self.config.expected_database_name}', "
                f"got '{identity.database_name}'"
            )

        if provider == "neon":
            if identity.neon_project_id != self.config.expected_neon_project_id:
                errors.append(
                    f"Neon project ID mismatch: expected '{self.config.expected_neon_project_id}', "
                    f"got '{identity.neon_project_id}'"
                )

            if identity.neon_branch_id != self.config.expected_neon_branch_id:
                errors.append(
                    f"Neon branch ID mismatch: expected '{self.config.expected_neon_branch_id}', "
                    f"got '{identity.neon_branch_id}'"
                )

            if identity.neon_branch_name and identity.neon_branch_name != self.config.expected_neon_branch_name:
                errors.append(
                    f"Neon branch name mismatch: expected '{self.config.expected_neon_branch_name}', "
                    f"got '{identity.neon_branch_name}'"
                )

        effective_host = identity.connection_host or identity.server_address
        expected_host = normalize_database_host(self.config.expected_database_host)
        observed_host = normalize_database_host(effective_host)
        if provider == "postgres":
            if not expected_host:
                errors.append("EXPECTED_DATABASE_HOST is required for postgres provider")
            elif observed_host != expected_host:
                errors.append(
                    f"Database host mismatch: expected {self.config.expected_database_host}, got {effective_host}"
                )
        elif expected_host and observed_host != expected_host:
            errors.append(
                f"Database host mismatch: expected {self.config.expected_database_host}, got {effective_host}"
            )

        if identity.is_in_recovery:
            errors.append("Database server is in recovery (not a primary)")

        if not identity.is_read_only:
            errors.append("Connection is not read-only")

        if identity.in_transaction:
            errors.append("Connection is in a transaction (should be autocommit for read-only)")

        return errors

    def get_target_records(self, conn: PgConnection, target_ids: list[int]) -> list[dict[str, Any]]:
        """Fetch full records for target IDs."""
        if not target_ids:
            return []

        placeholders = ','.join(['%s'] * len(target_ids))
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"""
                SELECT
                    id, title, country, degree, funding, funding_type,
                    deadline_date, deadline_display, deadline_precision,
                    status, fully_funded, funding_amount, funding_currency,
                    funding_period, tuition_coverage, living_cost_coverage,
                    travel_coverage, duration, conditions, funding_details,
                    official_source, official_source_url, official_details,
                    applicant_utility, programme_verification,
                    auto_delete_candidate_since, deletion_protected,
                    verification_status, last_verified_at, verified_by,
                    verification_notes, next_verification_due,
                    is_archived, archived_at, archived_reason,
                    image_url, image_source_url, image_source_type,
                    image_kind, image_verified_at, image_alt_text,
                    image_evaluation_status, image_evaluated_at,
                    departments, eligible_fields, eligible_programmes,
                    academic_provenance, region
                FROM scholarships
                WHERE id IN ({placeholders})
                ORDER BY deadline_date
            """, tuple(target_ids))
            return [dict(row) for row in cur.fetchall()]

    def get_all_foreign_keys(self, conn: PgConnection) -> list[ForeignKeyInfo]:
        """Discover ALL foreign keys referencing scholarships.id.

        Handles composite foreign keys by grouping columns by constraint.
        """
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT n.nspname AS table_schema,
                       c.relname AS table_name,
                       fk.conname AS constraint_name,
                       ARRAY(SELECT a.attname
                             FROM unnest(fk.conkey) WITH ORDINALITY AS col(attnum, ord)
                             JOIN pg_attribute a ON a.attrelid = fk.conrelid AND a.attnum = col.attnum
                             ORDER BY col.ord) AS column_names,
                       fn.nspname AS referenced_table_schema,
                       fr.relname AS referenced_table_name,
                       ARRAY(SELECT a.attname
                             FROM unnest(fk.confkey) WITH ORDINALITY AS col(attnum, ord)
                             JOIN pg_attribute a ON a.attrelid = fk.confrelid AND a.attnum = col.attnum
                             ORDER BY col.ord) AS referenced_column_names,
                       CASE WHEN fk.confdeltype = 'c' THEN 'CASCADE'
                            WHEN fk.confdeltype = 'n' THEN 'SET NULL'
                            WHEN fk.confdeltype = 'd' THEN 'SET DEFAULT'
                            WHEN fk.confdeltype = 'r' THEN 'RESTRICT'
                            ELSE 'NO ACTION' END AS on_delete_action,
                       CASE WHEN fk.confupdtype = 'c' THEN 'CASCADE'
                            WHEN fk.confupdtype = 'n' THEN 'SET NULL'
                            WHEN fk.confupdtype = 'd' THEN 'SET DEFAULT'
                            WHEN fk.confupdtype = 'r' THEN 'RESTRICT'
                            ELSE 'NO ACTION' END AS on_update_action
                FROM pg_constraint fk
                JOIN pg_class c ON c.oid = fk.conrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                JOIN pg_class fr ON fr.oid = fk.confrelid
                JOIN pg_namespace fn ON fn.oid = fr.relnamespace
                WHERE fk.contype = 'f'
                  AND fr.relname = 'scholarships'
                  AND EXISTS (
                      SELECT 1 FROM pg_attribute a
                      WHERE a.attrelid = fr.oid AND a.attname = 'id' AND a.attnum > 0
                  )
                  AND EXISTS (
                      SELECT 1 FROM unnest(fk.confkey) AS k(attnum)
                      WHERE k.attnum = (SELECT a.attnum FROM pg_attribute a WHERE a.attrelid = fr.oid AND a.attname = 'id')
                  )
                ORDER BY n.nspname, c.relname, fk.conname
                """
            )

            # Group by schema + table + constraint to handle composite FKs and
            # same-named constraints/tables in different schemas.
            from collections import defaultdict
            fk_groups = defaultdict(list)
            for row in cur.fetchall():
                key = (row["table_schema"], row["table_name"], row["constraint_name"])
                fk_groups[key].append(row)

            results = []
            for (schema_name, table_name, constraint_name), rows in fk_groups.items():
                first_row = rows[0]
                column_names = list(first_row["column_names"] or [])
                referenced_column_names = list(first_row["referenced_column_names"] or [])
                is_composite = len(column_names) > 1

                results.append(
                    ForeignKeyInfo(
                        constraint_name=constraint_name,
                        table_schema=schema_name,
                        table_name=table_name,
                        column_names=column_names,
                        referenced_table_schema=first_row["referenced_table_schema"],
                        referenced_table_name=first_row["referenced_table_name"],
                        referenced_column_names=referenced_column_names,
                        on_delete_action=first_row["on_delete_action"] or "NO ACTION",
                        on_update_action=first_row["on_update_action"] or "NO ACTION",
                        is_cascade=first_row["on_delete_action"] == "CASCADE",
                        is_composite=is_composite,
                    )
                )

            return results
            return results

    def count_references(
        self,
        conn: PgConnection,
        fk: ForeignKeyInfo,
        target_ids: list[int]
    ) -> int:
        """
        Count references to target IDs in a specific table/column(s).

        Handles both single-column and composite foreign keys.
        Uses parameterized query with safe identifier quoting.
        """
        if not target_ids:
            return 0

        # Safely quote identifiers (schema-qualified)
        quoted_table = self._quote_identifier_qualified(fk.table_schema, fk.table_name)
        quoted_columns = [self._quote_identifier(col) for col in fk.column_names]

        placeholders = ','.join(['%s'] * len(target_ids))

        if fk.is_composite:
            # For composite FK: (col1, col2, ...) IN ((id1, id2, ...), ...)
            # We need to check if ANY target_id tuple matches
            # Since we're checking references to scholarships.id (single column),
            # and the FK is composite, we need to check if any of the target_ids
            # appear in the referencing column that maps to scholarships.id
            # For simplicity, we check the first referenced column (which maps to id)
            # But actually, for a composite FK referencing scholarships(id),
            # only one column maps to id, the others map to other columns
            # We'll check the column that corresponds to the 'id' reference
            idx = fk.referenced_column_names.index('id') if 'id' in fk.referenced_column_names else 0
            quoted_column = quoted_columns[idx]
            query = f"SELECT COUNT(*) AS cnt FROM {quoted_table} WHERE {quoted_column} = ANY(%s)"
        else:
            quoted_column = quoted_columns[0]
            query = f"SELECT COUNT(*) AS cnt FROM {quoted_table} WHERE {quoted_column} = ANY(%s)"

        with conn.cursor() as cur:
            cur.execute(query, (list(target_ids),))
            return cur.fetchone()["cnt"]

    def count_references_per_target(
        self,
        conn: PgConnection,
        fk: ForeignKeyInfo,
        target_ids: list[int]
    ) -> dict[int, int]:
        """
        Count references for EACH target ID individually.

        Returns dict mapping target_id -> count for this FK.
        """
        if not target_ids:
            return {}

        quoted_table = self._quote_identifier_qualified(fk.table_schema, fk.table_name)

        if fk.is_composite:
            idx = fk.referenced_column_names.index('id') if 'id' in fk.referenced_column_names else 0
            quoted_column = self._quote_identifier(fk.column_names[idx])
        else:
            quoted_column = self._quote_identifier(fk.column_names[0])

        results = {}
        with conn.cursor() as cur:
            for tid in target_ids:
                cur.execute(
                    f"SELECT COUNT(*) AS cnt FROM {quoted_table} WHERE {quoted_column} = %s",
                    (tid,)
                )
                results[tid] = cur.fetchone()["cnt"]
        return results

    def count_all_references(
        self,
        conn: PgConnection,
        target_ids: list[int]
    ) -> dict[str, int]:
        """Count references across all referencing tables."""
        fks = self.get_all_foreign_keys(conn)
        results = {}

        for fk in fks:
            count = self.count_references(conn, fk, target_ids)
            if fk.is_composite:
                key = f"{fk.table_name}.({','.join(fk.column_names)})"
            else:
                key = f"{fk.table_name}.{fk.column_names[0]}"
            results[key] = count

        return results

    def count_all_references_per_target(
        self,
        conn: PgConnection,
        target_ids: list[int]
    ) -> dict[int, dict[str, int]]:
        """
        Count references for EACH target ID across ALL referencing tables.

        Returns:
            dict mapping target_id -> {fk_key -> count}
        """
        fks = self.get_all_foreign_keys(conn)
        results = {tid: {} for tid in target_ids}

        for fk in fks:
            if fk.is_composite:
                key = f"{fk.table_name}.({','.join(fk.column_names)})"
            else:
                key = f"{fk.table_name}.{fk.column_names[0]}"

            per_target = self.count_references_per_target(conn, fk, target_ids)
            for tid, count in per_target.items():
                results[tid][key] = count

        return results

    def verify_target_existence(
        self,
        conn: PgConnection,
        target_ids: list[int]
    ) -> tuple[set[int], set[int]]:
        """
        Verify which target IDs exist in the database.

        Returns:
            Tuple of (found_ids, missing_ids)
        """
        if not target_ids:
            return set(), set()

        placeholders = ','.join(['%s'] * len(target_ids))
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id FROM scholarships WHERE id IN ({placeholders})",
                (tuple(target_ids),)
            )
            found = {row["id"] for row in cur.fetchall()}

        expected = set(target_ids)
        missing = expected - found
        return found, missing

    def get_scholarship_count(self, conn: PgConnection) -> int:
        """Get total scholarship count."""
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM scholarships")
            return cur.fetchone()["cnt"]

    def execute_in_transaction(
        self,
        conn: PgConnection,
        operations: list[tuple[str, tuple]]
    ) -> list[Any]:
        """
        Execute multiple operations in a single transaction.

        Args:
            conn: Connection with autocommit=False
            operations: List of (sql, params) tuples

        Returns:
            List of results from each operation
        """
        results = []
        with conn.cursor() as cur:
            for sql, params in operations:
                cur.execute(sql, params)
                try:
                    results.append(cur.fetchall())
                except psycopg2.ProgrammingError:
                    results.append(None)
        return results

    @staticmethod
    def _quote_identifier_qualified(schema: str, table: str) -> str:
        """Safely quote a schema-qualified PostgreSQL identifier."""
        return f"{DatabaseAccessor._quote_identifier(schema)}.{DatabaseAccessor._quote_identifier(table)}"

    @staticmethod
    def _quote_identifier(identifier: str) -> str:
        """Safely quote a PostgreSQL identifier.

        Only allows the character set PostgreSQL accepts unquoted or as safe
        quoted identifiers; schema/table/column names with dots are rejected.
        """
        if not identifier or not all(c.isalnum() or c in "_" for c in identifier):
            raise ValueError(f"Invalid identifier: {identifier!r}")
        return '"' + identifier.replace('"', '""') + '"'


    def get_evidence_by_scholarship_ids(
        self,
        conn: PgConnection,
        target_ids: list[int]
    ) -> list[dict[str, Any]]:
        """Fetch authoritative evidence rows for target scholarships.

        Returns list of dicts with keys matching scholarship_evidence table columns.
        Fail closed: database errors propagate.
        """
        if not target_ids:
            return []
        placeholders = ",".join(["%s"] * len(target_ids))
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"SELECT scholarship_id, application_cycle, official_domain, official_url, "
                f"source_title, deadline, deadline_precision, supporting_excerpt, excerpt_hash, "
                f"retrieval_date, reviewer, decision "
                f"FROM scholarship_evidence WHERE scholarship_id = ANY(%s) "
                f"ORDER BY scholarship_id, application_cycle, deadline",
                (list(target_ids),)
            )
            return [dict(row) for row in cur.fetchall()]


def create_accessor(config: DatabaseConfig) -> DatabaseAccessor:
    """Factory function to create a DatabaseAccessor."""
    return DatabaseAccessor(config)