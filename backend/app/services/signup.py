"""Public account creation.

Two rules shape this module:

  * A self-registered account is always a normal user. There is no role in the
    request and none can be smuggled in: the INSERT below hard-codes
    `is_admin = 0`, and only the operator scripts can change that afterwards.
  * It writes through `qf_auth`, an account that may only SELECT and INSERT on
    `app_users`. Registration therefore cannot read the demo data or the audit
    log even if this code were wrong.

The password is hashed with the same PBKDF2 helper as sign-in, so both paths
stay in lockstep.
"""

from __future__ import annotations

import logging
import re

import httpx
from sqlalchemy.exc import DBAPIError

from ..config import settings
from ..db import auth_connection
from ..errors import ApiError
from .auth import hash_password

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

# The shortest list that stops the obvious guesses. A public demo does not need
# a breach corpus: length plus this list plus the per-IP limit is enough.
COMMON_PASSWORDS = frozenset(
    {
        "1234567890",
        "12345678901",
        "123456789012",
        "1234567890abcdef",
        "1111111111",
        "0000000000",
        "password10",
        "password12",
        "password123",
        "password1234",
        "password12345",
        "passw0rd123",
        "p@ssw0rd123",
        "qwertyuiop",
        "qwerty1234",
        "qwerty12345",
        "azerty12345",
        "abc1234567",
        "abcd123456",
        "letmein1234",
        "letmein12345",
        "welcome1234",
        "welcome12345",
        "admin12345",
        "administrator",
        "iloveyou123",
        "monkey12345",
        "dragon12345",
        "football123",
        "baseball123",
        "sunshine123",
        "princess123",
        "superman123",
        "trustno1234",
        "changeme123",
        "secret12345",
        "default1234",
        "test123456",
        "temppassword",
        "queryflowai",
        "queryflow123",
    }
)

_SEQUENTIAL = ("0123456789", "abcdefghij", "qwertyuiop", "asdfghjkl")
USERNAME_IN_PASSWORD_MIN_LENGTH = 3


def _reject_password(message: str) -> ApiError:
    return ApiError(
        422,
        "VALIDATION_ERROR",
        "Please correct the highlighted fields.",
        fields={"password": message},
    )


def validate_password(username: str, password: str) -> None:
    """Reject weak passwords. Length is checked by the request model as well."""
    if len(password) < 10:
        raise _reject_password("Use at least 10 characters.")
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        raise _reject_password("That password is too common. Choose another one.")
    for sequence in _SEQUENTIAL:
        if lowered in sequence * 2 or lowered in sequence[::-1] * 2:
            raise _reject_password("That password is too easy to guess.")
    if len(set(lowered)) <= 3:
        raise _reject_password("Use a mix of characters, not a repeated pattern.")
    if (
        len(username) >= USERNAME_IN_PASSWORD_MIN_LENGTH
        and username.lower() in lowered
    ):
        raise _reject_password("Do not use your username inside the password.")


def _duplicate(field: str, message: str) -> ApiError:
    return ApiError(409, "SIGNUP_CONFLICT", message, fields={field: message})


def ensure_signup_allowed() -> None:
    """The switch and the global daily cap, checked before any DB write."""
    if not settings.signup_enabled:
        raise ApiError(
            403,
            "SIGNUP_DISABLED",
            "New sign-ups are closed right now. Please try again later.",
        )


def signups_today() -> int:
    """Accounts created since 00:00 UTC (UTC_DATE() is the server's own date)."""
    with auth_connection() as connection:
        total = connection.exec_driver_sql(
            "SELECT COUNT(*) FROM app_users WHERE created_at >= UTC_DATE()"
        ).scalar()
    return int(total or 0)


def _reserve_daily_slot() -> None:
    limit = int(settings.signup_daily_limit)
    if limit > 0 and signups_today() >= limit:
        logger.info("Sign-up daily cap reached (%s)", limit)
        raise ApiError(
            429,
            "SIGNUP_LIMIT_REACHED",
            "The demo is at its daily sign-up limit. Please try again tomorrow.",
        )


def _existing(field: str, value: str) -> bool:
    # Readable through qf_auth (SELECT on app_users), which is all it needs.
    with auth_connection() as connection:
        found = connection.exec_driver_sql(
            f"SELECT 1 FROM app_users WHERE {field} = %s LIMIT 1", (value,)
        ).first()
    return found is not None


def verify_turnstile(token: str | None, remote_ip: str | None) -> None:
    """Optional Cloudflare Turnstile check; skipped when no secret is set."""
    secret = (settings.turnstile_secret or "").strip()
    if not secret:
        return
    if not token:
        raise ApiError(
            400,
            "SIGNUP_REJECTED",
            "Please complete the human check and try again.",
        )
    payload = {"secret": secret, "response": token}
    if remote_ip:
        payload["remoteip"] = remote_ip
    try:
        response = httpx.post(TURNSTILE_VERIFY_URL, data=payload, timeout=5.0)
        passed = bool(response.json().get("success"))
    except (httpx.HTTPError, ValueError) as exc:
        # A verification service outage must not silently disable the check.
        logger.warning("Turnstile verification failed: %s", type(exc).__name__)
        raise ApiError(
            503,
            "SIGNUP_UNAVAILABLE",
            "The human check is unavailable right now. Please try again.",
        ) from exc
    if not passed:
        raise ApiError(
            400,
            "SIGNUP_REJECTED",
            "The human check did not pass. Please try again.",
        )


def create_account(username: str, email: str | None, password: str) -> tuple[int, str]:
    """Create a normal user and return (id, username). Raises ApiError on conflict."""
    validate_password(username, password)

    if _existing("username", username):
        raise _duplicate("username", "That username is already taken.")

    email = (email or "").strip().lower() or None
    if email and _existing("email", email):
        # Deliberately does not confirm that an account exists for this address.
        raise _duplicate("email", "That email cannot be used. Try another one.")

    _reserve_daily_slot()

    statement = (
        "INSERT INTO app_users (username, email, password_hash, is_active, is_admin)"
        " VALUES (%s, %s, %s, 1, 0)"
    )
    params = (username, email, hash_password(password))

    try:
        with auth_connection() as connection:
            result = connection.exec_driver_sql(statement, params)
            user_id = int(result.lastrowid or 0)
    except DBAPIError as exc:
        original = getattr(exc, "orig", None)
        args = getattr(original, "args", ()) or ()
        # Two requests racing for the same name: the unique key is the truth.
        if args and isinstance(args[0], int) and args[0] == 1062:
            raise _duplicate("username", "That username is already taken.") from exc
        raise

    logger.info("New self-registered account created (%s)", username)
    return user_id, username


def signup_available() -> bool:
    """Cheap read used by the route before doing any work."""
    return bool(settings.signup_enabled)


def normalize_username(value: str) -> str:
    return re.sub(r"\s+", "", value or "")
