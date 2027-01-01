"""Fail-closed guard invariants for backup/restore scripts.

Hermetic: no real pg_dump/pg_restore/psql, no network, no production DBs.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


root_backup = _load("root_pg_backup_guards_under_test", REPO_ROOT / "scripts" / "pg_backup.py")
backup_crypto = _load("app.services.backup_crypto", BACKEND_ROOT / "app" / "services" / "backup_crypto.py")
backup_source = _load("app.services.backup_source", BACKEND_ROOT / "app" / "services" / "backup_source.py")
enc_backup = _load("enc_pg_backup_guards_under_test", BACKEND_ROOT / "scripts" / "pg_backup.py")
enc_restore = _load("enc_pg_restore_guards_under_test", BACKEND_ROOT / "scripts" / "pg_restore.py")

PRODUCTION_URL = "postgresql://user:secret@ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech/neondb"
SAFE_URL = "postgresql://user:secret@backup.staging.example.org/scholarzone"
SAFE_HOST = "backup.staging.example.org"


class DummyBackend:
    name = "dummy-aes"
    external = False

    def __init__(self, *, mismatch: bool = False):
        self.mismatch = mismatch
        self.encrypted: bytes | None = None

    def encrypt(self, plaintext: bytes, passphrase: str) -> bytes:
        del passphrase
        # framed payload with expected header marker; body is reversible toy bytes
        header = {
            "backend": self.name,
            "kdf": "pbkdf2-sha256",
            "iterations": 1,
            "salt": "00" * 16,
            "nonce": "00" * 12,
            "plaintext_sha256": backup_crypto.hashlib.sha256(plaintext).hexdigest(),
            "plaintext_bytes": len(plaintext),
        }
        body = bytes((b ^ 0x5A) for b in plaintext)
        self.encrypted = backup_crypto._frame(header, body)
        return self.encrypted

    def decrypt(self, payload: bytes, passphrase: str) -> bytes:
        del passphrase
        header, body = backup_crypto._unframe(payload)
        plain = bytes((b ^ 0x5A) for b in body)
        if self.mismatch:
            return plain + b"-tampered"
        backup_crypto._verify_digest(plain, header)
        return plain

    def summary(self):
        return {"backend": self.name, "external": False}


def _enc_args(tmp_path: Path, **overrides):
    values = {
        "source_url_env": "SZ_BACKUP_SOURCE_URL",
        "passphrase_env": "SZ_BACKUP_PASSPHRASE",
        "passphrase": "test-passphrase",
        "backend": None,
        "output_dir": str(tmp_path / "out"),
        "verify_restore_into": None,
        "authorization_mode": "scheduled",
        "runs_per_month": 4,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


# ---------------------------------------------------------------------------
# root scripts/pg_backup.py
# ---------------------------------------------------------------------------


def test_root_backup_parser_requires_verify_restore_into():
    old_argv = sys.argv[:]
    try:
        sys.argv = ["pg_backup.py", "--output-dir", "backups"]
        with pytest.raises(SystemExit) as exc:
            root_backup.main()
        assert exc.value.code == 2
    finally:
        sys.argv = old_argv


def test_root_backup_rejects_production_source(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", PRODUCTION_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech")
    monkeypatch.setenv(backup_source.PRODUCTION_AUTHORIZATION_ENV, "owner-ok")
    monkeypatch.setattr(root_backup, "_require_tool", lambda name: name)
    old_argv = sys.argv[:]
    try:
        sys.argv = [
            "pg_backup.py",
            "--output-dir",
            str(tmp_path),
            "--verify-restore-into",
            "postgresql://u:p@backup.staging.example.org/restore",
        ]
        with pytest.raises(root_backup.BackupError, match="authorised by a person|production"):
            root_backup.main()
    finally:
        sys.argv = old_argv


def test_root_backup_rejects_unknown_host(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", "postgresql://u:p@unlisted.example.org/db")
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(root_backup, "_require_tool", lambda name: name)
    old_argv = sys.argv[:]
    try:
        sys.argv = [
            "pg_backup.py",
            "--output-dir",
            str(tmp_path),
            "--verify-restore-into",
            f"postgresql://u:p@{SAFE_HOST}/restore",
        ]
        with pytest.raises(root_backup.BackupError, match="not in|allow-list|BACKUP REFUSED|refused"):
            root_backup.main()
    finally:
        sys.argv = old_argv


def test_root_backup_artifact_is_custom_dump_not_gzip(monkeypatch, tmp_path):
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    calls = []

    def fake_run(cmd):
        calls.append(cmd)
        # simulate pg_dump creating the artifact
        if cmd and cmd[0] == "pg_dump":
            Path(cmd[cmd.index("--file") + 1]).write_bytes(b"PGDMP-mock")
        if cmd and cmd[0] == "pg_restore" and "--list" in cmd:
            return type("R", (), {"stdout": "; toc\n", "stderr": "", "returncode": 0})()
        if cmd and cmd[0] == "psql":
            return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(root_backup, "_require_tool", lambda name: name)
    monkeypatch.setattr(root_backup, "_run", fake_run)
    monkeypatch.setattr(root_backup, "_relations", lambda uri: [])
    monkeypatch.setattr(root_backup, "_table_counts", lambda uri: {"scholarships": 0})

    old_argv = sys.argv[:]
    try:
        sys.argv = [
            "pg_backup.py",
            "--output-dir",
            str(tmp_path),
            "--verify-restore-into",
            f"postgresql://u:p@{SAFE_HOST}/empty",
        ]
        rc = root_backup.main()
    finally:
        sys.argv = old_argv

    assert rc == 0
    artifacts = list(tmp_path.glob("*.dump"))
    assert len(artifacts) == 1
    assert artifacts[0].suffix == ".dump"
    assert not artifacts[0].with_suffix(".dump.gz").exists()
    manifest = json.loads(list(tmp_path.glob("*.manifest.json"))[0].read_text())
    assert manifest["archive"] == "pg_dump --format=custom (no outer compression layer)"
    assert manifest["restore_verified"] is True
# ---------------------------------------------------------------------------
# encrypted backend/scripts/pg_backup.py
# ---------------------------------------------------------------------------


def test_encrypted_backup_refuses_missing_passphrase(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.delenv("SZ_BACKUP_PASSPHRASE", raising=False)
    args = _enc_args(tmp_path, passphrase="")
    with pytest.raises(enc_backup.BackupRefused, match="no backup passphrase"):
        enc_backup.run_backup(args)


def test_encrypted_backup_refuses_missing_source(monkeypatch, tmp_path):
    monkeypatch.delenv("SZ_BACKUP_SOURCE_URL", raising=False)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    args = _enc_args(tmp_path)
    with pytest.raises(enc_backup.BackupRefused, match="not set|explicit source"):
        enc_backup.run_backup(args)


def test_encrypted_backup_refuses_empty_allow_list(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.delenv(backup_source.ALLOW_LIST_ENV, raising=False)
    args = _enc_args(tmp_path)
    with pytest.raises(enc_backup.BackupRefused, match="allow-list|default-deny"):
        enc_backup.run_backup(args)


def test_encrypted_backup_refuses_when_no_crypto_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: (_ for _ in ()).throw(enc_backup.BackupCryptoUnavailable("no backend")))
    args = _enc_args(tmp_path)
    with pytest.raises(enc_backup.BackupRefused, match="no encryption backend|no backend"):
        enc_backup.run_backup(args)


def test_encrypted_backup_refuses_invalid_budget(monkeypatch, tmp_path):
    monkeypatch.setenv(enc_backup.BUDGET_ENV, "not-a-number")
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    args = _enc_args(tmp_path)
    with pytest.raises(enc_backup.BackupRefused, match="not a number"):
        enc_backup.run_backup(args)


def test_encrypted_backup_production_source_without_verify_target_refuses(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", PRODUCTION_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech")
    monkeypatch.setenv(backup_source.PRODUCTION_AUTHORIZATION_ENV, "owner-ok")
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend())
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP") or 5)
    args = _enc_args(tmp_path, authorization_mode="manual", verify_restore_into=None)
    with pytest.raises(enc_backup.BackupRefused, match="requires a restore target|verify-restore-into"):
        enc_backup.run_backup(args)


def test_encrypted_backup_verify_target_production_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, f"{SAFE_HOST},ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech")
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend())
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP") or 5)
    monkeypatch.setattr(enc_backup, "_which", lambda name: "/usr/bin/" + name)
    args = _enc_args(tmp_path, verify_restore_into=PRODUCTION_URL)
    with pytest.raises(enc_backup.BackupRefused, match="production host|restore target refused"):
        enc_backup.run_backup(args)


def test_encrypted_backup_verify_target_non_empty_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend())
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP") or 5)
    monkeypatch.setattr(enc_backup, "_which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(enc_backup, "_relations", lambda destination, psql: ["public.scholarships"])
    args = _enc_args(tmp_path, verify_restore_into=SAFE_URL)
    with pytest.raises(enc_backup.BackupRefused, match="not empty|existing relations"):
        enc_backup.run_backup(args)


def test_encrypted_backup_round_trip_mismatch_refuses_and_writes_no_artifact(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend(mismatch=True))
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP-secret") or 12)
    args = _enc_args(tmp_path)
    with pytest.raises(enc_backup.BackupRefused, match="did not decrypt back|unverifiable"):
        enc_backup.run_backup(args)
    out = tmp_path / "out"
    assert not any(out.glob("*.szbak")) if out.exists() else True
    assert not any(out.glob("*.manifest.json")) if out.exists() else True


def test_encrypted_backup_non_production_without_restore_target_marks_unverified(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend())
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP-data") or 10)
    args = _enc_args(tmp_path, verify_restore_into=None)
    result = enc_backup.run_backup(args)

    manifest = json.loads(Path(result["manifest"]).read_text())
    artefact = Path(result["artefact"]).read_bytes()
    assert manifest["restore_verified"] is False
    assert manifest["restore_verification"] is None
    assert manifest["round_trip_verified"] is True
    assert manifest["source_identity"] == f"postgresql://{SAFE_HOST}"
    assert manifest["outcome"] == "success"
    # no credential/URL leakage
    manifest_text = json.dumps(manifest)
    assert "secret" not in manifest_text
    assert "user:secret@" not in manifest_text
    assert SAFE_URL not in manifest_text
    # encrypted artifact is framed, not plaintext
    assert artefact.startswith((backup_crypto.FORMAT_ID + "\n").encode())
    assert b"PGDMP-data" not in artefact


def test_encrypted_backup_with_verified_restore_records_evidence(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_SOURCE_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_backup, "select_backend", lambda name=None: DummyBackend())
    monkeypatch.setattr(enc_backup, "_dump", lambda source_url, destination: destination.write_bytes(b"PGDMP-data") or 10)
    monkeypatch.setattr(enc_backup, "_which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(enc_backup, "_relations", lambda destination, psql: [])
    monkeypatch.setattr(enc_backup, "_table_rows", lambda destination, psql: {"scholarships": 3})

    run_calls = []
    def fake_run(cmd, **kwargs):
        run_calls.append(cmd)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    monkeypatch.setattr(enc_backup.subprocess, "run", fake_run)

    args = _enc_args(tmp_path, verify_restore_into=SAFE_URL)
    result = enc_backup.run_backup(args)

    manifest = json.loads(Path(result["manifest"]).read_text())
    assert manifest["restore_verified"] is True
    assert manifest["restore_verification"]["target_identity"] == f"postgresql://{SAFE_HOST}"
    assert manifest["restore_verification"]["table_row_counts"] == {"scholarships": 3}
    assert "secret" not in json.dumps(manifest)
    assert any(cmd[0].endswith("pg_restore") for cmd in run_calls)
# ---------------------------------------------------------------------------
# encrypted backend/scripts/pg_restore.py
# ---------------------------------------------------------------------------


def _restore_args(tmp_path: Path, artefact: Path, **overrides):
    values = {
        "artefact": str(artefact),
        "destination_url_env": "SZ_RESTORE_DEST_URL",
        "passphrase_env": "SZ_BACKUP_PASSPHRASE",
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def _make_artefact(tmp_path: Path, *, passphrase: str = "test-passphrase", plaintext: bytes = b"PGDMP-test") -> Path:
    backend = DummyBackend()
    payload = backend.encrypt(plaintext, passphrase)
    path = tmp_path / "backup.szbak"
    path.write_bytes(payload)
    return path


def test_encrypted_restore_refuses_missing_passphrase(monkeypatch, tmp_path):
    artefact = _make_artefact(tmp_path)
    monkeypatch.delenv("SZ_BACKUP_PASSPHRASE", raising=False)
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    with pytest.raises(enc_restore.RestoreRefused, match="not set|passphrase"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_encrypted_restore_refuses_missing_artefact(monkeypatch, tmp_path):
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    with pytest.raises(enc_restore.RestoreRefused, match="no such artefact"):
        enc_restore.run_restore(_restore_args(tmp_path, tmp_path / "missing.szbak"))


def test_encrypted_restore_refuses_non_postgres_destination(monkeypatch, tmp_path):
    artefact = _make_artefact(tmp_path)
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", "mysql://u:p@db.example.org/app")
    monkeypatch.setattr(enc_restore, "select_backend", lambda name=None: DummyBackend())
    with pytest.raises(enc_restore.RestoreRefused, match="not PostgreSQL"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_encrypted_restore_refuses_unlisted_destination(monkeypatch, tmp_path):
    artefact = _make_artefact(tmp_path)
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", "postgresql://u:p@unlisted.example.org/db")
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_restore, "select_backend", lambda name=None: DummyBackend())
    with pytest.raises(enc_restore.RestoreRefused, match="not in|allow-list|default-deny"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_encrypted_restore_refuses_production_destination(monkeypatch, tmp_path):
    artefact = _make_artefact(tmp_path)
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", PRODUCTION_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech")
    monkeypatch.delenv(backup_source.PRODUCTION_AUTHORIZATION_ENV, raising=False)
    monkeypatch.setattr(enc_restore, "select_backend", lambda name=None: DummyBackend())
    with pytest.raises(enc_restore.RestoreRefused, match="authorization|production|refused"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_encrypted_restore_wrong_passphrase_fails(monkeypatch, tmp_path):
    try:
        real_backend = backup_crypto.available_backends()[0]
    except Exception:
        pytest.skip("no real crypto backend available")
    artefact = tmp_path / "backup.szbak"
    artefact.write_bytes(real_backend.encrypt(b"PGDMP-test", "correct-passphrase"))
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "wrong-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_restore, "select_backend", lambda name=None: real_backend)
    with pytest.raises(enc_restore.RestoreRefused, match="could not be decrypted|wrong passphrase|corrupt"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_encrypted_restore_corrupt_artefact_fails(monkeypatch, tmp_path):
    try:
        real_backend = backup_crypto.available_backends()[0]
    except Exception:
        pytest.skip("no real crypto backend available")
    artefact = tmp_path / "backup.szbak"
    good = real_backend.encrypt(b"PGDMP-test", "test-passphrase")
    bad = bytearray(good)
    bad[-1] ^= 0xFF
    artefact.write_bytes(bytes(bad))
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_restore, "select_backend", lambda name=None: real_backend)
    with pytest.raises(enc_restore.RestoreRefused, match="could not be decrypted|digest|corrupt|decrypt"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))


def test_run_restore_passes_password_only_via_env_not_argv(monkeypatch, tmp_path):
    password = "super-secret-restore-password"
    destination = (
        "postgresql://restore_user:" + password
        + "@backup.staging.example.org:6543/restored_db"
        "?sslmode=require&connect_timeout=17&application_name=sz-restore"
        "&sslrootcert=%2Fetc%2Fssl%2Fca.pem"
    )
    dump = tmp_path / "restore.dump"
    dump.write_bytes(b"PGDMP")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs.get("env", {})))
        return type("R", (), {"returncode": 0, "stderr": b""})()

    monkeypatch.setattr(enc_restore.subprocess, "run", fake_run)
    enc_restore._run_restore("pg_restore", dump, destination)

    assert len(calls) == 1
    command, env = calls[0]
    joined = " ".join(str(part) for part in command)
    assert password not in joined
    assert destination not in joined
    assert "--dbname" in command
    assert command[command.index("--dbname") + 1] == "restored_db"
    assert env["PGHOST"] == "backup.staging.example.org"
    assert env["PGPORT"] == "6543"
    assert env["PGUSER"] == "restore_user"
    assert env["PGPASSWORD"] == password
    assert env["PGDATABASE"] == "restored_db"
    assert env["PGSSLMODE"] == "require"
    assert env["PGCONNECT_TIMEOUT"] == "17"
    assert env["PGAPPNAME"] == "sz-restore"
    assert env["PGSSLROOTCERT"] == "/etc/ssl/ca.pem"
    assert env["PGPASSFILE"] == os.devnull


def test_run_restore_error_text_scrubs_password(monkeypatch, tmp_path):
    password = "leak-me-not-please"
    destination = f"postgresql://u:{password}@backup.staging.example.org:5432/db"
    dump = tmp_path / "restore.dump"
    dump.write_bytes(b"PGDMP")

    def fake_run(command, **kwargs):
        return type(
            "R",
            (),
            {"returncode": 1, "stderr": f"could not connect with {password}".encode()},
        )()

    monkeypatch.setattr(enc_restore.subprocess, "run", fake_run)
    with pytest.raises(enc_restore.RestoreRefused) as exc:
        enc_restore._run_restore("pg_restore", dump, destination)
    assert password not in str(exc.value)
    assert "pg_restore exited 1" in str(exc.value)


def test_encrypted_restore_rejects_non_empty_target_before_pg_restore(monkeypatch, tmp_path):
    try:
        real_backend = backup_crypto.available_backends()[0]
    except Exception:
        pytest.skip("no real crypto backend available")
    artefact = tmp_path / "backup.szbak"
    artefact.write_bytes(real_backend.encrypt(b"PGDMP-test", "test-passphrase"))
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_restore, "_which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(enc_restore, "_assert_destination_is_empty", lambda destination: (_ for _ in ()).throw(enc_restore.RestoreRefused("the restore target is not empty (existing relations: ['public.scholarships'])")))
    called = {"restore": False}
    monkeypatch.setattr(enc_restore, "_run_restore", lambda *a, **k: called.__setitem__("restore", True))

    with pytest.raises(enc_restore.RestoreRefused, match="not empty"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))
    assert called["restore"] is False


def test_encrypted_restore_rejects_digest_mismatch_before_restore(monkeypatch, tmp_path):
    # Build a real encrypted artefact, then tamper the recorded digest while
    # keeping the ciphertext decryptable. This exercises the real digest-check
    # path without fragile cross-module monkeypatching of read_manifest.
    try:
        real_backend = backup_crypto.available_backends()[0]
    except Exception:
        pytest.skip("no real crypto backend available")

    plaintext = b"PGDMP-xyz"
    artefact = tmp_path / "backup.szbak"
    good_payload = real_backend.encrypt(plaintext, "test-passphrase")
    header, body = backup_crypto._unframe(good_payload)
    header["plaintext_sha256"] = "0" * 64
    artefact.write_bytes(backup_crypto._frame(header, body))

    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    monkeypatch.setattr(enc_restore, "_which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(enc_restore, "_assert_destination_is_empty", lambda destination: None)
    called = {"restore": False}
    monkeypatch.setattr(enc_restore, "_run_restore", lambda *a, **k: called.__setitem__("restore", True))

    with pytest.raises(enc_restore.RestoreRefused, match="digest|corrupt"):
        enc_restore.run_restore(_restore_args(tmp_path, artefact))
    assert called["restore"] is False


def test_encrypted_restore_plaintext_not_leaked_in_refusal(monkeypatch, tmp_path):
    artefact = _make_artefact(tmp_path, passphrase="correct-passphrase", plaintext=b"PGDMP-SUPERSECRET")
    try:
        real_backend = backup_crypto.available_backends()[0]
    except Exception:
        pytest.skip("no real crypto backend available")
    artefact.write_bytes(real_backend.encrypt(b"PGDMP-SUPERSECRET", "correct-passphrase"))
    monkeypatch.setenv("SZ_BACKUP_PASSPHRASE", "wrong-passphrase")
    monkeypatch.setenv("SZ_RESTORE_DEST_URL", SAFE_URL)
    monkeypatch.setenv(backup_source.ALLOW_LIST_ENV, SAFE_HOST)
    with pytest.raises(enc_restore.RestoreRefused) as exc:
        enc_restore.run_restore(_restore_args(tmp_path, artefact))
    assert "SUPERSECRET" not in str(exc.value)
