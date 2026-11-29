"""Insert Guard: whitelist, validation, reference resolution and SQL building."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.errors import ApiError
from app.services import insert_guard as ig

CUSTOMER = {"id": 1, "name": "Ali Khan", "email": "ali.khan@example.com"}
PRODUCT = {"id": 1, "name": "Wireless Mouse", "price": Decimal("24.99"), "stock_quantity": 150}
OTHER_PRODUCT = {"id": 7, "name": "Standing Desk", "price": Decimal("349.00"), "stock_quantity": 8}


@pytest.fixture(autouse=True)
def fake_database(monkeypatch):
    """No MySQL in unit tests: patch every lookup the guard performs."""
    monkeypatch.setattr(
        ig, "customer_email_exists", lambda email: email.lower() == "ali.khan@example.com"
    )
    monkeypatch.setattr(
        ig,
        "lookup_customer_by_email",
        lambda email: [CUSTOMER] if email.lower() == "ali.khan@example.com" else [],
    )
    monkeypatch.setattr(
        ig,
        "lookup_customer_by_id",
        lambda customer_id: [CUSTOMER] if int(customer_id) == 1 else [],
    )
    monkeypatch.setattr(
        ig,
        "lookup_product_by_name",
        lambda name: [PRODUCT] if name.lower() == "wireless mouse" else [],
    )
    monkeypatch.setattr(
        ig,
        "lookup_product_by_id",
        lambda product_id: ([PRODUCT] if int(product_id) == 1 else [])
        + ([OTHER_PRODUCT] if int(product_id) == 7 else []),
    )


# ---- customers -----------------------------------------------------------
def test_customer_valid_insert():
    prepared = ig.prepare_insert(
        "customers", {"name": "Sara Ahmed", "email": "SARA@Test.com", "city": "Karachi"}
    )
    assert prepared.errors == {}
    assert prepared.missing == []
    assert prepared.columns == ["name", "email", "city"]
    assert prepared.params == ["Sara Ahmed", "sara@test.com", "Karachi"]
    assert prepared.sql == (
        "INSERT INTO `customers` (`name`, `email`, `city`) VALUES (%s, %s, %s)"
    )
    assert prepared.sql.count("%s") == len(prepared.params)


def test_customer_missing_email_is_reported_not_guessed():
    prepared = ig.prepare_insert("customers", {"name": "Omar"})
    assert prepared.missing == ["email"]
    assert prepared.errors == {}
    email_field = next(field for field in prepared.fields if field.column == "email")
    assert email_field.required is True
    assert email_field.value is None


def test_customer_invalid_email():
    prepared = ig.prepare_insert("customers", {"name": "Sara", "email": "not-an-email"})
    assert "email" in prepared.errors


def test_customer_duplicate_email_is_flagged():
    prepared = ig.prepare_insert(
        "customers", {"name": "Ali Again", "email": "ali.khan@example.com"}
    )
    assert "email" in prepared.duplicates
    assert "already exists" in prepared.errors["email"]


def test_customer_phone_validation():
    prepared = ig.prepare_insert(
        "customers", {"name": "Sara", "email": "sara@test.com", "phone": "12"}
    )
    assert "phone" in prepared.errors


def test_customer_phone_accepts_plus_and_dashes():
    prepared = ig.prepare_insert(
        "customers",
        {"name": "Sara", "email": "sara@test.com", "phone": "+92-300-1111111"},
    )
    assert "phone" not in prepared.errors
    assert "+92-300-1111111" in prepared.params


def test_server_managed_columns_are_discarded():
    prepared = ig.prepare_insert(
        "customers",
        {"name": "Sara", "email": "sara@test.com", "id": 99, "created_at": "2020-01-01"},
    )
    assert "id" not in prepared.columns
    assert "created_at" not in prepared.columns


def test_unknown_columns_are_discarded():
    prepared = ig.prepare_insert(
        "customers",
        {"name": "Sara", "email": "sara@test.com", "password": "hunter2", "salary": 10},
    )
    assert all(column in {"name", "email"} for column in prepared.columns)


def test_name_longer_than_100_chars_is_rejected():
    prepared = ig.prepare_insert("customers", {"name": "x" * 101, "email": "a@b.com"})
    assert "name" in prepared.errors


# ---- products ------------------------------------------------------------
def test_product_valid_insert():
    prepared = ig.prepare_insert(
        "products",
        {"name": "Webcam HD", "category": "Electronics", "price": "59.99", "stock_quantity": 40},
    )
    assert prepared.errors == {}
    assert prepared.columns == ["name", "category", "price", "stock_quantity"]
    assert prepared.params[2] == Decimal("59.99")
    assert prepared.params[3] == 40


def test_product_stock_defaults_to_zero():
    prepared = ig.prepare_insert(
        "products", {"name": "Webcam HD", "category": "Electronics", "price": "59.99"}
    )
    assert "stock_quantity" in prepared.columns
    assert prepared.params[prepared.columns.index("stock_quantity")] == 0


def test_product_price_must_be_positive():
    prepared = ig.prepare_insert(
        "products", {"name": "Freebie", "category": "Misc", "price": "0"}
    )
    assert "price" in prepared.errors


def test_product_price_allows_at_most_two_decimals():
    prepared = ig.prepare_insert(
        "products", {"name": "Odd", "category": "Misc", "price": "12.345"}
    )
    assert "price" in prepared.errors


def test_product_price_upper_bound():
    prepared = ig.prepare_insert(
        "products", {"name": "Gold", "category": "Misc", "price": "100000000.00"}
    )
    assert "price" in prepared.errors


def test_product_negative_stock():
    prepared = ig.prepare_insert(
        "products",
        {"name": "Webcam", "category": "Electronics", "price": "10.00", "stock_quantity": -5},
    )
    assert "stock_quantity" in prepared.errors


def test_product_missing_required_fields():
    prepared = ig.prepare_insert("products", {"name": "Webcam"})
    assert set(prepared.missing) == {"category", "price"}


# ---- orders --------------------------------------------------------------
def test_order_valid_insert_computes_total():
    prepared = ig.prepare_insert(
        "orders",
        {"customer_email": "ali.khan@example.com", "product_name": "Wireless Mouse", "quantity": 2},
    )
    assert prepared.errors == {}
    assert prepared.columns == [
        "customer_id",
        "product_id",
        "quantity",
        "total_amount",
        "status",
    ]
    assert prepared.params[0] == 1
    assert prepared.params[1] == 1
    assert prepared.params[2] == 2
    assert prepared.params[3] == Decimal("49.98")
    assert prepared.params[4] == "pending"
    assert "total_amount" not in ig.ALLOWED_INPUT_COLUMNS["orders"]


def test_order_unknown_customer_email():
    prepared = ig.prepare_insert(
        "orders",
        {"customer_email": "nobody@example.com", "product_name": "Wireless Mouse", "quantity": 1},
    )
    assert prepared.errors["customer_email"] == "No customer found with email nobody@example.com"


def test_order_quantity_above_stock():
    prepared = ig.prepare_insert(
        "orders",
        {"customer_email": "ali.khan@example.com", "product_name": "Wireless Mouse", "quantity": 500},
    )
    assert prepared.errors["quantity"] == "Only 150 in stock"


def test_order_quantity_must_be_positive():
    prepared = ig.prepare_insert(
        "orders",
        {"customer_email": "ali.khan@example.com", "product_name": "Wireless Mouse", "quantity": 0},
    )
    assert "quantity" in prepared.errors


def test_order_invalid_status():
    prepared = ig.prepare_insert(
        "orders",
        {
            "customer_email": "ali.khan@example.com",
            "product_name": "Wireless Mouse",
            "quantity": 1,
            "status": "lost",
        },
    )
    assert "status" in prepared.errors


def test_order_by_ids_resolves_to_names():
    prepared = ig.prepare_insert(
        "orders", {"customer_id": 1, "product_id": 7, "quantity": 1}
    )
    assert prepared.errors == {}
    assert prepared.params[1] == 7
    assert prepared.params[3] == Decimal("349.00")
    resolved = [field for field in prepared.fields if field.read_only]
    assert any(field.value == "Standing Desk" for field in resolved)


def test_order_missing_references_are_listed():
    prepared = ig.prepare_insert("orders", {"quantity": 1})
    assert "customer_email" in prepared.missing
    assert "product_name" in prepared.missing


# ---- strict path ---------------------------------------------------------
def test_strict_insert_rejects_validation_errors():
    with pytest.raises(ApiError) as error:
        ig.build_strict_insert("customers", {"name": "Sara"})
    assert error.value.status_code == 422
    assert error.value.code == "VALIDATION_ERROR"


def test_strict_insert_rejects_duplicates():
    with pytest.raises(ApiError) as error:
        ig.build_strict_insert(
            "customers", {"name": "Ali", "email": "ali.khan@example.com"}
        )
    assert error.value.status_code == 409
    assert error.value.code == "DUPLICATE_RECORD"
    assert "email" in error.value.fields


def test_strict_insert_accepts_valid_customer():
    prepared = ig.build_strict_insert(
        "customers", {"name": "Sara Ahmed", "email": "sara@test.com", "city": "Karachi"}
    )
    assert prepared.sql.startswith("INSERT INTO `customers`")


def test_unknown_table_is_rejected():
    with pytest.raises(ApiError) as error:
        ig.prepare_insert("ai_audit_logs", {"name": "x"})
    assert error.value.status_code == 403
    assert error.value.code == "TABLE_NOT_ALLOWED"


def test_hostile_text_is_kept_as_plain_parameter():
    hostile = "Robert'); DROP TABLE customers;--"
    prepared = ig.prepare_insert("customers", {"name": hostile, "email": "robert@test.com"})
    assert prepared.params[0] == hostile
    assert "DROP" not in prepared.sql
