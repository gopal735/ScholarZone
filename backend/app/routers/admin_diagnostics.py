"""TEMPORARY read-only Production database diagnostic.

This router exists only to identify which database the Vercel Production
runtime is actually connected to. It is disabled unless the temporary
``SCHOLARZONE_DIAGNOSTIC_TOKEN`` environment variable is configured, requires
a constant-time bearer-token match, performs only read-only queries, and
returns sanitized metadata without connection strings or raw exceptions.
"""

from __future__ import annotations

import os
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.engine import make_url

from ..core.config import get_settings
from ..database import get_engine

TOKEN_ENV_VAR = "SCHOLARZONE_DIAGNOSTIC_TOKEN"

router = APIRouter(prefix="/admin", include_in_schema=False)


def _require_diagnostic_token(request: Request) -> None:
    expected = os.getenv(TOKEN_ENV_VAR, "").strip()
    if not expected:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

    authorization = request.headers.get("authorization") or ""
    scheme, separator, provided = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not provided:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not secrets.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _sanitized_connection_host() -> str | None:
    try:
        return make_url(get_settings().database_url).host
    except Exception:
        return None


def _optional_scalar(connection: Any, sql: str) -> Any:
    try:
        with connection.begin_nested():
            row = connection.execute(text(sql)).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def _optional_row(connection: Any, sql: str) -> Any:
    try:
        with connection.begin_nested():
            return connection.execute(text(sql)).fetchone()
    except Exception:
        return None


@router.get("/database-diagnostic", include_in_schema=False)
def database_diagnostic(request: Request, _: None = Depends(_require_diagnostic_token)) -> dict[str, Any]:
    host = _sanitized_connection_host()

    engine = get_engine()
    try:
        with engine.connect() as connection:
            if getattr(connection.dialect, "name", "") != "postgresql":
                raise RuntimeError("PostgreSQL required")

            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout = '5000ms'"))

            version_row = connection.execute(text("SELECT version()")).fetchone()
            database_row = connection.execute(text("SELECT current_database()")).fetchone()
            user_row = connection.execute(text("SELECT current_user")).fetchone()
            address_row = connection.execute(text("SELECT inet_server_addr()::text")).fetchone()

            ssl_row = _optional_row(
                connection,
                "SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()",
            )
            neon_project_id = _optional_scalar(
                connection,
                "SELECT current_setting('neon.project_id', true)",
            )
            public_table_count = _optional_scalar(
                connection,
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'",
            )
            scholarships_count = _optional_scalar(
                connection,
                "SELECT COUNT(*) FROM public.scholarships",
            )

            connection.rollback()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Read-only database diagnostic failed.",
        ) from None

    ssl_enabled = None
    ssl_version = None
    ssl_cipher = None
    if ssl_row is not None:
        ssl_enabled = bool(ssl_row[0]) if ssl_row[0] is not None else None
        ssl_version = ssl_row[1]
        ssl_cipher = ssl_row[2]

    provider = (
        "neon"
        if (neon_project_id or (host or "").lower().endswith(".neon.tech"))
        else "postgresql-generic"
    )

    return {
        "connection_host": host,
        "current_database": database_row[0] if database_row else None,
        "postgresql_version": version_row[0] if version_row else None,
        "inet_server_addr": address_row[0] if address_row else None,
        "current_user": user_row[0] if user_row else None,
        "ssl": {
            "enabled": ssl_enabled,
            "version": ssl_version,
            "cipher": ssl_cipher,
        },
        "neon_project_id": neon_project_id,
        "neon_project_id_note": "availability hint only; not proof of provider",
        "public_table_count": int(public_table_count) if public_table_count is not None else None,
        "scholarships_count": int(scholarships_count) if scholarships_count is not None else None,
        "provider_classification": provider,
        "read_only_transaction": True,
    }
