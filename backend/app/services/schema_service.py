"""Live schema introspection from INFORMATION_SCHEMA, cached for 60 seconds."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

from ..config import settings
from ..db import audit_connection, read_connection

ALLOWED_TABLES = ("customers", "products", "orders")
AUDIT_TABLE = "ai_audit_logs"
SYSTEM_TABLES = (AUDIT_TABLE,)
# Internal bookkeeping that no user or model should see or query.
HIDDEN_TABLES = ("insert_idempotency", "app_users")
CACHE_TTL_SECONDS = 60

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: dict | None = None
_cached_at: float = 0.0


def invalidate_schema_cache() -> None:
    global _cache, _cached_at
    with _lock:
        _cache = None
        _cached_at = 0.0


def _read_metadata(connection, table: str | None = None) -> tuple[list, list, list]:
    """Read columns, foreign keys and row counts, optionally for a single table."""
    only = " AND TABLE_NAME = %s" if table else ""
    params = (table,) if table else None

    columns = connection.exec_driver_sql(
        "SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name, DATA_TYPE AS data_type,"
        " COLUMN_TYPE AS column_type, IS_NULLABLE AS is_nullable, COLUMN_KEY AS column_key,"
        " COLUMN_DEFAULT AS column_default, EXTRA AS extra"
        f" FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = DATABASE(){only}"
        " ORDER BY TABLE_NAME, ORDINAL_POSITION",
        params,
    ).mappings().all()

    references = connection.exec_driver_sql(
        "SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name,"
        " REFERENCED_TABLE_NAME AS ref_table, REFERENCED_COLUMN_NAME AS ref_column"
        f" FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE(){only}"
        " AND REFERENCED_TABLE_NAME IS NOT NULL",
        params,
    ).mappings().all()

    row_counts = connection.exec_driver_sql(
        "SELECT TABLE_NAME AS table_name, TABLE_ROWS AS table_rows"
        f" FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = DATABASE(){only}",
        params,
    ).mappings().all()

    return columns, references, row_counts


def _fetch() -> dict:
    with read_connection() as connection:
        database = connection.exec_driver_sql("SELECT DATABASE()").scalar() or settings.db_name
        columns, references, row_counts = _read_metadata(connection)

    # qf_reader has no rights on the audit table, so its metadata comes from the
    # audit account. A broken audit account degrades the explorer, never the app.
    audit_metadata: tuple[list, list, list] = ([], [], [])
    try:
        with audit_connection() as connection:
            audit_metadata = _read_metadata(connection, AUDIT_TABLE)
    except Exception as exc:  # noqa: BLE001 - schema must degrade, not fail
        logger.warning("Audit schema metadata unavailable: %s", exc)

    columns, references, row_counts = (
        merged + audit
        for merged, audit in zip((columns, references, row_counts), audit_metadata)
    )

    ref_map = {
        (row["table_name"], row["column_name"]): f"{row['ref_table']}.{row['ref_column']}"
        for row in references
    }
    counts = {row["table_name"]: int(row["table_rows"] or 0) for row in row_counts}

    tables: dict[str, dict] = {}
    for row in columns:
        name = row["table_name"]
        if name in HIDDEN_TABLES:
            continue
        table = tables.setdefault(
            name,
            {
                "name": name,
                "approx_rows": counts.get(name, 0),
                "system": name in SYSTEM_TABLES,
                "columns": [],
            },
        )
        default_value = row["column_default"]
        table["columns"].append(
            {
                "name": row["column_name"],
                "data_type": row["data_type"],
                "column_type": row["column_type"],
                "is_nullable": str(row["is_nullable"]).upper() == "YES",
                "key": row["column_key"] or "",
                "default": None if default_value is None else str(default_value),
                "extra": row["extra"] or "",
                "references": ref_map.get((name, row["column_name"])),
            }
        )

    ordered = [tables[name] for name in sorted(tables, key=_table_sort_key)]
    return {
        "database": database,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "tables": ordered,
    }


def _table_sort_key(name: str) -> tuple[int, str]:
    order = {"customers": 0, "products": 1, "orders": 2, AUDIT_TABLE: 3}
    return (order.get(name, 99), name)


def get_schema(force: bool = False) -> dict:
    global _cache, _cached_at
    now = time.monotonic()
    with _lock:
        if not force and _cache is not None and (now - _cached_at) < CACHE_TTL_SECONDS:
            return _cache

    schema = _fetch()

    with _lock:
        _cache = schema
        _cached_at = time.monotonic()
    return schema


def live_schema_text(force: bool = False) -> str:
    """Compact schema description injected into the router prompt (no audit table)."""
    schema = get_schema(force=force)
    lines: list[str] = []
    for table in schema["tables"]:
        if table["system"]:
            continue
        lines.append(f"Table {table['name']} (~{table['approx_rows']} rows)")
        for column in table["columns"]:
            bits = [f"  {column['name']} {column['column_type']}"]
            if not column["is_nullable"]:
                bits.append("NOT NULL")
            if column["key"] == "PRI":
                bits.append("PRIMARY KEY")
            elif column["key"] == "UNI":
                bits.append("UNIQUE")
            if column.get("references"):
                bits.append(f"FK -> {column['references']}")
            if column["extra"]:
                bits.append(str(column["extra"]).upper())
            lines.append(" ".join(bits))
        lines.append("")
    return "\n".join(lines).strip()
