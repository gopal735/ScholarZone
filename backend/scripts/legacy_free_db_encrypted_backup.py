#!/usr/bin/env python3
"""Create an encrypted, read-only backup of the historical free database.

The repository-level ``SCHOLARZONE_DATABASE_URL`` secret is read from the
environment. Its connection parameters are placed into in-memory libpq ``PG*``
environment variables for ``pg_dump``; the DSN is never passed as a process
argument and never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from legacy_free_db_backup_crypto import (  # noqa: E402
    encrypt_file,
    load_public_key,
    public_key_fingerprint,
)


EXPECTED_PROJECT_ID = "noisy-voice-39538737"
EXPECTED_BRANCH_ID = "br-weathered-river-ayi29isd"
EXPECTED_SERVER_MAJOR = 18
EXPECTED_TABLE_COUNT = 31
EXPECTED_TOTAL_ROWS = 5127
EXPECTED_SCHOLARSHIPS_ROWS = 339
PG_DUMP_MAJOR = 18
CONNECT_TIMEOUT_SECONDS = 15
STATEMENT_TIMEOUT_MS = 30000
LOCK_TIMEOUT_MS = 10000
CONNECT_TIMEOUT_VALUE = 30
LOCK_WAIT_TIMEOUT_MS = 60000

DSN_QUERY_LIBPQ_ENV = {
    "application_name": "PGAPPNAME",
    "channel_binding": "PGCHANNELBINDING",
    "connect_timeout": "PGCONNECT_TIMEOUT",
    "gssencmode": "PGGSSENCMODE",
    "hostaddr": "PGHOSTADDR",
    "krbsrvname": "PGKRBSRVNAME",
    "options": "PGOPTIONS",
    "require_auth": "PGREQUIREAUTH",
    "sslcert": "PGSSLCERT",
    "sslkey": "PGSSLKEY",
    "sslmode": "PGSSLMODE",
    "sslnegotiation": "PGSSLNEGOTIATION",
    "sslrootcert": "PGSSLROOTCERT",
    "target_session_attrs": "PGTARGETSESSIONATTRS",
}
PG_ENV_KEYS_TO_REMOVE = (
    "PGHOST",
    "PGHOSTADDR",
    "PGPORT",
    "PGDATABASE",
    "PGUSER",
    "PGPASSWORD",
    "PGPASSFILE",
    "PGSERVICE",
    "PGSERVICEFILE",
    "PGSYSCONFDIR",
    "PGOPTIONS",
    "PGAPPNAME",
    "PGCONNECT_TIMEOUT",
    "PGSSLMODE",
    "PGSSLROOTCERT",
    "PGSSLCERT",
    "PGSSLKEY",
    "PGSSLNEGOTIATION",
    "PGCHANNELBINDING",
    "PGGSSENCMODE",
    "PGREQUIREAUTH",
    "PGKRBSRVNAME",
    "PGTARGETSESSIONATTRS",
)
DUMP_FLAGS = (
    "--format=custom",
    "--compress=6",
    "--no-owner",
    "--no-privileges",
    "--serializable-deferrable",
    f"--lock-wait-timeout={LOCK_WAIT_TIMEOUT_MS}",
)


def _redact(value: object, secrets: list[str]) -> str:
    text = "" if value is None else str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    text = re.sub(r"(?i)postgres(?:ql)?(?:\+[a-z0-9_]+)?://\S+", "***", text)
    return " ".join(text.split())


def _sanitized_error(exc: BaseException, secrets: list[str]) -> str:
    diag = getattr(exc, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag is not None else None
    sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
    detail = primary or str(exc)
    prefix = type(exc).__name__
    if sqlstate:
        prefix += f" (SQLSTATE {sqlstate})"
    return f"{prefix}: {_redact(detail, secrets)}"


def _parse_dsn(raw_dsn: str) -> tuple[str, dict[str, str], list[str]]:
    dsn = raw_dsn.strip()
    if dsn.startswith("postgresql+psycopg://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg://") :]
    elif dsn.startswith("postgresql+psycopg2://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg2://") :]

    parsed = urlsplit(dsn)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ValueError("SCHOLARZONE_DATABASE_URL is not a PostgreSQL URL")

    host = parsed.hostname or ""
    port = parsed.port or 5432
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    database = unquote(parsed.path.lstrip("/"))
    if not host:
        raise ValueError("SCHOLARZONE_DATABASE_URL has no host")
    if not username:
        raise ValueError("SCHOLARZONE_DATABASE_URL has no username")
    if not database:
        raise ValueError("SCHOLARZONE_DATABASE_URL has no database name")

    secrets = [
        raw_dsn,
        dsn,
        parsed.username or "",
        parsed.password or "",
        username,
        password,
    ]

    env = os.environ.copy()
    for key in PG_ENV_KEYS_TO_REMOVE:
        env.pop(key, None)
    env.pop("PGSERVICE", None)
    env.pop("PGSERVICEFILE", None)
    env.pop("PGSYSCONFDIR", None)
    env.update(
        {
            "PGHOST": host,
            "PGPORT": str(port),
            "PGUSER": username,
            "PGDATABASE": database,
            "PGCONNECT_TIMEOUT": str(CONNECT_TIMEOUT_VALUE),
            "PGAPPNAME": "legacy_free_db_encrypted_backup",
        }
    )
    if password:
        env["PGPASSWORD"] = password

    extra_options = ""
    for name, value in parse_qsl(parsed.query, keep_blank_values=True):
        env_name = DSN_QUERY_LIBPQ_ENV.get(name)
        if env_name is None:
            raise ValueError(f"unsupported DSN query parameter: {name}")
        if env_name == "PGOPTIONS":
            extra_options = value
        else:
            env[env_name] = value

    read_only_options = "-c default_transaction_read_only=on"
    env["PGOPTIONS"] = (
        f"{extra_options} {read_only_options}".strip()
        if extra_options
        else read_only_options
    )

    return dsn, env, secrets


def _pg_dump_version(pg_dump_binary: str, secrets: list[str]) -> str:
    try:
        completed = subprocess.run(
            [pg_dump_binary, "--version"],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception as exc:  # noqa: BLE001 - sanitized below
        raise RuntimeError(
            f"unable to execute pg_dump: {_sanitized_error(exc, secrets)}"
        ) from exc
    version = completed.stdout.strip()
    match = re.search(r"\(PostgreSQL\)\s+(\d+)\.(\d+)", version)
    if not match:
        raise RuntimeError(f"unrecognized pg_dump version output: {version}")
    if int(match.group(1)) != PG_DUMP_MAJOR:
        raise RuntimeError(
            f"pg_dump major version {match.group(1)} is incompatible; "
            f"PostgreSQL {PG_DUMP_MAJOR} client is required"
        )
    return version


def _server_major(version_text: str) -> int:
    match = re.search(r"PostgreSQL\s+(\d+)", version_text)
    if not match:
        raise RuntimeError(f"unrecognized PostgreSQL server version: {version_text}")
    return int(match.group(1))


def _secure_wipe(path: Path) -> None:
    if not path.exists():
        return
    size = path.stat().st_size
    try:
        with open(path, "r+b", buffering=0) as handle:
            remaining = size
            while remaining > 0:
                block = os.urandom(min(1024 * 1024, remaining))
                handle.write(block)
                remaining -= len(block)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        path.unlink(missing_ok=True)


def _query_source(
    dsn: str, secrets: list[str]
) -> tuple[dict, dict[str, int]]:
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("psycopg is required for source validation") from exc

    try:
        conn = psycopg.connect(
            dsn,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            application_name="legacy_free_db_encrypted_backup",
        )
    except Exception as exc:  # noqa: BLE001 - sanitized below
        raise RuntimeError(
            f"source connection failed: {_sanitized_error(exc, secrets)}"
        ) from exc

    try:
        conn.read_only = True
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'")
            cur.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
            cur.execute("SELECT version()")
            row = cur.fetchone()
            version_text = row[0] if row else ""
            cur.execute(
                "SELECT current_setting('neon.project_id', true), "
                "current_setting('neon.branch_id', true), "
                "current_setting('neon.branch_name', true)"
            )
            identity_row = cur.fetchone() or (None, None, None)
            project_id, branch_id, branch_name = identity_row

            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' "
                "AND table_type = 'BASE TABLE' "
                "ORDER BY table_name"
            )
            tables = [table_row[0] for table_row in cur.fetchall()]
            counts: dict[str, int] = {}
            for table in tables:
                identifier = 'public."' + table.replace('"', '""') + '"'
                cur.execute(f"SELECT COUNT(*) FROM {identifier}")
                counts[table] = int(cur.fetchone()[0])
        conn.rollback()
    except Exception as exc:  # noqa: BLE001 - sanitized below
        raise RuntimeError(
            f"source validation failed: {_sanitized_error(exc, secrets)}"
        ) from exc
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        conn.close()

    if project_id != EXPECTED_PROJECT_ID:
        raise RuntimeError(
            f"source project id mismatch: expected {EXPECTED_PROJECT_ID}, "
            f"got {project_id or 'unavailable'}"
        )
    if branch_id != EXPECTED_BRANCH_ID:
        raise RuntimeError(
            f"source branch id mismatch: expected {EXPECTED_BRANCH_ID}, "
            f"got {branch_id or 'unavailable'}"
        )
    if _server_major(version_text) != EXPECTED_SERVER_MAJOR:
        raise RuntimeError(
            f"source PostgreSQL major version mismatch: expected "
            f"{EXPECTED_SERVER_MAJOR}, got {version_text}"
        )

    source = {
        "classification": "historical free database (not current Production)",
        "provider": "neon",
        "project_id": project_id,
        "branch_id": branch_id,
        "branch_name": branch_name or None,
        "postgresql_version": version_text,
        "table_count": len(tables),
        "total_rows": sum(counts.values()),
        "scholarships_rows": counts.get("scholarships"),
        "tables": counts,
    }
    return source, counts


def _run_pg_dump(
    pg_dump_binary: str,
    plaintext_path: Path,
    pg_env: dict[str, str],
    secrets: list[str],
) -> None:
    command = [
        pg_dump_binary,
        *DUMP_FLAGS,
        f"--file={plaintext_path}",
    ]
    try:
        completed = subprocess.run(
            command,
            env=pg_env,
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception as exc:  # noqa: BLE001 - sanitized below
        raise RuntimeError(
            f"pg_dump execution failed: {_sanitized_error(exc, secrets)}"
        ) from exc
    if completed.returncode != 0:
        stderr = _redact(completed.stderr, secrets)
        stdout = _redact(completed.stdout, secrets)
        detail = stderr or stdout or "no output"
        raise RuntimeError(
            f"pg_dump exited with code {completed.returncode}: {detail}"
        )
    if not plaintext_path.exists() or plaintext_path.stat().st_size == 0:
        raise RuntimeError("pg_dump produced no output")
    with open(plaintext_path, "rb") as handle:
        if handle.read(5) != b"PGDMP":
            raise RuntimeError("pg_dump output is not a PostgreSQL custom archive")


def _write_checksum(path: Path, checksum: str, filename: str) -> None:
    path.write_text(f"{checksum}  {filename}\n", encoding="ascii")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--pg-dump", default="pg_dump")
    parser.add_argument("--label")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    raw_dsn = os.environ.get("SCHOLARZONE_DATABASE_URL", "").strip()
    if not raw_dsn:
        print("ERROR: SCHOLARZONE_DATABASE_URL is not set", file=sys.stderr)
        return 1

    secrets: list[str] = [raw_dsn]
    try:
        dsn, pg_env, dsn_secrets = _parse_dsn(raw_dsn)
        secrets.extend(dsn_secrets)
    except Exception as exc:  # noqa: BLE001 - no secret values included
        print(f"ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
        return 1

    label = args.label or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if not re.fullmatch(r"[0-9A-Za-z._-]+", label):
        print("ERROR: invalid artifact label", file=sys.stderr)
        return 1

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    public_key_path = args.public_key.resolve()
    public_key = load_public_key(public_key_path)
    fingerprint = public_key_fingerprint(public_key)

    encrypted_name = f"legacy-free-db-{label}.dump.enc"
    checksum_name = f"{encrypted_name}.sha256"
    manifest_name = f"legacy-free-db-{label}.manifest.json"
    encrypted_path = output_dir / encrypted_name
    checksum_path = output_dir / checksum_name
    manifest_path = output_dir / manifest_name

    created_files: list[Path] = []
    plaintext_dir = Path(tempfile.mkdtemp(prefix="legacy-free-db-plaintext-"))
    plaintext_path = plaintext_dir / f"legacy-free-db-{label}.dump"
    try:
        pg_dump_version = _pg_dump_version(args.pg_dump, secrets)
        source, counts = _query_source(dsn, secrets)

        if source["table_count"] != EXPECTED_TABLE_COUNT:
            print(
                "WARNING: public table count differs from discovered baseline: "
                f"expected {EXPECTED_TABLE_COUNT}, got {source['table_count']}",
                file=sys.stderr,
            )
        if source["total_rows"] != EXPECTED_TOTAL_ROWS:
            print(
                "WARNING: total row count differs from discovered baseline: "
                f"expected {EXPECTED_TOTAL_ROWS}, got {source['total_rows']}",
                file=sys.stderr,
            )
        if source["scholarships_rows"] != EXPECTED_SCHOLARSHIPS_ROWS:
            print(
                "WARNING: scholarships row count differs from discovered baseline: "
                f"expected {EXPECTED_SCHOLARSHIPS_ROWS}, "
                f"got {source['scholarships_rows']}",
                file=sys.stderr,
            )

        _run_pg_dump(args.pg_dump, plaintext_path, pg_env, secrets)
        encryption = encrypt_file(plaintext_path, encrypted_path, public_key)
        created_files.append(encrypted_path)
        _secure_wipe(plaintext_path)
        plaintext_verified_delete = not plaintext_path.exists()
        if not plaintext_verified_delete:
            raise RuntimeError("plaintext dump could not be deleted")

        ciphertext_sha256 = _sha256_file(encrypted_path)
        if ciphertext_sha256 != encryption["ciphertext_sha256"]:
            raise RuntimeError("ciphertext checksum mismatch after encryption")

        _write_checksum(checksum_path, ciphertext_sha256, encrypted_name)
        created_files.append(checksum_path)

        source["expected"] = {
            "project_id": EXPECTED_PROJECT_ID,
            "branch_id": EXPECTED_BRANCH_ID,
            "postgresql_major": EXPECTED_SERVER_MAJOR,
            "table_count": EXPECTED_TABLE_COUNT,
            "total_rows": EXPECTED_TOTAL_ROWS,
            "scholarships_rows": EXPECTED_SCHOLARSHIPS_ROWS,
        }
        source["matches_expected"] = {
            "identity": True,
            "table_count": source["table_count"] == EXPECTED_TABLE_COUNT,
            "total_rows": source["total_rows"] == EXPECTED_TOTAL_ROWS,
            "scholarships_rows": (
                source["scholarships_rows"] == EXPECTED_SCHOLARSHIPS_ROWS
            ),
        }

        manifest = {
            "manifest_version": 1,
            "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "workflow": {
                "repository": os.environ.get("GITHUB_REPOSITORY"),
                "run_id": os.environ.get("GITHUB_RUN_ID"),
                "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
                "sha": os.environ.get("GITHUB_SHA"),
                "ref": os.environ.get("GITHUB_REF"),
            },
            "source": source,
            "dump": {
                "format": "pg_dump custom archive",
                "pg_dump_version": pg_dump_version,
                "flags": list(DUMP_FLAGS),
                "plaintext_bytes": encryption["plaintext_bytes"],
                "plaintext_sha256": encryption["plaintext_sha256"],
                "plaintext_securely_deleted": plaintext_verified_delete,
            },
            "encryption": {
                "format": encryption["format"],
                "algorithm": encryption["algorithm"],
                "recipient_public_key_fingerprint_sha256": fingerprint,
                "ciphertext_file": encrypted_name,
                "ciphertext_bytes": encryption["ciphertext_bytes"],
                "ciphertext_sha256": ciphertext_sha256,
            },
        }
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        created_files.append(manifest_path)

        summary = {
            "status": "ok",
            "source_project_id": source["project_id"],
            "source_branch_id": source["branch_id"],
            "table_count": source["table_count"],
            "total_rows": source["total_rows"],
            "scholarships_rows": source["scholarships_rows"],
            "matches_expected": source["matches_expected"],
            "artifact_files": [
                encrypted_name,
                checksum_name,
                manifest_name,
            ],
            "plaintext_sha256": encryption["plaintext_sha256"],
            "ciphertext_sha256": ciphertext_sha256,
            "public_key_fingerprint_sha256": fingerprint,
            "plaintext_securely_deleted": plaintext_verified_delete,
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001 - sanitized below
        for path in created_files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        print(f"ERROR: {_sanitized_error(exc, secrets)}", file=sys.stderr)
        return 1
    finally:
        try:
            _secure_wipe(plaintext_path)
        except OSError:
            pass
        shutil.rmtree(plaintext_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
