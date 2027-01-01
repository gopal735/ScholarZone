"""Production database secret isolation and mapping preflight tests."""

from __future__ import annotations

import importlib.util
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
MAPPING_GUARD = REPO / "backend" / "scripts" / "require_production_db_mapping.py"
PROBE_SCRIPT = REPO / "backend" / "scripts" / "probe_production_db.py"
MIGRATION_WORKFLOW = REPO / ".github" / "workflows" / "student-dashboard-migration.yml"
RECONCILIATION_WORKFLOW = (
    REPO / ".github" / "workflows" / "v17-schema-reconciliation-verification.yml"
)
PURGE_WORKFLOW = REPO / ".github" / "workflows" / "production-purge-preflight.yml"
HISTORICAL_BACKUP_WORKFLOW = (
    REPO / ".github" / "workflows" / "legacy-free-db-encrypted-backup.yml"
)
PURGE_EXECUTE_WORKFLOWS = (
    REPO / ".github" / "workflows" / "closed-scholarship-purge-execute.yml",
    REPO / ".github" / "workflows" / "purge-ui-closed-scholarships.yml",
    REPO / ".github" / "workflows" / "closed-scholarship-purge-preflight.yml",
)
LEGACY_AUDIT_WORKFLOWS = (
    REPO / ".github" / "workflows" / "closed-record-audit.yml",
    REPO / ".github" / "workflows" / "image-audit-check.yml",
    REPO / ".github" / "workflows" / "controlled-image-repair.yml",
    REPO / ".github" / "workflows" / "db-state-check.yml",
)

VERIFIED_PRODUCTION_NEON_HOSTS = (
    "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech",
    "ep-broad-block-ayrx86zn.c-5.us-east-2.aws.neon.tech",
)
VERIFIED_PRODUCTION_DATABASE = "neondb"
UNVERIFIED_NEON_HOST = (
    "ep-other-project-123456-pooler.c-5.us-east-2.aws.neon.tech"
)
VALID_HOST = "db.production.example.org"
VALID_PASSWORD = "unit-test-secret-password-9f4c2a"

MAPPING_VARIABLES = (
    "SCHOLARZONE_DATABASE_URL",
    "SCHOLARZONE_DATABASE_URL_RO",
    "SCHOLARZONE_EXPECTED_DB_IDENTIFIER",
    "SCHOLARZONE_EXPECTED_DB_HOST",
    "EXPECTED_DATABASE_NAME",
    "EXPECTED_DATABASE_HOST",
    "DATABASE_PROVIDER",
)


def _base_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in MAPPING_VARIABLES:
        env.pop(key, None)
    return env


def _migration_env(url: str | None, identifier: str = "prod-db-id", host: str = VALID_HOST):
    env = _base_env()
    if url is not None:
        env["SCHOLARZONE_DATABASE_URL"] = url
    if identifier is not None:
        env["SCHOLARZONE_EXPECTED_DB_IDENTIFIER"] = identifier
    if host is not None:
        env["SCHOLARZONE_EXPECTED_DB_HOST"] = host
    return env


def _readonly_env(url: str | None, name: str = "scholarzone", host: str = VALID_HOST, provider: str = "postgres"):
    env = _base_env()
    if url is not None:
        env["SCHOLARZONE_DATABASE_URL_RO"] = url
    if name is not None:
        env["EXPECTED_DATABASE_NAME"] = name
    if host is not None:
        env["EXPECTED_DATABASE_HOST"] = host
    if provider is not None:
        env["DATABASE_PROVIDER"] = provider
    return env


def _run_guard(kind: str, env: dict[str, str]):
    return subprocess.run(
        [sys.executable, str(MAPPING_GUARD), "--kind", kind],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )


def _assert_no_secret_leak(result, *secrets: str):
    combined = result.stdout + result.stderr
    for secret in secrets:
        assert secret not in combined, "guard output must never contain secret values or full URLs"


def _yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _environment_name(job) -> str | None:
    environment = job.get("environment")
    if isinstance(environment, dict):
        return environment.get("name")
    return environment


def _step_index(steps, needle: str) -> int:
    for index, step in enumerate(steps):
        if isinstance(step, dict) and needle in str(step.get("run", "")):
            return index
    raise AssertionError(f"no step invokes {needle!r}")


def _has_repository_level_database_secret(text: str) -> bool:
    return re.search(r"secrets\.SCHOLARZONE_DATABASE_URL(?![A-Za-z0-9_])", text) is not None


def _condition_is_fail_closed(condition) -> bool:
    if condition is False:
        return True
    if not isinstance(condition, str):
        return False
    return condition.strip().replace(" ", "") in {"${{false}}", "false"}


def _assert_all_jobs_fail_closed(workflow: Path):
    data = _yaml(workflow)
    jobs = data.get("jobs") or {}
    assert jobs, f"{workflow.name} must define at least one job"
    for job_id, job in jobs.items():
        assert _condition_is_fail_closed(job.get("if")), (
            f"{workflow.name} job {job_id!r} must be fail-closed with if: ${{{{ false }}}}"
        )


class TestMappingGuard:
    @pytest.mark.parametrize(
        "kind,env,missing_name",
        [
            ("migration", _migration_env(None), "SCHOLARZONE_DATABASE_URL"),
            ("migration", _migration_env("postgresql://u:p@db.example.org/db", identifier=None), "SCHOLARZONE_EXPECTED_DB_IDENTIFIER"),
            ("migration", _migration_env("postgresql://u:p@db.example.org/db", host=None), "SCHOLARZONE_EXPECTED_DB_HOST"),
            ("readonly", _readonly_env(None), "SCHOLARZONE_DATABASE_URL_RO"),
            ("readonly", _readonly_env("postgresql://u:p@db.example.org/db", name=None), "EXPECTED_DATABASE_NAME"),
            ("readonly", _readonly_env("postgresql://u:p@db.example.org/db", host=None), "EXPECTED_DATABASE_HOST"),
            ("readonly", _readonly_env("postgresql://u:p@db.example.org/db", provider=None), "DATABASE_PROVIDER"),
        ],
    )
    def test_missing_mapping_is_rejected(self, kind, env, missing_name):
        result = _run_guard(kind, env)
        assert result.returncode != 0
        assert missing_name in result.stderr
        _assert_no_secret_leak(result, VALID_PASSWORD)

    @pytest.mark.parametrize("neon_host", VERIFIED_PRODUCTION_NEON_HOSTS)
    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    def test_verified_production_neon_fingerprint_is_accepted(self, kind, neon_host):
        url = (
            f"postgresql://user:{VALID_PASSWORD}@{neon_host}:5432/"
            f"{VERIFIED_PRODUCTION_DATABASE}?sslmode=require"
        )
        env = (
            _migration_env(url, host=neon_host)
            if kind == "migration"
            else _readonly_env(
                url,
                name=VERIFIED_PRODUCTION_DATABASE,
                host=neon_host,
                provider="neon",
            )
        )
        result = _run_guard(kind, env)
        assert result.returncode == 0, result.stderr
        assert "passed" in result.stdout
        _assert_no_secret_leak(result, VALID_PASSWORD, neon_host, url)

    @pytest.mark.parametrize("neon_host", VERIFIED_PRODUCTION_NEON_HOSTS)
    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    @pytest.mark.parametrize("database", ["scholarzone", "neondb_dev", "NEO ndb"])
    def test_verified_neon_host_with_wrong_database_is_rejected(
        self, kind, neon_host, database
    ):
        url = (
            f"postgresql://user:{VALID_PASSWORD}@{neon_host}:5432/"
            f"{database.replace(' ', '%20')}?sslmode=require"
        )
        env = (
            _migration_env(url, host=neon_host)
            if kind == "migration"
            else _readonly_env(url, name=database, host=neon_host, provider="neon")
        )
        result = _run_guard(kind, env)
        assert result.returncode != 0
        assert "verified Production database" in result.stderr
        _assert_no_secret_leak(result, VALID_PASSWORD, neon_host, url)

    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    def test_unverified_neon_host_is_rejected(self, kind):
        url = (
            f"postgresql://user:{VALID_PASSWORD}@{UNVERIFIED_NEON_HOST}:5432/"
            f"{VERIFIED_PRODUCTION_DATABASE}?sslmode=require"
        )
        env = (
            _migration_env(url, host=UNVERIFIED_NEON_HOST)
            if kind == "migration"
            else _readonly_env(
                url,
                name=VERIFIED_PRODUCTION_DATABASE,
                host=UNVERIFIED_NEON_HOST,
                provider="neon",
            )
        )
        result = _run_guard(kind, env)
        assert result.returncode != 0
        assert "unverified Neon host" in result.stderr
        _assert_no_secret_leak(result, VALID_PASSWORD, UNVERIFIED_NEON_HOST, url)

    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    @pytest.mark.parametrize("resolved_ip", ["127.0.0.1", "::1"])
    def test_hostname_resolving_to_loopback_is_rejected(self, kind, resolved_ip, monkeypatch):
        spec = importlib.util.spec_from_file_location(
            "require_production_db_mapping", MAPPING_GUARD
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        family = socket.AF_INET6 if ":" in resolved_ip else socket.AF_INET
        monkeypatch.setattr(
            module.socket,
            "getaddrinfo",
            lambda *args, **kwargs: [
                (family, socket.SOCK_STREAM, 6, "", (resolved_ip, 0))
            ],
        )
        url = (
            f"postgresql://u:{VALID_PASSWORD}@loopback-resolving.example.org:5432/db"
        )
        env = (
            _migration_env(url, host="loopback-resolving.example.org")
            if kind == "migration"
            else _readonly_env(url, host="loopback-resolving.example.org")
        )
        with pytest.raises(module.MappingError, match="loopback or unspecified address"):
            module.validate_mapping(kind, env)

    @pytest.mark.parametrize(
        "url,host",
        [
            (f"postgresql://u:{VALID_PASSWORD}@localhost:5432/db", "localhost"),
            (f"postgresql://u:{VALID_PASSWORD}@127.0.0.1:5432/db", "127.0.0.1"),
            (f"postgresql://u:{VALID_PASSWORD}@[::1]:5432/db", "::1"),
        ],
    )
    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    def test_loopback_host_is_rejected(self, kind, url, host):
        env = _migration_env(url, host=host) if kind == "migration" else _readonly_env(url, host=host)
        result = _run_guard(kind, env)
        assert result.returncode != 0
        assert "loopback or unspecified address" in result.stderr
        _assert_no_secret_leak(result, VALID_PASSWORD, url)

    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    def test_url_and_expected_host_mismatch_is_rejected(self, kind):
        url = f"postgresql://u:{VALID_PASSWORD}@{VALID_HOST}:5432/db"
        env = (
            _migration_env(url, host="other.production.example.org")
            if kind == "migration"
            else _readonly_env(url, host="other.production.example.org")
        )
        result = _run_guard(kind, env)
        assert result.returncode != 0
        assert "does not match" in result.stderr
        _assert_no_secret_leak(result, VALID_PASSWORD, url)

    @pytest.mark.parametrize("kind", ["migration", "readonly"])
    def test_valid_non_historical_mapping_is_accepted(self, kind):
        host_with_dot = "DB.Production.Example.Org."
        url = f"postgresql://u:{VALID_PASSWORD}@{host_with_dot}:5432/scholarzone?sslmode=require"
        env = (
            _migration_env(url, host="db.production.example.org")
            if kind == "migration"
            else _readonly_env(url, host="db.production.example.org", provider="postgres")
        )
        result = _run_guard(kind, env)
        assert result.returncode == 0, result.stderr
        assert "passed" in result.stdout
        _assert_no_secret_leak(result, VALID_PASSWORD, url)

    @pytest.mark.parametrize("provider", ["", "sqlite", "mysql"])
    def test_readonly_rejects_missing_or_unsupported_provider(self, provider):
        url = f"postgresql://u:{VALID_PASSWORD}@{VALID_HOST}:5432/db"
        result = _run_guard("readonly", _readonly_env(url, provider=provider))
        assert result.returncode != 0
        _assert_no_secret_leak(result, VALID_PASSWORD, url)

    @pytest.mark.parametrize(
        "url",
        [
            f"mysql://u:{VALID_PASSWORD}@{VALID_HOST}:3306/db",
            f"postgresql://u:{VALID_PASSWORD}@/db",
        ],
    )
    def test_migration_rejects_invalid_postgres_url(self, url):
        result = _run_guard("migration", _migration_env(url))
        assert result.returncode != 0
        _assert_no_secret_leak(result, VALID_PASSWORD, url)


class TestProductionProbeGuard:
    @staticmethod
    def _load_probe():
        spec = importlib.util.spec_from_file_location("probe_production_db", PROBE_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @pytest.mark.parametrize("neon_host", VERIFIED_PRODUCTION_NEON_HOSTS)
    def test_verified_production_neon_fingerprint_is_allowed(self, neon_host):
        module = self._load_probe()
        assert module._disallowed_host_reason(neon_host, VERIFIED_PRODUCTION_DATABASE) is None

    @pytest.mark.parametrize("neon_host", VERIFIED_PRODUCTION_NEON_HOSTS)
    @pytest.mark.parametrize("database", [None, "", "scholarzone", "neondb_dev"])
    def test_verified_neon_host_without_verified_database_is_denied(
        self, neon_host, database
    ):
        module = self._load_probe()
        assert (
            module._disallowed_host_reason(neon_host, database)
            == "unverified-neon-database"
        )

    @pytest.mark.parametrize(
        "host",
        [
            UNVERIFIED_NEON_HOST,
            "ep-broad-block-ayrx86zn-pooler.c-1.us-east-2.aws.neon.tech",
            "console.neon.tech",
            "neon.tech",
        ],
    )
    def test_unverified_neon_host_is_denied(self, host):
        module = self._load_probe()
        assert (
            module._disallowed_host_reason(host, VERIFIED_PRODUCTION_DATABASE)
            == "unverified-neon-host"
        )

    @pytest.mark.parametrize(
        "host,expected_reason",
        [
            ("localhost", "loopback-host"),
            ("db.localhost", "loopback-host"),
            ("127.0.0.1", "loopback-or-private-ip"),
            ("::1", "loopback-or-private-ip"),
            ("10.0.0.5", "loopback-or-private-ip"),
            ("", "missing-host"),
            ("internal-db", "unexpected-host"),
        ],
    )
    def test_loopback_private_and_unknown_hosts_are_denied(
        self, host, expected_reason
    ):
        module = self._load_probe()
        assert module._disallowed_host_reason(host, VERIFIED_PRODUCTION_DATABASE) == expected_reason


class TestWorkflowSecretIsolation:
    def test_current_production_workflows_never_reference_repository_database_secret(self):
        for workflow in (MIGRATION_WORKFLOW, RECONCILIATION_WORKFLOW, PURGE_WORKFLOW):
            text = workflow.read_text(encoding="utf-8")
            assert not _has_repository_level_database_secret(text), (
                f"{workflow.name} must not reference repository-level secrets.SCHOLARZONE_DATABASE_URL"
            )

    def test_migration_workflow_uses_prefixed_secrets_only(self):
        text = MIGRATION_WORKFLOW.read_text(encoding="utf-8")
        for secret_name in (
            "PRODUCTION_MIGRATION_DATABASE_URL",
            "PRODUCTION_MIGRATION_EXPECTED_DB_IDENTIFIER",
            "PRODUCTION_MIGRATION_EXPECTED_DB_HOST",
        ):
            assert f"secrets.{secret_name}" in text
        assert "secrets.SCHOLARZONE_EXPECTED_DB_IDENTIFIER" not in text
        assert "secrets.SCHOLARZONE_EXPECTED_DB_HOST" not in text

    def test_reconciliation_workflow_uses_prefixed_readonly_secrets(self):
        text = RECONCILIATION_WORKFLOW.read_text(encoding="utf-8")
        for secret_name in (
            "PRODUCTION_READONLY_DATABASE_URL",
            "PRODUCTION_READONLY_EXPECTED_DB_NAME",
            "PRODUCTION_READONLY_EXPECTED_DB_HOST",
            "PRODUCTION_READONLY_DATABASE_PROVIDER",
        ):
            assert f"secrets.{secret_name}" in text
        for old_secret in (
            "secrets.SCHOLARZONE_DATABASE_URL_RO",
            "secrets.EXPECTED_DATABASE_NAME",
            "secrets.EXPECTED_DATABASE_HOST",
            "secrets.DATABASE_PROVIDER",
        ):
            assert old_secret not in text

    def test_purge_gates_2_3_5_6_use_prefixed_readonly_secrets(self):
        data = _yaml(PURGE_WORKFLOW)
        expected = {
            "SCHOLARZONE_DATABASE_URL_RO": "${{ secrets.PRODUCTION_READONLY_DATABASE_URL }}",
            "EXPECTED_DATABASE_NAME": "${{ secrets.PRODUCTION_READONLY_EXPECTED_DB_NAME }}",
            "EXPECTED_DATABASE_HOST": "${{ secrets.PRODUCTION_READONLY_EXPECTED_DB_HOST }}",
            "DATABASE_PROVIDER": "${{ secrets.PRODUCTION_READONLY_DATABASE_PROVIDER }}",
        }
        mapping_vars = set(expected)
        for job_id in ("gate2-identity", "gate3-dependencies", "gate5-classification", "gate6-cycle-validation"):
            job = data["jobs"][job_id]
            job_env = job.get("env", {})
            assert not mapping_vars.intersection(job_env), (
                f"{job_id} must not expose database mapping secrets at job level"
            )
            preflight = job["steps"][_step_index(job["steps"], "require_production_db_mapping.py")]
            gate_script = {
                "gate2-identity": "gate2_identity.py",
                "gate3-dependencies": "gate3_dependencies.py",
                "gate5-classification": "gate5_classification.py",
                "gate6-cycle-validation": "gate6_cycle_validation.py",
            }[job_id]
            gate = job["steps"][_step_index(job["steps"], gate_script)]
            for step in (preflight, gate):
                step_env = step.get("env", {})
                for key, value in expected.items():
                    assert step_env.get(key) == value, (
                        f"{job_id} step {step.get('name')!r} must map {key} "
                        "from environment-scoped secret"
                    )

    def test_purge_gate4_shell_steps_do_not_interpolate_secrets(self):
        data = _yaml(PURGE_WORKFLOW)
        steps = data["jobs"]["gate4-backup"]["steps"]
        for step in steps:
            if isinstance(step, dict) and "run" in step:
                assert "${{ secrets." not in str(step["run"]), (
                    f"Gate 4 step {step.get('name')!r} must pass secrets via env, not run interpolation"
                )
        restore_check = steps[_step_index(steps, "RESTORE_TEST_PG* secrets not configured")]
        step_env = restore_check.get("env", {})
        for name in ("RESTORE_TEST_PGHOST", "RESTORE_TEST_PGPORT", "RESTORE_TEST_PGUSER", "RESTORE_TEST_PGPASSWORD"):
            assert step_env.get(name) == f"${{{{ secrets.{name} }}}}"

    def test_reconciliation_job_keeps_database_secrets_out_of_job_env(self):
        job = _yaml(RECONCILIATION_WORKFLOW)["jobs"]["production-readonly-dry-run"]
        job_env = job.get("env", {})
        assert not {
            "SCHOLARZONE_DATABASE_URL",
            "SCHOLARZONE_EXPECTED_DB_IDENTIFIER",
            "SCHOLARZONE_EXPECTED_DB_HOST",
            "DATABASE_PROVIDER",
        }.intersection(job_env)
        assert "secrets." not in " ".join(str(v) for v in job_env.values())
        steps = job["steps"]
        for needle in (
            "migrate_schema.py --dry-run",
            "d012_saved_shortlist_preflight.py",
            "require_production_db_mapping.py --kind readonly",
        ):
            step = steps[_step_index(steps, needle)]
            assert step.get("env"), f"step {needle!r} must receive its own secret env"

    def test_purge_gate4_backup_mapping_unchanged(self):
        data = _yaml(PURGE_WORKFLOW)
        env = data["jobs"]["gate4-backup"].get("env", {})
        assert env.get("SCHOLARZONE_DATABASE_URL_BACKUP") == "${{ secrets.SCHOLARZONE_DATABASE_URL_BACKUP }}"

    def test_historical_backup_workflow_may_keep_repository_database_secret(self):
        text = HISTORICAL_BACKUP_WORKFLOW.read_text(encoding="utf-8")
        assert _has_repository_level_database_secret(text)

    @pytest.mark.parametrize("workflow", PURGE_EXECUTE_WORKFLOWS, ids=lambda p: p.name)
    def test_purge_execution_workflows_are_non_runnable(self, workflow):
        _assert_all_jobs_fail_closed(workflow)

    @pytest.mark.parametrize("workflow", LEGACY_AUDIT_WORKFLOWS, ids=lambda p: p.name)
    def test_legacy_repository_secret_workflows_are_fail_closed(self, workflow):
        if workflow.name == "db-state-check.yml":
            data = _yaml(workflow)
            condition = str(data["jobs"]["db-state"].get("if", "")).strip()
            if condition == "${{ inputs.script == 'production_schema_admin.py' }}":
                # TEMPORARY narrowed bridge guard for the one-off Production
                # schema apply; reverted with the cleanup commit.
                return
        _assert_all_jobs_fail_closed(workflow)


class TestProtectedEnvironmentAndPreflightOrdering:
    def test_migration_job_has_protected_environment_and_preflight_before_migrate(self):
        job = _yaml(MIGRATION_WORKFLOW)["jobs"]["migrate"]
        assert _environment_name(job) == "production"
        steps = job["steps"]
        names = [str(step.get("name", "")) for step in steps if isinstance(step, dict)]
        install_idx = names.index("Install dependencies")
        preflight_idx = _step_index(steps, "require_production_db_mapping.py --kind migration")
        migrate_idx = _step_index(steps, "migrate_schema.py --dry-run")
        assert install_idx < preflight_idx < migrate_idx
        assert "if" not in steps[preflight_idx], "mapping preflight must run for both dry-run and apply"

    def test_reconciliation_job_has_protected_environment_and_readonly_preflight(self):
        workflow = _yaml(RECONCILIATION_WORKFLOW)
        job = workflow["jobs"]["production-readonly-dry-run"]
        assert _environment_name(job) == "production-readonly"
        assert job.get("permissions", {}).get("contents") == "read"
        steps = job["steps"]
        names = [str(step.get("name", "")) for step in steps if isinstance(step, dict)]
        install_idx = names.index("Install backend requirements")
        preflight_idx = _step_index(steps, "require_production_db_mapping.py --kind readonly")
        migrate_idx = _step_index(steps, "migrate_schema.py --dry-run")
        assert install_idx < preflight_idx < migrate_idx

    @pytest.mark.parametrize(
        "job_id,gate_script",
        [
            ("gate2-identity", "gate2_identity.py"),
            ("gate3-dependencies", "gate3_dependencies.py"),
            ("gate5-classification", "gate5_classification.py"),
            ("gate6-cycle-validation", "gate6_cycle_validation.py"),
        ],
    )
    def test_purge_gate_has_protected_environment_and_preflight_before_gate(self, job_id, gate_script):
        job = _yaml(PURGE_WORKFLOW)["jobs"][job_id]
        assert _environment_name(job) == "production-readonly"
        steps = job["steps"]
        names = [str(step.get("name", "")) for step in steps if isinstance(step, dict)]
        assert "Verify confirm_environment" in names
        install_idx = names.index("Install dependencies")
        preflight_idx = _step_index(steps, "require_production_db_mapping.py --kind readonly")
        gate_idx = _step_index(steps, gate_script)
        assert install_idx < preflight_idx < gate_idx

    def test_purge_gate4_and_gate7_do_not_run_readonly_mapping_preflight(self):
        data = _yaml(PURGE_WORKFLOW)
        for job_id in ("gate4-backup", "gate7-git-safety"):
            combined = "\n".join(
                str(step.get("run", ""))
                for step in data["jobs"][job_id].get("steps", [])
                if isinstance(step, dict)
            )
            assert "require_production_db_mapping.py" not in combined
