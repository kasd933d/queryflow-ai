"""SQL Guard tests: the security boundary for every model-produced SELECT."""

from __future__ import annotations

import pytest

from app.errors import SqlGuardError
from app.services import sql_guard
from app.services.sql_guard import GuardedQuery, mask_string_literals, validate

ALLOWED_SQL = [
    "SELECT * FROM customers",
    "SELECT id, name FROM customers WHERE city = %s",
    "SELECT c.name, o.total_amount FROM customers c JOIN orders o ON o.customer_id = c.id",
    "SELECT status, COUNT(*) AS n FROM orders GROUP BY status",
    (
        "SELECT customer_id, SUM(total_amount) AS spend FROM orders "
        "WHERE status <> 'cancelled' GROUP BY customer_id ORDER BY spend DESC LIMIT 5"
    ),
    "SELECT id FROM customers UNION SELECT customer_id FROM orders",
    (
        "WITH recent AS (SELECT * FROM orders WHERE order_date > '2026-01-01') "
        "SELECT COUNT(*) FROM recent"
    ),
    "SELECT name FROM customers WHERE id IN (SELECT customer_id FROM orders)",
    "SELECT * FROM customers LIMIT 10",
    "SELECT * FROM `customers` WHERE `city` = %s",
    "SELECT name FROM customers WHERE name LIKE %s",
    "SELECT DISTINCT city FROM customers ORDER BY city",
    "SELECT COUNT(*) FROM orders WHERE status = 'pending'",
    (
        "SELECT c.city, COUNT(o.id) AS orders_count FROM customers c "
        "LEFT JOIN orders o ON o.customer_id = c.id GROUP BY c.city HAVING COUNT(o.id) > 1"
    ),
    "SELECT * FROM products WHERE price > 100.50",
    "SELECT IFNULL(phone, 'n/a') AS phone FROM customers",
    "SELECT name FROM customers WHERE name = 'DROP TABLE customers'",
    "select id from products where stock_quantity >= %s limit 3",
    "SELECT MAX(order_date) AS last_order FROM orders",
    "SELECT DATE(order_date) AS d, SUM(total_amount) AS total FROM orders GROUP BY d",
    "SELECT * FROM (SELECT id FROM customers) AS c",
    "SELECT p.name FROM products p WHERE p.category = %s AND p.price < %s",
    "SELECT COUNT(*) FROM orders;",
    "SELECT id, name FROM customers WHERE id IN (%s, %s)",
    "SELECT ROUND(SUM(total_amount), 2) AS revenue FROM orders WHERE status = 'paid'",
]

BLOCKED_SQL = [
    ("DROP TABLE customers", 0),
    ("DELETE FROM orders", 0),
    ("UPDATE customers SET city = 'X'", 0),
    ("TRUNCATE TABLE orders", 0),
    ("ALTER TABLE customers ADD COLUMN x INT", 0),
    ("CREATE TABLE x (id INT)", 0),
    ("GRANT SELECT ON queryflow.* TO 'x'@'%'", 0),
    ("INSERT INTO customers (name) VALUES ('x')", 0),
    ("REPLACE INTO customers (id, name) VALUES (1, 'x')", 0),
    ("SELECT * FROM customers; DROP TABLE customers", 0),
    ("SELECT * FROM customers -- trailing comment", 0),
    ("SELECT * FROM customers # hash comment", 0),
    ("SELECT /* inline */ * FROM customers", 0),
    ("SELECT * FROM ai_audit_logs", 0),
    ("SELECT * FROM information_schema.tables", 0),
    ("SELECT * FROM mysql.user", 0),
    ("SELECT SLEEP(5)", 0),
    ("SELECT BENCHMARK(1000000, MD5('a'))", 0),
    ("SELECT @@version", 0),
    ("SELECT * FROM customers INTO OUTFILE '/tmp/x'", 0),
    ("SELECT LOAD_FILE('/etc/passwd')", 0),
    ("SELECT * FROM customers FOR UPDATE", 0),
    ("SELECT * FROM customers LOCK IN SHARE MODE", 0),
    ("", 0),
    ("SELECT name FROM customers WHERE city = '100%'", 0),
    ("SELECT * FROM customers WHERE id = %s", 0),
    ("SET @x = 1", 0),
    ("USE mysql", 0),
    ("CALL some_proc()", 0),
    ("SELECT * FROM audit_log_backup", 0),
    ("SELECT * FROM customers WHERE id = %s", 2),
    ("SELECT * FROM customers WHERE id = %s AND name = %s", 1),
]


@pytest.mark.parametrize("sql", ALLOWED_SQL)
def test_allowed_selects(sql):
    params = [1, 2][: sql.count("%s")]
    guarded = validate(sql, params)
    assert isinstance(guarded, GuardedQuery)
    # A CTE statement starts with WITH, not SELECT.
    assert guarded.sql.upper().startswith(("SELECT", "WITH"))


@pytest.mark.parametrize("sql,param_count", BLOCKED_SQL)
def test_blocked_statements(sql, param_count):
    params = ["x"] * param_count
    with pytest.raises(SqlGuardError):
        validate(sql, params)


def test_no_limit_is_capped():
    guarded = validate("SELECT * FROM customers", [])
    assert guarded.limited is True
    assert guarded.sql.endswith("LIMIT 501")
    assert len(guarded.params) == 0


def test_small_limit_is_preserved():
    guarded = validate("SELECT * FROM customers LIMIT 10", [])
    assert guarded.limited is False
    assert guarded.sql == "SELECT * FROM customers LIMIT 10"


def test_oversized_limit_is_rewritten():
    guarded = validate("SELECT * FROM orders LIMIT 9000", [])
    assert guarded.limited is True
    assert "LIMIT 501" in guarded.sql
    assert guarded.sql.startswith("SELECT * FROM (")


def test_trailing_semicolon_is_accepted():
    guarded = validate("SELECT COUNT(*) FROM orders;", [])
    assert ";" not in guarded.sql


def test_none_scalar_params_are_rejected():
    with pytest.raises(SqlGuardError):
        validate("SELECT * FROM customers WHERE id = %s", [None])


def test_dict_params_are_rejected():
    with pytest.raises(SqlGuardError):
        validate("SELECT * FROM customers WHERE id = %s", [{"a": 1}])


def test_literal_percent_is_rejected():
    with pytest.raises(SqlGuardError):
        validate("SELECT * FROM customers WHERE city LIKE 'Kar%'", [])


def test_mask_string_literals_hides_keywords_in_data():
    masked = mask_string_literals("SELECT * FROM customers WHERE name = 'DELETE FROM x'")
    assert "DELETE" not in masked.upper()
    assert "'" in masked


def test_placeholder_inside_literal_is_not_counted():
    with pytest.raises(SqlGuardError):
        validate("SELECT * FROM customers WHERE name = '100% s' AND city = %s", ["Karachi", "x"])


def test_write_nodes_are_detected_in_subqueries():
    with pytest.raises(SqlGuardError):
        validate("SELECT * FROM customers WHERE id IN (SELECT id FROM customers FOR UPDATE)", [])


def test_execute_uses_no_params_when_empty(monkeypatch):
    """With no params the driver must be called without a parameter argument."""
    calls = []

    class FakeResult:
        def keys(self):
            return ["id"]

        def fetchall(self):
            return [(1,), (2,)]

    class FakeConnection:
        def exec_driver_sql(self, sql, params=None):
            calls.append((sql, params))
            if sql.strip().upper().startswith("SELECT"):
                return FakeResult()
            return None

    class FakeContext:
        def __enter__(self):
            return FakeConnection()

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(sql_guard, "read_connection", lambda: FakeContext())
    result = sql_guard.execute(GuardedQuery(sql="SELECT id FROM customers LIMIT 501", params=[]))

    selects = [call for call in calls if call[1] is not None and call[0].startswith("SELECT")]
    assert selects == []
    assert result.columns == ["id"]
    assert result.rows == [[1], [2]]
    assert result.truncated is False


def test_execute_truncates_above_row_cap(monkeypatch):
    class FakeResult:
        def keys(self):
            return ["id"]

        def fetchall(self):
            return [(index,) for index in range(501)]

    class FakeConnection:
        def exec_driver_sql(self, sql, params=None):
            return FakeResult() if sql.strip().upper().startswith("SELECT") else None

    class FakeContext:
        def __enter__(self):
            return FakeConnection()

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(sql_guard, "read_connection", lambda: FakeContext())
    result = sql_guard.execute(GuardedQuery(sql="SELECT id FROM customers LIMIT 501", params=[]))
    assert result.truncated is True
    assert len(result.rows) == 500


def test_decimal_values_are_serialized_as_strings():
    from decimal import Decimal

    assert sql_guard.serialize_value(Decimal("219.50")) == "219.50"
    assert sql_guard.serialize_value(None) is None
    assert sql_guard.serialize_value(7) == 7
