"""Per-user daily cap on LLM calls (abuse protection for a public deployment).

The counter lives in MySQL so the cap survives restarts and is shared by every
uvicorn worker. `qf_writer` owns the table; the counter is incremented before the
provider is called, and a rejected call leaves the stored count at the cap.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import settings
from ..db import write_connection
from ..errors import ApiError

COUNTER_TABLE = "llm_daily_usage"


def _today() -> str:
    # UTC so the cap resets at the same moment for every deployment.
    return datetime.now(timezone.utc).date().isoformat()


def daily_usage(username: str) -> int:
    """LLM calls this user has made today (UTC)."""
    with write_connection() as connection:
        used = connection.exec_driver_sql(
            f"SELECT request_count FROM {COUNTER_TABLE}"
            " WHERE app_user = %s AND usage_date = %s",
            (username, _today()),
        ).scalar()
    return int(used or 0)


def daily_limit_for(is_admin: bool = False) -> int:
    """The operator's account keeps the full cap; self-registered users get less."""
    if is_admin:
        return int(settings.llm_daily_limit_per_user)
    return int(settings.signup_llm_daily_limit)


def global_usage_today(connection) -> int:
    """Every LLM call by every user today, summed from the per-user counters."""
    total = connection.exec_driver_sql(
        f"SELECT COALESCE(SUM(request_count), 0) FROM {COUNTER_TABLE}"
        " WHERE usage_date = %s",
        (_today(),),
    ).scalar()
    return int(total or 0)


def consume_daily_quota(username: str, is_admin: bool = False) -> int:
    """Count one LLM call, raising 429 once a per-user or global cap is spent."""
    limit = daily_limit_for(is_admin)
    global_limit = int(settings.global_llm_daily_limit)
    if limit <= 0 and global_limit <= 0:
        return 0

    with write_connection() as connection:
        # Checked before the provider is called, so a spent demo never spends a
        # token: the friendly "try tomorrow" message is free.
        if global_limit > 0 and global_usage_today(connection) >= global_limit:
            raise ApiError(
                429,
                "GLOBAL_LIMIT_REACHED",
                "The shared daily demo limit has been reached. Please come back tomorrow.",
            )

        if limit <= 0:
            return 0

        connection.exec_driver_sql(
            f"INSERT INTO {COUNTER_TABLE} (app_user, usage_date, request_count)"
            " VALUES (%s, %s, 1)"
            " ON DUPLICATE KEY UPDATE request_count = request_count + 1",
            (username, _today()),
        )
        used = connection.exec_driver_sql(
            f"SELECT request_count FROM {COUNTER_TABLE}"
            " WHERE app_user = %s AND usage_date = %s",
            (username, _today()),
        ).scalar()

    used = int(used or 1)
    if used > limit:
        raise ApiError(
            429,
            "DAILY_LIMIT_REACHED",
            f"You have reached today's limit of {limit} AI questions."
            " It resets at 00:00 UTC.",
        )
    return used
