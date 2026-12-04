"""Shared slowapi limiter instance (imported by routes and mounted in main)."""

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from .config import settings
from .errors import AuthError
from .services.auth import verify_session_token


def rate_limit_key(request: Request) -> str:
    """Limit per signed-in user; anonymous callers fall back to their IP.

    The limiter runs as middleware, before dependencies resolve, so the token is
    verified here rather than read from request state. An invalid token gets the
    IP bucket and is rejected by `require_user` anyway.
    """
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        try:
            return f"user:{verify_session_token(token.strip()).username}"
        except AuthError:
            pass
    return get_remote_address(request)


def client_ip(request: Request) -> str:
    """Client address, honouring the proxy header a hosted platform sets.

    Render (and most PaaS front ends) terminate TLS in front of the app, so the
    socket address is the proxy itself. The first `X-Forwarded-For` hop is the
    real client; without a proxy header this is just the socket address. Only
    enable such a header when the app really runs behind a trusted proxy —
    otherwise a client can pick its own bucket.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return get_remote_address(request)


limiter = Limiter(key_func=rate_limit_key, headers_enabled=False)


def _per_minute_rule(per_minute: int) -> str:
    if per_minute <= 0:
        return "1000000/minute"
    return f"{per_minute}/minute"


def rate_limit_rule() -> str:
    """Per-user rule for /api/chat and /api/execute-insert. 0 disables the limit."""
    return _per_minute_rule(int(settings.rate_limit_per_minute))


def ip_rate_limit_rule() -> str:
    """Per-IP ceiling for /api/chat, on top of the per-user one. 0 disables it."""
    return _per_minute_rule(int(settings.rate_limit_per_ip_per_minute))
