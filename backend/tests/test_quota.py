"""Daily LLM quota tests: per-role caps, the global cap, and the ordering."""

from __future__ import annotations

import contextlib

import pytest

from app.errors import ApiError
from app.services import quota


class FakeConnection:
    def __init__(self, used: int = 0, total: int | None = None):
        self.used = used
        self.total = used if total is None else total
        self.statements: list[str] = []

    def exec_driver_sql(self, sql, params=None):
        normalized = " ".join(sql.split())
        self.statements.append(normalized)

        class Result:
            def __init__(self, value):
                self.value = value

            def scalar(self):
                return self.value

        if normalized.upper().startswith("INSERT"):
            self.used += 1
            return Result(None)
        if "SUM(" in normalized.upper():
            return Result(self.total)
        return Result(self.used)


def use_connection(monkeypatch, connection):
    @contextlib.contextmanager
    def fake_write_connection():
        yield connection

    monkeypatch.setattr(quota, "write_connection", fake_write_connection)


def set_limits(monkeypatch, *, per_user=0, signup=0, global_limit=0):
    monkeypatch.setattr(quota.settings, "llm_daily_limit_per_user", per_user)
    monkeypatch.setattr(quota.settings, "signup_llm_daily_limit", signup)
    monkeypatch.setattr(quota.settings, "global_llm_daily_limit", global_limit)


def test_counter_increments_and_returns_the_new_total(monkeypatch):
    set_limits(monkeypatch, per_user=5, global_limit=300)
    connection = FakeConnection(used=2)
    use_connection(monkeypatch, connection)

    assert quota.consume_daily_quota("sara", is_admin=True) == 3
    insert = next(s for s in connection.statements if s.startswith("INSERT"))
    assert "ON DUPLICATE KEY UPDATE request_count = request_count + 1" in insert
    assert any(s.startswith("SELECT request_count") for s in connection.statements)


def test_cap_rejects_the_call_after_the_limit_is_spent(monkeypatch):
    set_limits(monkeypatch, per_user=2, global_limit=300)
    use_connection(monkeypatch, FakeConnection(used=2))

    with pytest.raises(ApiError) as spent:
        quota.consume_daily_quota("sara", is_admin=True)

    assert spent.value.status_code == 429
    assert spent.value.code == "DAILY_LIMIT_REACHED"


def test_zero_limits_disable_the_counter_entirely(monkeypatch):
    set_limits(monkeypatch, per_user=0, signup=0, global_limit=0)

    @contextlib.contextmanager
    def exploding_connection():
        raise AssertionError("the counter must not be touched when disabled")
        yield  # pragma: no cover

    monkeypatch.setattr(quota, "write_connection", exploding_connection)

    assert quota.consume_daily_quota("sara") == 0


def test_a_self_registered_user_gets_the_smaller_share(monkeypatch):
    set_limits(monkeypatch, per_user=100, signup=20)

    assert quota.daily_limit_for(is_admin=True) == 100
    assert quota.daily_limit_for(is_admin=False) == 20


def test_global_cap_blocks_before_the_provider_and_before_counting(monkeypatch):
    """The shared demo cap must answer 429 without spending a token."""
    set_limits(monkeypatch, per_user=100, signup=20, global_limit=300)
    connection = FakeConnection(used=3, total=300)
    use_connection(monkeypatch, connection)

    with pytest.raises(ApiError) as exhausted:
        quota.consume_daily_quota("sara", is_admin=False)

    assert exhausted.value.status_code == 429
    assert exhausted.value.code == "GLOBAL_LIMIT_REACHED"
    # The global check happened before the per-user increment.
    assert not any(s.startswith("INSERT") for s in connection.statements)
