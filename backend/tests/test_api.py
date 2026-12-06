"""HTTP layer tests. No MySQL or LLM is contacted: services are patched."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.errors import ApiError
from app.main import app
from app.routes import insert as insert_routes
from app.routes import auth as auth_routes
from app.services import auth as auth_service
from app.services.auth import SessionUser
from app.services.idempotency import payload_hash
from app.services.tokens import create_preview_token


class FakeIdempotencyStore:
    """In-memory stand-in for the MySQL store (API tests never touch MySQL)."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}

    def claim(self, key, table, values):
        digest = payload_hash(table, values)
        row = self.rows.get((key, table))
        if row is None:
            self.rows[(key, table)] = {"hash": digest, "response": None}
            return None
        if row["hash"] != digest:
            raise ApiError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "This idempotency key was already used with different values.",
            )
        return row["response"]

    def complete(self, key, table, values, response):
        self.rows[(key, table)]["response"] = response

    def release(self, key, table, values):
        row = self.rows.get((key, table))
        if row and row["hash"] == payload_hash(table, values) and row["response"] is None:
            self.rows.pop((key, table), None)


@pytest.fixture(autouse=True)
def stub_session_identity(monkeypatch):
    """No MySQL: an issued token belongs to an active user at its own epoch."""
    accounts: dict[int, tuple[str, bool, int, bool]] = {}
    real_create = auth_service.create_session_token

    def record_issue(user_id, username, ttl_minutes=None, session_epoch=0):
        # The operator's account signs in as an admin, which is what the insert
        # tests exercise; `register` tests add normal users explicitly.
        accounts[int(user_id)] = (str(username), True, int(session_epoch), True)
        return real_create(user_id, username, ttl_minutes, session_epoch)

    monkeypatch.setattr(auth_service, "create_session_token", record_issue)
    monkeypatch.setattr(auth_routes, "create_session_token", record_issue)
    monkeypatch.setattr(auth_service, "session_identity", accounts.get)


@pytest.fixture(autouse=True)
def fake_idempotency_store(monkeypatch):
    store = FakeIdempotencyStore()
    monkeypatch.setattr(insert_routes, "idempotency_store", store)
    return store


@pytest.fixture
def auth_token():
    token, _ = auth_service.create_session_token(1, "tester")
    return token


@pytest.fixture
def client(auth_token):
    """Signed in: every data/spend/audit route requires a session."""
    return TestClient(app, headers={"Authorization": f"Bearer {auth_token}"})


@pytest.fixture
def patched_insert(monkeypatch):
    """Patch the write + audit paths used by the confirm endpoint."""
    calls = {"insert": 0, "audit": 0}

    def fake_perform_insert(table, values):
        calls["insert"] += 1
        return {
            "inserted_id": 42,
            "target_table": table,
            "record": {"id": 42, **(values or {})},
            "executed_sql": f"INSERT INTO `{table}` (`name`) VALUES (%s)",
        }

    def fake_log_action(prompt, intent, status, generated_sql=None, actor="system"):  # noqa: ARG001
        calls["audit"] += 1
        return 900 + calls["audit"]

    monkeypatch.setattr(insert_routes, "perform_insert", fake_perform_insert)
    monkeypatch.setattr(insert_routes, "log_action", fake_log_action)
    monkeypatch.setattr(insert_routes, "invalidate_schema_cache", lambda: None)
    return calls


def preview_token(table: str = "customers") -> str:
    token, _ = create_preview_token(table, 7)
    return token


# --------------------------------------------------------------------------
# request validation and headers
# --------------------------------------------------------------------------
def test_blank_message_is_rejected_with_field_errors(client):
    response = client.post("/api/chat", json={"message": "   "})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "message" in body["fields"]


def test_message_over_limit_is_rejected(client):
    response = client.post("/api/chat", json={"message": "x" * 2001})

    assert response.status_code == 422


def test_chat_names_the_missing_provider_key_instead_of_a_generic_llm_error(client):
    """No key for the chosen provider is a setup problem, not a retryable outage."""
    response = client.post(
        "/api/chat", json={"message": "How many customers do we have?", "provider": "openai"}
    )

    assert response.status_code == 503
    body = response.json()["error"]
    assert body["code"] == "PROVIDER_NOT_CONFIGURED"
    assert "OPENAI_API_KEY" in body["message"]


def test_daily_cap_answers_429_without_calling_the_model(client, monkeypatch):
    """The daily quota is a spend guard, so it must short-circuit the request."""
    from app.routes import chat as chat_routes

    def spent(username, is_admin=False):  # noqa: ARG001
        raise ApiError(429, "DAILY_LIMIT_REACHED", "Daily limit reached.")

    monkeypatch.setattr(chat_routes, "consume_daily_quota", spent)

    response = client.post(
        "/api/chat", json={"message": "How many customers do we have?"}
    )

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "DAILY_LIMIT_REACHED"


def test_unknown_field_in_insert_request_is_rejected(client):
    response = client.post(
        "/api/execute-insert",
        json={"preview_id": "short", "target_table": "customers", "values": {}, "idempotency_key": "tiny"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_responses_are_not_cacheable_and_sniff_safe(client):
    response = client.get("/api/health")

    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_oversized_body_is_rejected_before_parsing(client):
    response = client.post(
        "/api/chat",
        content=b"{}",
        headers={"content-length": str(64 * 1024 + 1), "content-type": "application/json"},
    )

    assert response.status_code == 413


# --------------------------------------------------------------------------
# insert confirmation
# --------------------------------------------------------------------------
def test_confirm_insert_returns_201_and_audits(client, patched_insert):
    response = client.post(
        "/api/execute-insert",
        json={
            "preview_id": preview_token(),
            "target_table": "customers",
            "values": {"name": "Zainab Khan", "email": "zainab@example.com"},
            "idempotency_key": "idem-key-0001",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SUCCESS"
    assert body["inserted_id"] == 42
    assert body["audit_log_id"] == 901
    assert patched_insert == {"insert": 1, "audit": 1}


def test_repeated_idempotency_key_does_not_insert_twice(client, patched_insert):
    payload = {
        "preview_id": preview_token(),
        "target_table": "customers",
        "values": {"name": "Zainab Khan", "email": "zainab@example.com"},
        "idempotency_key": "idem-key-0002",
    }

    first = client.post("/api/execute-insert", json=payload)
    second = client.post("/api/execute-insert", json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()
    assert patched_insert == {"insert": 1, "audit": 1}


def test_retried_confirmation_with_anchored_token_inserts_one_row(client, patched_insert):
    previewed = {"name": "Zainab Khan", "email": "zainab@example.com"}
    token, _ = create_preview_token("customers", 7, previewed)
    payload = {
        "preview_id": token,
        "target_table": "customers",
        "values": previewed,
        "idempotency_key": "idem-key-0009",
    }

    first = client.post("/api/execute-insert", json=payload)
    retry = client.post("/api/execute-insert", json=payload)

    assert first.status_code == 201
    assert retry.status_code == 201
    assert retry.json() == first.json()
    assert patched_insert == {"insert": 1, "audit": 1}


def test_same_idempotency_key_with_different_values_is_conflict(client, patched_insert):
    payload = {
        "preview_id": preview_token(),
        "target_table": "customers",
        "values": {"name": "Zainab Khan", "email": "zainab@example.com"},
        "idempotency_key": "idem-key-0005",
    }

    first = client.post("/api/execute-insert", json=payload)
    second = client.post(
        "/api/execute-insert",
        json={**payload, "values": {"name": "Someone Else", "email": "else@example.com"}},
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert patched_insert == {"insert": 1, "audit": 1}


def test_failed_insert_releases_the_idempotency_key(client, monkeypatch, fake_idempotency_store):
    state = {"fail": True}

    def flaky_perform_insert(table, values):
        if state["fail"]:
            state["fail"] = False
            raise ApiError(422, "VALIDATION_ERROR", "Please correct the highlighted fields.")
        return {
            "inserted_id": 51,
            "target_table": table,
            "record": {"id": 51, **(values or {})},
            "executed_sql": f"INSERT INTO `{table}` (`name`) VALUES (%s)",
        }

    monkeypatch.setattr(insert_routes, "perform_insert", flaky_perform_insert)
    monkeypatch.setattr(insert_routes, "log_action", lambda *args, **kwargs: 950)
    monkeypatch.setattr(insert_routes, "invalidate_schema_cache", lambda: None)
    payload = {
        "preview_id": preview_token(),
        "target_table": "customers",
        "values": {"name": "Retry Khan", "email": "retry@example.com"},
        "idempotency_key": "idem-key-0006",
    }

    first = client.post("/api/execute-insert", json=payload)
    retry = client.post("/api/execute-insert", json=payload)

    assert first.status_code == 422
    assert retry.status_code == 201
    assert retry.json()["inserted_id"] == 51
    assert ("idem-key-0006", "customers") in fake_idempotency_store.rows


def test_confirmation_matches_the_previewed_values(client, patched_insert):
    previewed = {"name": "Zainab Khan", "email": "zainab@example.com"}
    token, _ = create_preview_token("customers", 7, previewed)

    response = client.post(
        "/api/execute-insert",
        json={
            "preview_id": token,
            "target_table": "customers",
            "values": previewed,
            "idempotency_key": "idem-key-0007",
        },
    )

    assert response.status_code == 201
    assert patched_insert == {"insert": 1, "audit": 1}


def test_confirmation_with_changed_values_is_forbidden(client, patched_insert):
    previewed = {"name": "Zainab Khan", "email": "zainab@example.com"}
    token, _ = create_preview_token("customers", 7, previewed)

    response = client.post(
        "/api/execute-insert",
        json={
            "preview_id": token,
            "target_table": "customers",
            "values": {"name": "Someone Else", "email": "else@example.com"},
            "idempotency_key": "idem-key-0008",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PREVIEW_VALUES_MISMATCH"
    assert patched_insert["insert"] == 0


def test_expired_or_tampered_preview_returns_410(client, patched_insert):
    response = client.post(
        "/api/execute-insert",
        json={
            "preview_id": "tampered-token-value.signature",
            "target_table": "customers",
            "values": {"name": "X", "email": "x@example.com"},
            "idempotency_key": "idem-key-0003",
        },
    )

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "PREVIEW_EXPIRED"
    assert patched_insert["insert"] == 0


def test_preview_for_another_table_is_forbidden(client, patched_insert):
    response = client.post(
        "/api/execute-insert",
        json={
            "preview_id": preview_token("products"),
            "target_table": "customers",
            "values": {"name": "X", "email": "x@example.com"},
            "idempotency_key": "idem-key-0004",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "TABLE_NOT_ALLOWED"
    assert patched_insert["insert"] == 0


def test_cancel_preview_is_audited(client, patched_insert):
    response = client.post("/api/cancel-insert", json={"preview_id": preview_token()})

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    assert patched_insert["audit"] == 1


# --------------------------------------------------------------------------
# health
# --------------------------------------------------------------------------
def test_health_reports_database_state(client, monkeypatch):
    from app.routes import health as health_routes

    monkeypatch.setattr(
        health_routes,
        "health_check",
        lambda: {"connected": True, "name": "queryflow", "latency_ms": 1.2},
    )

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"]["name"] == "queryflow"


def test_health_reports_degraded_when_the_audit_account_is_down(client, monkeypatch):
    from app.routes import health as health_routes

    monkeypatch.setattr(
        health_routes,
        "health_check",
        lambda: {
            "connected": True,
            "name": "queryflow",
            "latency_ms": 1.0,
            "audit_connected": False,
        },
    )

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"


def test_committed_insert_cannot_be_repeated_when_the_audit_write_fails(
    client, monkeypatch
):
    calls = {"insert": 0}

    def fake_perform_insert(table, values):
        calls["insert"] += 1
        return {
            "inserted_id": 42,
            "target_table": table,
            "record": {"id": 42, **(values or {})},
            "executed_sql": f"INSERT INTO `{table}` (`name`) VALUES (%s)",
        }

    def failing_audit(*args, **kwargs):  # noqa: ARG001
        raise ApiError(500, "INTERNAL_ERROR", "Could not record the audit log entry.")

    monkeypatch.setattr(insert_routes, "perform_insert", fake_perform_insert)
    monkeypatch.setattr(insert_routes, "log_action", failing_audit)
    monkeypatch.setattr(insert_routes, "invalidate_schema_cache", lambda: None)

    payload = {
        "preview_id": preview_token("customers"),
        "target_table": "customers",
        "values": {"name": "Sara Ahmed", "email": "sara@test.com"},
        "idempotency_key": "audit-failure-key-0001",
    }

    first = client.post("/api/execute-insert", json=payload)
    assert first.status_code == 500

    # The row is already committed, so a retry must replay it, not insert again.
    second = client.post("/api/execute-insert", json=payload)
    assert second.status_code == 201
    assert second.json()["inserted_id"] == 42
    assert calls["insert"] == 1


# --------------------------------------------------------------------------
# authentication and per-user scoping
# --------------------------------------------------------------------------
PROTECTED = [
    ("get", "/api/schema", None),
    ("get", "/api/logs", None),
    ("get", "/api/models", None),
    ("post", "/api/chat", {"message": "show all customers"}),
    ("post", "/api/execute-insert", {"preview_id": "x" * 20}),
    ("post", "/api/cancel-insert", {"preview_id": "x" * 20}),
]


@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_protected_endpoints_require_a_session(method, path, body):
    anonymous = TestClient(app)

    response = getattr(anonymous, method)(path, json=body) if body else getattr(anonymous, method)(path)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"
    assert response.headers["www-authenticate"] == "Bearer"


def test_health_stays_public():
    # A down database still answers; the point is that the request is not
    # rejected by the session dependency before reaching the handler.
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert "status" in response.json()


def test_tampered_session_token_is_rejected():
    token, _ = auth_service.create_session_token(1, "tester")
    encoded, signature = token.rsplit(".", 1)
    forged = TestClient(
        app, headers={"Authorization": f"Bearer {encoded}.{'0' * len(signature)}"}
    )

    response = forged.get("/api/logs")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_INVALID"


def test_logs_are_scoped_to_the_signed_in_user(client, monkeypatch):
    from app.routes import logs as logs_routes

    seen = {}

    def fake_recent_logs(limit, offset, intent, status, actor):
        seen.update(actor=actor, limit=limit)
        return {"total": 0, "items": []}

    monkeypatch.setattr(logs_routes, "recent_logs", fake_recent_logs)

    response = client.get("/api/logs")

    assert response.status_code == 200
    assert seen["actor"] == "tester"


def test_login_returns_a_token_for_valid_credentials(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.routes import auth as auth_routes

    monkeypatch.setattr(
        auth_routes,
        "authenticate",
        lambda username, password: SessionUser(
            id=3,
            username=username,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        ),
    )

    response = TestClient(app).post(
        "/api/auth/login", json={"username": "sara", "password": "hunter22"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"id": 3, "username": "sara"}
    assert body["token"]

    # The issued token works on a protected route without re-entering a password.
    me = TestClient(app, headers={"Authorization": f"Bearer {body['token']}"}).get(
        "/api/auth/me"
    )
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "sara"


def test_login_rejects_bad_credentials(monkeypatch):
    from app.routes import auth as auth_routes

    monkeypatch.setattr(auth_routes, "authenticate", lambda username, password: None)

    response = TestClient(app).post(
        "/api/auth/login", json={"username": "sara", "password": "wrong"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_cors_preflight_allows_the_authorization_header():
    """The SPA sends a bearer token on every call; preflight must accept it."""
    response = TestClient(app).options(
        "/api/schema",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_request_rejected_before_the_handler_is_still_readable_cross_origin():
    """CORS sits outside the body-size guard, so a browser can read the 413."""
    response = TestClient(app).post(
        "/api/chat",
        headers={"Origin": "http://localhost:5173", "Content-Type": "application/json"},
        content=b"x" * (64 * 1024 + 1),
    )

    assert response.status_code == 413
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
