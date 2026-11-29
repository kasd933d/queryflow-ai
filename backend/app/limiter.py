"""Shared slowapi limiter instance (imported by routes and mounted in main)."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from .config import settings

limiter = Limiter(key_func=get_remote_address, headers_enabled=False)


def rate_limit_rule() -> str:
    """Per-IP rule for /api/chat and /api/execute-insert. 0 disables the limit."""
    per_minute = int(settings.rate_limit_per_minute)
    if per_minute <= 0:
        return "1000000/minute"
    return f"{per_minute}/minute"
