"""Signed insert-preview tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..config import settings
from ..errors import PreviewTokenError

PREVIEW_TABLE_ALLOWED = ("customers", "products", "orders")


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: bytes) -> str:
    secret = settings.app_secret_key.encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class PreviewClaims:
    table: str
    audit_id: int
    expires_at: datetime

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at


def create_preview_token(
    table: str, audit_id: int, ttl_minutes: int | None = None
) -> tuple[str, datetime]:
    """Return (token, expires_at). Token is HMAC-SHA256 over table + audit id + expiry."""
    if table not in PREVIEW_TABLE_ALLOWED:
        raise ValueError(f"Table '{table}' is not insertable")
    minutes = settings.preview_ttl_minutes if ttl_minutes is None else ttl_minutes
    # Truncate to whole seconds: the token stores an integer timestamp, so the
    # returned datetime must match exactly what verification will produce.
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0)
    payload = json.dumps(
        {"t": table, "a": int(audit_id), "e": int(expires_at.timestamp())},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    token = f"{_b64encode(payload)}.{_sign(payload)}"
    return token, expires_at


def verify_preview_token(token: str, now: datetime | None = None) -> PreviewClaims:
    """Validate signature, structure and expiry. Raises PreviewTokenError."""
    if not token or "." not in token:
        raise PreviewTokenError("Preview token is missing or malformed.")
    encoded, signature = token.rsplit(".", 1)
    try:
        payload = _b64decode(encoded)
    except Exception as exc:  # noqa: BLE001 - any decode failure is invalid
        raise PreviewTokenError("Preview token is malformed.") from exc

    expected = _sign(payload)
    if not hmac.compare_digest(signature, expected):
        raise PreviewTokenError("Preview token signature is invalid.")

    try:
        data = json.loads(payload.decode("utf-8"))
        table = str(data["t"])
        audit_id = int(data["a"])
        expires_ts = int(data["e"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise PreviewTokenError("Preview token payload is invalid.") from exc

    if table not in PREVIEW_TABLE_ALLOWED:
        raise PreviewTokenError("Preview token table is not allowed.")

    expires_at = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
    reference = now or datetime.now(timezone.utc)
    if reference >= expires_at:
        raise PreviewTokenError("This preview has expired. Please ask again.")

    return PreviewClaims(table=table, audit_id=audit_id, expires_at=expires_at)

