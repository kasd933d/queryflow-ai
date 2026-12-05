"""SQL Guard: the security boundary for every model-produced SELECT.

The guard runs before MySQL sees anything, and the read connection uses an
account that only has SELECT privileges, so a guard bug is still not a write.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, time as time_type, timedelta
from decimal import Decimal
from typing import Any

import sqlglot
from sqlalchemy.exc import DBAPIError

from ..config import settings
from ..db import DatabaseUnavailable, read_connection
from ..errors import SqlExecutionError, SqlGuardError

logger = logging.getLogger(__name__)

ALLOWED_TABLES = {"customers", "products", "orders"}
BLOCKED_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}

BANNED_KEYWORDS = (
    "DROP",
    "TRUNCATE",
    "DELETE",
    "UPDATE",
    "ALTER",
    "CREATE",
    "GRANT",
    "REVOKE",
    "LOAD_FILE",
    "SLEEP",
    "BENCHMARK",
    "GET_LOCK",
)
BANNED_PHRASES = ("REPLACE INTO", "INTO OUTFILE", "INTO DUMPFILE")
BANNED_FUNCTIONS = {"sleep", "benchmark", "get_lock", "load_file", "release_lock"}

RETRYABLE_MYSQL_CODES = {1064, 1054, 1146, 1052, 1111}

MAX_SQL_LENGTH = 20000


@dataclass
class GuardedQuery:
    sql: str
    params: list[Any] = field(default_factory=list)
    limited: bool = False


@dataclass
class ExecutedQuery:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
    executed_sql: str
    params: list[Any]
    elapsed_ms: int


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def serialize_value(value: Any) -> Any:
    """Convert DB values to JSON-safe primitives (DECIMAL stays exact as a string)."""
    if value is None or isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date, time_type)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return str(value)


def mask_string_literals(sql: str) -> str:
    """Blank out the inside of quoted literals so keyword scans cannot be spoofed."""
    out: list[str] = []
    quote: str | None = None
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        if quote is not None:
            if char == "\\" and quote in ("'", '"'):
                index += 2
                continue
            if char == quote:
                if index + 1 < length and sql[index + 1] == quote:
                    index += 2
                    continue
                quote = None
                out.append(char)
                index += 1
                continue
            out.append(" ")
            index += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
            out.append(char)
            index += 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def substitute_placeholders(sql: str) -> str:
    """Replace `%s` markers outside literals with `?` before parsing.

    sqlglot reads MySQL `%` as the modulo operator, so raw `%s` placeholders
    would otherwise make every parameterized query unparseable.
    """
    out: list[str] = []
    quote: str | None = None
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        if quote is not None:
            out.append(char)
            if char == "\\" and quote in ("'", '"') and index + 1 < length:
                out.append(sql[index + 1])
                index += 2
                continue
            if char == quote:
                if index + 1 < length and sql[index + 1] == quote:
                    out.append(sql[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
            out.append(char)
            index += 1
            continue
        if char == "%" and index + 1 < length and sql[index + 1] in ("s", "S"):
            out.append("?")
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _limit_value(root: Any) -> int | None:
    limit_node = root.args.get("limit") if hasattr(root, "args") else None
    if limit_node is None:
        return None
    expression = limit_node.args.get("expression") or limit_node.args.get("this")
    if isinstance(expression, sqlglot.exp.Literal) and str(expression.this).isdigit():
        return int(expression.this)
    return None


def validate(sql: str | None, params: list[Any] | None) -> GuardedQuery:
    """Validate a model-produced statement or raise SqlGuardError."""
    raw_sql = (sql or "").strip()
    raw_params = list(params or [])

    if not raw_sql:
        raise SqlGuardError("The generated query was empty.")
    if len(raw_sql) > MAX_SQL_LENGTH:
        raise SqlGuardError("The generated query was too long.")

    masked = mask_string_literals(raw_sql)

    if not masked.strip():
        raise SqlGuardError("The generated query was empty.")

    # 1. comments
    if "--" in masked or "#" in masked or "/*" in masked or "*/" in masked:
        raise SqlGuardError("Comments are not allowed in generated SQL.")

    # 2. exactly one statement
    body = masked.strip()
    if body.endswith(";"):
        body = body[:-1]
    if ";" in body:
        raise SqlGuardError("Only a single statement is allowed.")

    # 3. keyword backstop outside literals
    upper = masked.upper()
    for keyword in BANNED_KEYWORDS:
        if re.search(rf"\b{keyword}\b", upper):
            raise SqlGuardError("That request would change data, and QueryFlow AI only runs read-only queries.")
    for phrase in BANNED_PHRASES:
        if phrase in upper:
            raise SqlGuardError("That request would change data, and QueryFlow AI only runs read-only queries.")
    if "@@" in masked:
        raise SqlGuardError("System variables are not allowed in generated SQL.")
    if re.search(r"%[^s]", raw_sql):
        raise SqlGuardError(
            "Literal percent signs are not allowed; pass LIKE patterns as parameters."
        )

    # 4. parse: exactly one expression, rooted at SELECT or UNION
    try:
        parseable_sql = substitute_placeholders(raw_sql)
        statements = [
            statement for statement in sqlglot.parse(parseable_sql, read="mysql") if statement
        ]
    except Exception as exc:  # noqa: BLE001 - parse failures are blocked, not retried
        raise SqlGuardError("The generated query could not be parsed safely.") from exc

    if len(statements) != 1:
        raise SqlGuardError("Only a single statement is allowed.")

    root = statements[0]
    if not isinstance(root, (sqlglot.exp.Select, sqlglot.exp.Union)):
        raise SqlGuardError("That request would change data, and QueryFlow AI only runs read-only queries.")

    # 5. walk the AST for write/DDL/locking nodes
    write_nodes = tuple(
        node
        for node in (
            getattr(sqlglot.exp, "Insert", None),
            getattr(sqlglot.exp, "Update", None),
            getattr(sqlglot.exp, "Delete", None),
            getattr(sqlglot.exp, "Drop", None),
            getattr(sqlglot.exp, "Alter", None),
            getattr(sqlglot.exp, "Create", None),
            getattr(sqlglot.exp, "TruncateTable", None),
            getattr(sqlglot.exp, "Command", None),
            getattr(sqlglot.exp, "Set", None),
            getattr(sqlglot.exp, "Use", None),
            getattr(sqlglot.exp, "Grant", None),
            getattr(sqlglot.exp, "Revoke", None),
            getattr(sqlglot.exp, "Into", None),
            getattr(sqlglot.exp, "Lock", None),
            getattr(sqlglot.exp, "Merge", None),
            getattr(sqlglot.exp, "Transaction", None),
        )
        if node is not None
    )

    for node in root.walk():
        if write_nodes and isinstance(node, write_nodes):
            raise SqlGuardError("That request would change data, and QueryFlow AI only runs read-only queries.")
        if isinstance(node, sqlglot.exp.Anonymous):
            if str(node.name).lower() in BANNED_FUNCTIONS:
                raise SqlGuardError("That function is not allowed in generated SQL.")

    # 6. table allowlist (CTE names are resolved inside this statement, so they are
    #    allowed as references; the CTE bodies' real tables are walked separately)
    cte_names = {str(cte.alias_or_name).lower() for cte in root.find_all(sqlglot.exp.CTE)}
    for table in root.find_all(sqlglot.exp.Table):
        schema = table.args.get("db") or table.args.get("catalog")
        schema_name = str(schema).lower() if schema else ""
        if schema_name and (schema_name in BLOCKED_SCHEMAS or schema_name != settings.db_name.lower()):
            raise SqlGuardError("Only the queryflow tables are available.")
        name = (table.name or "").lower()
        if not name:
            raise SqlGuardError("Unnamed tables are not allowed.")
        if name in cte_names and not schema_name:
            continue
        if name not in ALLOWED_TABLES:
            raise SqlGuardError("Only the customers, products and orders tables can be queried.")

    # 7. parameter contract
    for value in raw_params:
        if isinstance(value, bool):
            continue
        if not isinstance(value, (str, int, float)):
            raise SqlGuardError("Query parameters must be strings, integers or decimals.")
    placeholder_count = masked.count("%s")
    if placeholder_count != len(raw_params):
        raise SqlGuardError(
            "The generated query has a mismatched number of parameters and placeholders."
        )

    # 8. row cap
    limited_sql = raw_sql
    limited = False
    cap = max(1, int(settings.max_rows))
    limit_value = _limit_value(root)

    if limit_value is None:
        trimmed = raw_sql.rstrip().rstrip(";").rstrip()
        limited_sql = f"{trimmed} LIMIT {cap + 1}"
        limited = True
    elif limit_value > cap:
        trimmed = raw_sql.rstrip().rstrip(";").rstrip()
        limited_sql = f"SELECT * FROM ({trimmed}) AS qf_limited LIMIT {cap + 1}"
        limited = True

    return GuardedQuery(sql=limited_sql, params=raw_params, limited=limited)


def _mysql_error(exc: DBAPIError) -> tuple[int | None, str]:
    original = getattr(exc, "orig", None)
    args = getattr(original, "args", ()) or ()
    code: int | None = None
    message = ""
    if args:
        if isinstance(args[0], int):
            code = int(args[0])
            message = str(args[1]) if len(args) > 1 else str(exc)
        else:
            message = str(args[0])
    if not message:
        message = str(exc)
    return code, message


def _enforce_read_only(connection) -> None:
    """Best-effort read-only session; the account itself is the boundary.

    `qf_reader` only holds SELECT grants, so a guard bug still cannot write. TiDB
    implements `SET TRANSACTION READ ONLY` as a no-op and rejects the statement
    with error 1235 unless `tidb_enable_noop_functions` is on, which is why this
    must never fail the query (it used to be reported as DB_UNAVAILABLE).
    """
    try:
        connection.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
    except DBAPIError as exc:
        logger.debug("This server does not support a read-only session: %s", exc)


def _apply_timeout(connection) -> None:
    """Apply a statement timeout (MySQL 8 or MariaDB wording), best effort."""
    timeout_ms = int(settings.query_timeout_ms)
    if timeout_ms <= 0:
        return
    try:
        connection.exec_driver_sql(f"SET SESSION MAX_EXECUTION_TIME = {timeout_ms}")
        return
    except DBAPIError:
        pass
    try:
        connection.exec_driver_sql(f"SET SESSION max_statement_time = {timeout_ms / 1000:.3f}")
    except DBAPIError:
        logger.warning("This server does not support a per-session statement timeout.")


def execute(guarded: GuardedQuery) -> ExecutedQuery:
    """Run a validated SELECT on the read-only connection with row cap + timeout."""
    started = time.perf_counter()
    try:
        with read_connection() as connection:
            _enforce_read_only(connection)
            _apply_timeout(connection)
            if guarded.params:
                result = connection.exec_driver_sql(guarded.sql, tuple(guarded.params))
            else:
                # No params: call without a parameter argument so a stray '%' cannot
                # break PyMySQL formatting.
                result = connection.exec_driver_sql(guarded.sql)
            columns = [str(column) for column in result.keys()]
            raw_rows = result.fetchall()
    except DatabaseUnavailable:
        raise
    except DBAPIError as exc:
        code, message = _mysql_error(exc)
        raise SqlExecutionError(code, message, retryable=code in RETRYABLE_MYSQL_CODES) from exc

    cap = max(1, int(settings.max_rows))
    truncated = len(raw_rows) > cap
    rows = [[serialize_value(value) for value in row] for row in raw_rows[:cap]]
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    return ExecutedQuery(
        columns=columns,
        rows=rows,
        truncated=truncated,
        executed_sql=guarded.sql,
        params=guarded.params,
        elapsed_ms=elapsed_ms,
    )
