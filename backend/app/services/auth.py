"""Session authentication and per-user identity.

The PRD lists multi-user authentication as a v1 non-goal; this module is the
follow-up the owner asked for, so it is deliberately small: one `app_users`
table, password logins that mint an HMAC-signed bearer token, and the signed-in
username recorded on every audit row so the audit panel can be scoped to it.

There is no session table: tokens are stateless and self-expiring, so signing
out is the client dropping its token. The signing key is `APP_SECRET_KEY`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Header

from ..config import settings
from ..db import read_connection
from ..errors import ApiError, AuthError

PBKDF2_ITERATIONS = 260_000
_SALT_BYTES = 16


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: bytes) -> str:
    secret = settings.app_secret_key.encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Return `pbkdf2_sha256$rounds$salt$hash`; the salt is per password."""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${_b64encode(salt)}${_b64encode(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    """Constant-time check of a password against a stored hash."""
    try:
        scheme, rounds, salt, expected = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _b64decode(salt), int(rounds)
        )
        return hmac.compare_digest(_b64encode(digest), expected)
    except (ValueError, TypeError):
        return False


# Verifying against a real hash when the user does not exist keeps the response
# time from revealing which usernames are registered.
_dummy_hash: str | None = None


def _burn_password_check(password: str) -> None:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password("not-a-real-password")
    verify_password(password, _dummy_hash)


@dataclass(frozen=True)
class SessionUser:
    id: int
    username: str
    expires_at: datetime


def create_session_token(
    user_id: int, username: str, ttl_minutes: int | None = None
) -> tuple[str, datetime]:
    """Return (token, expires_at). The token carries only id, name and expiry."""
    minutes = settings.session_ttl_minutes if ttl_minutes is None else ttl_minutes
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0)
    payload = json.dumps(
        {"u": int(user_id), "n": username, "e": int(expires_at.timestamp())},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"{_b64encode(payload)}.{_sign(payload)}", expires_at


def verify_session_token(token: str, now: datetime | None = None) -> SessionUser:
    """Validate signature, structure and expiry. Raises AuthError."""
    if not token or "." not in token:
        raise AuthError("Sign in to continue.")
    encoded, signature = token.rsplit(".", 1)
    try:
        payload = _b64decode(encoded)
    except Exception as exc:  # noqa: BLE001 - any decode failure is invalid
        raise AuthError("Sign in to continue.") from exc

    if not hmac.compare_digest(signature, _sign(payload)):
        raise AuthError("Your session is invalid. Please sign in again.")

    try:
        data = json.loads(payload.decode("utf-8"))
        user_id = int(data["u"])
        username = str(data["n"])
        expires_ts = int(data["e"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise AuthError("Your session is invalid. Please sign in again.") from exc

    if not username or user_id <= 0:
        raise AuthError("Your session is invalid. Please sign in again.")

    expires_at = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
    if (now or datetime.now(timezone.utc)) >= expires_at:
        raise AuthError("Your session has expired. Please sign in again.")

    return SessionUser(id=user_id, username=username, expires_at=expires_at)


def authenticate(username: str, password: str) -> SessionUser | None:
    """Look up an active user and check the password. None means a failed login."""
    username = (username or "").strip()
    if not username or not password:
        return None

    with read_connection() as connection:
        row = connection.exec_driver_sql(
            "SELECT id, username, password_hash FROM app_users"
            " WHERE username = %s AND is_active = 1",
            (username,),
        ).mappings().first()

    if row is None:
        _burn_password_check(password)
        return None
    if not verify_password(password, str(row["password_hash"])):
        return None

    return SessionUser(
        id=int(row["id"]),
        username=str(row["username"]),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.session_ttl_minutes),
    )


def require_user(authorization: str | None = Header(default=None)) -> SessionUser:
    """FastAPI dependency: resolve `Authorization: Bearer <session token>`.

    Every route that touches data, spends provider credits, or reads the audit
    trail depends on this. `/api/health` and `/api/auth/login` stay public.
    """
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApiError(
            401,
            "AUTH_REQUIRED",
            "Sign in to use QueryFlow AI.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return verify_session_token(token.strip())
    except AuthError as exc:
        raise ApiError(
            401,
            "AUTH_INVALID",
            str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
