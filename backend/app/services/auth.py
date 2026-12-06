"""Session authentication and per-user identity.

The PRD lists multi-user authentication as a v1 non-goal; this module is the
follow-up the owner asked for, so it is deliberately small: one `app_users`
table, password logins that mint an HMAC-signed bearer token, and the signed-in
username recorded on every audit row so the audit panel can be scoped to it.

There is no session table: tokens are stateless and self-expiring, so signing
out is the client dropping its token. The signing key is `APP_SECRET_KEY`.

Because a token cannot be deleted, each one also carries the user's
`session_epoch`, and `require_user` compares it with the stored value. Bumping
the epoch (scripts/revoke_sessions.py) or deactivating the account therefore
ends every issued token immediately instead of at its expiry.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, replace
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
    session_epoch: int = 0
    # Read from the database on every request, never carried in the token: a
    # token cannot be edited into an administrator session.
    is_admin: bool = False


def create_session_token(
    user_id: int,
    username: str,
    ttl_minutes: int | None = None,
    session_epoch: int = 0,
) -> tuple[str, datetime]:
    """Return (token, expires_at). The token carries id, name, expiry and epoch."""
    minutes = settings.session_ttl_minutes if ttl_minutes is None else ttl_minutes
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0)
    payload = json.dumps(
        {
            "u": int(user_id),
            "n": username,
            "e": int(expires_at.timestamp()),
            "v": int(session_epoch),
        },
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
        # Tokens minted before sessions could be revoked carry no epoch: they
        # behave as epoch 0, so the migration signs nobody out.
        session_epoch = int(data.get("v", 0))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise AuthError("Your session is invalid. Please sign in again.") from exc

    if not username or user_id <= 0:
        raise AuthError("Your session is invalid. Please sign in again.")

    expires_at = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
    if (now or datetime.now(timezone.utc)) >= expires_at:
        raise AuthError("Your session has expired. Please sign in again.")

    return SessionUser(
        id=user_id,
        username=username,
        expires_at=expires_at,
        session_epoch=session_epoch,
    )


def authenticate(username: str, password: str) -> SessionUser | None:
    """Look up an active user and check the password. None means a failed login."""
    username = (username or "").strip()
    if not username or not password:
        return None

    with read_connection() as connection:
        row = connection.exec_driver_sql(
            "SELECT id, username, password_hash, session_epoch FROM app_users"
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
        session_epoch=int(row["session_epoch"]),
    )


def session_identity(user_id: int) -> tuple[str, bool, int, bool] | None:
    """Return (username, is_active, session_epoch, is_admin), or None if gone."""
    with read_connection() as connection:
        row = connection.exec_driver_sql(
            "SELECT username, is_active, session_epoch, is_admin FROM app_users"
            " WHERE id = %s",
            (int(user_id),),
        ).mappings().first()
    if row is None:
        return None
    return (
        str(row["username"]),
        bool(row["is_active"]),
        int(row["session_epoch"]),
        bool(row["is_admin"]),
    )


def _unauthorized(message: str, code: str = "AUTH_INVALID") -> ApiError:
    return ApiError(401, code, message, headers={"WWW-Authenticate": "Bearer"})


def require_user(authorization: str | None = Header(default=None)) -> SessionUser:
    """FastAPI dependency: resolve `Authorization: Bearer <session token>`.

    Every route that touches data, spends provider credits, or reads the audit
    trail depends on this. `/api/health` and `/api/auth/login` stay public.
    """
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("Sign in to use QueryFlow AI.", "AUTH_REQUIRED")
    try:
        user = verify_session_token(token.strip())
    except AuthError as exc:
        raise _unauthorized(str(exc)) from exc

    # One primary-key lookup per request: a token stays valid only while the
    # account is active and its epoch still matches. A missing row means the
    # account was deleted, which is treated the same as deactivation.
    username, is_active, session_epoch, is_admin = session_identity(user.id) or (
        "",
        False,
        0,
        False,
    )
    if not is_active:
        raise _unauthorized("This account is no longer active. Please sign in again.")
    if session_epoch != user.session_epoch:
        raise _unauthorized("Your session was signed out. Please sign in again.")

    return replace(
        user, username=username, session_epoch=session_epoch, is_admin=is_admin
    )
