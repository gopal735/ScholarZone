#!/usr/bin/env python3
"""Hybrid public-key encryption helpers for the historical free database backup.

Format ``scholarzone-backup-v1`` uses an ephemeral X25519 key, HKDF-SHA256, and
chunked AES-256-GCM. Only public key material is committed to the repository;
private key material must stay in a protected local directory.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import secrets
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


MAGIC = b"SZBKUP1\n"
FORMAT = "scholarzone-backup-v1"
ALGORITHM = "X25519-HKDF-SHA256-AES-256-GCM-CHUNKED"
DEFAULT_CHUNK_SIZE = 4 * 1024 * 1024
MAX_HEADER_BYTES = 64 * 1024
MAX_CHUNK_BYTES = 64 * 1024 * 1024
KEY_DERIVATION_INFO_PREFIX = b"scholarzone-backup-v1|"


def _raw_public_bytes(public_key: X25519PublicKey) -> bytes:
    return public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def public_key_fingerprint(public_key: X25519PublicKey) -> str:
    return hashlib.sha256(_raw_public_bytes(public_key)).hexdigest()


def load_public_key(path: Path) -> X25519PublicKey:
    key = serialization.load_pem_public_key(Path(path).read_bytes())
    if not isinstance(key, X25519PublicKey):
        raise ValueError("public key is not an X25519 key")
    return key


def load_private_key(path: Path) -> X25519PrivateKey:
    key = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(key, X25519PrivateKey):
        raise ValueError("private key is not an X25519 key")
    return key


def _restrict_windows_acl(path: Path, directory: bool) -> None:
    if os.name != "nt":
        return
    username = os.environ.get("USERNAME") or getpass.getuser()
    domain = os.environ.get("USERDOMAIN")
    principal = f"{domain}\\{username}" if domain else username
    grant = f"{principal}:(OI)(CI)F" if directory else f"{principal}:F"
    subprocess.run(
        ["icacls", str(path), "/inheritance:r", "/grant:r", grant],
        check=True,
        capture_output=True,
        text=True,
    )


def _restrict_posix_modes(path: Path, directory: bool) -> None:
    if os.name == "nt":
        return
    os.chmod(path, 0o700 if directory else 0o600)


def generate_key_pair(private_path: Path, public_path: Path) -> dict:
    private_path = Path(private_path)
    public_path = Path(public_path)
    if private_path.exists():
        raise FileExistsError(f"private key already exists: {private_path}")
    if public_path.exists():
        raise FileExistsError(f"public key already exists: {public_path}")

    private_dir = private_path.parent
    private_dir.mkdir(parents=True, exist_ok=True)
    _restrict_posix_modes(private_dir, directory=True)
    _restrict_windows_acl(private_dir, directory=True)

    public_path.parent.mkdir(parents=True, exist_ok=True)
    private_key = X25519PrivateKey.generate()
    public_key = private_key.public_key()
    fingerprint = public_key_fingerprint(public_key)

    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(private_bytes)
        handle.flush()
        os.fsync(handle.fileno())
    _restrict_posix_modes(private_path, directory=False)
    _restrict_windows_acl(private_path, directory=False)

    public_path.write_bytes(public_bytes)
    return {
        "format": FORMAT,
        "private_key_path": str(private_path),
        "public_key_path": str(public_path),
        "fingerprint_sha256": fingerprint,
    }


def _derive_key(shared_secret: bytes, salt: bytes, recipient_fingerprint: str) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=KEY_DERIVATION_INFO_PREFIX + recipient_fingerprint.encode("ascii"),
    )
    return hkdf.derive(shared_secret)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def encrypt_file(
    input_path: Path,
    output_path: Path,
    public_key: X25519PublicKey,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict:
    if chunk_size <= 0 or chunk_size > MAX_CHUNK_BYTES:
        raise ValueError("invalid chunk size")

    input_path = Path(input_path)
    output_path = Path(output_path)
    recipient_fingerprint = public_key_fingerprint(public_key)

    ephemeral_private = X25519PrivateKey.generate()
    ephemeral_public_raw = _raw_public_bytes(ephemeral_private.public_key())
    salt = secrets.token_bytes(32)
    nonce_prefix = secrets.token_bytes(8)

    header = {
        "algorithm": ALGORITHM,
        "chunk_size": chunk_size,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ephemeral_public_key": base64.b64encode(ephemeral_public_raw).decode("ascii"),
        "format": FORMAT,
        "nonce_prefix": base64.b64encode(nonce_prefix).decode("ascii"),
        "recipient_fingerprint_sha256": recipient_fingerprint,
        "salt": base64.b64encode(salt).decode("ascii"),
    }
    header_bytes = json.dumps(
        header, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    if len(header_bytes) > MAX_HEADER_BYTES:
        raise ValueError("encryption header too large")

    shared_secret = ephemeral_private.exchange(public_key)
    key = _derive_key(shared_secret, salt, recipient_fingerprint)
    aead = AESGCM(key)

    plaintext_digest = hashlib.sha256()
    ciphertext_digest = hashlib.sha256()
    plaintext_bytes = 0
    ciphertext_bytes = 0
    chunk_index = 0

    prefix = MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    try:
        with open(input_path, "rb") as source, open(output_path, "wb") as target:
            target.write(prefix)
            ciphertext_digest.update(prefix)
            ciphertext_bytes += len(prefix)

            while True:
                if chunk_index > 0xFFFFFFFF:
                    raise ValueError("input too large for chunk counter")
                chunk = source.read(chunk_size)
                plaintext_digest.update(chunk)
                plaintext_bytes += len(chunk)
                nonce = nonce_prefix + struct.pack(">I", chunk_index)
                aad = header_bytes + struct.pack(">I", chunk_index)
                encrypted = aead.encrypt(nonce, chunk, aad)
                length_prefix = struct.pack(">I", len(encrypted))
                target.write(length_prefix)
                target.write(encrypted)
                ciphertext_digest.update(length_prefix)
                ciphertext_digest.update(encrypted)
                ciphertext_bytes += len(length_prefix) + len(encrypted)
                if len(chunk) < chunk_size:
                    break
                chunk_index += 1

            target.flush()
            os.fsync(target.fileno())
    except Exception:
        try:
            output_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return {
        "algorithm": ALGORITHM,
        "ciphertext_bytes": ciphertext_bytes,
        "ciphertext_sha256": ciphertext_digest.hexdigest(),
        "format": FORMAT,
        "recipient_fingerprint_sha256": recipient_fingerprint,
        "plaintext_bytes": plaintext_bytes,
        "plaintext_sha256": plaintext_digest.hexdigest(),
    }


def _read_exact(handle, size: int) -> bytes:
    data = handle.read(size)
    if len(data) != size:
        raise ValueError("truncated encrypted backup")
    return data


def decrypt_file(
    input_path: Path,
    output_path: Path,
    private_key: X25519PrivateKey,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict:
    input_path = Path(input_path)
    output_path = Path(output_path)
    ciphertext_sha256 = _file_sha256(input_path)
    ciphertext_bytes = input_path.stat().st_size

    with open(input_path, "rb") as source:
        magic = _read_exact(source, len(MAGIC))
        if magic != MAGIC:
            raise ValueError("not a scholarzone-backup-v1 file")
        header_length = struct.unpack(">I", _read_exact(source, 4))[0]
        if header_length <= 0 or header_length > MAX_HEADER_BYTES:
            raise ValueError("invalid encryption header length")
        header_bytes = _read_exact(source, header_length)
        try:
            header = json.loads(header_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid encryption header") from exc

        if header.get("format") != FORMAT or header.get("algorithm") != ALGORITHM:
            raise ValueError("unsupported backup encryption format")
        if int(header.get("chunk_size", 0)) != chunk_size:
            raise ValueError("decryption chunk size does not match header")

        recipient_fingerprint = public_key_fingerprint(private_key.public_key())
        if header.get("recipient_fingerprint_sha256") != recipient_fingerprint:
            raise ValueError("backup was not encrypted for this private key")

        try:
            ephemeral_public_raw = base64.b64decode(
                header["ephemeral_public_key"], validate=True
            )
            salt = base64.b64decode(header["salt"], validate=True)
            nonce_prefix = base64.b64decode(header["nonce_prefix"], validate=True)
        except (KeyError, ValueError) as exc:
            raise ValueError("invalid encryption header fields") from exc
        if len(ephemeral_public_raw) != 32 or len(salt) != 32 or len(nonce_prefix) != 8:
            raise ValueError("invalid encryption header key material")

        shared_secret = private_key.exchange(
            X25519PublicKey.from_public_bytes(ephemeral_public_raw)
        )
        key = _derive_key(shared_secret, salt, recipient_fingerprint)
        aead = AESGCM(key)

        plaintext_digest = hashlib.sha256()
        plaintext_bytes = 0
        chunk_index = 0
        completed = False

        try:
            with open(output_path, "wb") as target:
                while True:
                    length_raw = source.read(4)
                    if not length_raw:
                        break
                    if len(length_raw) != 4:
                        raise ValueError("truncated encrypted backup chunk header")
                    encrypted_length = struct.unpack(">I", length_raw)[0]
                    if encrypted_length < 16 or encrypted_length > chunk_size + 16:
                        raise ValueError("invalid encrypted chunk length")
                    encrypted = _read_exact(source, encrypted_length)
                    nonce = nonce_prefix + struct.pack(">I", chunk_index)
                    aad = header_bytes + struct.pack(">I", chunk_index)
                    try:
                        plaintext = aead.decrypt(nonce, encrypted, aad)
                    except InvalidTag as exc:
                        raise ValueError("encrypted backup authentication failed") from exc
                    target.write(plaintext)
                    plaintext_digest.update(plaintext)
                    plaintext_bytes += len(plaintext)
                    if len(plaintext) < chunk_size:
                        if source.read(1):
                            raise ValueError("trailing data after final backup chunk")
                        completed = True
                        break
                    chunk_index += 1
                    if chunk_index > 0xFFFFFFFF:
                        raise ValueError("encrypted backup chunk counter overflow")
                target.flush()
                os.fsync(target.fileno())
            if not completed:
                raise ValueError("encrypted backup is missing its final chunk")
        except Exception:
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    return {
        "algorithm": ALGORITHM,
        "ciphertext_bytes": ciphertext_bytes,
        "ciphertext_sha256": ciphertext_sha256,
        "format": FORMAT,
        "header": header,
        "plaintext_bytes": plaintext_bytes,
        "plaintext_sha256": plaintext_digest.hexdigest(),
        "recipient_fingerprint_sha256": recipient_fingerprint,
    }


def inspect_file(input_path: Path) -> dict:
    input_path = Path(input_path)
    with open(input_path, "rb") as source:
        magic = _read_exact(source, len(MAGIC))
        if magic != MAGIC:
            raise ValueError("not a scholarzone-backup-v1 file")
        header_length = struct.unpack(">I", _read_exact(source, 4))[0]
        if header_length <= 0 or header_length > MAX_HEADER_BYTES:
            raise ValueError("invalid encryption header length")
        header = json.loads(_read_exact(source, header_length).decode("utf-8"))
    return {
        "ciphertext_bytes": input_path.stat().st_size,
        "ciphertext_sha256": _file_sha256(input_path),
        "format": header.get("format"),
        "header": header,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    keygen = subparsers.add_parser("keygen", help="generate a new X25519 key pair")
    keygen.add_argument("--private-key", required=True, type=Path)
    keygen.add_argument("--public-key", required=True, type=Path)

    fingerprint = subparsers.add_parser("fingerprint", help="print public key fingerprint")
    fingerprint.add_argument("--public-key", required=True, type=Path)

    encrypt = subparsers.add_parser("encrypt", help="encrypt a file to a public key")
    encrypt.add_argument("--public-key", required=True, type=Path)
    encrypt.add_argument("--input", required=True, type=Path)
    encrypt.add_argument("--output", required=True, type=Path)
    encrypt.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)

    decrypt = subparsers.add_parser("decrypt", help="decrypt a file with a private key")
    decrypt.add_argument("--private-key", required=True, type=Path)
    decrypt.add_argument("--input", required=True, type=Path)
    decrypt.add_argument("--output", required=True, type=Path)
    decrypt.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)

    inspect = subparsers.add_parser("inspect", help="inspect an encrypted file header")
    inspect.add_argument("--input", required=True, type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "keygen":
        result = generate_key_pair(args.private_key, args.public_key)
    elif args.command == "fingerprint":
        result = {
            "fingerprint_sha256": public_key_fingerprint(load_public_key(args.public_key))
        }
    elif args.command == "encrypt":
        result = encrypt_file(
            args.input,
            args.output,
            load_public_key(args.public_key),
            chunk_size=args.chunk_size,
        )
    elif args.command == "decrypt":
        result = decrypt_file(
            args.input,
            args.output,
            load_private_key(args.private_key),
            chunk_size=args.chunk_size,
        )
    elif args.command == "inspect":
        result = inspect_file(args.input)
    else:
        raise ValueError(f"unsupported command: {args.command}")

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - error text contains no key material
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
