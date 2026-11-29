"""HTTP layer tests. No MySQL or LLM is contacted: services are patched."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.errors import ApiError
from app.main import app
from app.routes import insert as insert_routes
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
def fake_idempotency_store(monkeypatch):
    store = FakeIdempotencyStore()
    monkeypatch.setattr(insert_routes, "idempotency_store", store)
    return store


@pytest.fixture
def client():
    return TestClient(app)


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

    def fake_log_action(prompt, intent, status, generated_sql=None):  # noqa: ARG001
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
