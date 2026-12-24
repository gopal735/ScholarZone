"""Opt-in disposable-PostgreSQL restore drill integration test.

SAFE: uses only an explicit TEST_POSTGRESQL_URL on an approved loopback
disposable server, validates with app.test_db_safety, creates uniquely named
temp DBs, drops them in finally. Never uses SCHOLARZONE_DATABASE_URL.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.test_db_safety import (  # noqa: E402
    validate_disposable_postgres_url,
    verify_disposable_db_identity,
)

ENCRYPTED_BACKUP = REPO_ROOT / "backend" / "scripts" / "pg_backup.py"
ENCRYPTED_RESTORE = REPO_ROOT / "backend" / "scripts" / "pg_restore.py"


def _require_tools():
    for name in ("psql", "pg_dump", "pg_restore"):
        if not shutil.which(name):
            pytest.skip(f"{name} not on PATH")


def _admin_url(test_url: str) -> str:
    parts = urlsplit(test_url)
    # connect to postgres admin DB on same server
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", parts.query, parts.fragment))


def _db_url(test_url: str, dbname: str) -> str:
    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", parts.query, parts.fragment))


def _psql(url: str, sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(["psql", url, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True, check=True)


def _run_script(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env, cwd=str(REPO_ROOT))


def _seed_source(url: str) -> None:
    _psql(
        url,
        "CREATE TABLE scholarships ("
        "id serial PRIMARY KEY, title text NOT NULL, country text NOT NULL, "
        "status text NOT NULL DEFAULT 'open', "
        "is_archived boolean NOT NULL DEFAULT false, "
        "verification_status text NOT NULL DEFAULT 'verified')",
    )
    _psql(url, "CREATE TABLE scholarship_verification_history (id serial PRIMARY KEY, scholarship_id integer NOT NULL, note text NOT NULL)")
    _psql(url, "CREATE TABLE scholarship_reviews (id serial PRIMARY KEY, scholarship_id integer NOT NULL, rating integer NOT NULL)")
    _psql(url, "INSERT INTO scholarships (title,country) VALUES ('A','X'),('B','Y'),('C','Z')")
    _psql(url, "INSERT INTO scholarship_verification_history (scholarship_id,note) VALUES (1,'created'),(2,'created'),(3,'created')")
    _psql(url, "INSERT INTO scholarship_reviews (scholarship_id,rating) VALUES (1,5),(2,4)")


@pytest.mark.integration
def test_disposable_pg_restore_drill_backup_restore_round_trip(tmp_path):
    _require_tools()
    test_url = os.environ.get("TEST_POSTGRESQL_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRESQL_URL not set")

    # Safety: explicit disposable URL only.
    allow_flag = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port = int(os.environ.get("TEST_POSTGRESQL_EXPECTED_PORT", "5432"))
    validate_disposable_postgres_url(test_url, allow_flag, expected_port)

    # Never touch app-configured DB.
    app_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    assert not app_url or test_url != app_url

    admin = _admin_url(test_url)
    suffix = uuid.uuid4().hex[:10]
    source_db = f"sz_drill_src_{suffix}"
    verify_db = f"sz_drill_ver_{suffix}"
    restore_db = f"sz_drill_rst_{suffix}"
    source_url = _db_url(test_url, source_db)
    verify_url = _db_url(test_url, verify_db)
    restore_url = _db_url(test_url, restore_db)

    created = []
    try:
        for name in (source_db, verify_db, restore_db):
            _psql(admin, f'CREATE DATABASE "{name}"')
            created.append(name)

        # prove identity on source before seeding
        eng = create_engine(source_url)
        with eng.connect() as conn:
            verify_disposable_db_identity(conn, source_db)
        eng.dispose()

        _seed_source(source_url)
        for name, url in ((verify_db, verify_url), (restore_db, restore_url)):
            # empty by contract
            count = _psql(url, "SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S')").stdout.strip()
            assert count == "0"

        out_dir = tmp_path / "out"
        out_dir.mkdir()
        env = dict(os.environ)
        env.update({
            "SZ_BACKUP_SOURCE_URL": source_url,
            "SZ_BACKUP_PASSPHRASE": "drill-passphrase-not-secret",
            "SZ_BACKUP_ALLOWED_HOSTS": "localhost,127.0.0.1,::1",
            "SZ_RESTORE_DEST_URL": restore_url,
        })

        backup = _run_script([
            str(ENCRYPTED_BACKUP),
            "--source-url-env", "SZ_BACKUP_SOURCE_URL",
            "--passphrase-env", "SZ_BACKUP_PASSPHRASE",
            "--output-dir", str(out_dir),
            "--verify-restore-into", verify_url,
            "--authorization-mode", "manual",
            "--runs-per-month", "1",
        ], env)
        assert backup.returncode == 0, backup.stdout + "\n" + backup.stderr
        summary = json.loads(backup.stdout)
        artefact = Path(summary["artefact"])
        manifest = json.loads(Path(summary["manifest"]).read_text())
        assert artefact.exists()
        assert manifest["restore_verified"] is True
        assert manifest["restore_verification"]["table_row_counts"]["scholarships"] == 3

        # independent restore
        restore = _run_script([
            str(ENCRYPTED_RESTORE),
            "--artefact", str(artefact),
            "--destination-url-env", "SZ_RESTORE_DEST_URL",
            "--passphrase-env", "SZ_BACKUP_PASSPHRASE",
        ], env)
        assert restore.returncode == 0, restore.stdout + "\n" + restore.stderr
        result = json.loads(restore.stdout)
        assert result["row_counts"]["scholarships"] == 3
        assert result["row_counts"]["scholarship_verification_history"] == 3
        assert result["row_counts"]["scholarship_reviews"] == 2
        assert _psql(restore_url, "SELECT COUNT(*) FROM scholarships").stdout.strip() == "3"
        assert _psql(restore_url, "SELECT COUNT(*) FROM scholarship_reviews").stdout.strip() == "2"

        # negative: wrong passphrase
        wrong = dict(env)
        wrong["SZ_BACKUP_PASSPHRASE"] = "wrong-passphrase"
        bad_pw = _run_script([
            str(ENCRYPTED_RESTORE),
            "--artefact", str(artefact),
            "--destination-url-env", "SZ_RESTORE_DEST_URL",
            "--passphrase-env", "SZ_BACKUP_PASSPHRASE",
        ], wrong)
        assert bad_pw.returncode != 0
        assert "REFUSED" in (bad_pw.stdout + bad_pw.stderr).upper()

        # negative: corrupt artefact
        corrupt = tmp_path / "corrupt.szbak"
        data = bytearray(artefact.read_bytes())
        data[-1] ^= 0xFF
        corrupt.write_bytes(bytes(data))
        bad_corrupt = _run_script([
            str(ENCRYPTED_RESTORE),
            "--artefact", str(corrupt),
            "--destination-url-env", "SZ_RESTORE_DEST_URL",
            "--passphrase-env", "SZ_BACKUP_PASSPHRASE",
        ], env)
        assert bad_corrupt.returncode != 0

        # negative: non-empty target
        non_empty = _run_script([
            str(ENCRYPTED_RESTORE),
            "--artefact", str(artefact),
            "--destination-url-env", "SZ_RESTORE_DEST_URL",
            "--passphrase-env", "SZ_BACKUP_PASSPHRASE",
        ], env)
        assert non_empty.returncode != 0
        combined = (non_empty.stdout + non_empty.stderr).lower()
        assert "not empty" in combined or "refused" in combined

        # negative: gzip-wrapped dump is not acceptable to pg_restore --list
        plain = tmp_path / "plain.dump"
        # decrypt by running a tiny python snippet through crypto module
        dec = subprocess.run([
            sys.executable, "-c",
            "import sys, pathlib; sys.path.insert(0, r'" + str(BACKEND_ROOT) + "'); "
            "from app.services.backup_crypto import select_backend; "
            "p=pathlib.Path(sys.argv[1]); o=pathlib.Path(sys.argv[2]); "
            "o.write_bytes(select_backend().decrypt(p.read_bytes(), sys.argv[3]))",
            str(artefact), str(plain), "drill-passphrase-not-secret"
        ], capture_output=True, text=True)
        assert dec.returncode == 0, dec.stdout + dec.stderr
        wrapped = tmp_path / "wrapped.dump.gz"
        import gzip
        with open(plain, 'rb') as src, gzip.open(wrapped, 'wb') as dst:
            shutil.copyfileobj(src, dst)
        listed = subprocess.run(["pg_restore", "--list", str(wrapped)], capture_output=True, text=True)
        assert listed.returncode != 0

    finally:
        # drop temp dbs from admin connection
        cleanup = subprocess.run(["psql", admin, "-At", "-c", "SELECT 1"], capture_output=True, text=True)
        if cleanup.returncode == 0:
            for name in created:
                subprocess.run(["psql", admin, "-v", "ON_ERROR_STOP=1", "-c", f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'], capture_output=True, text=True)
