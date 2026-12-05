"""SQLAlchemy engines for the three MySQL accounts.

Every piece of state that has to be correct (idempotency keys, the daily LLM
counter, audit rows, sessions) lives in MySQL, so any instance may serve any
request and a recycled instance loses nothing. Only the connection pools and the
schema cache are per process, and both are rebuilt on demand.

`qf_reader` is used for every generated read query and can only SELECT the data
tables. `qf_writer` is used for the confirmed single-row inserts. `qf_audit` owns
`ai_audit_logs` (SELECT + INSERT only), so raw prompts never pass through the
data accounts.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine

from .config import settings

_reader_engine: Engine | None = None
_writer_engine: Engine | None = None
_audit_engine: Engine | None = None


class DatabaseUnavailable(RuntimeError):
    """Raised when MySQL cannot be reached."""


def _make_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        # TiDB Cloud Starter drops public-endpoint connections that sit idle for
        # about 340 s and recommends a maximum connection lifetime of roughly
        # five minutes, so recycle well before that rather than the MySQL 8
        # default of 30 minutes. Harmless for a local MySQL.
        pool_recycle=280,
        # Small on purpose: a serverless host runs many instances, each with its
        # own three engines, and TiDB caps concurrent connections. The defaults
        # (5 + 5) suit a single long-lived uvicorn process; the deployment sets
        # these to 2 + 2 so one instance holds at most 12 connections.
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        # Do not make a request wait the 30 s default for a free connection.
        pool_timeout=settings.db_pool_timeout,
        connect_args={
            "connect_timeout": 5,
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


@contextmanager
def read_connection() -> Iterator[Connection]:
    try:
        with reader_engine().connect() as connection:
            yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - connection level failure
        from sqlalchemy.exc import DBAPIError, OperationalError

        if isinstance(exc, (OperationalError, DBAPIError)):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


@contextmanager
def write_connection() -> Iterator[Connection]:
    try:
        with writer_engine().begin() as connection:
            yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        from sqlalchemy.exc import OperationalError

        if isinstance(exc, OperationalError):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


@contextmanager
def audit_connection() -> Iterator[Connection]:
    """Read or append audit rows; this account cannot touch the data tables."""
    try:
        with audit_engine().begin() as connection:
            yield connection
    except DatabaseUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - connection level failure
        from sqlalchemy.exc import DBAPIError, OperationalError

        if isinstance(exc, (OperationalError, DBAPIError)):
            raise DatabaseUnavailable(str(exc)) from exc
        raise


def health_check() -> dict:
    """Return connection status, database name, latency and audit-account state."""
    started = time.perf_counter()
    try:
        with reader_engine().connect() as connection:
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
        with audit_engine().connect() as connection:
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
