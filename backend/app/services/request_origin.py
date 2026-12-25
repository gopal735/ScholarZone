"""Origin / referer guard for state-changing requests.

This is defence in depth for browser requests that carry ambient credentials
(session cookies). The primary controls remain server-side session ownership and
SameSite cookie policy; this guard blocks cross-site/cross-origin browser
requests that would otherwise be credentialled in clients that mishandle
SameSite.

Policy:
- Safe methods are always allowed.
- A request with an explicit Origin header must match an allowed origin.
- A request with no Origin but an explicit Referer must match an allowed origin.
- A state-changing request with neither Origin nor Referer is rejected when it
  carries a ScholarZone session cookie (ambient cookie-authenticated context).
- A state-changing request with neither Origin nor Referer and no session cookie
  is allowed for non-browser/machine clients that do not carry ambient session
  credentials.
- "null" Origin/Referer is treated as untrusted.

Allowed origins come from application settings (explicit list, never wildcard).
Trusted proxy configuration is handled elsewhere (client IP resolution); this
guard does not trust forwarded headers for origin decisions.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request

from ..core.config import get_settings
from .auth import session_cookie_names


class RequestOriginError(ValueError):
    """Raised when a state-changing request comes from an untrusted origin."""


def _normalize_origin(value: str | None) -> str | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    # Browsers may send the literal string "null" for opaque origins.
    if raw.lower() == "null":
        return "null"
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    scheme = (parts.scheme or "").lower()
    netloc = (parts.netloc or "").lower()
    if scheme not in {"http", "https"} or not netloc:
        return None
    return f"{scheme}://{netloc}"


def _allowed_origins() -> set[str]:
    allowed: set[str] = set()
    for origin in get_settings().allowed_origins:
        normalized = _normalize_origin(origin)
        if normalized:
            allowed.add(normalized)
    return allowed


def _has_session_cookie(request: Request) -> bool:
    for name in session_cookie_names():
        value = request.cookies.get(name)
        if value:
            return True
    return False


def request_origin_is_trusted(request: Request) -> tuple[bool, str]:
    """Return (trusted, reason) for CSRF/origin checks."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return True, "safe_method"

    allowed = _allowed_origins()

    origin_header = request.headers.get("origin")
    if origin_header is not None:
        origin = _normalize_origin(origin_header)
        if origin and origin in allowed:
            return True, "origin_allowlist"
        return False, "origin_rejected"

    referer_header = request.headers.get("referer")
    if referer_header is not None:
        referer = _normalize_origin(referer_header)
        if referer and referer in allowed:
            return True, "referer_allowlist"
        return False, "referer_rejected"

    # No Origin/Referer metadata. Cookie-authenticated mutations must prove origin.
    if _has_session_cookie(request):
        return False, "missing_origin_for_cookie_auth"

    # No ambient session cookie: allow non-browser/machine clients.
    return True, "no_origin_metadata_no_session_cookie"


def enforce_same_origin(request: Request, *, detail: str = "This request did not come from an allowed origin.") -> None:
    trusted, _reason = request_origin_is_trusted(request)
    if not trusted:
        raise RequestOriginError(detail)
