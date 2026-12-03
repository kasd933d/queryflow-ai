"""Insert Guard: validates, resolves references and builds the INSERT itself.

The model's `sql_query` is display-only and is never executed. Identifiers always
come from the hard-coded whitelist below; values only ever travel as parameters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.exc import DBAPIError

from ..db import DatabaseUnavailable, read_connection, write_connection
from ..errors import ApiError
from ..schemas import InsertField, InsertPreview
from .sql_guard import serialize_value
from .tokens import anchored_values, create_preview_token

INSERTABLE_TABLES = ("customers", "products", "orders")
ORDER_STATUSES = ["pending", "paid", "shipped", "delivered", "cancelled"]

ALLOWED_INPUT_COLUMNS: dict[str, set[str]] = {
    "customers": {"name", "email", "phone", "city"},
    "products": {"name", "category", "price", "stock_quantity"},
    "orders": {"customer_id", "customer_email", "product_id", "product_name", "quantity", "status"},
}

SERVER_MANAGED_COLUMNS = {"id", "created_at", "total_amount", "order_date"}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9()\- ]+$")
INT_RE = re.compile(r"^-?\d+$")

PRICE_MAX = Decimal("99999999.99")


# --------------------------------------------------------------------------
# lookup helpers (separate functions so tests can patch them)
# --------------------------------------------------------------------------
def lookup_customer_by_email(email: str) -> list[dict]:
    with read_connection() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, name, email FROM customers WHERE LOWER(email) = LOWER(%s) LIMIT 5",
            (email,),
        ).mappings().all()
    return [dict(row) for row in rows]


def lookup_customer_by_id(customer_id: int) -> list[dict]:
    with read_connection() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, name, email FROM customers WHERE id = %s LIMIT 5", (customer_id,)
        ).mappings().all()
    return [dict(row) for row in rows]


def lookup_product_by_name(name: str) -> list[dict]:
    with read_connection() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, name, price, stock_quantity FROM products WHERE LOWER(name) = LOWER(%s) LIMIT 5",
            (name,),
        ).mappings().all()
    return [dict(row) for row in rows]


def lookup_product_by_id(product_id: int) -> list[dict]:
    with read_connection() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, name, price, stock_quantity FROM products WHERE id = %s LIMIT 5",
            (product_id,),
        ).mappings().all()
    return [dict(row) for row in rows]


def customer_email_exists(email: str) -> bool:
    with read_connection() as connection:
        found = connection.exec_driver_sql(
            "SELECT 1 FROM customers WHERE LOWER(email) = LOWER(%s) LIMIT 1", (email,)
        ).first()
    return found is not None


# --------------------------------------------------------------------------
# value coercion
# --------------------------------------------------------------------------
@dataclass
class PreparedInsert:
    table: str
    fields: list[InsertField] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    duplicates: set[str] = field(default_factory=set)
    columns: list[str] = field(default_factory=list)
    params: list[Any] = field(default_factory=list)
    sql: str = ""
    display: dict[str, Any] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors and not self.missing


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return ("%f" % value).rstrip("0").rstrip(".") if value != int(value) else str(int(value))
    return str(value).strip()


def _as_decimal(value: str) -> Decimal | None:
    cleaned = value.replace(",", "").replace("$", "").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None


def _as_int(value: str) -> int | None:
    cleaned = value.strip()
    if not cleaned or not INT_RE.match(cleaned):
        return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01")), "f")


def sanitize_values(table: str, data: dict | None) -> dict[str, Any]:
    """Drop unknown and server-managed keys; trim text values."""
    if table not in INSERTABLE_TABLES:
        raise ApiError(
            403,
            "TABLE_NOT_ALLOWED",
            "Only customers, products and orders records can be added.",
        )
    allowed = ALLOWED_INPUT_COLUMNS[table]
    cleaned: dict[str, Any] = {}
    for key, value in (data or {}).items():
        column = str(key).strip().lower()
        if column in SERVER_MANAGED_COLUMNS or column not in allowed:
            continue
        if value is None:
            continue
        text = _as_text(value)
        if text == "":
            continue
        cleaned[column] = value if isinstance(value, (int, float)) and not isinstance(value, bool) else text
    return cleaned


def _build_sql(table: str, columns: list[str], fallback_columns: list[str]) -> str:
    used = columns or fallback_columns
    if not used:
        return f"INSERT INTO `{table}` () VALUES ()"
    column_list = ", ".join(f"`{column}`" for column in used)
    placeholders = ", ".join(["%s"] * len(used))
    return f"INSERT INTO `{table}` ({column_list}) VALUES ({placeholders})"


def _field(
    column: str,
    label: str,
    sql_type: str,
    value: Any,
    *,
    required: bool = False,
    max_length: int | None = None,
    options: list[str] | None = None,
    read_only: bool = False,
    error: str | None = None,
    input_type: str = "text",
) -> InsertField:
    return InsertField(
        column=column,
        label=label,
        value=value,
        sql_type=sql_type,
        required=required,
        max_length=max_length,
        options=options,
        read_only=read_only,
        error=error,
        input_type=input_type,
    )


# --------------------------------------------------------------------------
# per-table preparation
# --------------------------------------------------------------------------
def _prepare_customers(data: dict[str, Any]) -> PreparedInsert:
    prepared = PreparedInsert(table="customers")

    name_raw = _as_text(data.get("name"))
    name = " ".join(name_raw.split())
    if not name:
        prepared.missing.append("name")
    elif len(name) > 100:
        prepared.errors["name"] = "Name must be at most 100 characters."
    else:
        prepared.columns.append("name")
        prepared.params.append(name)

    email_raw = _as_text(data.get("email")).lower()
    email = email_raw.strip()
    if not email:
        prepared.missing.append("email")
    elif len(email) > 150 or not EMAIL_RE.match(email):
        prepared.errors["email"] = "Enter a valid email address, for example name@example.com."
    else:
        prepared.columns.append("email")
        prepared.params.append(email)
        if customer_email_exists(email):
            prepared.errors["email"] = "A customer with this email already exists."
            prepared.duplicates.add("email")

    phone_raw = _as_text(data.get("phone"))
    phone = phone_raw.strip()
    if phone:
        digits = re.sub(r"\D", "", phone)
        if len(phone) > 20 or len(phone) < 7 or not PHONE_RE.match(phone) or len(digits) < 7:
            prepared.errors["phone"] = (
                "Enter a valid phone number (7-20 characters using digits, + ( ) - and spaces)."
            )
        else:
            prepared.columns.append("phone")
            prepared.params.append(phone)

    city_raw = _as_text(data.get("city"))
    city = " ".join(city_raw.split())
    if city:
        if len(city) > 80:
            prepared.errors["city"] = "City must be at most 80 characters."
        else:
            prepared.columns.append("city")
            prepared.params.append(city)

    prepared.fields = [
        _field("name", "Name", "VARCHAR(100)", name or None, required=True, max_length=100,
               error=prepared.errors.get("name")),
        _field("email", "Email", "VARCHAR(150)", email or None, required=True, max_length=150,
               error=prepared.errors.get("email"), input_type="email"),
        _field("phone", "Phone", "VARCHAR(20)", phone or None, max_length=20,
               error=prepared.errors.get("phone"), input_type="tel"),
        _field("city", "City", "VARCHAR(80)", city or None, max_length=80,
               error=prepared.errors.get("city")),
    ]
    prepared.sql = _build_sql("customers", prepared.columns, ["name", "email"])
    prepared.display = dict(zip(prepared.columns, prepared.params))
    return prepared


def _prepare_products(data: dict[str, Any]) -> PreparedInsert:
    prepared = PreparedInsert(table="products")

    name_raw = _as_text(data.get("name"))
    name = " ".join(name_raw.split())
    if not name:
        prepared.missing.append("name")
    elif len(name) > 120:
        prepared.errors["name"] = "Product name must be at most 120 characters."
    else:
        prepared.columns.append("name")
        prepared.params.append(name)

    category_raw = _as_text(data.get("category"))
    category = " ".join(category_raw.split())
    if not category:
        prepared.missing.append("category")
    elif len(category) > 60:
        prepared.errors["category"] = "Category must be at most 60 characters."
    else:
        prepared.columns.append("category")
        prepared.params.append(category)

    price_raw = _as_text(data.get("price"))
    price: Decimal | None = None
    if not price_raw:
        prepared.missing.append("price")
    else:
        price = _as_decimal(price_raw)
        if price is None:
            prepared.errors["price"] = "Price must be a number."
        elif price.as_tuple().exponent < -2:
            prepared.errors["price"] = "Price can have at most 2 decimal places."
        elif price <= 0:
            prepared.errors["price"] = "Price must be greater than 0."
        elif price > PRICE_MAX:
            prepared.errors["price"] = "Price must be at most 99999999.99."
        else:
            prepared.columns.append("price")
            prepared.params.append(price)

    stock_raw = _as_text(data.get("stock_quantity"))
    stock_display: Any = stock_raw
    if stock_raw:
        stock = _as_int(stock_raw)
        if stock is None:
            prepared.errors["stock_quantity"] = "Stock quantity must be a whole number."
        elif stock < 0:
            prepared.errors["stock_quantity"] = "Stock quantity cannot be negative."
        else:
            prepared.columns.append("stock_quantity")
            prepared.params.append(stock)
    else:
        stock_display = "0"
        prepared.columns.append("stock_quantity")
        prepared.params.append(0)

    prepared.fields = [
        _field("name", "Product name", "VARCHAR(120)", name or None, required=True,
               max_length=120, error=prepared.errors.get("name")),
        _field("category", "Category", "VARCHAR(60)", category or None, required=True,
               max_length=60, error=prepared.errors.get("category")),
        _field("price", "Price", "DECIMAL(10,2)", price_raw or None, required=True,
               error=prepared.errors.get("price"), input_type="number"),
        _field("stock_quantity", "Stock quantity", "INT", stock_display, max_length=None,
               error=prepared.errors.get("stock_quantity"), input_type="number"),
    ]
    prepared.sql = _build_sql("products", prepared.columns, ["name", "category", "price"])
    prepared.display = dict(zip(prepared.columns, prepared.params))
    return prepared


def _prepare_orders(data: dict[str, Any]) -> PreparedInsert:
    prepared = PreparedInsert(table="orders")

    has_email = bool(_as_text(data.get("customer_email")))
    customer_key = "customer_email" if has_email or not _as_text(data.get("customer_id")) else "customer_id"
    has_name = bool(_as_text(data.get("product_name")))
    product_key = "product_name" if has_name or not _as_text(data.get("product_id")) else "product_id"

    customer: dict | None = None
    customer_display: Any = None

    if customer_key == "customer_email":
        email = _as_text(data.get("customer_email")).lower()
        customer_display = email or None
        if not email:
            prepared.missing.append("customer_email")
        elif not EMAIL_RE.match(email) or len(email) > 150:
            prepared.errors["customer_email"] = "Enter a valid customer email address."
        else:
            matches = lookup_customer_by_email(email)
            if not matches:
                prepared.errors["customer_email"] = f"No customer found with email {email}"
            elif len(matches) > 1:
                prepared.errors["customer_email"] = f"More than one customer uses {email}"
            else:
                customer = matches[0]
    else:
        raw_id = _as_text(data.get("customer_id"))
        customer_display = raw_id or None
        if not raw_id:
            prepared.missing.append("customer_id")
        else:
            customer_id = _as_int(raw_id)
            if customer_id is None or customer_id < 1:
                prepared.errors["customer_id"] = "Customer ID must be a positive whole number."
            else:
                matches = lookup_customer_by_id(customer_id)
                if not matches:
                    prepared.errors["customer_id"] = f"No customer found with ID {customer_id}"
                else:
                    customer = matches[0]

    product: dict | None = None
    product_display: Any = None

    if product_key == "product_name":
        product_name = " ".join(_as_text(data.get("product_name")).split())
        product_display = product_name or None
        if not product_name:
            prepared.missing.append("product_name")
        elif len(product_name) > 120:
            prepared.errors["product_name"] = "Product name must be at most 120 characters."
        else:
            matches = lookup_product_by_name(product_name)
            if not matches:
                prepared.errors["product_name"] = f"No product found named {product_name}"
            elif len(matches) > 1:
                prepared.errors["product_name"] = (
                    f"More than one product is named {product_name} — use the product ID instead."
                )
            else:
                product = matches[0]
    else:
        raw_id = _as_text(data.get("product_id"))
        product_display = raw_id or None
        if not raw_id:
            prepared.missing.append("product_id")
        else:
            product_id = _as_int(raw_id)
            if product_id is None or product_id < 1:
                prepared.errors["product_id"] = "Product ID must be a positive whole number."
            else:
                matches = lookup_product_by_id(product_id)
                if not matches:
                    prepared.errors["product_id"] = f"No product found with ID {product_id}"
                else:
                    product = matches[0]

    quantity_raw = _as_text(data.get("quantity"))
    quantity: int | None = None
    if not quantity_raw:
        prepared.missing.append("quantity")
    else:
        quantity = _as_int(quantity_raw)
        if quantity is None:
            prepared.errors["quantity"] = "Quantity must be a whole number."
        elif quantity < 1:
            prepared.errors["quantity"] = "Quantity must be at least 1."
        elif product is not None and quantity > int(product.get("stock_quantity") or 0):
            prepared.errors["quantity"] = f"Only {int(product.get('stock_quantity') or 0)} in stock"

    status_raw = _as_text(data.get("status")).lower()
    status = status_raw or "pending"
    if status_raw and status_raw not in ORDER_STATUSES:
        prepared.errors["status"] = f"Status must be one of: {', '.join(ORDER_STATUSES)}."

    total: Decimal | None = None
    if product is not None and quantity is not None:
        total = (Decimal(str(product.get("price") or 0)) * quantity).quantize(Decimal("0.01"))

    blocking = bool(prepared.errors) or bool(prepared.missing)
    if not blocking and customer is not None and product is not None and quantity is not None and total is not None:
        prepared.columns = ["customer_id", "product_id", "quantity", "total_amount", "status"]
        prepared.params = [int(customer["id"]), int(product["id"]), quantity, total, status]

    prepared.fields = [
        _field(
            customer_key,
            "Customer email" if customer_key == "customer_email" else "Customer ID",
            "VARCHAR(150)" if customer_key == "customer_email" else "INT UNSIGNED",
            customer_display,
            required=True,
            max_length=150 if customer_key == "customer_email" else None,
            error=prepared.errors.get(customer_key),
            input_type="email" if customer_key == "customer_email" else "number",
        ),
    ]

    if customer is not None:
        prepared.fields.append(
            _field("customer_name", "Resolved customer", "VARCHAR(100)", customer.get("name"),
                   read_only=True)
        )

    prepared.fields.append(
        _field(
            product_key,
            "Product name" if product_key == "product_name" else "Product ID",
            "VARCHAR(120)" if product_key == "product_name" else "INT UNSIGNED",
            product_display,
            required=True,
            max_length=120 if product_key == "product_name" else None,
            error=prepared.errors.get(product_key),
            input_type="text" if product_key == "product_name" else "number",
        )
    )

    if product is not None:
        if product_key == "product_id":
            prepared.fields.append(
                _field("product_name_resolved", "Resolved product", "VARCHAR(120)",
                       product.get("name"), read_only=True)
            )
        prepared.fields.append(
            _field("product_id_resolved", "Resolved product ID", "INT UNSIGNED",
                   int(product["id"]), read_only=True)
        )
        prepared.fields.append(
            _field("unit_price", "Unit price", "DECIMAL(10,2)",
                   _money(Decimal(str(product.get("price") or 0))), read_only=True)
        )

    prepared.fields.append(
        _field("quantity", "Quantity", "INT", quantity_raw or None, required=True,
               error=prepared.errors.get("quantity"), input_type="number")
    )
    prepared.fields.append(
        _field("status", "Status", "ENUM", status, options=ORDER_STATUSES,
               error=prepared.errors.get("status"))
    )
    if total is not None:
        prepared.fields.append(
            _field("total_amount", "Total amount (price × quantity)", "DECIMAL(12,2)",
                   _money(total), read_only=True)
        )

    prepared.sql = _build_sql("orders", prepared.columns,
                              ["customer_id", "product_id", "quantity", "total_amount", "status"])
    prepared.display = {
        "customer_id": int(customer["id"]) if customer else None,
        "product_id": int(product["id"]) if product else None,
        "quantity": quantity,
        "total_amount": _money(total) if total is not None else None,
        "status": status,
    }
    return prepared


def prepare_insert(table: str, data: dict[str, Any] | None) -> PreparedInsert:
    """Validate + resolve without writing anything."""
    if table not in INSERTABLE_TABLES:
        raise ApiError(403, "TABLE_NOT_ALLOWED", "Only customers, products and orders records can be added.")
    cleaned = sanitize_values(table, data)
    if table == "customers":
        return _prepare_customers(cleaned)
    if table == "products":
        return _prepare_products(cleaned)
    return _prepare_orders(cleaned)


# --------------------------------------------------------------------------
# preview + execution
# --------------------------------------------------------------------------
def build_preview(table: str, data: dict[str, Any] | None, audit_id: int) -> InsertPreview:
    prepared = prepare_insert(table, data)
    token, expires_at = create_preview_token(
        table, audit_id, anchored_values(prepared.fields)
    )
    return InsertPreview(
        preview_id=token,
        target_table=table,  # type: ignore[arg-type]
        fields=prepared.fields,
        missing_required_fields=prepared.missing,
        sql_preview=prepared.sql,
        expires_at=expires_at.isoformat(),
    )


def build_strict_insert(table: str, values: dict[str, Any] | None) -> PreparedInsert:
    """Server-side re-validation for the confirm path (the client is untrusted)."""
    prepared = prepare_insert(table, values)

    if prepared.duplicates:
        fields = {
            column: prepared.errors.get(column, "This value already exists.")
            for column in prepared.duplicates
        }
        raise ApiError(
            409,
            "DUPLICATE_RECORD",
            "A record with these values already exists.",
            fields=fields,
        )

    if prepared.errors:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields=prepared.errors,
        )

    if prepared.missing:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please fill in all required fields.",
            fields={column: "Required — not provided" for column in prepared.missing},
        )

    return prepared


def perform_insert(table: str, values: dict[str, Any] | None) -> dict:
    """Build and run the parameterized INSERT in a single transaction."""
    prepared = build_strict_insert(table, values)

    try:
        with write_connection() as connection:
            result = connection.exec_driver_sql(prepared.sql, tuple(prepared.params))
            inserted_id = int(result.lastrowid or 0)
            row = connection.exec_driver_sql(
                f"SELECT * FROM `{table}` WHERE id = %s", (inserted_id,)
            ).mappings().first()
    except DatabaseUnavailable:
        raise
    except DBAPIError as exc:
        original = getattr(exc, "orig", None)
        args = getattr(original, "args", ()) or ()
        code = args[0] if args and isinstance(args[0], int) else None
        if code == 1062:
            raise ApiError(
                409,
                "DUPLICATE_RECORD",
                "A record with these values already exists.",
                fields={"email": "A customer with this email already exists."}
                if table == "customers"
                else {},
            ) from exc
        raise

    record = {key: serialize_value(value) for key, value in dict(row).items()} if row else {}
    return {
        "inserted_id": inserted_id,
        "target_table": table,
        "record": record,
        "executed_sql": prepared.sql,
    }
