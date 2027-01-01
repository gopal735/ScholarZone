"""Fingerprint-guard tests for the temporary Production schema admin script.

No database connection is required: every test exercises the fail-closed
pre-connection guard or the isolated child-env builder.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ADMIN_SCRIPT = REPO / "backend" / "scripts" / "production_schema_admin.py"

VERIFIED_HOST = "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech"
VERIFIED_DIRECT_HOST = "ep-broad-block-ayrx86zn.c-5.us-east-2.aws.neon.tech"
VERIFIED_DATABASE = "neondb"
UNVERIFIED_HOST = "ep-other-project-123456-pooler.c-5.us-east-2.aws.neon.tech"
PASSWORD = "unit-test-production-admin-secret-7b1f"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "production_schema_admin", ADMIN_SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _url(host: str, database: str, scheme: str = "postgresql") -> str:
    return f"{scheme}://role:{PASSWORD}@{host}:5432/{database}?sslmode=require"


def _run_main(monkeypatch, module, argv, url):
    if url is None:
        monkeypatch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    return module.main(argv)


class TestProductionFingerprintGuard:
    @pytest.mark.parametrize("host", [VERIFIED_HOST, VERIFIED_DIRECT_HOST])
    @pytest.mark.parametrize(
        "scheme", ["postgresql", "postgres", "postgresql+psycopg", "postgresql+psycopg2"]
    )
    def test_verified_fingerprint_is_accepted(self, host, scheme):
        module = _load_module()
        parsed_host, database, port = module.parse_fingerprint(
            _url(host, VERIFIED_DATABASE, scheme)
        )
        assert parsed_host == host
        assert database == VERIFIED_DATABASE
        assert port == 5432

    @pytest.mark.parametrize("host", [VERIFIED_HOST, VERIFIED_DIRECT_HOST])
    @pytest.mark.parametrize("database", ["scholarzone", "neondb_dev", "", "NEOndb"])
    def test_verified_host_with_wrong_database_is_rejected(self, host, database):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, database))
        assert "database" in str(excinfo.value)

    @pytest.mark.parametrize(
        "host",
        [
            UNVERIFIED_HOST,
            "ep-broad-block-ayrx86zn-pooler.c-1.us-east-2.aws.neon.tech",
            "console.neon.tech",
            "neon.tech",
        ],
    )
    def test_unverified_neon_host_is_rejected(self, host):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, VERIFIED_DATABASE))
        assert str(excinfo.value) == "unverified-neon-host"

    @pytest.mark.parametrize(
        "host",
        [
            "localhost",
            "127.0.0.1",
            "10.0.0.5",
            "db.production.example.org",
            "internal-db",
        ],
    )
    def test_unexpected_hosts_are_rejected(self, host):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(host, VERIFIED_DATABASE))
        assert str(excinfo.value) == "unexpected-host"

    def test_unsupported_scheme_is_rejected(self):
        module = _load_module()
        with pytest.raises(module.FingerprintError) as excinfo:
            module.parse_fingerprint(_url(VERIFIED_HOST, VERIFIED_DATABASE, "mysql"))
        assert str(excinfo.value) == "unsupported-scheme"

    @pytest.mark.parametrize("raw", ["", "   ", None])
    def test_missing_dsn_is_rejected(self, raw):
        module = _load_module()
        with pytest.raises(module.FingerprintError):
            module.parse_fingerprint(raw)

    def test_apply_mode_is_not_supported(self, monkeypatch):
        module = _load_module()
        with pytest.raises(SystemExit) as excinfo:
            module.main(["--mode", "apply"])
        assert excinfo.value.code == 2


class TestProductionAdminCliFailClosed:
    @staticmethod
    def _run(env_url: str | None, mode: str = "inspect"):
        env = os.environ.copy()
        for key in (
            "SCHOLARZONE_DATABASE_URL",
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER",
            "SCHOLARZONE_EXPECTED_DB_HOST",
            "SCHOLARZONE_ENVIRONMENT",
        ):
            env.pop(key, None)
        if env_url is not None:
            env["SCHOLARZONE_DATABASE_URL"] = env_url
        return subprocess.run(
            [sys.executable, str(ADMIN_SCRIPT), "--mode", mode],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_missing_secret_fails_closed_without_credentials(self):
        result = self._run(None)
        assert result.returncode == 2
        assert "fingerprint_guard: failed" in result.stdout
        assert "SCHOLARZONE_DATABASE_URL is not set" in result.stderr

    @pytest.mark.parametrize(
        "url",
        [
            _url(UNVERIFIED_HOST, VERIFIED_DATABASE),
            _url(VERIFIED_HOST, "otherdb"),
            _url("localhost", VERIFIED_DATABASE),
        ],
    )
    @pytest.mark.parametrize("mode", ["inspect", "dry-run"])
    def test_rejected_fingerprint_never_leaks_credentials(self, url, mode):
        result = self._run(url, mode)
        assert result.returncode == 2
        assert "fingerprint_guard: failed" in result.stdout
        combined = result.stdout + result.stderr
        assert PASSWORD not in combined
        assert url not in combined
        assert "role:" not in combined


class TestDryRunChildEnvironment:
    def test_build_dry_run_env_sets_gates_without_mutating_base(self):
        module = _load_module()
        base = {
            "SCHOLARZONE_DATABASE_URL": _url(VERIFIED_HOST, VERIFIED_DATABASE),
            "UNRELATED": "value",
        }
        snapshot = dict(base)
        child = module.build_dry_run_env(base, VERIFIED_HOST)
        assert child is not base
        assert base == snapshot
        assert child["SCHOLARZONE_EXPECTED_DB_IDENTIFIER"] == VERIFIED_DATABASE
        assert child["SCHOLARZONE_EXPECTED_DB_HOST"] == VERIFIED_HOST
        assert child["SCHOLARZONE_ENVIRONMENT"] == "production"
        assert child["UNRELATED"] == "value"

    def test_build_dry_run_env_keeps_dsn_unchanged(self):
        module = _load_module()
        url = _url(VERIFIED_HOST, VERIFIED_DATABASE)
        child = module.build_dry_run_env({"SCHOLARZONE_DATABASE_URL": url}, VERIFIED_HOST)
        assert child["SCHOLARZONE_DATABASE_URL"] == url
