"""Session auth tests: hashing, signed tokens, login lookup (no MySQL needed)."""

from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.errors import AuthError
from app.services import auth


class FakeMappings:
    def __init__(self, row):
        self._row = row

    def first(self):
        return self._row


class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return FakeMappings(self._row)


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.calls: list[tuple[str, tuple | None]] = []

    def exec_driver_sql(self, sql, params=None):
        self.calls.append((sql, params))
        return FakeResult(self.row)


def use_connection(monkeypatch, connection):
    @contextlib.contextmanager
    def fake_read_connection():
        yield connection

    monkeypatch.setattr(auth, "read_connection", fake_read_connection)


def test_password_hash_roundtrip():
    encoded = auth.hash_password("correct horse battery")

    assert encoded.startswith("pbkdf2_sha256$")
    assert "correct horse battery" not in encoded
    assert auth.verify_password("correct horse battery", encoded)
    assert not auth.verify_password("wrong password", encoded)
    assert not auth.verify_password("correct horse battery", "garbage")


def test_session_token_roundtrip_carries_identity():
    token, expires_at = auth.create_session_token(7, "sara", ttl_minutes=30)

    user = auth.verify_session_token(token)

    assert user.id == 7
    assert user.username == "sara"
    assert user.expires_at == expires_at


def test_session_token_rejects_a_tampered_payload():
    token, _ = auth.create_session_token(7, "sara")
    encoded, signature = token.rsplit(".", 1)
    forged = auth._b64encode(b'{"e":9999999999,"n":"admin","u":1}')

    with pytest.raises(AuthError):
        auth.verify_session_token(f"{forged}.{signature}")


def test_session_token_rejects_a_tampered_signature_and_garbage():
    token, _ = auth.create_session_token(7, "sara")
    encoded, signature = token.rsplit(".", 1)

    with pytest.raises(AuthError):
        auth.verify_session_token(f"{encoded}.{'0' * len(signature)}")
    with pytest.raises(AuthError):
        auth.verify_session_token("not-a-token")


def test_expired_session_token_is_rejected():
    token, _ = auth.create_session_token(7, "sara", ttl_minutes=-1)

    with pytest.raises(AuthError, match="expired"):
        auth.verify_session_token(token)


def test_authenticate_accepts_the_right_password(monkeypatch):
    row = {
        "id": 3,
        "username": "sara",
        "password_hash": auth.hash_password("hunter22"),
        "session_epoch": 4,
    }
    connection = FakeConnection(row)
    use_connection(monkeypatch, connection)

    user = auth.authenticate("sara", "hunter22")

    assert user is not None
    assert (user.id, user.username, user.session_epoch) == (3, "sara", 4)
    sql, params = connection.calls[0]
    assert "FROM app_users" in sql and "is_active = 1" in sql
    assert params == ("sara",)


def test_authenticate_rejects_a_wrong_password_and_unknown_user(monkeypatch):
    row = {
        "id": 3,
        "username": "sara",
        "password_hash": auth.hash_password("hunter22"),
        "session_epoch": 0,
    }
    use_connection(monkeypatch, FakeConnection(row))
    assert auth.authenticate("sara", "wrong-password") is None

    use_connection(monkeypatch, FakeConnection(None))
    assert auth.authenticate("nobody", "hunter22") is None


def test_require_user_raises_401_without_a_bearer_token():
    with pytest.raises(HTTPException) as missing:
        auth.require_user(None)
    with pytest.raises(HTTPException) as wrong_scheme:
        auth.require_user("Basic abc")

    assert missing.value.status_code == 401
    assert missing.value.detail["error"]["code"] == "AUTH_REQUIRED"
    assert wrong_scheme.value.status_code == 401


def stub_identity(monkeypatch, identity):
    monkeypatch.setattr(auth, "session_identity", lambda user_id: identity)


def test_require_user_returns_the_session_user(monkeypatch):
    token, _ = auth.create_session_token(9, "imran")
    stub_identity(monkeypatch, ("imran", True, 0, False))

    user = auth.require_user(f"Bearer {token}")

    assert user.username == "imran"
    assert user.id == 9
    assert user.is_admin is False


def test_require_user_rejects_a_token_whose_epoch_was_bumped(monkeypatch):
    """Revoking a session must not wait for the token to expire."""
    token, _ = auth.create_session_token(9, "imran")
    stub_identity(monkeypatch, ("imran", True, 1, False))

    with pytest.raises(HTTPException) as revoked:
        auth.require_user(f"Bearer {token}")

    assert revoked.value.status_code == 401
    assert revoked.value.detail["error"]["code"] == "AUTH_INVALID"


def test_require_user_rejects_a_deactivated_or_deleted_account(monkeypatch):
    token, _ = auth.create_session_token(9, "imran")

    stub_identity(monkeypatch, ("imran", False, 0, False))
    with pytest.raises(HTTPException) as inactive:
        auth.require_user(f"Bearer {token}")

    stub_identity(monkeypatch, None)
    with pytest.raises(HTTPException) as deleted:
        auth.require_user(f"Bearer {token}")

    assert inactive.value.status_code == 401
    assert deleted.value.status_code == 401
    assert inactive.value.detail["error"]["code"] == "AUTH_INVALID"


def test_session_token_without_an_epoch_still_validates():
    """Tokens issued before revocation existed keep working until they expire."""
    expires = int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())
    payload = json.dumps(
        {"u": 9, "n": "imran", "e": expires}, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    legacy = f"{auth._b64encode(payload)}.{auth._sign(payload)}"

    assert auth.verify_session_token(legacy).session_epoch == 0


def test_admin_flag_comes_from_the_database_not_the_token(monkeypatch):
    """A token is only an identity; the role is re-read on every request."""
    token, _ = auth.create_session_token(9, "imran")
    stub_identity(monkeypatch, ("imran", True, 0, True))

    assert auth.require_user(f"Bearer {token}").is_admin is True


def test_rate_limit_key_is_per_user_then_per_ip(monkeypatch):
    from starlette.requests import Request

    from app import limiter as limiter_module

    token, _ = auth.create_session_token(4, "sara", ttl_minutes=5)
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", f"Bearer {token}".encode())],
            "client": ("10.0.0.5", 1234),
        }
    )
    anonymous = Request(
        {"type": "http", "headers": [], "client": ("10.0.0.5", 1234)}
    )

    assert limiter_module.rate_limit_key(request) == "user:sara"
    assert limiter_module.rate_limit_key(anonymous) == "10.0.0.5"
