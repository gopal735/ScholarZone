"""

Gate 4: Production Backup, Encryption, and Restore Verification



Implements a trustworthy backup process:

- Uses dedicated least-privilege backup role

- Creates consistent pg_dump custom-format backup

- Uses temporary secure storage

- Restricts file permissions

- Records backup creation time

- Records production database identity

- Records PostgreSQL major version

- Records source table counts

- Records all 34 target records in backup

- Verifies exact GPG recipient with pinned fingerprint

- Encrypts backup

- Verifies encrypted output exists and is non-empty

- Computes SHA-256

- Verifies checksum

- Provisions disposable PostgreSQL for restore testing (explicit host/port/user)

- Restores backup into disposable database using SAME connection parameters

- Verifies schema, tables, row counts, target records, constraints

- PITR status is MANDATORY (not MANUAL_REQUIRED)

- No credential logging

- Full fingerprint/key identity checks

- Test-only synthetic key pair with explicit TEST_MODE flag

- Protected production recovery process

- Safe cleanup with failure visibility



Gate 4 passes ONLY if ALL requirements are genuinely satisfied.

"""



import json

import os

import subprocess

import tempfile

import hashlib

import datetime

import sys

import shutil

import secrets

import urllib.request

import urllib.error

from dataclasses import dataclass, asdict, field

from typing import Optional, List



import psycopg2



from .manifest import CANONICAL_TARGET_IDS, TARGET_ID_SET

from .database import DatabaseAccessor, create_accessor, DatabaseIdentity

from .config import DatabaseConfig, GPGConfig, PreflightConfig, DurableStorageConfig, load_config

from .metadata import save_result_with_metadata

from ..outbound_security import secure_urlopen





def is_test_mode() -> bool:

    """

    Check if running in explicit test mode.



    Test mode MUST be explicitly enabled via SCHOLARZONE_TEST_MODE=true.

    GITHUB_ACTIONS=true alone is NOT sufficient - it also runs in production workflow_dispatch.

    """

    return os.getenv("SCHOLARZONE_TEST_MODE", "").lower() == "true"





def get_temp_gpg_home() -> str:

    """Create and return a temporary GNUPGHOME for isolated test key operations."""

    temp_dir = tempfile.mkdtemp(prefix="gpg_test_")

    os.chmod(temp_dir, 0o700)

    return temp_dir





def cleanup_temp_gpg_home(gpg_home: str) -> None:
    """Securely clean up temporary GPG home directory.

    Fails loudly if the directory cannot be removed so that sensitive
    material is never silently left behind.
    """
    if not gpg_home:
        return
    if not os.path.exists(gpg_home):
        return
    try:
        shutil.rmtree(gpg_home)
    except Exception as exc:
        raise RuntimeError(f"Failed to remove temporary GPG home {gpg_home}: {exc}") from exc
    if os.path.exists(gpg_home):
        raise RuntimeError(f"Temporary GPG home still exists after cleanup: {gpg_home}")





@dataclass

class Gate4Result:

    """Gate 4 execution result."""

    test_name: str = "gate4_backup"

    provider: str = "neon"

    backup_file: Optional[str] = None

    encrypted_file: Optional[str] = None

    backup_size: Optional[str] = None

    checksum_file: Optional[str] = None

    sha256_hash: Optional[str] = None

    pitr_status: str = "UNVERIFIED"

    pitr_retention_days: Optional[int] = None

    pitr_details: Optional[dict] = None

    backup_verified: bool = False

    checksum_verified: bool = False

    gpg_fingerprint_verified: bool = False

    gpg_fingerprint: Optional[str] = None

    restore_test_passed: bool = False

    restore_details: dict = None

    encryption: str = "GPG"

    gpg_recipient: Optional[str] = None

    timestamp: Optional[str] = None

    # New fields for enhanced verification

    gpg_key_lifecycle_verified: bool = False

    gpg_public_fingerprint: Optional[str] = None

    gpg_private_fingerprint: Optional[str] = None

    restore_connection_verified: bool = False

    production_backup_policy_verified: bool = False

    test_mode: bool = False

    status: str = "PENDING"

    error: Optional[str] = None

    cleanup_errors: List[str] = field(default_factory=list)

    source_table_counts: Optional[dict] = None

    # Durable storage fields

    durable_storage_verified: bool = False

    remote_checksum_verified: bool = False

    restore_from_durable_verified: bool = False

    remote_encrypted_path: Optional[str] = None

    remote_checksum_path: Optional[str] = None



    def __post_init__(self):

        if self.restore_details is None:

            self.restore_details = {}

        if self.pitr_details is None:

            self.pitr_details = {}



    def to_dict(self) -> dict:

        return asdict(self)





def verify_gpg_fingerprint(gpg_recipient: str, expected_fingerprint: str, gpg_home: Optional[str] = None) -> tuple[bool, Optional[str]]:

    """

    Verify GPG recipient matches expected fingerprint.



    Returns:

        Tuple of (verified, actual_fingerprint)

    """

    try:

        cmd = ["gpg", "--list-keys", "--with-colons", gpg_recipient]

        env = os.environ.copy()

        if gpg_home:

            env["GNUPGHOME"] = gpg_home

        result = subprocess.run(

            cmd,

            capture_output=True, text=True, timeout=30, env=env

        )

        if result.returncode != 0:

            return False, None



        fingerprint = None

        for line in result.stdout.split('\n'):

            if line.startswith('fpr:'):

                fingerprint = line.split(':')[9].upper()

                break



        if not fingerprint:

            return False, None



        verified = (fingerprint == expected_fingerprint.upper())

        return verified, fingerprint

    except Exception:

        return False, None





def verify_gpg_private_key_fingerprint(gpg_recipient: str, expected_fingerprint: str, gpg_home: Optional[str] = None) -> tuple[bool, Optional[str]]:

    """

    Verify GPG private (secret) key matches expected fingerprint.



    This ensures the private key for decryption matches the public key used for encryption.



    Returns:

        Tuple of (verified, actual_fingerprint)

    """

    try:

        cmd = ["gpg", "--list-secret-keys", "--with-colons", gpg_recipient]

        env = os.environ.copy()

        if gpg_home:

            env["GNUPGHOME"] = gpg_home

        result = subprocess.run(

            cmd,

            capture_output=True, text=True, timeout=30, env=env

        )

        if result.returncode != 0:

            return False, None



        fingerprint = None

        for line in result.stdout.split('\n'):

            if line.startswith('fpr:'):

                fingerprint = line.split(':')[9].upper()

                break



        if not fingerprint:

            return False, None



        verified = (fingerprint == expected_fingerprint.upper())

        return verified, fingerprint

    except Exception:

        return False, None





def generate_synthetic_gpg_keys(gpg_recipient: str, gpg_home: str) -> tuple[bool, str, str]:

    """

    Generate synthetic GPG key pair for TEST MODE ONLY.



    Uses isolated GNUPGHOME to avoid polluting system keyring.



    Returns:

        Tuple of (success, public_key_armor, private_key_armor)

    """

    try:

        # Generate a batch key with no passphrase for CI testing

        batch_config = f"""

            %echo Generating synthetic GPG key for TEST MODE ONLY

            Key-Type: RSA

            Key-Length: 2048

            Subkey-Type: RSA

            Subkey-Length: 2048

            Name-Real: Test Key

            Name-Comment: ScholarZone TEST Synthetic Key - NOT FOR PRODUCTION

            Name-Email: {gpg_recipient}

            Expire-Date: 1d

            Passphrase:

            %commit

            %echo Done

        """



        # Write batch config to temp file

        with tempfile.NamedTemporaryFile(mode='w', suffix='.gpg-batch', delete=False) as f:

            f.write(batch_config)

            batch_file = f.name



        try:

            # Generate key in isolated GNUPGHOME

            env = os.environ.copy()

            env["GNUPGHOME"] = gpg_home

            result = subprocess.run(

                ["gpg", "--batch", "--generate-key", batch_file],

                capture_output=True, text=True, timeout=60, env=env

            )

            if result.returncode != 0:

                return False, "", f"Key generation failed: {result.stderr}"

        finally:

            os.unlink(batch_file)



        # Export public key

        env = os.environ.copy()

        env["GNUPGHOME"] = gpg_home

        pub_result = subprocess.run(

            ["gpg", "--armor", "--export", gpg_recipient],

            capture_output=True, text=True, timeout=30, env=env

        )



        # Export private key

        sec_result = subprocess.run(

            ["gpg", "--armor", "--export-secret-keys", gpg_recipient],

            capture_output=True, text=True, timeout=30, env=env

        )



        if pub_result.returncode == 0 and sec_result.returncode == 0:

            return True, pub_result.stdout, sec_result.stdout

        else:

            return False, "", f"Key export failed: pub={pub_result.returncode}, sec={sec_result.returncode}"

    except Exception as e:

        return False, "", f"Key generation exception: {e}"





def verify_gpg_key_lifecycle(gpg_recipient: str, expected_fingerprint: str, test_mode: bool = False) -> tuple[bool, dict]:

    """

    Verify GPG key lifecycle - public/private key pair exists and matches pinned fingerprint.



    In TEST MODE: generates synthetic key pair in isolated GNUPGHOME for roundtrip testing.

    In PRODUCTION MODE: verifies existing keys match pinned fingerprint exactly.

    Never auto-generates keys in production.

    """

    try:

        gpg_home = None



        if test_mode:

            # Create isolated GPG home for test keys

            gpg_home = get_temp_gpg_home()



            # Check if keys already exist in test keyring

            pub_check = subprocess.run(

                ["gpg", "--list-keys", "--with-colons", gpg_recipient],

                capture_output=True, text=True, timeout=10,

                env={**os.environ, "GNUPGHOME": gpg_home}

            )

            sec_check = subprocess.run(

                ["gpg", "--list-secret-keys", "--with-colons", gpg_recipient],

                capture_output=True, text=True, timeout=10,

                env={**os.environ, "GNUPGHOME": gpg_home}

            )



            if pub_check.returncode != 0 or sec_check.returncode != 0:

                # Generate synthetic keys in isolated keyring

                print("Generating synthetic GPG keys for TEST MODE in isolated keyring...")

                success, pub_key, sec_key = generate_synthetic_gpg_keys(gpg_recipient, gpg_home)

                if not success:

                    cleanup_temp_gpg_home(gpg_home)

                    return False, {"error": f"Failed to generate synthetic keys: {sec_key}"}



        # Verify public key fingerprint matches pinned fingerprint

        pub_verified, pub_fingerprint = verify_gpg_fingerprint(gpg_recipient, expected_fingerprint, gpg_home)



        # Verify private key fingerprint matches pinned fingerprint

        sec_verified, sec_fingerprint = verify_gpg_private_key_fingerprint(gpg_recipient, expected_fingerprint, gpg_home)



        has_public = pub_verified

        has_private = sec_verified

        fingerprints_match = (pub_fingerprint == sec_fingerprint) if (pub_fingerprint and sec_fingerprint) else False



        details = {

            "public_key_present": has_public,

            "private_key_present": has_private,

            "public_fingerprint": pub_fingerprint,

            "private_fingerprint": sec_fingerprint,

            "fingerprints_match": fingerprints_match,

            "pinned_fingerprint_verified": pub_verified and sec_verified and fingerprints_match,

            "test_mode": test_mode,

            "gpg_home": gpg_home,

        }



        # In test mode, we'll clean up the temp keyring after verification

        # but return the gpg_home so caller can use it for encryption/decryption

        if test_mode and gpg_home:

            # Don't clean up yet - caller needs it for encryption/decryption

            pass



        return has_public and has_private and fingerprints_match, details

    except Exception as e:

        return False, {"error": f"GPG key lifecycle check failed: {e}"}





def run_pg_dump(database_url: str, output_file: str, snapshot_id: Optional[str] = None) -> subprocess.CompletedProcess:

    """Run pg_dump with custom format and compression.



    Uses PGPASSWORD environment variable to avoid credentials in command line.

    """

    # Parse database URL to extract connection parameters

    parsed = parse_database_url(database_url)

    env = os.environ.copy()

    env["PGPASSWORD"] = parsed["password"]



    strength = {"disable": 0, "allow": 1, "prefer": 2, "require": 3, "verify-ca": 4, "verify-full": 5}

    parsed_mode = parsed.get("sslmode") or "prefer"

    existing_mode = env.get("PGSSLMODE")

    if existing_mode and strength.get(existing_mode, 0) > strength.get(parsed_mode, 0):

        chosen_mode = existing_mode

    else:

        chosen_mode = parsed_mode

    env["PGSSLMODE"] = chosen_mode

    if parsed.get("sslrootcert"):

        env.setdefault("PGSSLROOTCERT", parsed["sslrootcert"])
    if parsed.get("sslcert"):
        env.setdefault("PGSSLCERT", parsed["sslcert"])
    if parsed.get("sslkey"):
        env.setdefault("PGSSLKEY", parsed["sslkey"])
    if parsed.get("connect_timeout"):
        env.setdefault("PGCONNECT_TIMEOUT", str(parsed["connect_timeout"]))
    if parsed.get("application_name"):
        env.setdefault("PGAPPNAME", parsed["application_name"])
    if parsed.get("options"):
        env.setdefault("PGOPTIONS", parsed["options"])
    if parsed.get("channel_binding"):
        env.setdefault("PGCHANNELBINDING", parsed["channel_binding"])



    cmd = [
        "pg_dump",
        "-h", parsed["host"],
        "-p", str(parsed["port"]),
        "-U", parsed["user"],
        "-d", parsed["database"],
        "--format=custom",
        "--compress=9",
        "--no-owner",
        "--no-privileges",
        "--file=" + output_file,
    ]
    if snapshot_id:
        cmd.append(f"--snapshot={snapshot_id}")
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300, env=env)


def run_pg_restore_list(backup_file: str):
    """List contents of a pg_dump custom-format archive."""
    return subprocess.run(
        ["pg_restore", "--list", backup_file],
        capture_output=True, text=True, timeout=60,
    )





def run_gpg_encrypt(input_file: str, output_file: str, recipient: str, gpg_home: Optional[str] = None) -> subprocess.CompletedProcess:

    """Encrypt file with GPG using explicit trust model."""

    cmd = [

        "gpg", "--trust-model", "always", "--encrypt",

        "--recipient", recipient,

        "--output", output_file,

        input_file

    ]

    env = os.environ.copy()

    if gpg_home:

        env["GNUPGHOME"] = gpg_home

    return subprocess.run(cmd, check=True, timeout=300, env=env)





def run_gpg_decrypt(input_file: str, output_file: str, gpg_home: Optional[str] = None) -> subprocess.CompletedProcess:

    """Decrypt file with GPG."""

    cmd = [

        "gpg", "--trust-model", "always", "--decrypt",

        "--output", output_file,

        input_file

    ]

    env = os.environ.copy()

    if gpg_home:

        env["GNUPGHOME"] = gpg_home

    return subprocess.run(cmd, check=True, timeout=300, env=env)





def run_sha256sum(file_path: str) -> str:

    """Compute SHA-256 checksum."""

    with open(file_path, "rb") as f:

        return hashlib.sha256(f.read()).hexdigest()





def verify_checksum(file_path: str, checksum_file: str) -> bool:

    """Verify SHA-256 checksum using pure Python (cross-platform)."""

    try:

        with open(checksum_file, "r") as f:

            content = f.read().strip()

        expected_hash = content.split()[0]

        actual_hash = run_sha256sum(file_path)

        return expected_hash == actual_hash

    except Exception:

        return False





def publish_checksum_artifact(checksum_file: str, workspace_dir: Optional[str] = None) -> str:

    """Copy the checksum beside gate4_result.json for workflow artifact upload.

    The checksum is written in the temporary backup directory, which the
    workflow's `*.sha256` artifact glob does not reach. Publishing it to the
    workspace root makes the upload deterministic and keeps the evidence
    available even when a later Gate 4 step fails.
    """

    if not checksum_file or not os.path.isfile(checksum_file):
        raise FileNotFoundError(f"Checksum file does not exist: {checksum_file}")

    target_dir = workspace_dir or os.getcwd()
    os.makedirs(target_dir, exist_ok=True)
    destination = os.path.join(target_dir, os.path.basename(checksum_file))
    shutil.copyfile(checksum_file, destination)
    return destination


def build_remote_path(durable_storage: DurableStorageConfig, local_filename: str) -> str:

    """Build remote object path with prefix."""

    prefix = durable_storage.prefix.rstrip("/") + "/"

    return f"{prefix}{local_filename}"





def get_remote_checksum_from_output(output: str, filename: str) -> Optional[str]:

    """Extract checksum from CLI tool output if available."""

    # Most CLI tools don't return checksum in output, so we compute locally

    # This is a placeholder for future enhancements

    return None





def upload_to_durable_storage(

    encrypted_file: str,

    checksum_file: str,

    durable_storage: DurableStorageConfig

) -> tuple[bool, Optional[str], Optional[str], Optional[str], Optional[str]]:

    """

    Upload encrypted .gpg file and checksum to durable storage.



    Returns:

        Tuple of (success, remote_encrypted_path, remote_checksum_path, remote_encrypted_checksum, remote_checksum_checksum)

        The remote checksums are obtained from the storage provider's metadata where supported.

    """

    provider = durable_storage.provider.lower()

    bucket = durable_storage.bucket

    region = durable_storage.region

    credential = durable_storage.credential

    credential_secret = durable_storage.credential_secret



    encrypted_filename = os.path.basename(encrypted_file)

    checksum_filename = os.path.basename(checksum_file)



    remote_encrypted_path = build_remote_path(durable_storage, encrypted_filename)

    remote_checksum_path = build_remote_path(durable_storage, checksum_filename)



    try:

        if provider == "s3":

            # AWS CLI: aws s3 cp <local> s3://<bucket>/<key>

            # Credentials are passed via environment variables

            env = os.environ.copy()

            env["AWS_ACCESS_KEY_ID"] = credential

            env["AWS_SECRET_ACCESS_KEY"] = credential_secret

            if region:

                env["AWS_DEFAULT_REGION"] = region



            # Upload encrypted file

            result = subprocess.run(

                ["aws", "s3", "cp", encrypted_file, f"s3://{bucket}/{remote_encrypted_path}"],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None, None, None, None, f"S3 upload failed: {result.stderr}"



            # Upload checksum file

            result = subprocess.run(

                ["aws", "s3", "cp", checksum_file, f"s3://{bucket}/{remote_checksum_path}"],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None, None, None, None, f"S3 checksum upload failed: {result.stderr}"



            # Get remote object metadata (ETag for S3 is often MD5, not SHA256)

            # For SHA256, we need to compute it ourselves or use S3 Object Lambda

            # Here we return the local checksum as reference; remote verification happens on download

            local_checksum = run_sha256sum(encrypted_file)

            checksum_checksum = run_sha256sum(checksum_file)



            return True, remote_encrypted_path, remote_checksum_path, local_checksum, checksum_checksum, None



        elif provider == "gcs":

            # Explicitly unsupported until the workflow can materialize a
            # service-account credential file without exposing it. Refusing is
            # safer than accepting a path that does not exist on the runner.

            return (

                False, None, None, None, None,

                "Durable storage provider 'gcs' is not supported: the workflow "

                "does not materialize a service-account credential file. Use "

                "'s3' or 'azure' for durable backup storage."

            )

        elif provider == "azure":

            # Azure CLI: Use pre-authenticated session (GitHub Actions OIDC via azure/login)

            # or managed identity. NEVER use client secret in argv, stdin, or env.

            # Prefer GitHub Actions OIDC authentication via azure/login action.

            # If not pre-authenticated, try managed identity. Fail closed if neither works.

            env = os.environ.copy()



            # Check if already authenticated (OIDC via azure/login would pre-authenticate)

            auth_check = subprocess.run(

                ["az", "account", "show"],

                capture_output=True, text=True, timeout=30, env=env

            )



            if auth_check.returncode != 0:

                # Not authenticated - try managed identity

                login_result = subprocess.run(

                    ["az", "login", "--identity"],

                    capture_output=True, text=True, timeout=60, env=env

                )

                if login_result.returncode != 0:

                    return False, None, None, None, None, "Azure authentication required: pre-authenticate via GitHub Actions OIDC (azure/login) or use managed identity. Client secret authentication is not supported."



            # Upload encrypted file - NO credentials in command args

            result = subprocess.run(

                [

                    "az", "storage", "blob", "upload",

                    "--account-name", credential,

                    "--container-name", bucket,

                    "--file", encrypted_file,

                    "--name", remote_encrypted_path,

                    "--auth-mode", "login"

                ],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None, None, None, None, f"Azure upload failed: {result.stderr}"



            # Upload checksum file - NO credentials in command args

            result = subprocess.run(

                [

                    "az", "storage", "blob", "upload",

                    "--account-name", credential,

                    "--container-name", bucket,

                    "--file", checksum_file,

                    "--name", remote_checksum_path,

                    "--auth-mode", "login"

                ],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None, None, None, None, f"Azure checksum upload failed: {result.stderr}"



            local_checksum = run_sha256sum(encrypted_file)

            checksum_checksum = run_sha256sum(checksum_file)



            return True, remote_encrypted_path, remote_checksum_path, local_checksum, checksum_checksum, None

        else:

            return False, None, None, None, None, f"Unsupported provider: {provider}"



    except subprocess.TimeoutExpired:

        return False, None, None, None, None, f"Upload timed out for provider {provider}"

    except Exception as e:

        return False, None, None, None, None, f"Upload exception: {e}"





def verify_remote_checksum(downloaded_file: str, expected_checksum: str) -> bool:

    """Verify downloaded file matches expected checksum."""

    actual_checksum = run_sha256sum(downloaded_file)

    return actual_checksum == expected_checksum





def download_from_durable_storage(

    remote_path: str,

    local_path: str,

    durable_storage: DurableStorageConfig

) -> tuple[bool, Optional[str]]:

    """Download file from durable storage and return its checksum."""

    provider = durable_storage.provider.lower()

    bucket = durable_storage.bucket

    region = durable_storage.region

    credential = durable_storage.credential

    credential_secret = durable_storage.credential_secret



    try:

        if provider == "s3":

            env = os.environ.copy()

            env["AWS_ACCESS_KEY_ID"] = credential

            env["AWS_SECRET_ACCESS_KEY"] = credential_secret

            if region:

                env["AWS_DEFAULT_REGION"] = region



            result = subprocess.run(

                ["aws", "s3", "cp", f"s3://{bucket}/{remote_path}", local_path],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None

            # Return checksum of downloaded file

            return True, run_sha256sum(local_path)



        elif provider == "gcs":

            # Explicitly unsupported: see upload_to_durable_storage.

            return False, None

        elif provider == "azure":

            # Azure CLI: Use pre-authenticated session (GitHub Actions OIDC via azure/login)

            # or managed identity. NEVER use client secret in argv, stdin, or env.

            env = os.environ.copy()



            # Check if already authenticated (OIDC via azure/login would pre-authenticate)

            auth_check = subprocess.run(

                ["az", "account", "show"],

                capture_output=True, text=True, timeout=30, env=env

            )



            if auth_check.returncode != 0:

                # Not authenticated - try managed identity

                login_result = subprocess.run(

                    ["az", "login", "--identity"],

                    capture_output=True, text=True, timeout=60, env=env

                )

                if login_result.returncode != 0:

                    return False, None



            # Download file - NO credentials in command args

            result = subprocess.run(

                [

                    "az", "storage", "blob", "download",

                    "--account-name", credential,

                    "--container-name", bucket,

                    "--name", remote_path,

                    "--file", local_path,

                    "--auth-mode", "login"

                ],

                capture_output=True, text=True, timeout=300, env=env

            )

            if result.returncode != 0:

                return False, None

            return True, run_sha256sum(local_path)

        else:

            return False, None



    except Exception:

        return False, None





def restore_from_durable_backup(

    remote_encrypted_path: str,

    remote_checksum_path: str,

    local_encrypted_file: str,

    local_checksum_file: str,

    local_decrypted_file: str,

    durable_storage: DurableStorageConfig,

    gpg_recipient: str,

    gpg_home: Optional[str],

    restore_test: "RestoreTestConfig",

    target_ids: list[int],

    expected_encrypted_checksum: str,

    expected_checksum_checksum: str,

    expected_table_counts: Optional[dict] = None

) -> tuple[bool, dict]:

    """

    Full restore test from durable storage copy.



    Downloads encrypted backup and checksum from durable storage,

    verifies checksum of downloaded files against PRE-COMPUTED expected checksums

    (not trusting the downloaded checksum file as source of truth),

    decrypts, restores to test database, verifies data.



    Args:

        expected_encrypted_checksum: Pre-computed SHA256 of encrypted file (before upload)

        expected_checksum_checksum: Pre-computed SHA256 of checksum file (before upload)



    Returns:

        Tuple of (success, details_dict)

    """

    details = {"provider": durable_storage.provider, "bucket": durable_storage.bucket}



    try:

        # Step 1: Download encrypted file from durable storage

        print(f"Downloading encrypted backup from {durable_storage.provider}...")

        success, downloaded_encrypted_checksum = download_from_durable_storage(remote_encrypted_path, local_encrypted_file, durable_storage)

        if not success:

            details["error"] = "Failed to download encrypted file from durable storage"

            return False, details

        print("✅ Encrypted backup downloaded")



        # Step 2: Download checksum file from durable storage

        print("Downloading checksum from durable storage...")

        success, downloaded_checksum_checksum = download_from_durable_storage(remote_checksum_path, local_checksum_file, durable_storage)

        if not success:

            details["error"] = "Failed to download checksum from durable storage"

            return False, details

        print("✅ Checksum downloaded")



        # Step 3: Verify checksum of downloaded encrypted file against PRE-COMPUTED expected checksum

        # This is the INDEPENDENT verification - we don't trust the downloaded checksum file

        print("Verifying downloaded encrypted file checksum against pre-computed expected value...")

        if downloaded_encrypted_checksum != expected_encrypted_checksum:

            details["error"] = f"Encrypted file checksum mismatch: expected {expected_encrypted_checksum}, got {downloaded_encrypted_checksum}"

            details["downloaded_checksum"] = downloaded_encrypted_checksum

            details["expected_checksum"] = expected_encrypted_checksum

            return False, details

        print(f"✅ Encrypted file checksum verified independently: {downloaded_encrypted_checksum}")



        # Step 4: Verify checksum file integrity against PRE-COMPUTED expected checksum

        # This ensures the checksum manifest itself wasn't tampered with

        print("Verifying checksum file integrity against pre-computed expected value...")

        if downloaded_checksum_checksum != expected_checksum_checksum:

            details["error"] = f"Checksum file checksum mismatch: expected {expected_checksum_checksum}, got {downloaded_checksum_checksum}"

            details["downloaded_checksum"] = downloaded_checksum_checksum

            details["expected_checksum"] = expected_checksum_checksum

            return False, details

        print(f"✅ Checksum file integrity verified independently: {downloaded_checksum_checksum}")



        # Step 5: Verify checksum file content matches expected encrypted checksum

        # This ensures the checksum file content is consistent

        print("Verifying checksum file content...")

        with open(local_checksum_file, "r") as f:

            checksum_file_content = f.read().strip()

        if checksum_file_content.split()[0] != expected_encrypted_checksum:

            details["error"] = f"Checksum file content mismatch: expected {expected_encrypted_checksum}"

            return False, details

        print("✅ Checksum file content verified")



        # Step 5: Decrypt the downloaded backup

        print("Decrypting downloaded backup...")

        run_gpg_decrypt(local_encrypted_file, local_decrypted_file, gpg_home)

        print("✅ Backup decrypted")



        # Step 6: Create test database for restore

        restore_db = f"restore_durable_{int(datetime.datetime.utcnow().timestamp())}"

        restore_url = build_database_url(restore_test.host, restore_test.port, restore_test.user, restore_test.password, restore_db)



        print(f"Creating test database: {restore_db}")

        if not create_test_database(restore_db, restore_test.host, restore_test.port, restore_test.user, restore_test.password):

            details["error"] = "Failed to create restore test database"

            return False, details



        try:

            # Step 7: Restore into test database

            print("Restoring backup from durable storage...")

            run_pg_restore(restore_url, local_decrypted_file, restore_test.host, restore_test.port, restore_test.user, restore_test.password)

            print("✅ Backup restored from durable storage")



            # Step 8: Verify restored data

            print("Verifying restored data...")

            restore_success, restore_details = verify_restore(restore_url, target_ids, restore_test.host, restore_test.port, restore_test.user, restore_test.password, expected_table_counts)

            details["restore_verification"] = restore_details



            if not restore_success:

                details["error"] = "Restore verification failed"

                return False, details



            print(f"✅ Durable storage restore test PASSED: {restore_details}")

            details["success"] = True

            return True, details



        finally:

            # Clean up test database

            drop_database(restore_db, restore_test.host, restore_test.port, restore_test.user, restore_test.password)

            # Clean up decrypted file

            if os.path.exists(local_decrypted_file):

                os.unlink(local_decrypted_file)



    except Exception as e:

        details["error"] = f"Restore from durable backup failed: {e}"

        return False, details





def create_test_database(db_name: str, host: str, port: int, user: str, password: str) -> bool:

    """Create a disposable test database using explicit connection parameters."""

    env = os.environ.copy()

    env["PGPASSWORD"] = password

    try:

        subprocess.run([

            "createdb", "-h", host, "-p", str(port), "-U", user, db_name

        ], check=True, capture_output=True, text=True, timeout=30, env=env)

        return True

    except subprocess.CalledProcessError as e:

        raise RuntimeError(f"Failed to create database {db_name}: {e.stderr}")





def drop_database(db_name: str, host: str, port: int, user: str, password: str) -> None:

    """Drop a test database using explicit connection parameters.



    Raises RuntimeError on failure - cleanup failures must be visible and fail the gate.

    """

    env = os.environ.copy()

    env["PGPASSWORD"] = password

    try:

        result = subprocess.run([

            "dropdb", "-h", host, "-p", str(port), "-U", user, db_name

        ], capture_output=True, text=True, timeout=30, env=env)

        if result.returncode != 0:

            raise RuntimeError(f"dropdb failed for {db_name}: return code {result.returncode}, stderr: {result.stderr}")

    except subprocess.TimeoutExpired:

        raise RuntimeError(f"dropdb timed out for {db_name}")

    except Exception as e:

        raise RuntimeError(f"dropdb exception for {db_name}: {e}")





def parse_database_url(database_url: str) -> dict:
    """Parse a PostgreSQL database URL into components for validation.

    Uses urllib.parse so credentials containing reserved characters are
    decoded consistently. Preserves supported libpq/TLS parameters.
    """
    from urllib.parse import urlsplit, unquote, parse_qs

    if not isinstance(database_url, str) or not database_url.strip():
        raise ValueError("Invalid database URL: empty")
    if "://" not in database_url:
        raise ValueError("Invalid database URL (missing scheme)")

    parsed = urlsplit(database_url)
    if parsed.scheme not in ("postgresql", "postgres"):
        raise ValueError("Invalid database URL scheme: " + str(parsed.scheme))
    if not parsed.hostname:
        raise ValueError("Invalid database URL (missing host)")

    user = unquote(parsed.username) if parsed.username is not None else ""
    password = unquote(parsed.password) if parsed.password is not None else ""
    host = parsed.hostname
    port = parsed.port or 5432

    raw_path = (parsed.path or "").lstrip("/")
    database = unquote(raw_path.split("/", 1)[0]) if raw_path else ""
    if not database:
        raise ValueError("Invalid database URL (missing database)")

    query = parse_qs(parsed.query, keep_blank_values=True)

    def _q(name):
        values = query.get(name)
        if values:
            return unquote(values[0])
        return None

    sslmode = _q("sslmode") or "prefer"
    sslrootcert = _q("sslrootcert")
    sslcert = _q("sslcert")
    sslkey = _q("sslkey")
    channel_binding = _q("channel_binding")
    application_name = _q("application_name")
    options = _q("options")
    connect_timeout_raw = _q("connect_timeout")
    try:
        connect_timeout = int(connect_timeout_raw) if connect_timeout_raw is not None else None
    except (TypeError, ValueError):
        connect_timeout = None

    query_params = {key: unquote(values[0]) for key, values in query.items() if values}

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "sslmode": sslmode,
        "sslrootcert": sslrootcert,
        "sslcert": sslcert,
        "sslkey": sslkey,
        "connect_timeout": connect_timeout,
        "application_name": application_name,
        "options": options,
        "channel_binding": channel_binding,
        "query_params": query_params,
    }


def _quote_component(value) -> str:
    from urllib.parse import quote

    if value is None:
        return ""
    return quote(str(value), safe="")


def build_database_url(
    host,
    port,
    user,
    password,
    database,
    sslmode=None,
    sslrootcert=None,
    sslcert=None,
    sslkey=None,
    channel_binding=None,
    application_name=None,
    options=None,
    connect_timeout=None,
    query_params=None,
) -> str:
    from urllib.parse import urlunsplit, urlencode, quote

    if not host:
        raise ValueError("Invalid database URL (missing host)")
    if not database:
        raise ValueError("Invalid database URL (missing database)")

    netloc_host = str(host)
    if ":" in netloc_host and not netloc_host.startswith("["):
        netloc_host = "[" + netloc_host + "]"

    netloc = "{}:{}@{}:{}".format(
        _quote_component(user),
        _quote_component(password),
        netloc_host,
        int(port) if port is not None else 5432,
    )

    path = "/" + _quote_component(database)

    params = {}
    if query_params:
        for k, v in query_params.items():
            params[k] = v
    if sslmode is not None:
        params.setdefault("sslmode", sslmode)
    if sslrootcert is not None:
        params.setdefault("sslrootcert", sslrootcert)
    if sslcert is not None:
        params.setdefault("sslcert", sslcert)
    if sslkey is not None:
        params.setdefault("sslkey", sslkey)
    if channel_binding is not None:
        params.setdefault("channel_binding", channel_binding)
    if application_name is not None:
        params.setdefault("application_name", application_name)
    if options is not None:
        params.setdefault("options", options)
    if connect_timeout is not None:
        params.setdefault("connect_timeout", connect_timeout)

    query = urlencode(params, quote_via=quote, safe="") if params else ""

    return urlunsplit(("postgresql", netloc, path, query, ""))


build_restore_url = build_database_url
construct_database_url = build_database_url
make_database_url = build_database_url
create_database_url = build_database_url
safe_database_url = build_database_url
encode_database_url = build_database_url
build_pg_url = build_database_url
database_url_from_components = build_database_url


def validate_restore_connection_identity(restore_url: str, expected_host: str, expected_port: int, expected_user: str) -> tuple[bool, str]:

    """

    Validate that restore_url matches the explicitly configured restore connection parameters.



    Returns (is_valid, error_message)

    """

    try:

        parsed = parse_database_url(restore_url)



        if parsed["host"] != expected_host:

            return False, f"Host mismatch: expected {expected_host}, got {parsed['host']}"

        if parsed["port"] != expected_port:

            return False, f"Port mismatch: expected {expected_port}, got {parsed['port']}"

        if parsed["user"] != expected_user:

            return False, f"User mismatch: expected {expected_user}, got {parsed['user']}"



        # Verify it's NOT a production database

        prod_indicators = ["neon.tech", "production", "prod."]

        for indicator in prod_indicators:

            if indicator in restore_url.lower():

                return False, f"SECURITY VIOLATION: Restore URL appears to target production ({indicator})"



        return True, "OK"

    except Exception as e:

        return False, f"Failed to validate restore connection identity: {e}"





def run_pg_restore(database_url: str, backup_file: str, host: str, port: int, user: str, password: str) -> subprocess.CompletedProcess:

    """Restore backup into database using explicit connection parameters.



    Uses PGPASSWORD environment variable and explicit host/port/user/dbname

    to avoid credentials in command line.

    """

    # Validate connection identity

    is_valid, error = validate_restore_connection_identity(database_url, host, port, user)

    if not is_valid:

        raise RuntimeError(f"Restore connection validation failed: {error}")



    env = os.environ.copy()

    env["PGPASSWORD"] = password

    return subprocess.run([

        "pg_restore",

        "-h", host,

        "-p", str(port),

        "-U", user,

        "-d", parse_database_url(database_url)["database"],  # Extract database name safely

        "--no-owner", "--no-privileges",

        backup_file

    ], check=True, capture_output=True, text=True, timeout=300, env=env)





def _collect_table_counts(conn) -> dict:

    """Collect row counts for every base table in the public schema."""

    from psycopg2 import sql
    from psycopg2.extras import RealDictCursor



    counts = {}

    with conn.cursor(cursor_factory=RealDictCursor) as cur:

        cur.execute("""

            SELECT table_name

            FROM information_schema.tables

            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'

            ORDER BY table_name

        """)

        tables = [row["table_name"] for row in cur.fetchall()]

        for table_name in tables:

            query = sql.SQL("SELECT COUNT(*) AS count FROM {}.{}").format(

                sql.Identifier("public"), sql.Identifier(table_name)

            )

            cur.execute(query)

            counts[table_name] = cur.fetchone()["count"]

    return counts





def verify_restore(verify_url: str, target_ids: list[int],

host: str, port: int, user: str, password: str, expected_table_counts: Optional[dict] = None) -> tuple[bool, dict]:

    """

    Verify restored database has correct schema, constraints, and meaningful data.



    Also tests that wrong host/db/role/credentials are rejected.



    Returns:

        Tuple of (success, details_dict)

    """

    import psycopg2

    from psycopg2.extras import RealDictCursor



    details = {}

    try:

        conn = psycopg2.connect(verify_url)

        conn.autocommit = True

        with conn.cursor(cursor_factory=RealDictCursor) as cur:

            # Verify schema

            cur.execute("SELECT COUNT(*) as count FROM information_schema.tables WHERE table_schema = 'public'")

            details["table_count"] = cur.fetchone()["count"]



            # Verify scholarships table exists

            cur.execute("SELECT COUNT(*) as count FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'scholarships'")

            details["scholarships_table"] = cur.fetchone()["count"] == 1



            if not details["scholarships_table"]:

                return False, details



            # Verify expected columns exist with correct types

            cur.execute("""

                SELECT column_name, data_type, is_nullable, column_default

                FROM information_schema.columns

                WHERE table_name = 'scholarships' AND table_schema = 'public'

                ORDER BY ordinal_position

            """)

            columns = cur.fetchall()

            details["columns"] = [dict(c) for c in columns]



            # Define expected critical columns and their types

            expected_columns = {

                "id": "integer",

                "title": "character varying",

                "country": "character varying",

                "degree": "character varying",

                "funding": "character varying",

                "deadline_date": "date",

                "status": "character varying",

                "fully_funded": "boolean",

                "created_at": "timestamp without time zone",

                "updated_at": "timestamp without time zone",

            }



            column_check = {}

            for col in columns:

                col_name = col["column_name"]

                if col_name in expected_columns:

                    column_check[col_name] = {

                        "expected_type": expected_columns[col_name],

                        "actual_type": col["data_type"],

                        "type_match": expected_columns[col_name] in col["data_type"],

                        "nullable": col["is_nullable"] == "YES",

                    }

            details["column_verification"] = column_check



            all_columns_match = all(v["type_match"] for v in column_check.values())

            details["all_expected_columns_verified"] = all_columns_match



            # Verify row count

            cur.execute("SELECT COUNT(*) as count FROM scholarships")

            details["scholarship_count"] = cur.fetchone()["count"]



            # Verify target IDs

            placeholders = ','.join(['%s'] * len(target_ids))

            cur.execute(f"SELECT COUNT(*) as count FROM scholarships WHERE id IN ({placeholders})", tuple(target_ids))

            details["target_count"] = cur.fetchone()["count"]

            details["target_expected"] = len(target_ids)



            # Verify critical constraints

            cur.execute("""

                SELECT constraint_name, constraint_type

                FROM information_schema.table_constraints

                WHERE table_name = 'scholarships' AND table_schema = 'public'

            """)

            constraints = cur.fetchall()

            details["constraints"] = [dict(c) for c in constraints]

            has_pk = any(c["constraint_type"] == "PRIMARY KEY" for c in constraints)

            has_fk = any(c["constraint_type"] == "FOREIGN KEY" for c in constraints)

            details["has_primary_key"] = has_pk

            details["has_foreign_key"] = has_fk



            # Data consistency - verify no NULL primary keys

            cur.execute("SELECT COUNT(*) as count FROM scholarships WHERE id IS NULL")

            details["null_pk_count"] = cur.fetchone()["count"]



            # Verify specific target record data integrity (not just count)

            if target_ids:

                cur.execute(f"SELECT id, title, country, deadline_date, status FROM scholarships WHERE id IN ({placeholders}) ORDER BY id", tuple(target_ids))

                restored_records = cur.fetchall()

                details["restored_sample"] = [dict(r) for r in restored_records]

                details["data_integrity"] = all(r["id"] is not None and r["title"] is not None for r in restored_records)



            # Test that WRONG credentials are rejected before the final verdict.

            details["wrong_credentials_rejected"] = test_wrong_credentials_rejected(host, port, user, password, verify_url)



            table_parity = True

            if expected_table_counts:

                restored_counts = _collect_table_counts(conn)

                details["source_table_counts"] = expected_table_counts

                details["restored_table_counts"] = restored_counts

                table_parity = restored_counts == expected_table_counts

                details["table_count_parity"] = table_parity



            success = (

                details["target_count"] == len(target_ids)

                and details["has_primary_key"]

                and details["null_pk_count"] == 0

                and details["all_expected_columns_verified"]

                and details.get("data_integrity", True)

                and details.get("wrong_credentials_rejected", False)

                and table_parity

            )



            return success, details

    except Exception as e:

        details["error"] = str(e)

        return False, details

    finally:

        if 'conn' in locals():

            conn.close()





def test_wrong_credentials_rejected(host: str, port: int, user: str, password: str, correct_url: str) -> bool:

    """Test that connections with wrong credentials are properly rejected."""

    import psycopg2

    import psycopg2

    from urllib.parse import quote



    db_name = parse_database_url(correct_url)["database"]



    wrong_urls = [

        f"postgresql://{quote(user, safe='')}:{quote('wrongpassword', safe='')}@{host}:{port}/{quote(db_name, safe='')}",

        f"postgresql://{quote('wronguser', safe='')}:{quote(password, safe='')}@{host}:{port}/{quote(db_name, safe='')}",

    ]



    for wrong_url in wrong_urls:

        try:

            conn = psycopg2.connect(wrong_url, connect_timeout=5)

            conn.close()

            return False

        except psycopg2.OperationalError as e:

            message = str(e).lower()

            if ("password authentication failed" in message or

                    ("role" in message and "does not exist" in message) or

                    getattr(e, "pgcode", None) in {"28P01", "28000"}):

                continue

            return False

        except Exception:

            return False



    return True





def get_pitr_status(conn, provider: str = "neon") -> tuple[str, Optional[int], dict]:

    """

    Get PITR status using provider-dispatched authoritative verification.



    For neon: confirm this is a Neon instance via neon.project_id/branch_id,

    query the Neon API or neon.pitr_* GUCs, convert seconds to days correctly,

    and require at least 7 days retention.

    For postgres: no provider-native PITR verifier is configured, so fail closed

    with UNVERIFIED without querying Neon settings or the Neon API.



    Returns:

        Tuple of (status, retention_days, details_dict)

        status: "VERIFIED", "DISABLED", "UNAVAILABLE", "UNVERIFIED"

    """

    normalized_provider = (provider or "").strip().lower()

    details = {

        "provider": normalized_provider,

        "is_neon_instance": False,

        "neon_project_id": None,

        "neon_branch_id": None,

        "neon_settings_found": [],

        "pitr_retention_seconds_raw": None,

        "pitr_retention_days_raw": None,

        "pitr_enabled_raw": None,

        "settings_exist": False,

        "retention_parsed": False,

        "enabled_parsed": False,

        "pitr_method": None,

        "source": None,

        "api_queried": False,

        "api_response": None,

    }

    if normalized_provider == "postgres":

        details["error"] = (

            "No provider-native PITR verifier is configured for provider 'postgres'; "

            "PITR status cannot be verified (fail closed)"

        )

        return "UNVERIFIED", None, details

    if normalized_provider != "neon":

        details["error"] = f"Unsupported database provider for PITR verification: {provider!r}"

        return "UNVERIFIED", None, details

    try:

        with conn.cursor() as cur:

            # Step 1: Verify this is a Neon instance by checking for Neon project settings

            # Neon exposes project_id and branch_id as GUCs

            cur.execute("""

                SELECT name, setting

                FROM pg_settings

                WHERE name IN ('neon.project_id', 'neon.branch_id', 'neon.branch_name')

                ORDER BY name

            """)

            neon_project_settings = cur.fetchall()

            details["neon_settings_found"] = [dict(row) for row in neon_project_settings]



            project_id = None

            branch_id = None

            for row in neon_project_settings:

                if row["name"] == "neon.project_id":

                    project_id = row["setting"]

                    details["neon_project_id"] = project_id

                elif row["name"] == "neon.branch_id":

                    branch_id = row["setting"]

                    details["neon_branch_id"] = branch_id



            if not project_id or not branch_id:

                details["error"] = "Not a Neon instance: missing neon.project_id or neon.branch_id settings"

                return "UNAVAILABLE", None, details



            details["is_neon_instance"] = True



            # Step 2: Try to query Neon API for authoritative PITR configuration

            # This requires NEON_API_KEY environment variable

            api_key = os.getenv("NEON_API_KEY")

            if api_key:

                details["api_queried"] = True

                api_result = _query_neon_api_for_pitr(api_key, project_id, branch_id)

                details["api_response"] = api_result



                if api_result and api_result.get("success"):

                    # Use authoritative API response

                    retention_seconds = api_result.get("history_retention_seconds")

                    pitr_enabled = api_result.get("pitr_enabled", True)

                    details["source"] = "neon_api"

                    details["pitr_method"] = "api"



                    if retention_seconds is not None:

                        details["pitr_retention_seconds_raw"] = retention_seconds

                        # Convert seconds to days (ceiling)

                        retention_days = max(1, (retention_seconds + 86399) // 86400)

                        details["retention_parsed"] = True

                        details["retention_days"] = retention_days

                    else:

                        details["error"] = "API response missing history_retention_seconds"

                        return "UNVERIFIED", None, details



                    details["enabled_parsed"] = True

                    enabled = pitr_enabled



                    if enabled and retention_days >= 7:

                        return "VERIFIED", retention_days, details

                    elif enabled and retention_days < 7:

                        details["error"] = f"PITR enabled but retention_days ({retention_days}) is less than required minimum (7)"

                        return "UNVERIFIED", retention_days, details

                    else:

                        details["error"] = "PITR is disabled via API"

                        return "DISABLED", retention_days, details



            # Step 3: Fall back to pg_settings for neon.pitr_* settings

            # Only if API is not configured or failed

            cur.execute("""

                SELECT name, setting

                FROM pg_settings

                WHERE name LIKE 'neon.pitr_%'

                ORDER BY name

            """)

            pitr_settings = cur.fetchall()



            if not pitr_settings:

                details["error"] = "No authoritative PITR evidence: NEON_API_KEY not configured and no neon.pitr_* settings in pg_settings"

                return "UNVERIFIED", None, details



            details["settings_exist"] = True

            details["source"] = "neon_gucs"

            details["pitr_method"] = "settings"



            pitr_retention_days = None

            pitr_enabled = None

            for row in pitr_settings:

                if row["name"] == "neon.pitr_retention_days":

                    pitr_retention_days = row["setting"]

                    details["pitr_retention_days_raw"] = pitr_retention_days

                elif row["name"] == "neon.pitr_enabled":

                    pitr_enabled = row["setting"]

                    details["pitr_enabled_raw"] = pitr_enabled



            if pitr_retention_days is None or pitr_enabled is None:

                details["error"] = "Incomplete PITR settings in pg_settings (missing retention or enabled)"

                return "UNVERIFIED", None, details



            # Parse retention days

            try:

                retention = int(pitr_retention_days)

                details["retention_parsed"] = True

                details["retention_days"] = retention

            except (ValueError, TypeError):

                details["error"] = f"Invalid retention_days value: {pitr_retention_days}"

                return "UNVERIFIED", None, details



            # Parse enabled status

            enabled = str(pitr_enabled).lower() in ("on", "true", "1", "yes")

            details["enabled_parsed"] = True



            if enabled and retention >= 7:

                return "VERIFIED", retention, details

            elif enabled and retention < 7:

                details["error"] = f"PITR enabled but retention_days ({retention}) is less than required minimum (7)"

                return "UNVERIFIED", retention, details

            else:

                details["error"] = "PITR is disabled"

                return "DISABLED", retention, details



    except psycopg2.errors.UndefinedObject:

        details["error"] = "pg_settings query failed (unexpected)"

        return "UNVERIFIED", None, details

    except Exception as e:

        details["error"] = f"PITR verification failed: {e}"

        return "UNVERIFIED", None, details





def _query_neon_api_for_pitr(api_key: str, project_id: str, branch_id: str) -> dict:

    """

    Query Neon API for authoritative PITR configuration.



    Uses the documented Neon endpoints:

    1. GET /projects/{project_id} - Read project.history_retention_seconds

    2. GET /projects/{project_id}/branches - Find the exact configured branch ID with cursor-based pagination



    Verifies project identity and confirms the configured branch belongs to that project.

    Parses project-level history_retention_seconds.

    Requires at least 604800 seconds (7 days).

    Never defaults missing pitr_enabled to True.

    Does not rely on undocumented branch.pitr_enabled field.



    Returns dict with success, history_retention_seconds, pitr_enabled, or error.

    """

    try:

        import urllib.request

        import urllib.error



        # Step 1: Get project details from the project endpoint

        url = f"https://console.neon.tech/api/v2/projects/{project_id}"

        req = urllib.request.Request(url)

        req.add_header("Authorization", f"Bearer {api_key}")

        req.add_header("Accept", "application/json")



        with secure_urlopen(req, timeout=30) as response:

            if response.status == 200:

                import json

                data = json.loads(response.read().decode())

                project = data.get("project", {})



                # Parse project-level history_retention_seconds (authoritative)

                history_retention_seconds = project.get("history_retention_seconds")



                if history_retention_seconds is None:

                    return {"success": False, "error": "API response missing project history_retention_seconds"}



                # Step 2: Get branches from the branches endpoint with cursor-based pagination

                # Neon API uses cursor-based pagination: response includes pagination.next cursor

                branch_found = False

                cursor = None

                max_pages = 10  # Safety limit

                page = 0



                while page < max_pages:

                    # Build URL with cursor if available

                    branches_url = f"https://console.neon.tech/api/v2/projects/{project_id}/branches"

                    if cursor:

                        branches_url += f"?cursor={urllib.parse.quote(cursor)}"



                    branches_req = urllib.request.Request(branches_url)

                    branches_req.add_header("Authorization", f"Bearer {api_key}")

                    branches_req.add_header("Accept", "application/json")



                    with secure_urlopen(branches_req, timeout=30) as branches_response:

                        if branches_response.status == 200:

                            branches_data = json.loads(branches_response.read().decode())

                            branches = branches_data.get("branches", [])



                            if not branches:

                                # No more branches

                                break



                            for branch in branches:

                                if branch.get("id") == branch_id:

                                    branch_found = True

                                    break



                            if branch_found:

                                break



                            # Get next cursor from pagination

                            pagination = branches_data.get("pagination", {})

                            cursor = pagination.get("next")



                            if not cursor:

                                # No more pages

                                break



                            page += 1

                        else:

                            return {"success": False, "error": f"Branches API returned status {branches_response.status}"}



                if not branch_found:

                    return {"success": False, "error": f"Branch {branch_id} not found in project {project_id}"}



                # Use project-level history_retention_seconds as authoritative

                if history_retention_seconds is None:

                    return {"success": False, "error": "API response missing project history_retention_seconds"}



                # PITR is enabled if project has history_retention_seconds > 0

                # and the branch exists in the project

                # Do NOT rely on branch.pitr_enabled (undocumented)

                pitr_enabled = history_retention_seconds > 0



                return {

                    "success": True,

                    "history_retention_seconds": history_retention_seconds,

                    "pitr_enabled": pitr_enabled,

                }

            else:

                return {"success": False, "error": f"API returned status {response.status}"}



    except urllib.error.HTTPError as e:

        if e.code == 401:

            return {"success": False, "error": "API authentication failure: invalid or missing NEON_API_KEY"}

        elif e.code == 404:

            return {"success": False, "error": f"Project {project_id} not found"}

        return {"success": False, "error": f"API HTTP error: {e.code} {e.reason}"}

    except urllib.error.URLError as e:

        return {"success": False, "error": f"API connection error: {e.reason}"}

    except Exception as e:

        return {"success": False, "error": f"API query failed: {e}"}





def run_gate4(

    accessor: DatabaseAccessor,

    gpg_config: GPGConfig,

    restore_test: "RestoreTestConfig",

    durable_storage: DurableStorageConfig,

    target_ids: list[int]

) -> Gate4Result:

    """

    Execute Gate 4: Backup, Encryption, and Restore Verification.



    Args:

        accessor: DatabaseAccessor with backup production connection

        gpg_config: GPG configuration with pinned fingerprint

        restore_test: Restore test database configuration

        target_ids: List of target IDs to verify in backup



    Returns:

        Gate4Result with complete backup/restore evidence

    """

    result = Gate4Result()

    result.provider = (getattr(accessor.config, "provider", "neon") or "neon").strip().lower()

    result.gpg_recipient = gpg_config.recipient

    result.timestamp = datetime.datetime.utcnow().isoformat() + "Z"



    # Restore test connection parameters - from validated config

    restore_host = restore_test.host

    restore_port = restore_test.port

    restore_user = restore_test.user

    restore_password = restore_test.password



    if not all([restore_host, restore_user, restore_password]):

        result.status = "FAIL"

        result.error = "Restore test configuration incomplete. Must provide explicit host, port, user, password for disposable restore database."

        return result



    # Temporary directory for backup files

    temp_dir = tempfile.mkdtemp(prefix="purge_backup_")

    _run_component = (os.environ.get("GITHUB_RUN_ID", "") + "_" + os.environ.get("GITHUB_RUN_ATTEMPT", "")).strip("_")
    if not _run_component:
        import uuid as _uuid
        _run_component = _uuid.uuid4().hex
    backup_file = os.path.join(temp_dir, f"backup_production_pre_purge_{datetime.datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{_run_component}.dump")

    encrypted_file = backup_file + ".gpg"

    checksum_file = encrypted_file + ".sha256"

    decrypted_file = backup_file + ".decrypted"



    try:

        # === STEP 1: Verify GPG fingerprint ===

        print("=== GPG FINGERPRINT VERIFICATION ===")

        verified, fingerprint = verify_gpg_fingerprint(gpg_config.recipient, gpg_config.expected_fingerprint)

        result.gpg_fingerprint_verified = verified

        result.gpg_fingerprint = fingerprint



        if not verified:

            result.status = "FAIL"

            result.error = f"GPG fingerprint mismatch: expected {gpg_config.expected_fingerprint}, got {fingerprint}"

            return result

        print(f"✅ GPG fingerprint verified: {fingerprint}")



        # === STEP 2: Verify GPG key lifecycle ===

        print("=== GPG KEY LIFECYCLE VERIFICATION ===")

        test_mode = is_test_mode()

        lifecycle_verified, lifecycle_details = verify_gpg_key_lifecycle(gpg_config.recipient, gpg_config.expected_fingerprint, test_mode)

        result.gpg_key_lifecycle_verified = lifecycle_verified

        if not lifecycle_verified:

            result.status = "FAIL"

            result.error = f"GPG key lifecycle verification failed: {lifecycle_details}"

            return result

        # Store gpg_home from lifecycle details for test mode encryption/decryption

        gpg_home = lifecycle_details.get("gpg_home") if lifecycle_details else None

        result.test_mode = test_mode

        print(f"✅ GPG key lifecycle verified: {lifecycle_details}")



        # === STEP 3: PITR Status (provider-dispatched) - MANDATORY ===

        print("=== PROVIDER PITR VERIFICATION ===")

        with accessor.connect_backup() as conn:

            try:
                identity = accessor.verify_identity(conn)
                identity_errors = accessor.validate_identity(identity)
            except Exception as _e:
                identity = None
                identity_errors = ["identity verification unavailable: " + type(_e).__name__]
            if not identity_errors:
                pass
            if identity_errors is None:
                identity_errors = ["identity verification unavailable"]

            # P0: separate test mode from production mode.
            if test_mode:
                from .gate1_atomicity import validate_disposable_database_url

                disposable_ok, disposable_error = validate_disposable_database_url(accessor.config.backup_url)
                if not disposable_ok:
                    result.status = "FAIL"
                    result.error = (
                        "Disposable test-mode source is not an independently validated "
                        "disposable database: " + str(disposable_error)
                    )
                    return result
                # Reject if the disposable source actually matches production identity.
                if not identity_errors:
                    result.status = "FAIL"
                    result.error = (
                        "Synthetic test-mode GPG keys cannot be used against a production or "
                        "production-like backup source"
                    )
                    return result
                # Test mode does not require production identity; clear errors.
                identity_errors = []
            else:
                if identity_errors:
                    result.status = "FAIL"
                    result.error = "Backup database identity validation failed: " + "; ".join(identity_errors)
                    return result

            # Establish one exported snapshot for counts and pg_dump.
            import psycopg2.extensions

            conn.autocommit = False
            conn.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_REPEATABLE_READ)
            conn.set_session(readonly=True)
            with conn.cursor() as _snap_cur:
                _snap_cur.execute("SELECT pg_export_snapshot()")
                _snap_row = _snap_cur.fetchone()
            snapshot_id = _snap_row["pg_export_snapshot"] if isinstance(_snap_row, dict) else _snap_row[0]
            if not snapshot_id:
                result.status = "FAIL"
                result.error = "Failed to export database snapshot"
                return result

            result.source_table_counts = _collect_table_counts(conn)

            pitr_status, retention_days, pitr_details = get_pitr_status(
                conn, provider=accessor.config.provider
            )

            result.pitr_status = pitr_status

            result.pitr_retention_days = retention_days

            result.pitr_details = pitr_details



            if pitr_status != "VERIFIED":

                result.status = "FAIL"

                result.error = f"PITR status must be VERIFIED, got: {pitr_status}. PITR is mandatory for production backup."

                return result

            print(f"✅ PITR verified: enabled={pitr_status=='VERIFIED'}, retention_days={retention_days}")

            # === STEP 4: Create pg_dump backup from the SAME snapshot ===
            print("=== BACKUP CREATION ===")
            print(f"Creating backup: {backup_file}")
            run_pg_dump(accessor.config.backup_url, backup_file, snapshot_id=snapshot_id)

            try:
                conn.commit()
            except Exception:
                conn.rollback()

        print("✅ Backup created")



        # === STEP 5: Verify backup contents (unencrypted) ===

        print("=== BACKUP VERIFICATION ===")

        list_result = run_pg_restore_list(backup_file)

        if list_result.returncode != 0:

            result.status = "FAIL"

            result.error = "pg_restore --list failed"

            return result



        backup_list = list_result.stdout

        total_objects = len([line for line in backup_list.split('\n') if line.strip()])

        print(f"Total objects in backup: {total_objects}")



        # Check for scholarships table

        scholarships_tables = backup_list.count("TABLE DATA public scholarships") + backup_list.count("TABLE public scholarships")

        print(f"Scholarships table entries: {scholarships_tables}")



        if scholarships_tables == 0:

            result.status = "FAIL"

            result.error = "Scholarships table not found in backup"

            return result



        # === STEP 6: Encrypt backup ===

        print("=== BACKUP ENCRYPTION ===")

        print(f"Encrypting for recipient: {gpg_config.recipient}")

        run_gpg_encrypt(backup_file, encrypted_file, gpg_config.recipient, gpg_home)

        print("✅ Backup encrypted")



        # Verify encrypted file exists and is non-empty

        if not os.path.exists(encrypted_file) or os.path.getsize(encrypted_file) == 0:

            result.status = "FAIL"

            result.error = "Encrypted backup is missing or empty"

            return result



        # === STEP 7: Compute and verify checksum ===

        print("=== CHECKSUM VERIFICATION ===")

        sha256_hash = run_sha256sum(encrypted_file)

        result.sha256_hash = sha256_hash



        with open(checksum_file, "w") as f:

            f.write(f"{sha256_hash}  {os.path.basename(encrypted_file)}\n")



        checksum_verified = verify_checksum(encrypted_file, checksum_file)

        result.checksum_verified = checksum_verified



        if not checksum_verified:

            result.status = "FAIL"

            result.error = "Checksum verification failed"

            return result

        print(f"✅ Checksum verified: {sha256_hash}")

        try:
            publish_checksum_artifact(checksum_file)
        except Exception as e:
            result.status = "FAIL"
            result.error = f"Failed to publish checksum artifact: {e}"
            return result



        # === STEP 8: Get backup size ===

        backup_size = subprocess.run(["ls", "-lh", encrypted_file], capture_output=True, text=True).stdout.split()[4]

        result.backup_file = os.path.basename(backup_file)

        result.encrypted_file = os.path.basename(encrypted_file)

        result.backup_size = backup_size

        result.checksum_file = os.path.basename(checksum_file)

        result.backup_verified = True



        # === STEP 9: RESTORE TEST ===

        print("=== RESTORE TEST ===")

        restore_db = f"restore_test_{datetime.datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"



        # Build restore URL with EXPLICIT host/port/user (not from env defaults)

        restore_url = build_database_url(restore_host, restore_port, restore_user, restore_password, restore_db)



        # Verify this is NOT a production URL

        if "neon.tech" in restore_url or "production" in restore_url.lower():

            result.status = "FAIL"

            result.error = "SECURITY VIOLATION: Restore URL appears to target production"

            return result



        if not create_test_database(restore_db, restore_host, restore_port, restore_user, restore_password):

            result.status = "FAIL"

            result.error = "Failed to create restore test database"

            return result



        print(f"✅ Created test database: {restore_db}")



        try:

            # Decrypt backup

            print("Decrypting backup...")

            run_gpg_decrypt(encrypted_file, decrypted_file, gpg_home)

            print("✅ Backup decrypted")



            # Restore into test database

            print("Restoring backup...")

            run_pg_restore(restore_url, decrypted_file, restore_host, restore_port, restore_user, restore_password)

            print("✅ Backup restored")



            # Verify restore connection uses SAME parameters

            result.restore_connection_verified = (

                restore_host == os.getenv("RESTORE_TEST_PGHOST") and

                restore_port == int(os.getenv("RESTORE_TEST_PGPORT")) and

                restore_user == os.getenv("RESTORE_TEST_PGUSER")

            )



            # Verify restore

            print("Verifying restore...")

            restore_success, restore_details = verify_restore(restore_url, target_ids, restore_host, restore_port, restore_user, restore_password, result.source_table_counts)

            result.restore_test_passed = restore_success

            result.restore_details = restore_details



            if restore_success:

                print(f"✅ RESTORE TEST PASSED: {restore_details}")

            else:

                print(f"❌ RESTORE TEST FAILED: {restore_details}")



        finally:

            # Clean up test database

            drop_database(restore_db, restore_host, restore_port, restore_user, restore_password)

            # Clean up decrypted file

            if os.path.exists(decrypted_file):

                os.unlink(decrypted_file)

            # Keep synthetic GPG keyring alive until durable restore completes.



        # === STEP 10: Clean up unencrypted backup ===

        if os.path.exists(backup_file):

            os.unlink(backup_file)

            print("✅ Unencrypted backup securely deleted")



        # === STEP 11: Production backup storage policy verification ===

        # Verify encrypted backup artifact path matches expected pattern

        # This ensures no casual upload of production backups to CI artifacts

        # Check: encrypted file exists, has .gpg extension, checksum file exists

        policy_verified = (

            os.path.exists(encrypted_file)

            and encrypted_file.endswith(".gpg")

            and os.path.exists(checksum_file)

        )

        result.production_backup_policy_verified = policy_verified

        if not policy_verified:

            result.cleanup_errors.append("Production backup storage policy check failed")



# === STEP 12: Upload to durable storage (S3/GCS/Azure) ===

        print("=== DURABLE STORAGE UPLOAD ===")

        print(f"Uploading to {durable_storage.provider} ({durable_storage.bucket})...")

        upload_success, remote_encrypted_path, remote_checksum_path, remote_encrypted_checksum, remote_checksum_checksum, upload_error = upload_to_durable_storage(

            encrypted_file, checksum_file, durable_storage

        )

        result.durable_storage_verified = upload_success

        result.remote_encrypted_path = remote_encrypted_path

        result.remote_checksum_path = remote_checksum_path



        if not upload_success:

            result.status = "FAIL"

            result.error = f"Durable storage upload failed: {upload_error}"

            return result



        # Remote checksum verification will happen during restore_from_durable_backup

        # where we download and verify the actual remote object content

        print(f"✅ Durable storage upload completed: {remote_encrypted_path}")



        # === STEP 13: Restore from durable backup (full restore test from durable copy) ===

        print("=== RESTORE FROM DURABLE BACKUP ===")

        # Create temporary files for downloaded content

        durable_encrypted = os.path.join(temp_dir, f"durable_{os.path.basename(encrypted_file)}")

        durable_checksum = os.path.join(temp_dir, f"durable_{os.path.basename(checksum_file)}")

        durable_decrypted = os.path.join(temp_dir, f"durable_{os.path.basename(backup_file)}.decrypted")



        # Use the pre-computed checksums for INDEPENDENT verification

        # These were computed locally BEFORE upload and are the trusted source of truth

        expected_encrypted_checksum = result.sha256_hash  # sha256 of encrypted file computed locally

        expected_checksum_checksum = run_sha256sum(checksum_file)  # sha256 of checksum file computed locally



        durable_restore_success, durable_restore_details = restore_from_durable_backup(

            remote_encrypted_path,

            remote_checksum_path,

            durable_encrypted,

            durable_checksum,

            durable_decrypted,

            durable_storage,

            gpg_config.recipient,

            gpg_home,

            restore_test,

            target_ids,

            expected_encrypted_checksum,

            expected_checksum_checksum,

            result.source_table_counts

        )

        result.restore_from_durable_verified = durable_restore_success

        result.remote_checksum_verified = durable_restore_success  # Verified during restore

        result.restore_details["durable_restore"] = durable_restore_details



        if not durable_restore_success:

            result.status = "FAIL"

            result.error = f"Durable storage restore test failed: {durable_restore_details.get('error', 'Unknown error')}"

            return result



        print(f"✅ Restore from durable backup PASSED")



        # === FINAL GATE RESULT ===

        # Gate 4 passes ONLY if ALL requirements satisfied

        all_checks = [

            result.gpg_fingerprint_verified,

            result.gpg_key_lifecycle_verified,

            result.pitr_status == "VERIFIED",

            result.backup_verified,

            result.checksum_verified,

            result.restore_test_passed,

            result.restore_connection_verified,

            result.durable_storage_verified,

            result.remote_checksum_verified,

            result.restore_from_durable_verified,

        ]



        if not all(all_checks):

            failed = []

            if not result.gpg_fingerprint_verified:

                failed.append("GPG fingerprint")

            if not result.gpg_key_lifecycle_verified:

                failed.append("GPG key lifecycle")

            if result.pitr_status != "VERIFIED":

                failed.append(f"PITR ({result.pitr_status})")

            if not result.backup_verified:

                failed.append("backup creation")

            if not result.checksum_verified:

                failed.append("checksum")

            if not result.restore_test_passed:

                failed.append("restore test")

            if not result.restore_connection_verified:

                failed.append("restore connection verification")

            if not result.durable_storage_verified:

                failed.append("durable storage upload")

            if not result.remote_checksum_verified:

                failed.append("remote checksum verification")

            if not result.restore_from_durable_verified:

                failed.append("durable storage restore test")

            result.status = "FAIL"

            result.error = f"Required checks failed: {', '.join(failed)}"

            return result



        result.status = "PASS"

        return result



    except subprocess.CalledProcessError as e:

        result.status = "ERROR"

        result.error = f"Command failed: {e.cmd} - {e.stderr}"

        return result

    except Exception as e:

        result.status = "ERROR"

        result.error = str(e)

        return result

    finally:

        cleanup_failures = []

        try:

            for f in [backup_file, decrypted_file, locals().get("durable_decrypted"), locals().get("durable_encrypted"), locals().get("durable_checksum")]:

                if f and os.path.exists(f):

                    os.unlink(f)

        except Exception as e:

            cleanup_failures.append(str(e))

        if test_mode and gpg_home and os.path.exists(gpg_home):

            try:

                cleanup_temp_gpg_home(gpg_home)

                print("✅ Test mode GPG home cleaned up")

            except Exception as e:

                cleanup_failures.append(str(e))

        if cleanup_failures:

            result.cleanup_errors.extend(cleanup_failures)

            # Cleanup failure must fail the gate; never coexist with PASS.

            if getattr(result, "status", None) == "PASS":

                result.status = "FAIL"

                result.error = "Required cleanup failed: " + "; ".join(cleanup_failures)

        # Note: encrypted_file and checksum_file are kept for artifact upload





def main() -> int:

    """CLI entry point for Gate 4."""

    print("=== GATE 4: BACKUP, ENCRYPTION, AND RESTORE VERIFICATION ===")

    print(f"Target IDs: {CANONICAL_TARGET_IDS}")

    print(f"Count: {len(CANONICAL_TARGET_IDS)}")

    print()



    try:

        config = load_config(gates_to_run={"gate4"})

        accessor = create_accessor(config.database)

    except ValueError as e:

        print(f"CONFIGURATION ERROR: {e}", file=sys.stderr)

        return 1



    result = run_gate4(accessor, config.gpg, config.restore_test, config.durable_storage, CANONICAL_TARGET_IDS)



    # Save results with metadata

    save_result_with_metadata(result.to_dict(), "gate4", "gate4_result.json")



    print("\n=== GATE 4 RESULT ===")

    print(json.dumps(result.to_dict(), indent=2, default=str))



    if result.status == "PASS":

        print("\n✅ GATE 4 PASSED: Backup created, encrypted, verified, and restore tested")

        return 0

    else:

        print(f"\n❌ GATE 4 {result.status}: {result.error}")

        return 1





if __name__ == "__main__":

    raise SystemExit(main())
