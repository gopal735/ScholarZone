"""Origin validation for cookie-authenticated mutating requests.

This is defense in depth. Session cookies are SameSite=Lax, but same-site does
not mean same-origin and Lax does not protect every mutating surface. Mutating
routes must reject requests that declare an untrusted Origin. When Origin is
absent, a Referer from an untrusted origin is rejected; missing Origin/Referer
is allowed for non-browser callers (same policy as applications router).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

from ..core.config import get_settings


def _normalize_origin(value: str | None) -> str | None:
    if not value:
        return None
    # Explicit "null" Origin (per Fetch spec for opaque origins) is untrusted.
    # Treat as a definite bad origin rather than missing, so it is rejected.
    if value.strip().lower() == "null":
        return "__NULL_ORIGIN__"
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".rstrip("/").lower()


def _allowed_origins() -> set[str]:
    settings = get_settings()
    return {origin.rstrip("/").lower() for origin in settings.allowed_origins}


def require_trusted_origin(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return

    allowed = _allowed_origins()
    origin = _normalize_origin(request.headers.get("origin"))
    if origin is not None:
        if origin == "__NULL_ORIGIN__":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-site requests are not allowed.",
            )
        if origin in allowed:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-site requests are not allowed.",
        )

    referer = _normalize_origin(request.headers.get("referer"))
    if referer is not None:
        if referer == "__NULL_ORIGIN__":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-site requests are not allowed.",
            )
        if referer in allowed:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-site requests are not allowed.",
        )

    # No Origin/Referer: allow non-browser/API clients. Cookie-auth still applies.
    return None
