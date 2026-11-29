"""Schema service tests: the API shows the audit table, the prompt never does."""

from __future__ import annotations

import contextlib
import logging

from app.services import schema_service

READER_COLUMNS = [
    {
        "table_name": "customers",
        "column_name": "id",
        "data_type": "int",
        "column_type": "int unsigned",
        "is_nullable": "NO",
        "column_key": "PRI",
        "column_default": None,
        "extra": "auto_increment",
    },
    {
        "table_name": "customers",
        "column_name": "email",
        "data_type": "varchar",
        "column_type": "varchar(150)",
        "is_nullable": "NO",
        "column_key": "UNI",
        "column_default": None,
        "extra": "",
    },
    {
        "table_name": "insert_idempotency",
        "column_name": "idempotency_key",
        "data_type": "varchar",
        "column_type": "varchar(128)",
        "is_nullable": "NO",
        "column_key": "PRI",
        "column_default": None,
        "extra": "",
    },
]

AUDIT_COLUMNS = [
    {
        "table_name": "ai_audit_logs",
        "column_name": "id",
        "data_type": "bigint",
        "column_type": "bigint unsigned",
        "is_nullable": "NO",
        "column_key": "PRI",
        "column_default": None,
        "extra": "auto_increment",
    },
    {
        "table_name": "ai_audit_logs",
        "column_name": "question",
        "data_type": "text",
        "column_type": "text",
        "is_nullable": "NO",
        "column_key": "",
        "column_default": None,
        "extra": "",
    },
]


class FakeResult:
    def __init__(self, rows=None, scalar=None) -> None:
        self._rows = rows or []
        self._scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class FakeConnection:
    """Mimics INFORMATION_SCHEMA visibility for one MySQL account."""

    def __init__(self, columns, counts) -> None:
        self.columns = columns
        self.counts = counts

    @staticmethod
    def _visible(rows, params):
        return rows if not params else [row for row in rows if row["table_name"] == params[0]]

    def exec_driver_sql(self, sql, params=None):
        if sql.startswith("SELECT DATABASE()"):
            return FakeResult(scalar="queryflow")
        if "INFORMATION_SCHEMA.COLUMNS" in sql:
            return FakeResult(self._visible(self.columns, params))
        if "KEY_COLUMN_USAGE" in sql:
            return FakeResult()
        if "INFORMATION_SCHEMA.TABLES" in sql:
            return FakeResult(self._visible(self.counts, params))
        raise AssertionError(f"Unexpected query: {sql}")


@contextlib.contextmanager
def reader_connection():
    yield FakeConnection(READER_COLUMNS, [{"table_name": "customers", "table_rows": 8}])


@contextlib.contextmanager
def audit_connection():
    yield FakeConnection(AUDIT_COLUMNS, [{"table_name": "ai_audit_logs", "table_rows": 2}])


@contextlib.contextmanager
def unavailable_audit_connection():
    raise RuntimeError("audit account unreachable")
    yield  # pragma: no cover


def _patch(monkeypatch, audit=audit_connection):
    monkeypatch.setattr(schema_service, "read_connection", reader_connection)
    monkeypatch.setattr(schema_service, "audit_connection", audit)


def test_audit_table_is_merged_and_hidden_table_dropped(monkeypatch):
    _patch(monkeypatch)

    schema = schema_service.get_schema(force=True)

    assert [table["name"] for table in schema["tables"]] == ["customers", "ai_audit_logs"]
    audit = schema["tables"][1]
    assert audit["system"] is True
    assert audit["approx_rows"] == 2
    assert [column["name"] for column in audit["columns"]] == ["id", "question"]
    customers = schema["tables"][0]
    assert customers["system"] is False
    assert customers["columns"][1]["key"] == "UNI"


def test_prompt_schema_excludes_system_and_internal_tables(monkeypatch):
    _patch(monkeypatch)

    text = schema_service.live_schema_text(force=True)

    assert "Table customers" in text
    assert "ai_audit_logs" not in text
    assert "insert_idempotency" not in text


def test_unavailable_audit_account_degrades_to_reader_tables(monkeypatch, caplog):
    _patch(monkeypatch, audit=unavailable_audit_connection)

    with caplog.at_level(logging.WARNING):
        schema = schema_service.get_schema(force=True)

    assert [table["name"] for table in schema["tables"]] == ["customers"]
    assert "Audit schema metadata unavailable" in caplog.text
