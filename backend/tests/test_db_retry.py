"""Connection retry behaviour for a serverless host.

The deployment sits behind links that TiDB, its public endpoint or a frozen Vercel
instance can drop at any time, so `db._connect` retries the *connection* exactly
once. It must never retry a statement (a write would run twice) and never treat a
statement error as an outage.
"""

from __future__ import annotations

from sqlalchemy.exc import NotSupportedError, OperationalError

import pytest

from app import db
from app.services import sql_guard


class FakeEngine:
    """Minimal stand-in for a SQLAlchemy Engine."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.attempts = 0
        self.disposed = 0

    def connect(self):
        self.attempts += 1
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def dispose(self):
        self.disposed += 1


class FakeOriginal(Exception):
    """Stands in for pymysql's error, whose args are (code, message)."""


def link_error() -> OperationalError:
    return OperationalError("SELECT 1", {}, FakeOriginal(2013, "Lost connection to MySQL server"))


def test_link_failure_is_retried_once_and_the_pool_is_disposed():
    connection = object()
    engine = FakeEngine([link_error(), connection])

    assert db._connect(engine) is connection  # noqa: SLF001 - the unit under test
    assert engine.attempts == 2
    assert engine.disposed == 1


def test_a_second_link_failure_is_not_retried_again():
    engine = FakeEngine([link_error(), link_error()])

    with pytest.raises(OperationalError):
        db._connect(engine)  # noqa: SLF001
    assert engine.attempts == 2


def test_statement_errors_are_not_retried():
    # The production bug: TiDB answers `SET SESSION TRANSACTION READ ONLY` with
    # 1235 because READ ONLY is a no-op function there. That is the statement's
    # fault, so it must surface as a query error, not cost a second round trip.
    statement_error = NotSupportedError(
        "SET SESSION TRANSACTION READ ONLY",
        {},
        FakeOriginal(
            1235,
            "function READ ONLY has only noop implementation in tidb now,"
            " use tidb_enable_noop_functions to enable these functions",
        ),
    )
    engine = FakeEngine([statement_error, object()])

    assert not db.is_link_error(statement_error)
    with pytest.raises(NotSupportedError):
        db._connect(engine)  # noqa: SLF001
    assert engine.attempts == 1
    assert engine.disposed == 0


def test_read_connection_maps_a_link_failure_to_database_unavailable(monkeypatch):
    engine = FakeEngine([link_error()])
    monkeypatch.setattr(db, "reader_engine", lambda: engine)

    with pytest.raises(db.DatabaseUnavailable):
        with db.read_connection():
            raise AssertionError("the connection should never open")

    assert engine.attempts == 2


def test_enforcing_read_only_is_best_effort():
    class RefusingConnection:
        def exec_driver_sql(self, statement):
            raise NotSupportedError(statement, {}, FakeOriginal(1235, "noop function"))

    # TiDB refuses the statement; the query must still run (qf_reader has no
    # write grants, so the account is the real boundary).
    sql_guard._enforce_read_only(RefusingConnection())  # noqa: SLF001
