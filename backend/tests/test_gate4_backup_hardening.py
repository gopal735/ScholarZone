"""Focused regressions for Gate 4 hardening and the secondary backup workflow."""

from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.purge_preflight import gate4_backup as gate4  # noqa: E402
from app.services.purge_preflight.config import DurableStorageConfig  # noqa: E402

PREFLIGHT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "production-purge-preflight.yml"
BACKUP_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "database-backup.yml"


def _load_pg_backup():
    spec = importlib.util.spec_from_file_location(
        "pg_backup_gate4_hardening_under_test",
        BACKEND_ROOT / "scripts" / "pg_backup.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _gate4_upload_step() -> dict:
    data = yaml.safe_load(PREFLIGHT_WORKFLOW.read_text(encoding="utf-8"))
    for step in data["jobs"]["gate4-backup"]["steps"]:
        if (
            step.get("uses", "").startswith("actions/upload-artifact@")
            and step.get("with", {}).get("name") == "gate4-backup-result"
        ):
            return step
    raise AssertionError("gate4-backup-result upload step not found")


def _backup_step_block(name: str) -> str:
    text = BACKUP_WORKFLOW.read_text(encoding="utf-8")
    start = text.find(f"- name: {name}")
    assert start != -1, f"step {name!r} not found"
    end = text.find("\n      - name:", start)
    return text[start:] if end == -1 else text[start:end]


def test_checksum_is_published_to_workspace_for_gate4_artifact_upload(tmp_path):
    source_dir = tmp_path / "tmp-backup"
    source_dir.mkdir()
    checksum_source = source_dir / "backup_production_pre_purge.dump.gpg.sha256"
    checksum_source.write_text("a" * 64 + "  backup_production_pre_purge.dump.gpg\n", encoding="utf-8")
    workspace = tmp_path / "workspace"

    published = gate4.publish_checksum_artifact(str(checksum_source), str(workspace))

    published_path = Path(published)
    assert published_path.parent == workspace
    assert published_path.name == checksum_source.name
    assert published_path.read_text(encoding="utf-8") == checksum_source.read_text(encoding="utf-8")

    upload = _gate4_upload_step()
    artifact_paths = upload["with"]["path"]
    assert "gate4_result.json" in artifact_paths
    assert "*.sha256" in artifact_paths
    assert "publish_checksum_artifact(" in inspect.getsource(gate4.run_gate4)


def test_database_backup_workflow_uses_secret_and_env_for_restore_uri():
    text = BACKUP_WORKFLOW.read_text(encoding="utf-8")
    assert "${{ secrets.SZ_BACKUP_RESTORE_URI }}" in text
    assert "${{ vars.SZ_BACKUP_RESTORE_URI }}" not in text
    assert "--verify-restore-into-env SZ_BACKUP_RESTORE_URI" in text
    assert '--verify-restore-into "$SZ_BACKUP_RESTORE_URI"' not in text


def test_database_backup_workflow_fails_when_required_secrets_are_missing():
    block = _backup_step_block("Fail when required backup secrets are missing")
    assert "exit 1" in block
    assert "exit 0" not in block
    assert "::error::" in block
    text = BACKUP_WORKFLOW.read_text(encoding="utf-8")
    assert "skipped=true" not in text


def test_pg_backup_resolves_restore_uri_from_environment_variable(monkeypatch):
    module = _load_pg_backup()
    secret_uri = "postgresql://operator:topsecret@backup.staging.example.org/restore"
    monkeypatch.setenv("SZ_BACKUP_RESTORE_URI", secret_uri)

    args = module._build_parser().parse_args(
        ["--verify-restore-into-env", "SZ_BACKUP_RESTORE_URI"]
    )

    assert module._resolve_verify_restore_target(args) == secret_uri


def test_pg_backup_restore_commands_do_not_expose_restore_uri_in_argv(monkeypatch):
    module = _load_pg_backup()
    secret_uri = "postgresql://operator:supersecret@backup.staging.example.org/restore"
    monkeypatch.setenv("SZ_BACKUP_ALLOWED_HOSTS", "backup.staging.example.org")
    monkeypatch.setattr(module, "_which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(module, "_relations", lambda destination, psql: [])
    monkeypatch.setattr(module, "_table_rows", lambda destination, psql: {})
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append([str(part) for part in cmd])
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(module.subprocess, "run", fake_run)

    details = module._restore_verify(b"PGDMP-test", secret_uri)

    assert details["target_identity"] == "postgresql://backup.staging.example.org"
    assert calls
    for command in calls:
        joined = " ".join(command)
        assert "supersecret" not in joined
        assert secret_uri not in joined


def test_gcs_durable_storage_is_explicitly_rejected(monkeypatch, tmp_path):
    called = []

    def fail_if_called(*args, **kwargs):
        called.append(args)
        raise AssertionError("gcs provider must not invoke gsutil")

    monkeypatch.setattr(gate4.subprocess, "run", fail_if_called)
    encrypted = tmp_path / "backup.dump.gpg"
    checksum = tmp_path / "backup.dump.gpg.sha256"
    encrypted.write_bytes(b"ciphertext")
    checksum.write_text("0" * 64 + "  backup.dump.gpg\n", encoding="utf-8")
    config = DurableStorageConfig(
        provider="gcs",
        bucket="bucket",
        region="us-central1",
        credential="/tmp/service-account.json",
    )

    success, remote_encrypted, remote_checksum, enc_sum, chk_sum, error = (
        gate4.upload_to_durable_storage(str(encrypted), str(checksum), config)
    )

    assert success is False
    assert remote_encrypted is None and remote_checksum is None
    assert enc_sum is None and chk_sum is None
    assert "gcs" in error.lower()
    assert "not supported" in error.lower()
    assert called == []
    assert gate4.download_from_durable_storage("backup.gpg", str(tmp_path / "out"), config) == (
        False,
        None,
    )
    assert called == []
