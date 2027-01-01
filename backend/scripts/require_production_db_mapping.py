#!/usr/bin/env python3
"""Fail-closed preflight for explicit Production database mappings.

This guard runs before any database connection is attempted. It refuses to
proceed when required environment-scoped mapping variables are missing,
disagree, are (or resolve to) a loopback/unspecified address, or name an
unverified Neon host. Only the exact verified Production Neon fingerprint
(pooler or direct endpoint with database ``neondb``) is permitted. Error
messages identify the failing variable or condition only; secret values and
full connection URLs are never printed.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import socket
import sys
from typing import Mapping
from urllib.parse import unquote, urlsplit

VERIFIED_PRODUCTION_DATABASE = "neondb"
VERIFIED_PRODUCTION_NEON_HOSTS = {
    "ep-broad-block-ayrx86zn-pooler.c-5.us-east-2.aws.neon.tech",
    "ep-broad-block-ayrx86zn.c-5.us-east-2.aws.neon.tech",
}
ALLOWED_DATABASE_PROVIDERS = ("neon", "postgres")
POSTGRES_SCHEMES = ("postgresql", "postgres")
LOOPBACK_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}


class MappingError(RuntimeError):
    """A required Production database mapping is missing or unsafe."""


def _normalize_host(host: str) -> str:
    return host.strip().strip("[]").rstrip(".").lower()


def _hostname_resolves_to_loopback(host: str) -> bool:
    try:
        entries = socket.getaddrinfo(host, None)
    except (socket.gaierror, OSError):
        return False
    for entry in entries:
        sockaddr = entry[4]
        if not isinstance(sockaddr, tuple) or not sockaddr:
            continue
        try:
            address = ipaddress.ip_address(str(sockaddr[0]).split("%", 1)[0])
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified:
            return True
    return False


def _is_loopback_host(host: str) -> bool:
    normalized = _normalize_host(host)
    if not normalized:
        return False
    if normalized in LOOPBACK_HOSTNAMES or normalized.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return _hostname_resolves_to_loopback(normalized)
    return address.is_loopback or address.is_unspecified


def _require_value(environ: Mapping[str, str], variable: str) -> str:
    value = (environ.get(variable) or "").strip()
    if not value:
        raise MappingError(f"{variable} is required and must be non-empty")
    return value


def _is_neon_host(host: str) -> bool:
    normalized = _normalize_host(host)
    return normalized == "neon.tech" or normalized.endswith(".neon.tech")


def _url_identity(url_variable: str, url: str) -> tuple[str, str]:
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise MappingError(f"{url_variable} is not a valid PostgreSQL URL") from None
    if parsed.scheme.lower() not in POSTGRES_SCHEMES:
        raise MappingError(
            f"{url_variable} must use a PostgreSQL URL scheme (postgresql or postgres)"
        )
    if not parsed.hostname:
        raise MappingError(f"{url_variable} must include a database host")
    database = unquote(parsed.path.lstrip("/"))
    return parsed.hostname, database


def _validate_neon_identity(
    host: str,
    database: str,
    *,
    host_variable: str,
    database_variable: str,
) -> None:
    normalized = _normalize_host(host)
    if normalized in VERIFIED_PRODUCTION_NEON_HOSTS:
        if database != VERIFIED_PRODUCTION_DATABASE:
            raise MappingError(
                f"{database_variable} must target the verified Production database "
                f"'{VERIFIED_PRODUCTION_DATABASE}' for the verified Neon host in {host_variable}"
            )
        return
    if _is_neon_host(normalized):
        raise MappingError(
            f"{host_variable} points to an unverified Neon host; "
            "only the verified Production Neon endpoint pair is allowed"
        )


def _validate_url_and_host(
    environ: Mapping[str, str],
    *,
    url_variable: str,
    expected_host_variable: str,
) -> None:
    url = _require_value(environ, url_variable)
    expected_host = _require_value(environ, expected_host_variable)
    url_host, url_database = _url_identity(url_variable, url)

    if _is_loopback_host(url_host):
        raise MappingError(
            f"{url_variable} host must not be a loopback or unspecified address"
        )
    _validate_neon_identity(
        url_host,
        url_database,
        host_variable=url_variable,
        database_variable=url_variable,
    )
    if _is_loopback_host(expected_host):
        raise MappingError(
            f"{expected_host_variable} must not be a loopback or unspecified address"
        )
    _validate_neon_identity(
        expected_host,
        url_database,
        host_variable=expected_host_variable,
        database_variable=expected_host_variable,
    )
    if _normalize_host(url_host) != _normalize_host(expected_host):
        raise MappingError(
            f"{expected_host_variable} does not match the host in {url_variable} "
            "(case-insensitive, trailing-dot normalized)"
        )


def validate_mapping(kind: str, environ: Mapping[str, str] | None = None) -> None:
    env = os.environ if environ is None else environ
    if kind == "migration":
        _require_value(env, "SCHOLARZONE_DATABASE_URL")
        _require_value(env, "SCHOLARZONE_EXPECTED_DB_IDENTIFIER")
        _require_value(env, "SCHOLARZONE_EXPECTED_DB_HOST")
        _validate_url_and_host(
            env,
            url_variable="SCHOLARZONE_DATABASE_URL",
            expected_host_variable="SCHOLARZONE_EXPECTED_DB_HOST",
        )
        return
    if kind == "readonly":
        _require_value(env, "SCHOLARZONE_DATABASE_URL_RO")
        _require_value(env, "EXPECTED_DATABASE_NAME")
        _require_value(env, "EXPECTED_DATABASE_HOST")
        provider = _require_value(env, "DATABASE_PROVIDER").lower()
        _validate_url_and_host(
            env,
            url_variable="SCHOLARZONE_DATABASE_URL_RO",
            expected_host_variable="EXPECTED_DATABASE_HOST",
        )
        if provider not in ALLOWED_DATABASE_PROVIDERS:
            allowed = ", ".join(ALLOWED_DATABASE_PROVIDERS)
            raise MappingError(
                f"DATABASE_PROVIDER must be set to one of the allowed providers: {allowed}"
            )
        return
    raise MappingError("--kind must be one of: migration, readonly")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Require explicit environment-scoped Production database mapping."
    )
    parser.add_argument("--kind", required=True, choices=("migration", "readonly"))
    args = parser.parse_args(argv)
    try:
        validate_mapping(args.kind)
    except MappingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Production database mapping preflight passed ({args.kind}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
