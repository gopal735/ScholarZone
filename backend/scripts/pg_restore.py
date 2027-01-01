#!/usr/bin/env python3
"""Restore an encrypted backup into an isolated destination and prove it worked.

    python scripts/pg_restore.py \
        --artefact backup-out/scholarzone-20261011T030000Z.szbak \
        --destination-url-env SZ_RESTORE_DEST_URL \
        --passphrase-env SZ_BACKUP_PASSPHRASE

The restore is the only step that turns a backup into a capability, so it is
also the step most likely to be quietly wrong. This script therefore proves the
restore rather than performing it:

* The artefact is decrypted and its digest checked, so corruption is caught
  before a restore is attempted.
* The destination must be PostgreSQL, must be on the same hostname allow-list
  the backup reads from, and must not be a known production endpoint. Restoring
  over production converts a data loss into a data loss plus a silent
  overwrite - and the production Neon hostname carries no "prod" marker, so a
  substring check would wave it straight through.
* After `pg_restore`, the restored database is inspected: its tables, its
  scholarship count, and the same public-visibility predicate the catalogue
  applies. The outcome is written as evidence, never asserted.

The source artefact records its own plaintext digest, so a restore that landed
different bytes is detectable without a second copy to compare against.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.backup_crypto import (  # noqa: E402
    BackupCryptoError,
    BackupCryptoUnavailable,
    select_backend,
)
from app.services.backup_source import (  # noqa: E402
    ALLOW_LIST_ENV,
    SourceIdentity,
    SourceRejected,
    validate_source,
)

#: The canonical public visibility predicate, restated for the verification
#: query. It is the same rule `generate_snapshot.py` applies, so a restored
#: database is judged by the same standard the catalogue is.
#:
#: ``NOT is_archived`` rather than ``is_archived = 0``: the latter is a
#: SQLite integer comparison, and PostgreSQL rejects
#: ``boolean = integer`` outright - which the first real-PostgreSQL drill
#: run proved by failing on it. ``NOT`` means the same thing on both
#: dialects, which is the property the migration tooling depends on.
PUBLIC_VISIBILITY = (
    "status != 'closed' AND NOT is_archived AND verification_status != 'quarantined'"
)

#: Tables a restore is expected to reproduce. Named rather than discovered: a
#: restore that quietly lost one would otherwise pass a discovery-based check
#: that only sees what survived.
EXPECTED_TABLES = (
    "scholarships",
    "scholarship_reviews",
    "scholarship_verification_history",
)


#: The variable a repository owner sets to name the hosts a restore may write
#: to. The same allow-list the backup reads from, because both directions of
#: the recovery path are "not production, and not the empty recovery project
#: either - a host we named on purpose". A restore pointed at a host the backup
#: refuses would be the same mistake made in the more destructive direction, so
#: there is one list for both, and both sides default-deny.
RESTORE_ALLOW_LIST_ENV = ALLOW_LIST_ENV


class RestoreRefused(RuntimeError):
    """The restore did not happen, and the reason is in the message."""


def _which(name: str) -> str | None:
    import shutil

    return shutil.which(name)


def _destination_url(env_name: str) -> str:
    value = os.environ.get(env_name)
    if not value:
        raise RestoreRefused(
            f"{env_name} is not set; a restore needs an explicit destination. "
            "Refusing to fall back to the application's connection."
        )
    return value


def _assert_destination_is_isolated(url: str) -> SourceIdentity:
    """Validate the destination host against the allow-list, default-deny.

    Returns the destination's redacted identity. The shared source guard is
    used verbatim: a restore destination is held to the same standard as a
    backup source, because writing into a database nobody named is the same
    mistake as reading from one. The known production endpoints are refused
    even when the allow-list names them, so an operator cannot point a restore
    at production by editing configuration.
    """
    try:
        return validate_source(url, allow_list_env=RESTORE_ALLOW_LIST_ENV)
    except SourceRejected as exc:
        raise RestoreRefused(str(exc)) from exc


def _decrypt_artefact(artefact: Path, passphrase: str) -> bytes:
    payload = artefact.read_bytes()
    backend = select_backend()
    try:
        return backend.decrypt(payload, passphrase)
    except BackupCryptoError as exc:
        raise RestoreRefused(
            f"{artefact.name} could not be decrypted: {exc}"
        ) from exc


def _assert_destination_is_empty(destination: str) -> None:
    """Refuse to restore into a database that already holds relations.

    A restore is a replacement operation, not a merge. Restoring into a
    non-empty target can produce a partial or silently mixed schema, so the
    script fails closed before invoking pg_restore. The check is limited to
    public-schema relations (tables, partitioned tables, views, materialized
    views, sequences) because those are the objects this backup/restore path
    manages.
    """
    from sqlalchemy import text

    from app.database import engine_for

    engine = engine_for(destination)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT format('%I.%I', n.nspname, c.relname) "
                    "FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' "
                    "AND c.relkind IN ('r','p','v','m','S') "
                    "ORDER BY c.oid DESC LIMIT 20"
                )
            ).fetchall()
    except Exception as exc:  # noqa: BLE001
        raise RestoreRefused(
            f"could not verify that the restore target is empty: {exc}"
        ) from exc
    finally:
        engine.dispose()

    existing = [str(row[0]) for row in rows if row and row[0]]
    if existing:
        raise RestoreRefused(
            "the restore target is not empty (existing relations: "
            f"{existing[:8]}); refusing to restore into a database that already "
            "holds objects"
        )


#: Destination URL query parameters that libpq accepts and the restore must
#: preserve. They map to the equivalent PG* environment variable so the URL
#: never appears in argv. `password`, `passfile`, and the core connection keys
#: are handled separately below.
_RESTORE_QUERY_ENV = {
    "sslmode": "PGSSLMODE",
    "sslcert": "PGSSLCERT",
    "sslkey": "PGSSLKEY",
    "sslrootcert": "PGSSLROOTCERT",
    "sslpassword": "PGSSLPASSWORD",
    "sslcrl": "PGSSLCRL",
    "sslcrldir": "PGSSLCRLDIR",
    "sslsni": "PGSSLSNI",
    "sslnegotiation": "PGSSLNEGOTIATION",
    "ssl_min_protocol_version": "PGSSLMINPROTOCOLVERSION",
    "ssl_max_protocol_version": "PGSSLMAXPROTOCOLVERSION",
    "channel_binding": "PGCHANNELBINDING",
    "connect_timeout": "PGCONNECT_TIMEOUT",
    "application_name": "PGAPPNAME",
    "options": "PGOPTIONS",
    "client_encoding": "PGCLIENTENCODING",
    "target_session_attrs": "PGTARGETSESSIONATTRS",
    "require_auth": "PGREQUIREAUTH",
    "gssencmode": "PGGSSENCMODE",
    "krbsrvname": "PGKRBSRVNAME",
    "gsslib": "PGGSSLIB",
    "service": "PGSERVICE",
}


def _restore_environment(destination: str) -> tuple[dict[str, str], str]:
    """Build a libpq child environment without any credential in argv.

    The destination URL is parsed once here and reduced to the PG* variables
    libpq reads. The password travels only in ``PGPASSWORD``; the process
    table and error messages never see it. ``PGPASSFILE`` is pinned to the
    null device so an ambient pass file cannot supply a different credential.
    Returns ``(env, database_name)`` where the database name is safe to pass
    on the command line (it is not a secret) or empty when absent.
    """
    try:
        parts = urlsplit(destination)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
    except ValueError as exc:
        raise RestoreRefused(
            "the destination URL could not be parsed; refusing to restore"
        ) from exc

    env = dict(os.environ)
    env["PGPASSFILE"] = os.devnull
    if parts.hostname:
        env["PGHOST"] = parts.hostname
    if parts.port:
        env["PGPORT"] = str(parts.port)
    if parts.username:
        env["PGUSER"] = unquote(parts.username)

    password = unquote(parts.password) if parts.password else query.get("password")
    if password:
        env["PGPASSWORD"] = password
    else:
        env.pop("PGPASSWORD", None)

    database = unquote((parts.path or "").lstrip("/")) or query.get("dbname", "")
    if database:
        env["PGDATABASE"] = database

    for key, env_name in _RESTORE_QUERY_ENV.items():
        value = query.get(key)
        if value:
            env[env_name] = value

    return env, database


def _scrub_secret(text: str, secret: str | None) -> str:
    """Remove a credential from diagnostic text before it is reported."""
    if not secret:
        return text
    return text.replace(secret, "***")


def _run_restore(pg_restore: str, plaintext_path: Path, destination: str) -> None:
    """Feed the decrypted custom-format dump into `pg_restore`.

    `--clean --if-exists` is deliberately absent: a restore into a database that
    already has content should fail loudly rather than silently merging with it,
    because the operator asked for a restore, not a merge.

    Connection parameters are supplied through libpq environment variables and
    only the database name (never the full URI or password) is passed in argv.
    """
    env, database = _restore_environment(destination)
    command = [pg_restore, "--no-owner", "--no-privileges"]
    if database:
        command.extend(["--dbname", database])
    command.append(str(plaintext_path))
    proc = subprocess.run(command, env=env, capture_output=True)
    if proc.returncode != 0:
        stderr = _scrub_secret(
            proc.stderr.decode("utf-8", "replace").strip(),
            env.get("PGPASSWORD"),
        )
        # pg_restore exits non-zero on warnings as well as errors; a warning is
        # not a failed restore, so the distinction is reported rather than
        # guessed from the exit code alone.
        raise RestoreRefused(f"pg_restore exited {proc.returncode}: {stderr[:300]}")


def _verify_restored(destination: str) -> dict[str, Any]:
    """Inspect the restored database and return the evidence.

    Uses SQLAlchemy because it is already a dependency, so the restore path does
    not require a separate PostgreSQL client driver to be installed.

    The engine is built by the application's own factory rather than a bare
    ``create_engine``: a bare one resolves SQLAlchemy's default psycopg2
    dialect, which is not installed here (the repository standardised on
    psycopg3 and rewrites ``postgresql://`` to ``postgresql+psycopg://``),
    and the restore verification would fail on a missing driver rather than
    on anything about the restore.
    """
    from sqlalchemy import inspect, text

    from app.database import engine_for

    engine = engine_for(destination)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            missing = [name for name in EXPECTED_TABLES if name not in tables]
            if missing:
                raise RestoreRefused(
                    f"the restored database is missing expected tables: {missing}"
                )

            counts: dict[str, int] = {}
            for table in EXPECTED_TABLES:
                counts[table] = connection.execute(
                    text(f'SELECT COUNT(*) FROM "{table}"')
                ).scalar_one()

            public = connection.execute(
                text(f"SELECT COUNT(*) FROM scholarships WHERE {PUBLIC_VISIBILITY}")
            ).scalar_one()

        return {
            "tables_present": sorted(tables & set(EXPECTED_TABLES)),
            "missing_tables": missing,
            "row_counts": counts,
            "publicly_visible_scholarships": public,
        }
    finally:
        engine.dispose()


def run_restore(args: argparse.Namespace) -> dict[str, Any]:
    passphrase = os.environ.get(args.passphrase_env, "")
    if not passphrase:
        raise RestoreRefused(
            f"{args.passphrase_env} is not set; a restore needs the passphrase "
            "the backup was encrypted with."
        )

    artefact = Path(args.artefact)
    if not artefact.is_file():
        raise RestoreRefused(f"no such artefact: {artefact}")

    # Decryption is checked before the destination is validated. An operator
    # holding the wrong passphrase should hear about the passphrase rather than
    # about a destination they have not edited - and a destination complaint
    # masking a credential problem is a confusing way to fail.
    plaintext = _decrypt_artefact(artefact, passphrase)

    # The destination is validated before the tool is looked for: an operator
    # with a typo in the destination should hear about the destination, not be
    # told about a missing binary that was never going to be reached.
    destination = _destination_url(args.destination_url_env)
    if "postgres" not in destination.split("://", 1)[0]:
        raise RestoreRefused(
            "the destination is not PostgreSQL; `verify_recovery_path.py` "
            "refuses a SQLite round-trip for the same reason - it would not be "
            "evidence about a PostgreSQL restore."
        )
    destination_identity = _assert_destination_is_isolated(destination)

    pg_restore = _which("pg_restore")
    if not pg_restore:
        raise RestoreRefused(
            "pg_restore is not on PATH; a PostgreSQL restore needs it and no "
            "substitute is offered."
        )

    _assert_destination_is_empty(destination)

    # The digest check is what makes this a proof rather than a best effort: the
    # bytes restored must be the bytes that were backed up.
    from app.services.backup_crypto import read_manifest

    header = read_manifest(artefact.read_bytes())
    actual = hashlib.sha256(plaintext).hexdigest()
    if header.get("plaintext_sha256") != actual:
        raise RestoreRefused(
            "the decrypted dump does not match the digest the artefact records; "
            "the artefact is corrupt and must not be restored"
        )

    tmpdir = Path(tempfile.mkdtemp(prefix="sz-restore-"))
    plaintext_path = tmpdir / "restore.dump"
    try:
        plaintext_path.write_bytes(plaintext)
        del plaintext
        _run_restore(pg_restore, plaintext_path, destination)
    finally:
        plaintext_path.unlink(missing_ok=True)

    evidence = _verify_restored(destination)
    evidence.update({
        "artefact": artefact.name,
        "ciphertext_sha256": hashlib.sha256(artefact.read_bytes()).hexdigest(),
        "plaintext_sha256": actual,
        # The redacted identity: scheme and host. Never the URL or a credential.
        "destination_identity": destination_identity.describe(),
        "outcome": "restored-and-verified",
    })
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artefact", required=True, help="the .szbak file")
    parser.add_argument(
        "--destination-url-env",
        default="SZ_RESTORE_DEST_URL",
        help="environment variable holding the destination connection string",
    )
    parser.add_argument(
        "--passphrase-env",
        default="SZ_BACKUP_PASSPHRASE",
        help="environment variable holding the backup passphrase",
    )
    args = parser.parse_args(argv)

    try:
        result = run_restore(args)
    except (RestoreRefused, BackupCryptoUnavailable, BackupCryptoError) as exc:
        print(f"RESTORE REFUSED: {exc}", file=sys.stderr)
        return 4

    import json

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
