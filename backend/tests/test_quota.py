"""Daily LLM quota tests: the counter increments and the cap rejects (no MySQL)."""

from __future__ import annotations

import contextlib

import pytest

from app.errors import ApiError
from app.services import quota


class FakeConnection:
    def __init__(self, used: int = 0):
        self.used = used
        self.statements: list[str] = []

    def exec_driver_sql(self, sql, params=None):
        self.statements.append(" ".join(sql.split()))

        class Result:
            def __init__(self, value):
                self.value = value

            def scalar(self):
                return self.value

        if sql.strip().upper().startswith("INSERT"):
            self.used += 1
            return Result(None)
        return Result(self.used)


def use_connection(monkeypatch, connection):
    @contextlib.contextmanager
    def fake_write_connection():
        yield connection

    monkeypatch.setattr(quota, "write_connection", fake_write_connection)


def set_limit(monkeypatch, limit: int):
    monkeypatch.setattr(quota.settings, "llm_daily_limit_per_user", limit)


def test_counter_increments_and_returns_the_new_total(monkeypatch):
    set_limit(monkeypatch, 5)
    connection = FakeConnection(used=2)
    use_connection(monkeypatch, connection)

    assert quota.consume_daily_quota("sara") == 3
    assert "ON DUPLICATE KEY UPDATE request_count = request_count + 1" in connection.statements[0]
    assert connection.statements[1].startswith("SELECT request_count")


def test_cap_rejects_the_call_after_the_limit_is_spent(monkeypatch):
    set_limit(monkeypatch, 2)
    use_connection(monkeypatch, FakeConnection(used=2))

    with pytest.raises(ApiError) as spent:
        quota.consume_daily_quota("sara")

    assert spent.value.status_code == 429
    assert spent.value.code == "DAILY_LIMIT_REACHED"


def test_zero_limit_disables_the_counter_entirely(monkeypatch):
    set_limit(monkeypatch, 0)

    @contextlib.contextmanager
    def exploding_connection():
        raise AssertionError("the counter must not be touched when disabled")
        yield  # pragma: no cover

    monkeypatch.setattr(quota, "write_connection", exploding_connection)

    assert quota.consume_daily_quota("sara") == 0
