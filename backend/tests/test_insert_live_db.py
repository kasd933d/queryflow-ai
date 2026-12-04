"""Live insert test against the local MariaDB.

Exercises the real path end to end: Insert Guard preview (no write), the actual
`POST /api/execute-insert` endpoint (token -> idempotency claim -> strict
re-validation -> parameterized INSERT on `qf_writer` -> SUCCESS audit row), the
replay/conflict behaviour of the MySQL idempotency store, and cleanup.

Skipped when MySQL is unreachable. `qf_writer` deliberately has no DELETE right,
so cleanup uses `DB_ADMIN_USER` / `DB_ADMIN_PASSWORD` (default root with an empty
password, which is what XAMPP uses locally).
"""

from __future__ import annotations

import os
import uuid
from decimal import Decimal
from urllib.parse import quote_plus

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.config import settings
from app.db import health_check
from app.main import app
from app.schemas import AuditStatus, Intent
from app.services.audit import log_action
from app.services.auth import create_session_token
from app.services.insert_guard import build_preview

PROMPT = "Live test: add an order for ali.khan@example.com: 3 Wireless Mouse"
CUSTOMER_EMAIL = "ali.khan@example.com"
PRODUCT_NAME = "Wireless Mouse"
QUANTITY = 3
EXPECTED_TOTAL = Decimal("74.97")  # 24.99 x 3, computed by the Insert Guard


def _admin_engine():
    url = (
        "mysql+pymysql://"
        f"{quote_plus(os.environ.get('DB_ADMIN_USER', 'root'))}:"
        f"{quote_plus(os.environ.get('DB_ADMIN_PASSWORD', ''))}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}?charset=utf8mb4"
    )
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})


@pytest.fixture(scope="module")
def live_db():
    if not health_check()["connected"]:
        pytest.skip("MySQL is not reachable; the live insert test is opt-in.")

    engine = _admin_engine()
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except Exception as exc:  # noqa: BLE001 - any admin connection failure means no cleanup
        engine.dispose()
        pytest.skip(f"Needs an admin MySQL account to clean up the test row: {exc}")

    yield engine
    engine.dispose()


def _signed_client(engine) -> TestClient:
    """Every insert route requires a session, so sign a test user in.

    The token carries the account's current session_epoch: a token minted at a
    stale epoch is rejected, so a live `revoke_sessions.py` run would break these.
    """
    with engine.connect() as connection:
        epoch = connection.exec_driver_sql(
            "SELECT session_epoch FROM app_users WHERE id = 1"
        ).scalar_one()
    token, _ = create_session_token(1, "live-test", session_epoch=int(epoch))
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def _order_count(connection) -> int:
    return int(connection.exec_driver_sql("SELECT COUNT(*) FROM orders").scalar() or 0)


def _cleanup(engine, order_id, audit_ids: list[int], idempotency_key: str) -> None:
    """Remove the order, audit rows and idempotency row this test produced."""
    placeholders = ", ".join(["%s"] * len(audit_ids))
    with engine.begin() as connection:
        connection.exec_driver_sql("DELETE FROM orders WHERE id = %s", (order_id,))
        connection.exec_driver_sql(
            "DELETE FROM insert_idempotency WHERE idempotency_key = %s", (idempotency_key,)
        )
        connection.exec_driver_sql(
            f"DELETE FROM ai_audit_logs WHERE id IN ({placeholders})", tuple(audit_ids)
        )
        # The mismatch path audits a BLOCKED row without returning its id.
        connection.exec_driver_sql(
            "DELETE FROM ai_audit_logs WHERE app_user = %s", ("live-test",)
        )


def test_confirmed_order_insert_writes_one_row_with_computed_total(live_db):
    client = _signed_client(live_db)
    idempotency_key = str(uuid.uuid4())
    values = {
        "customer_email": CUSTOMER_EMAIL,
        "product_name": PRODUCT_NAME,
        "quantity": QUANTITY,
        "status": "pending",
    }

    def confirm(confirm_values):
        return client.post(
            "/api/execute-insert",
            json={
                "preview_id": preview.preview_id,
                "target_table": "orders",
                "values": confirm_values,
                "idempotency_key": idempotency_key,
            },
        )

    with live_db.connect() as connection:
        before_count = _order_count(connection)

    pending_audit_id = log_action(PROMPT, Intent.INSERT, AuditStatus.PENDING_CONFIRMATION)
    audit_ids = [pending_audit_id]
    inserted_id: int | None = None

    try:
        preview = build_preview("orders", values, pending_audit_id)
        assert preview.missing_required_fields == []
        total_field = next(field for field in preview.fields if field.column == "total_amount")
        assert total_field.value == str(EXPECTED_TOTAL)
        assert total_field.read_only

        response = confirm(values)
        assert response.status_code == 201, response.text
        body = response.json()
        inserted_id = body["inserted_id"]
        audit_ids.append(body["audit_log_id"])

        assert body["status"] == "SUCCESS"
        assert body["target_table"] == "orders"
        assert body["executed_sql"] == preview.sql_preview

        with live_db.connect() as connection:
            order = (
                connection.exec_driver_sql(
                    "SELECT customer_id, quantity, total_amount, status"
                    " FROM orders WHERE id = %s",
                    (inserted_id,),
                )
                .mappings()
                .one()
            )
            customer_id = connection.exec_driver_sql(
                "SELECT id FROM customers WHERE email = %s", (CUSTOMER_EMAIL,)
            ).scalar()
            success_row = (
                connection.exec_driver_sql(
                    "SELECT intent_type, execution_status, generated_sql"
                    " FROM ai_audit_logs WHERE id = %s",
                    (body["audit_log_id"],),
                )
                .mappings()
                .one()
            )
            after_count = _order_count(connection)

        # exactly one row, for the right references, with the server-computed total
        assert after_count == before_count + 1
        assert order["quantity"] == QUANTITY
        assert order["total_amount"] == EXPECTED_TOTAL
        assert order["status"] == "pending"
        assert int(order["customer_id"]) == int(customer_id)

        # the response record is the row that was written
        assert body["record"]["id"] == inserted_id
        assert body["record"]["total_amount"] == str(EXPECTED_TOTAL)

        # the confirm wrote its own SUCCESS audit row
        assert success_row["intent_type"] == "INSERT"
        assert success_row["execution_status"] == "SUCCESS"
        assert success_row["generated_sql"] == body["executed_sql"]

        # an exact replay returns the stored response without a second INSERT
        replay = confirm(values)
        assert replay.status_code == 201
        assert replay.json() == body

        # the preview token binds the values the user reviewed, so a changed
        # value is refused (and audited as BLOCKED) before any write
        conflict = confirm({**values, "quantity": QUANTITY + 1})
        assert conflict.status_code == 403
        assert conflict.json()["error"]["code"] == "PREVIEW_VALUES_MISMATCH"

        with live_db.connect() as connection:
            assert _order_count(connection) == before_count + 1
    finally:
        _cleanup(live_db, inserted_id, audit_ids, idempotency_key)

    placeholders = ", ".join(["%s"] * len(audit_ids))
    with live_db.connect() as connection:
        assert _order_count(connection) == before_count
        assert (
            connection.exec_driver_sql(
                f"SELECT COUNT(*) FROM ai_audit_logs WHERE id IN ({placeholders})",
                tuple(audit_ids),
            ).scalar()
            == 0
        )
        assert (
            connection.exec_driver_sql(
                "SELECT COUNT(*) FROM insert_idempotency WHERE idempotency_key = %s",
                (idempotency_key,),
            ).scalar()
            == 0
        )


def test_duplicate_customer_email_is_rejected_without_writing(live_db):
    client = _signed_client(live_db)
    idempotency_key = str(uuid.uuid4())
    values = {"name": "Ali Khan Copy", "email": CUSTOMER_EMAIL}

    with live_db.connect() as connection:
        before_customers = int(
            connection.exec_driver_sql("SELECT COUNT(*) FROM customers").scalar() or 0
        )
        before_audits = int(
            connection.exec_driver_sql("SELECT COUNT(*) FROM ai_audit_logs").scalar() or 0
        )

    pending_audit_id = log_action(
        "Live test: add a customer with an existing email",
        Intent.INSERT,
        AuditStatus.PENDING_CONFIRMATION,
    )

    try:
        preview = build_preview("customers", values, pending_audit_id)
        email_field = next(field for field in preview.fields if field.column == "email")
        assert email_field.error == "A customer with this email already exists."

        response = client.post(
            "/api/execute-insert",
            json={
                "preview_id": preview.preview_id,
                "target_table": "customers",
                "values": values,
                "idempotency_key": idempotency_key,
            },
        )

        assert response.status_code == 409, response.text
        body = response.json()
        assert body["error"]["code"] == "DUPLICATE_RECORD"
        assert body["fields"]["email"] == "A customer with this email already exists."

        with live_db.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT COUNT(*) FROM customers").scalar()
                == before_customers
            )
            # only the preview row: the failed confirm wrote no audit row
            assert (
                connection.exec_driver_sql("SELECT COUNT(*) FROM ai_audit_logs").scalar()
                == before_audits + 1
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM insert_idempotency WHERE idempotency_key = %s",
                    (idempotency_key,),
                ).scalar()
                == 0
            )
    finally:
        _cleanup(live_db, None, [pending_audit_id], idempotency_key)
