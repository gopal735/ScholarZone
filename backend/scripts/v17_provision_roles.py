#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

RO_ROLE = "scholarzone_v17_ro"
BACKUP_ROLE = "scholarzone_v17_backup"
ALL_ROLES = (RO_ROLE, BACKUP_ROLE)
TRANSFER_RECIPIENT = "v17-transfer@scholarzone.local"
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
ENCRYPTED_OUTPUT = BACKEND_DIR / "v17_provisioning.gpg"
IDENTITY_OUTPUT = BACKEND_DIR / "v17_provisioning_identity.json"
EXPECTED_IDENTITY = {
    "project_id": "noisy-voice-39538737",
    "branch_id": "br-weathered-river-ayi29isd",
    "database": "neondb",
    "host": "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech",
}
WRITE_TABLE_PRIVILEGES = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
)


def _normalise_dsn(raw: str) -> str:
    text = raw.strip()
    if text.startswith("postgresql+"):
        _, _, rest = text.partition("://")
        return "postgresql://" + rest
    if text.startswith("postgres://"):
        return "postgresql://" + text[len("postgres://") :]
    return text


def _safe_error(exc: BaseException, secrets_to_redact: list[str]) -> str:
    message = str(exc)
    for secret in secrets_to_redact:
        if secret:
            message = message.replace(secret, "[redacted]")
    message = re.sub(
        r"postgres(?:ql)?(?:\+[a-z0-9_]+)?://[^\s'\"]+",
        "postgresql://[redacted]",
        message,
        flags=re.IGNORECASE,
    )
    message = re.sub(r"(?i)(password\s*=\s*)\S+", r"\1[redacted]", message)
    message = re.sub(r"(?i)(PASSWORD\s+)'[^']*'", r"\1'[redacted]'", message)
    return f"{type(exc).__name__}: {message}"


def _replace_credentials(dsn: str, user: str, password: str) -> str:
    parts = urlsplit(dsn)
    host_part = parts.netloc.rsplit("@", 1)[-1]
    netloc = f"{quote(user, safe='')}:{quote(password, safe='')}@{host_part}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _connect(dsn: str):
    import psycopg2

    return psycopg2.connect(_normalise_dsn(dsn))


def _role_exists(cur, role: str) -> bool:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
    return cur.fetchone() is not None


def _apply_role(cur, role: str, password: str, is_backup: bool, database: str) -> dict:
    from psycopg2 import sql

    if _role_exists(cur, role):
        operation = "updated"
        cur.execute(
            sql.SQL(
                "ALTER ROLE {} WITH LOGIN PASSWORD {} "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
    else:
        operation = "created"
        cur.execute(
            sql.SQL(
                "CREATE ROLE {} WITH LOGIN PASSWORD {} "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(role), sql.Literal(password))
        )

    cur.execute(
        """
        SELECT r.rolname
        FROM pg_auth_members m
        JOIN pg_roles r ON r.oid = m.roleid
        JOIN pg_roles u ON u.oid = m.member
        WHERE u.rolname = %s
        ORDER BY r.rolname
        """,
        (role,),
    )
    removed_memberships = [row[0] for row in cur.fetchall()]
    for parent_role in removed_memberships:
        cur.execute(
            sql.SQL("REVOKE {} FROM {}").format(
                sql.Identifier(parent_role), sql.Identifier(role)
            )
        )

    cur.execute(
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = 'on'").format(
            sql.Identifier(role)
        )
    )
    cur.execute(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), sql.Identifier(role)
        )
    )
    cur.execute(
        sql.SQL("REVOKE CREATE ON DATABASE {} FROM {}").format(
            sql.Identifier(database), sql.Identifier(role)
        )
    )
    cur.execute(
        sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(
            sql.Identifier(role)
        )
    )
    cur.execute(
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role))
    )
    cur.execute(
        sql.SQL(
            "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {}"
        ).format(sql.Identifier(role))
    )
    cur.execute(
        sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(
            sql.Identifier(role)
        )
    )
    cur.execute(
        sql.SQL(
            "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {}"
        ).format(sql.Identifier(role))
    )
    if is_backup:
        cur.execute(
            sql.SQL("GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                sql.Identifier(role)
            )
        )

    return {"operation": operation, "removed_role_memberships": removed_memberships}


def _provision_roles(owner_dsn: str, ro_password: str, backup_password: str) -> dict:
    conn = _connect(owner_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            database = cur.fetchone()[0]
            result = {}
            for role, password, is_backup in (
                (RO_ROLE, ro_password, False),
                (BACKUP_ROLE, backup_password, True),
            ):
                result[role] = _apply_role(cur, role, password, is_backup, database)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _collect_identity(owner_dsn: str) -> dict:
    conn = _connect(owner_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_user, current_database(), "
                "current_setting('neon.project_id', true), "
                "current_setting('neon.branch_id', true), "
                "current_setting('neon.branch_name', true)"
            )
            owner, database, project_id, branch_id, branch_name = cur.fetchone()
        return {
            "owner_current_user": owner,
            "project_id": project_id,
            "branch_id": branch_id,
            "branch_name": branch_name,
            "database": database,
            "host": conn.info.host,
            "port": int(conn.info.port) if conn.info.port is not None else None,
        }
    finally:
        conn.close()


def _verify_identity(identity: dict) -> None:
    checks = (
        ("project_id", identity.get("project_id")),
        ("branch_id", identity.get("branch_id")),
        ("database", identity.get("database")),
    )
    for key, actual in checks:
        if actual != EXPECTED_IDENTITY[key]:
            raise RuntimeError(
                f"Connected database identity mismatch for {key}: "
                f"expected {EXPECTED_IDENTITY[key]!r}, got {actual!r}"
            )
    actual_host = (identity.get("host") or "").lower()
    if actual_host != EXPECTED_IDENTITY["host"].lower():
        raise RuntimeError(
            "Connected database identity mismatch for host: "
            f"expected {EXPECTED_IDENTITY['host']!r}, got {identity.get('host')!r}"
        )


def _inspect_role(
    role_dsn: str,
    role: str,
    is_backup: bool,
    secrets_to_redact: list[str],
) -> dict:
    from psycopg2 import sql

    conn = _connect(role_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_user, current_database(), "
                "current_setting('default_transaction_read_only')"
            )
            current_user, current_database, default_read_only = cur.fetchone()

            cur.execute(
                """
                SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb,
                       rolcanlogin, rolreplication, rolbypassrls
                FROM pg_roles
                WHERE rolname = current_user
                """
            )
            attr_row = cur.fetchone()
            attributes = {
                "superuser": bool(attr_row[0]),
                "inherit": bool(attr_row[1]),
                "createrole": bool(attr_row[2]),
                "createdb": bool(attr_row[3]),
                "can_login": bool(attr_row[4]),
                "replication": bool(attr_row[5]),
                "bypassrls": bool(attr_row[6]),
            }

            cur.execute(
                """
                SELECT r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                       r.rolreplication, r.rolbypassrls
                FROM pg_auth_members m
                JOIN pg_roles r ON r.oid = m.roleid
                WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = current_user)
                ORDER BY r.rolname
                """
            )
            membership_rows = cur.fetchall()
            member_of = [row[0] for row in membership_rows]
            member_of_privileged = [
                row[0]
                for row in membership_rows
                if any(bool(value) for value in row[1:])
            ]

            cur.execute(
                """
                SELECT nspname,
                       has_schema_privilege(current_user, nspname, 'USAGE'),
                       has_schema_privilege(current_user, nspname, 'CREATE')
                FROM pg_namespace
                WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
                ORDER BY nspname
                """
            )
            schema_grants = [
                {"name": row[0], "usage": bool(row[1]), "create": bool(row[2])}
                for row in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT c.relname,
                       has_table_privilege(current_user, c.oid, 'SELECT'),
                       has_table_privilege(current_user, c.oid, 'INSERT'),
                       has_table_privilege(current_user, c.oid, 'UPDATE'),
                       has_table_privilege(current_user, c.oid, 'DELETE'),
                       has_table_privilege(current_user, c.oid, 'TRUNCATE'),
                       has_table_privilege(current_user, c.oid, 'REFERENCES'),
                       has_table_privilege(current_user, c.oid, 'TRIGGER'),
                       has_any_column_privilege(current_user, c.oid, 'INSERT'),
                       has_any_column_privilege(current_user, c.oid, 'UPDATE'),
                       has_any_column_privilege(current_user, c.oid, 'REFERENCES')
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                ORDER BY c.relname
                """
            )
            table_rows = cur.fetchall()
            table_names = [row[0] for row in table_rows]
            select_all_public_tables = all(bool(row[1]) for row in table_rows)
            any_table_write_privilege = any(
                any(bool(value) for value in row[2:])
                for row in table_rows
            )
            write_privilege_tables = [
                row[0]
                for row in table_rows
                if any(bool(value) for value in row[2:])
            ]

            cur.execute(
                """
                SELECT c.relname,
                       has_sequence_privilege(current_user, c.oid, 'SELECT'),
                       has_sequence_privilege(current_user, c.oid, 'USAGE'),
                       has_sequence_privilege(current_user, c.oid, 'UPDATE')
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'S'
                ORDER BY c.relname
                """
            )
            sequence_rows = cur.fetchall()
            select_all_public_sequences = all(bool(row[1]) for row in sequence_rows)
            any_sequence_usage_privilege = any(bool(row[2]) for row in sequence_rows)
            any_sequence_update_privilege = any(bool(row[3]) for row in sequence_rows)
            sequence_privilege_names = [
                row[0] for row in sequence_rows if bool(row[1]) or bool(row[2]) or bool(row[3])
            ]

            select_probe_table = table_names[0] if table_names else None
            select_probe_ok = True
            select_probe_error = None
            if select_probe_table is not None:
                try:
                    cur.execute(
                        sql.SQL("SELECT 1 FROM {}.{} LIMIT 1").format(
                            sql.Identifier("public"),
                            sql.Identifier(select_probe_table),
                        )
                    )
                    cur.fetchall()
                except Exception as exc:
                    select_probe_ok = False
                    select_probe_error = _safe_error(exc, secrets_to_redact)

            any_write_privilege = bool(
                any_table_write_privilege
                or any_sequence_usage_privilege
                or any_sequence_update_privilege
            )

            if is_backup:
                verification_ok = bool(
                    current_user == role
                    and default_read_only == "on"
                    and attributes["can_login"]
                    and not attributes["superuser"]
                    and not attributes["createdb"]
                    and not attributes["createrole"]
                    and not attributes["replication"]
                    and not attributes["bypassrls"]
                    and not member_of_privileged
                    and select_all_public_tables
                    and select_all_public_sequences
                    and not any_write_privilege
                    and select_probe_ok
                    and any(
                        grant["name"] == "public" and grant["usage"]
                        for grant in schema_grants
                    )
                    and not any(grant["create"] for grant in schema_grants)
                )
            else:
                verification_ok = bool(
                    current_user == role
                    and default_read_only == "on"
                    and attributes["can_login"]
                    and not attributes["superuser"]
                    and not attributes["createdb"]
                    and not attributes["createrole"]
                    and not attributes["replication"]
                    and not attributes["bypassrls"]
                    and not member_of_privileged
                    and select_all_public_tables
                    and not any_write_privilege
                    and select_probe_ok
                    and not any(sequence_privilege_names)
                    and any(
                        grant["name"] == "public" and grant["usage"]
                        for grant in schema_grants
                    )
                    and not any(grant["create"] for grant in schema_grants)
                )

            return {
                "role": role,
                "exists": True,
                "current_user": current_user,
                "current_database": current_database,
                "default_transaction_read_only": default_read_only,
                "attributes": attributes,
                "memberships": {
                    "member_of": member_of,
                    "member_of_privileged": member_of_privileged,
                },
                "schema_grants": schema_grants,
                "table_privileges": {
                    "public_table_count": len(table_names),
                    "select_all_public_tables": select_all_public_tables,
                    "any_write_privilege": any_table_write_privilege,
                    "tables_with_write_privilege": write_privilege_tables,
                    "checked_write_privileges": list(WRITE_TABLE_PRIVILEGES),
                },
                "sequence_privileges": {
                    "public_sequence_count": len(sequence_rows),
                    "select_all_public_sequences": select_all_public_sequences,
                    "any_usage_privilege": any_sequence_usage_privilege,
                    "any_update_privilege": any_sequence_update_privilege,
                    "sequences_with_any_privilege": sequence_privilege_names,
                },
                "select_probe": {
                    "table": select_probe_table,
                    "ok": select_probe_ok,
                    "error": select_probe_error,
                },
                "any_write_privilege": any_write_privilege,
                "verification_ok": verification_ok,
            }
    finally:
        conn.close()


def _encrypt_payload(payload: dict) -> None:
    gpg = shutil.which("gpg") or shutil.which("gpg2")
    if not gpg:
        raise RuntimeError("gpg executable was not found")

    fd, plaintext_path = tempfile.mkstemp(prefix="sz-v17-payload-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        ENCRYPTED_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        completed = subprocess.run(
            [
                gpg,
                "--batch",
                "--yes",
                "--trust-model",
                "always",
                "--encrypt",
                "--recipient",
                TRANSFER_RECIPIENT,
                "--output",
                str(ENCRYPTED_OUTPUT),
                plaintext_path,
            ],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if completed.returncode != 0:
            stderr_line = (completed.stderr or "").strip().splitlines()
            detail = stderr_line[0] if stderr_line else "unknown gpg failure"
            raise RuntimeError(f"gpg encryption failed: {detail}")
    finally:
        try:
            os.unlink(plaintext_path)
        except FileNotFoundError:
            pass


def _write_identity(report: dict) -> None:
    IDENTITY_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    IDENTITY_OUTPUT.write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )


def main() -> int:
    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    generated_at = datetime.now(timezone.utc).isoformat()
    report: dict = {
        "generated_at": generated_at,
        "status": "starting",
        "identity": None,
        "roles": {},
        "provisioning": {},
    }
    secrets_to_redact: list[str] = [raw_dsn]
    if not raw_dsn:
        report["status"] = "error"
        report["error"] = {
            "type": "MissingConfiguration",
            "message": "SCHOLARZONE_DATABASE_URL is not set",
        }
        _write_identity(report)
        print(json.dumps({"error": report["error"]}))
        return 1

    ro_password = secrets.token_urlsafe(32)
    backup_password = secrets.token_urlsafe(32)
    ro_url = _replace_credentials(raw_dsn, RO_ROLE, ro_password)
    backup_url = _replace_credentials(raw_dsn, BACKUP_ROLE, backup_password)
    secrets_to_redact.extend([ro_password, backup_password, ro_url, backup_url])

    try:
        identity = _collect_identity(raw_dsn)
        report["identity"] = identity
        _verify_identity(identity)

        provisioning = _provision_roles(raw_dsn, ro_password, backup_password)
        report["provisioning"] = provisioning

        verification = {
            RO_ROLE: _inspect_role(ro_url, RO_ROLE, False, secrets_to_redact),
            BACKUP_ROLE: _inspect_role(
                backup_url, BACKUP_ROLE, True, secrets_to_redact
            ),
        }
        report["roles"] = verification

        if not all(item.get("verification_ok") for item in verification.values()):
            report["status"] = "verification_failed"
            _write_identity(report)
            print(
                json.dumps(
                    {
                        "error": {
                            "type": "RoleVerificationFailed",
                            "message": "One or more provisioned roles failed verification",
                        },
                        "verification": {
                            role: {
                                "verification_ok": item.get("verification_ok"),
                                "default_transaction_read_only": item.get(
                                    "default_transaction_read_only"
                                ),
                                "any_write_privilege": item.get(
                                    "any_write_privilege"
                                ),
                            }
                            for role, item in verification.items()
                        },
                    },
                    sort_keys=True,
                )
            )
            return 1

        payload = {
            "generated_at": generated_at,
            "identity": {
                "project_id": identity["project_id"],
                "branch_id": identity["branch_id"],
                "branch_name": identity["branch_name"],
                "database": identity["database"],
                "host": identity["host"],
                "port": identity["port"],
            },
            "database_urls": {
                RO_ROLE: ro_url,
                BACKUP_ROLE: backup_url,
            },
        }
        _encrypt_payload(payload)
        report["status"] = "ok"
        _write_identity(report)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "roles": {
                        role: {
                            "verification_ok": item["verification_ok"],
                            "current_user": item["current_user"],
                            "default_transaction_read_only": item[
                                "default_transaction_read_only"
                            ],
                            "any_write_privilege": item["any_write_privilege"],
                        }
                        for role, item in verification.items()
                    },
                },
                sort_keys=True,
            )
        )
        return 0
    except Exception as exc:
        safe = _safe_error(exc, secrets_to_redact)
        report["status"] = "error"
        report["error"] = safe
        _write_identity(report)
        print(json.dumps({"error": safe}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
