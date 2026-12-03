"""Signed insert-preview tokens.

The token authorizes exactly one preview: the target table, the audit row that
recorded it, the expiry, and the values that preview showed. A confirmation may
fill in blank fields, but it cannot change or replace a value the preview
already carried.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from ..config import settings
from ..errors import PreviewTokenError
from .idempotency import payload_hash

PREVIEW_TABLE_ALLOWED = ("customers", "products", "orders")


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: bytes) -> str:
    secret = settings.app_secret_key.encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def anchored_values(fields: Iterable[Any]) -> dict[str, str]:
    """Values the preview displayed, which a confirmation may not change.

    Blank fields are left out on purpose: the Preview Card exists to let the user
    fill them in, so a filled-in value must not look like a substitution.
    """
    anchored: dict[str, str] = {}
    for field in fields:
        if field.read_only:
            continue
        text = _text(field.value)
        if text:
            anchored[field.column] = text
    return anchored


@dataclass(frozen=True)
class PreviewClaims:
    table: str
    audit_id: int
    expires_at: datetime
    anchored_columns: tuple[str, ...] = ()
    values_hash: str = ""

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at

    def matches(self, values: dict[str, Any] | None) -> bool:
        """True when the submitted values still carry what the preview showed."""
        if not self.anchored_columns:
            return True
        submitted = {
            column: _text((values or {}).get(column)) for column in self.anchored_columns
        }
        return hmac.compare_digest(payload_hash(self.table, submitted), self.values_hash)


def create_preview_token(
    table: str,
    audit_id: int,
    anchored: dict[str, Any] | None = None,
    ttl_minutes: int | None = None,
) -> tuple[str, datetime]:
    """Return (token, expires_at). HMAC-SHA256 over table, audit id, expiry and values."""
    if table not in PREVIEW_TABLE_ALLOWED:
        raise ValueError(f"Table '{table}' is not insertable")
    minutes = settings.preview_ttl_minutes if ttl_minutes is None else ttl_minutes
    # Truncate to whole seconds: the token stores an integer timestamp, so the
    # returned datetime must match exactly what verification will produce.
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0)
    previewed = {
        column: _text(value) for column, value in (anchored or {}).items() if _text(value)
    }
    payload = json.dumps(
        {
            "t": table,
            "a": int(audit_id),
            "e": int(expires_at.timestamp()),
            "c": sorted(previewed),
            "h": payload_hash(table, previewed),
        },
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
        columns = tuple(str(column) for column in data["c"])
        values_hash = str(data["h"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise PreviewTokenError("Preview token payload is invalid.") from exc

    if table not in PREVIEW_TABLE_ALLOWED:
        raise PreviewTokenError("Preview token table is not allowed.")
    if len(values_hash) != 64:
        raise PreviewTokenError("Preview token payload is invalid.")

    expires_at = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
    reference = now or datetime.now(timezone.utc)
    if reference >= expires_at:
        raise PreviewTokenError("This preview has expired. Please ask again.")

    return PreviewClaims(
        table=table,
        audit_id=audit_id,
        expires_at=expires_at,
        anchored_columns=columns,
        values_hash=values_hash,
    )
