"""SQLAlchemy engines for the three MySQL accounts.

Every piece of state that has to be correct (idempotency keys, the daily LLM
counter, audit rows, sessions) lives in MySQL, so any instance may serve any
request and a recycled instance loses nothing. Only the connection pools and the
schema cache are per process, and both are rebuilt on demand.

`qf_reader` is used for every generated read query and can only SELECT the data
tables. `qf_writer` is used for the confirmed single-row inserts. `qf_audit` owns
`ai_audit_logs` (SELECT + INSERT only), so raw prompts never pass through the
data accounts.

A serverless host freezes instances without warning, which kills the MySQL links
inside their pools. Two things handle that: `pool_pre_ping` checks a pooled
connection at checkout, and `_connect` retries a link-level failure once after
disposing the pool. Only the connection attempt is retried, never the caller's
statement, so a write cannot be executed twice by a retry.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import InterfaceError, OperationalError

from .config import settings

logger = logging.getLogger(__name__)

_reader_engine: Engine | None = None
_writer_engine: Engine | None = None
_audit_engine: Engine | None = None
_auth_engine: Engine | None = None

# MySQL codes that mean "the link to the server failed", not "the statement was
# wrong": 2003/2006/2013 client-side, 1040/1129/1130/1203 server-side (too many
# connections, host blocked), 4031 TiDB's "connection closed by the server".
# A statement error such as TiDB's 1235 for READ ONLY is deliberately absent: it
# must surface as a query failure, not as an unavailable database.
LINK_ERROR_CODES = frozenset({1040, 1129, 1130, 1203, 2003, 2006, 2013, 4031})


class DatabaseUnavailable(RuntimeError):
    """Raised when MySQL cannot be reached."""


def _mysql_code(exc: BaseException) -> int | None:
    """Best-effort MySQL error number from a SQLAlchemy/PyMySQL exception."""
    original = getattr(exc, "orig", exc)
    args = getattr(original, "args", ()) or ()
    if args and isinstance(args[0], int):
        return int(args[0])
    return None


def is_link_error(exc: BaseException) -> bool:
    """True when the connection failed rather than the statement."""
    if isinstance(exc, (InterfaceError, OperationalError)):
        return True
    return _mysql_code(exc) in LINK_ERROR_CODES


def _connect(engine: Engine) -> Connection:
    """Open a connection, retrying a link-level failure exactly once.

    A frozen Vercel instance comes back with dead sockets in its pool.
    `pool_pre_ping` notices one at checkout; disposing the pool and dialling once
    more replaces it without surfacing `DB_UNAVAILABLE` for a single bad link.
    """
    try:
        return engine.connect()
    except Exception as exc:
        if not is_link_error(exc):
            raise
        logger.warning(
            "Database connection failed (%s); recreating the pool and retrying once",
            type(exc).__name__,
        )
        engine.dispose()
        return engine.connect()


def _make_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        # TiDB Cloud Starter closes connections that sit idle, and its docs
        # recommend a connection lifetime of about five minutes, so recycle well
        # before that rather than the MySQL 8 default of 30 minutes. Harmless for
        # a local MySQL.
        pool_recycle=280,
        # One connection per account per instance: a serverless host runs many
        # instances, each with its own three engines, and the database caps
        # concurrent connections. Overflow is off on purpose so a burst cannot
        # quietly open more.
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        # Do not make a request wait the 30 s default for a free connection.
        pool_timeout=settings.db_pool_timeout,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            "read_timeout": 30,
            "write_timeout": 30,
            # TLS settings for a cloud MySQL; empty for a local server.
            **settings.ssl_connect_args,
        },
    )


def reader_engine() -> Engine:
    global _reader_engine
    if _reader_engine is None:
        _reader_engine = _make_engine(settings.read_database_url)
    return _reader_engine


def writer_engine() -> Engine:
    global _writer_engine
    if _writer_engine is None:
        _writer_engine = _make_engine(settings.write_database_url)
    return _writer_engine


def audit_engine() -> Engine:
    global _audit_engine
    if _audit_engine is None:
        _audit_engine = _make_engine(settings.audit_database_url)
    return _audit_engine


def auth_engine() -> Engine:
    global _auth_engine
    if _auth_engine is None:
        _auth_engine = _make_engine(settings.auth_database_url)
    return _auth_engine


@contextmanager
def read_connection() -> Iterator[Connection]:
    try:
        with _connect(reader_engine()) as connection:
            yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - link failure becomes a 503
        if is_link_error(exc):
            raise DatabaseUnavailable(str(exc)) from exc
        # A statement error belongs to the query layer (SQL Guard maps it to
        # QUERY_FAILED); calling it "database unavailable" hides the truth.
        raise


@contextmanager
def write_connection() -> Iterator[Connection]:
    try:
        with _connect(writer_engine()) as connection:
            with connection.begin():
                yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        if is_link_error(exc):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


@contextmanager
def audit_connection() -> Iterator[Connection]:
    """Read or append audit rows; this account cannot touch the data tables."""
    try:
        with _connect(audit_engine()) as connection:
            with connection.begin():
                yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - link failure becomes a 503
        if is_link_error(exc):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


@contextmanager
def auth_connection() -> Iterator[Connection]:
    """Registration only: SELECT + INSERT on app_users, nothing else."""
    try:
        with _connect(auth_engine()) as connection:
            with connection.begin():
                yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        if is_link_error(exc):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


def health_check() -> dict:
    """Return connection status, database name, latency and audit-account state."""
    started = time.perf_counter()
    try:
        with _connect(reader_engine()) as connection:
            name = connection.exec_driver_sql("SELECT DATABASE()").scalar()
    except Exception:  # noqa: BLE001 - health must never raise
        return {
            "connected": False,
            "name": settings.db_name,
            "latency_ms": None,
            "audit_connected": False,
        }

    latency = round((time.perf_counter() - started) * 1000, 1)

    # Every request also writes an audit row, so a broken audit account is a
    # degraded service rather than a fully healthy one.
    try:
        with _connect(audit_engine()) as connection:
            connection.exec_driver_sql("SELECT 1")
        audit_connected = True
    except Exception:  # noqa: BLE001
        audit_connected = False

    return {
        "connected": True,
        "name": name or settings.db_name,
        "latency_ms": latency,
        "audit_connected": audit_connected,
    }
