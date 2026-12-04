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


def consume_daily_quota(username: str) -> int:
    """Count one LLM call for the user, raising 429 once the daily cap is spent."""
    limit = int(settings.llm_daily_limit_per_user)
    if limit <= 0:
        return 0
    with write_connection() as connection:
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
    if limit > 0 and used > limit:
        raise ApiError(
            429,
            "DAILY_LIMIT_REACHED",
            f"You have reached the daily limit of {limit} AI questions."
            " It resets at 00:00 UTC.",
        )
    return used
