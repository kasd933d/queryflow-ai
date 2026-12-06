"""Public sign-up: creation, validation, abuse limits and the read-only default."""

from __future__ import annotations

import contextlib

import pytest
from fastapi.testclient import TestClient

from app.errors import ApiError
from app.limiter import limiter
from app.main import app
from app.services import auth as auth_service
from app.services import signup


class _Result:
    def __init__(self, *, scalar=None, first=None, lastrowid=None):
        self._scalar = scalar
        self._first = first
        self.lastrowid = lastrowid

    def scalar(self):
        return self._scalar

    def first(self):
        return self._first


class FakeAuthConnection:
    """In-memory stand-in for the qf_auth connection (no MySQL)."""

    def __init__(self, *, usernames=(), emails=(), today=0):
        self.usernames = set(usernames)
        self.emails = set(emails)
        self.today = today
        self.inserts: list[tuple[str, tuple]] = []

    def exec_driver_sql(self, sql, params=None):
        normalized = " ".join(sql.split())
        if normalized.upper().startswith("INSERT"):
            self.inserts.append((normalized, params or ()))
            return _Result(lastrowid=11)
        if "COUNT(*)" in normalized:
            return _Result(scalar=self.today)
        if "username = %s" in normalized:
            return _Result(first=1 if params[0] in self.usernames else None)
        return _Result(first=1 if params[0] in self.emails else None)


class AuthStub:
    """Holds the fake connection and swaps it in for a test that needs another."""

    def __init__(self):
        self.connection = FakeAuthConnection()

    def use(self, connection):
        self.connection = connection
        return connection


@pytest.fixture
def fake_auth(monkeypatch):
    stub = AuthStub()

    @contextlib.contextmanager
    def fake_auth_connection():
        yield stub.connection

    monkeypatch.setattr(signup, "auth_connection", fake_auth_connection)
    return stub


# --------------------------------------------------------------------------
# service level
# --------------------------------------------------------------------------
def test_create_account_hashes_the_password_and_forces_a_normal_user(fake_auth):
    user_id, username = signup.create_account("sara_1", None, "correct horse 42")

    assert (user_id, username) == (11, "sara_1")
    sql, params = fake_auth.connection.inserts[0]
    assert "is_admin, is_active" in sql or "is_active, is_admin" in sql
    assert params[0] == "sara_1"
    assert params[1] is None
    assert params[2].startswith("pbkdf2_sha256$")
    # The literal zero in the statement is what makes every sign-up normal.
    assert ", 1, 0)" in sql


def test_duplicate_username_is_a_409_naming_only_that_field(fake_auth):
    fake_auth.use(FakeAuthConnection(usernames={"sara_1"}))

    with pytest.raises(ApiError) as conflict:
        signup.create_account("sara_1", None, "correct horse 42")

    assert conflict.value.status_code == 409
    assert conflict.value.code == "SIGNUP_CONFLICT"
    assert set(conflict.value.fields) == {"username"}


def test_duplicate_email_is_refused_without_confirming_the_account(fake_auth):
    fake_auth.use(FakeAuthConnection(emails={"taken@example.com"}))

    with pytest.raises(ApiError) as conflict:
        signup.create_account("new_person", "taken@example.com", "correct horse 42")

    assert conflict.value.status_code == 409
    assert set(conflict.value.fields) == {"email"}
    assert "taken@example.com" not in conflict.value.message


@pytest.mark.parametrize(
    "password",
    [
        "short1",  # too short
        "password123",  # common
        "aaaaaaaaaaaaaa",  # repeated
        "sara_1isnotsecret",  # contains the username
    ],
)
def test_weak_passwords_are_rejected(fake_auth, password):
    with pytest.raises(ApiError) as weak:
        signup.create_account("sara_1", None, password)

    assert weak.value.status_code == 422
    assert "password" in weak.value.fields


def test_daily_cap_stops_signups(fake_auth, monkeypatch):
    monkeypatch.setattr(signup.settings, "signup_daily_limit", 2)
    fake_auth.use(FakeAuthConnection(today=2))

    with pytest.raises(ApiError) as capped:
        signup.create_account("sara_1", None, "correct horse 42")

    assert capped.value.status_code == 429
    assert capped.value.code == "SIGNUP_LIMIT_REACHED"
    assert fake_auth.connection.inserts == []


def test_disabled_switch_refuses_immediately(monkeypatch):
    monkeypatch.setattr(signup.settings, "signup_enabled", False)

    with pytest.raises(ApiError) as closed:
        signup.ensure_signup_allowed()

    assert closed.value.status_code == 403
    assert closed.value.code == "SIGNUP_DISABLED"


# --------------------------------------------------------------------------
# HTTP level
# --------------------------------------------------------------------------
@pytest.fixture
def spy_create(monkeypatch):
    calls: list[tuple] = []

    def fake_create(username, email, password):
        calls.append((username, email, password))
        return 21, username

    monkeypatch.setattr(signup, "create_account", fake_create)
    return calls


def test_register_returns_the_login_token_shape(spy_create):
    response = TestClient(app).post(
        "/api/auth/register",
        json={"username": "new_user", "password": "correct horse 42"},
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"token", "expires_at", "user"}
    assert body["user"] == {"id": 21, "username": "new_user"}
    assert auth_service.verify_session_token(body["token"]).username == "new_user"
    assert spy_create == [("new_user", None, "correct horse 42")]


def test_register_rejects_a_weak_password_before_touching_the_database(spy_create):
    response = TestClient(app).post(
        "/api/auth/register",
        json={"username": "new_user", "password": "short"},
    )

    assert response.status_code == 422
    assert "password" in response.json()["fields"]
    assert spy_create == []


def test_register_rejects_a_bad_username(spy_create):
    response = TestClient(app).post(
        "/api/auth/register",
        json={"username": "no spaces here", "password": "correct horse 42"},
    )

    assert response.status_code == 422
    assert "username" in response.json()["fields"]
    assert spy_create == []


def test_register_honeypot_is_silently_refused(spy_create):
    response = TestClient(app).post(
        "/api/auth/register",
        json={
            "username": "new_user",
            "password": "correct horse 42",
            "website": "http://spam.example",
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "SIGNUP_REJECTED"
    assert spy_create == []


def test_register_is_closed_when_the_switch_is_off(monkeypatch, spy_create):
    monkeypatch.setattr(signup.settings, "signup_enabled", False)

    response = TestClient(app).post(
        "/api/auth/register",
        json={"username": "new_user", "password": "correct horse 42"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SIGNUP_DISABLED"
    assert spy_create == []


def test_register_requires_the_turnstile_token_when_configured(monkeypatch, spy_create):
    monkeypatch.setattr(signup.settings, "turnstile_secret", "test-secret")

    response = TestClient(app).post(
        "/api/auth/register",
        json={"username": "new_user", "password": "correct horse 42"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "SIGNUP_REJECTED"
    assert spy_create == []


def test_register_is_rate_limited_per_ip(monkeypatch, spy_create):
    monkeypatch.setattr(signup.settings, "signup_rate_limit_per_hour", 2)
    limiter.reset()
    client = TestClient(app)
    payload = {"username": "new_user", "password": "correct horse 42"}

    first = client.post("/api/auth/register", json=payload)
    second = client.post("/api/auth/register", json=payload)
    third = client.post("/api/auth/register", json=payload)

    assert (first.status_code, second.status_code) == (201, 201)
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "RATE_LIMITED"
    assert len(spy_create) == 2
    limiter.reset()


# --------------------------------------------------------------------------
# read-only by default
# --------------------------------------------------------------------------
@pytest.fixture
def normal_client(monkeypatch):
    token, _ = auth_service.create_session_token(31, "visitor")
    monkeypatch.setattr(
        auth_service, "session_identity", lambda user_id: ("visitor", True, 0, False)
    )
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def test_a_normal_user_cannot_confirm_an_insert(normal_client):
    response = normal_client.post(
        "/api/execute-insert",
        json={
            "preview_id": "a" * 20,
            "target_table": "customers",
            "values": {"name": "X", "email": "x@example.com"},
            "idempotency_key": "idem-key-1234",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ADMIN_ONLY"


def test_a_normal_user_is_told_inserts_are_admin_only(normal_client, monkeypatch):
    from app.routes import chat as chat_routes

    seen = {}

    def fake_quota(username, is_admin=False):
        seen.update(username=username, is_admin=is_admin)
        return 1

    monkeypatch.setattr(chat_routes, "consume_daily_quota", fake_quota)
    monkeypatch.setattr(
        chat_routes,
        "handle_chat",
        lambda payload, actor="system", is_admin=False: {
            "status": "UNSUPPORTED",
            "assistant_message": "admin only",
        },
    )

    response = normal_client.post("/api/chat", json={"message": "add a customer"})

    assert response.status_code == 200
    assert seen == {"username": "visitor", "is_admin": False}
