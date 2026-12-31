"""
Configuration management for Purge Preflight Gates.

All configuration is loaded from environment variables with clear
validation and no silent defaults for production-critical values.

Each gate requires only the credentials and configuration it actually needs:
- Gate 1 (Atomicity): TEST_DATABASE_URL only (disposable test DB)
- Gate 2 (Identity): SCHOLARZONE_DATABASE_URL_RO + identity vars
- Gate 3 (Dependencies): SCHOLARZONE_DATABASE_URL_RO + identity vars
- Gate 4 (Backup): SCHOLARZONE_DATABASE_URL_BACKUP + GPG vars + RESTORE_TEST_* vars + DURABLE_STORAGE_* vars
- Gate 5 (Classification): SCHOLARZONE_DATABASE_URL_RO + identity vars
- Gate 6 (Cycle Validation): SCHOLARZONE_DATABASE_URL_RO + identity vars
- Gate 7 (Git Safety): No database config needed
"""

import os
from dataclasses import dataclass, field
from typing import Optional, Set


@dataclass(frozen=True)
class GateConfig:
    """Configuration for a single gate execution."""
    enabled: bool = True
    timeout_seconds: int = 300
    require_evidence: bool = True


@dataclass(frozen=True)
class DatabaseConfig:
    """Database connection configuration."""
    # Read-only connection for Gates 2, 3, 5, 6
    readonly_url: str = ""
    # Backup role connection for Gate 4
    backup_url: str = ""
    # Expected production identity (MANDATORY for production-connected gates)
    expected_neon_project_id: str = ""
    expected_neon_branch_id: str = ""
    expected_neon_branch_name: str = ""
    expected_database_name: str = ""
    expected_database_host: str = ""
    # Test database URL for Gate 1 (MUST be disposable)
    test_url: Optional[str] = None
    # Database provider: "neon" or "postgres" (explicitly configured; no default)
    provider: str = ""


@dataclass(frozen=True)
class GPGConfig:
    """GPG encryption configuration."""
    recipient: str = ""
    expected_fingerprint: str = ""  # Full 40-char fingerprint, pinned


@dataclass(frozen=True)
class RestoreTestConfig:
    """Restore test database configuration (Gate 4 only)."""
    host: str = ""
    port: int = 5432
    user: str = ""
    password: str = ""


@dataclass(frozen=True)
class DurableStorageConfig:
    """Durable external backup storage configuration (Gate 4 only)."""
    # Supported: s3, gcs, azure
    provider: str = ""
    # S3: bucket name, GCS: bucket name, Azure: container name
    bucket: str = ""
    # S3: region, GCS: location, Azure: account name
    region: str = ""
    # S3: access_key_id, GCS: service_account_json path, Azure: account key
    credential: str = ""
    # S3: secret_access_key (if not in credential), GCS: N/A, Azure: N/A
    credential_secret: str = ""
    # Optional: object prefix/prefix path
    prefix: str = "purge-preflight-backups/"


@dataclass(frozen=True)
class PreflightConfig:
    """Complete preflight configuration."""
    database: DatabaseConfig
    gpg: GPGConfig
    restore_test: RestoreTestConfig
    durable_storage: DurableStorageConfig
    gates: dict[str, GateConfig] = field(default_factory=dict)
    artifact_retention_days: int = 30

    # Gate-specific required environment variables (provider-specific vars are
    # added dynamically by _get_required_vars based on DATABASE_PROVIDER).
    GATE_REQUIREMENTS = {
        "gate1": {"TEST_DATABASE_URL"},
        "gate2": {"SCHOLARZONE_DATABASE_URL_RO", "EXPECTED_DATABASE_NAME", "DATABASE_PROVIDER"},
        "gate3": {"SCHOLARZONE_DATABASE_URL_RO", "EXPECTED_DATABASE_NAME", "DATABASE_PROVIDER"},
        "gate4": {"SCHOLARZONE_DATABASE_URL_BACKUP", "GPG_RECIPIENT", "GPG_EXPECTED_FINGERPRINT", "RESTORE_TEST_PGHOST", "RESTORE_TEST_PGPORT", "RESTORE_TEST_PGUSER", "RESTORE_TEST_PGPASSWORD", "DURABLE_STORAGE_PROVIDER", "DURABLE_STORAGE_BUCKET", "DURABLE_STORAGE_REGION", "DURABLE_STORAGE_CREDENTIAL", "EXPECTED_DATABASE_NAME", "DATABASE_PROVIDER"},
        "gate5": {"SCHOLARZONE_DATABASE_URL_RO", "EXPECTED_DATABASE_NAME", "DATABASE_PROVIDER"},
        "gate6": {"SCHOLARZONE_DATABASE_URL_RO", "EXPECTED_DATABASE_NAME", "DATABASE_PROVIDER"},
        "gate7": set(),  # No environment variables required
    }
    _DATABASE_PROVIDER_GATES = {"gate2", "gate3", "gate4", "gate5", "gate6"}
    _PROVIDER_REQUIREMENTS = {
        "neon": {"EXPECTED_NEON_PROJECT_ID", "EXPECTED_NEON_BRANCH_ID", "EXPECTED_NEON_BRANCH_NAME"},
        "postgres": {"EXPECTED_DATABASE_HOST"},
    }

    @classmethod
    def _normalize_database_provider(cls, provider: Optional[str]) -> str:
        """Normalize and validate DATABASE_PROVIDER."""
        normalized = (provider or "").strip().lower()
        if normalized not in ("neon", "postgres"):
            raise ValueError(f"DATABASE_PROVIDER must be one of: neon, postgres, got: {normalized}")
        return normalized

    @classmethod
    def _validate_fingerprint(cls, fingerprint: str) -> str:
        """Validate GPG fingerprint format (40 hex chars)."""
        fingerprint = fingerprint.strip()
        if len(fingerprint) != 40 or not all(c in "0123456789ABCDEFabcdef" for c in fingerprint):
            raise ValueError(f"GPG_EXPECTED_FINGERPRINT must be 40 hex characters, got: {fingerprint}")
        return fingerprint.upper()

    @classmethod
    def _validate_durable_storage_provider(cls, provider: str) -> str:
        """Validate durable storage provider."""
        provider = provider.strip().lower()
        if provider not in ("s3", "gcs", "azure"):
            raise ValueError(f"DURABLE_STORAGE_PROVIDER must be one of: s3, gcs, azure, got: {provider}")
        return provider

    @classmethod
    def _get_required_vars(cls, gates_to_run: Optional[Set[str]] = None) -> Set[str]:
        """Get required environment variables for specified gates."""
        selected = set(gates_to_run) if gates_to_run is not None else set(cls.GATE_REQUIREMENTS)
        required = set()
        for gate in selected:
            if gate in cls.GATE_REQUIREMENTS:
                required.update(cls.GATE_REQUIREMENTS[gate])
        if selected & cls._DATABASE_PROVIDER_GATES:
            raw_provider = (os.getenv("DATABASE_PROVIDER") or "").strip().lower()
            if raw_provider:
                provider = cls._normalize_database_provider(raw_provider)
                required.update(cls._PROVIDER_REQUIREMENTS[provider])
        # DURABLE_STORAGE_CREDENTIAL_SECRET is consumed only by the S3 provider.
        # Make it mandatory only when Gate 4 runs against S3, so GCS/Azure are
        # not blocked by an unused field.
        if "gate4" in selected:
            provider = (os.getenv("DURABLE_STORAGE_PROVIDER") or "").strip().lower()
            if provider == "s3":
                required.add("DURABLE_STORAGE_CREDENTIAL_SECRET")
        return required

    @classmethod
    def from_env(cls, gates_to_run: Optional[Set[str]] = None) -> "PreflightConfig":
        """Load configuration from environment variables for specified gates.

        Args:
            gates_to_run: Set of gate names to load config for (e.g., {"gate1", "gate2"}).
                          If None, loads config for all gates.

        Required environment variables per gate:
        - Gate 1: TEST_DATABASE_URL
        - Gates 2,3,5,6: SCHOLARZONE_DATABASE_URL_RO, EXPECTED_DATABASE_NAME, DATABASE_PROVIDER
          Providers:
          - neon: EXPECTED_NEON_PROJECT_ID, EXPECTED_NEON_BRANCH_ID, EXPECTED_NEON_BRANCH_NAME
          - postgres: EXPECTED_DATABASE_HOST
        - Gate 4: SCHOLARZONE_DATABASE_URL_BACKUP, GPG_RECIPIENT, GPG_EXPECTED_FINGERPRINT,
                  RESTORE_TEST_PGHOST, RESTORE_TEST_PGPORT, RESTORE_TEST_PGUSER, RESTORE_TEST_PGPASSWORD,
                  DURABLE_STORAGE_PROVIDER, DURABLE_STORAGE_BUCKET, DURABLE_STORAGE_REGION,
                  DURABLE_STORAGE_CREDENTIAL, EXPECTED_DATABASE_NAME, DATABASE_PROVIDER
                  plus the same provider-specific identity vars as Gates 2,3,5,6.
        - Gate 7: (none)

        Raises:
            ValueError: If any required variable for the specified gates is missing or invalid.
        """
        required_vars = cls._get_required_vars(gates_to_run)

        missing = [k for k in required_vars if not os.getenv(k)]
        if missing:
            raise ValueError(f"Missing required environment variables for gates {sorted(gates_to_run) if gates_to_run else 'all'}: {', '.join(sorted(missing))}")

        selected = set(gates_to_run) if gates_to_run is not None else set(cls.GATE_REQUIREMENTS)
        if selected & cls._DATABASE_PROVIDER_GATES:
            database_provider = cls._normalize_database_provider(os.getenv("DATABASE_PROVIDER"))
        else:
            raw_provider = (os.getenv("DATABASE_PROVIDER") or "").strip().lower()
            database_provider = (
                cls._normalize_database_provider(raw_provider) if raw_provider else ""
            )

        # Build database config with only required fields populated
        db_config = DatabaseConfig(
            readonly_url=os.getenv("SCHOLARZONE_DATABASE_URL_RO", ""),
            backup_url=os.getenv("SCHOLARZONE_DATABASE_URL_BACKUP", ""),
            test_url=os.getenv("TEST_DATABASE_URL"),
            expected_neon_project_id=os.getenv("EXPECTED_NEON_PROJECT_ID", ""),
            expected_neon_branch_id=os.getenv("EXPECTED_NEON_BRANCH_ID", ""),
            expected_neon_branch_name=os.getenv("EXPECTED_NEON_BRANCH_NAME", ""),
            expected_database_name=os.getenv("EXPECTED_DATABASE_NAME", ""),
            expected_database_host=os.getenv("EXPECTED_DATABASE_HOST", ""),
            provider=database_provider,
        )

        # Build GPG config (only if Gate 4 is running)
        gpg_config = GPGConfig()
        if gates_to_run is None or "gate4" in gates_to_run:
            fingerprint = cls._validate_fingerprint(os.getenv("GPG_EXPECTED_FINGERPRINT", ""))
            gpg_config = GPGConfig(
                recipient=os.getenv("GPG_RECIPIENT", ""),
                expected_fingerprint=fingerprint,
            )

        # Build restore test config (only if Gate 4 is running)
        restore_test = RestoreTestConfig()
        if gates_to_run is None or "gate4" in gates_to_run:
            restore_test = RestoreTestConfig(
                host=os.getenv("RESTORE_TEST_PGHOST", ""),
                port=int(os.getenv("RESTORE_TEST_PGPORT", "5432")),
                user=os.getenv("RESTORE_TEST_PGUSER", ""),
                password=os.getenv("RESTORE_TEST_PGPASSWORD", ""),
            )

        # Build durable storage config (only if Gate 4 is running)
        durable_storage = DurableStorageConfig()
        if gates_to_run is None or "gate4" in gates_to_run:
            provider = cls._validate_durable_storage_provider(os.getenv("DURABLE_STORAGE_PROVIDER", ""))
            durable_storage = DurableStorageConfig(
                provider=provider,
                bucket=os.getenv("DURABLE_STORAGE_BUCKET", ""),
                region=os.getenv("DURABLE_STORAGE_REGION", ""),
                credential=os.getenv("DURABLE_STORAGE_CREDENTIAL", ""),
                credential_secret=os.getenv("DURABLE_STORAGE_CREDENTIAL_SECRET", ""),
                prefix=os.getenv("DURABLE_STORAGE_PREFIX", "purge-preflight-backups/"),
            )

        # Gate configs with defaults
        gates = {
            "gate1": GateConfig(enabled=True, timeout_seconds=120),
            "gate2": GateConfig(enabled=True, timeout_seconds=60),
            "gate3": GateConfig(enabled=True, timeout_seconds=60),
            "gate4": GateConfig(enabled=True, timeout_seconds=600),
            "gate5": GateConfig(enabled=True, timeout_seconds=60),
            "gate6": GateConfig(enabled=True, timeout_seconds=60),
            "gate7": GateConfig(enabled=True, timeout_seconds=60),
        }

        return cls(
            database=db_config,
            gpg=gpg_config,
            restore_test=restore_test,
            durable_storage=durable_storage,
            gates=gates,
            artifact_retention_days=int(os.getenv("ARTIFACT_RETENTION_DAYS", "30")),
        )


def load_config(gates_to_run: Optional[Set[str]] = None) -> PreflightConfig:
    """Load and validate configuration from environment for specified gates.

    Args:
        gates_to_run: Set of gate names to load config for. If None, loads all gates.
    """
    return PreflightConfig.from_env(gates_to_run)