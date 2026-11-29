"""Append-only audit logging (one new row per state change)."""

from __future__ import annotations

import logging

from ..db import audit_connection
from ..errors import ApiError
from ..schemas import AuditStatus, Intent

logger = logging.getLogger(__name__)

AUDIT_TABLE = "ai_audit_logs"


def log_action(
    prompt: str,
    intent: Intent | str,
    status: AuditStatus | str,
    generated_sql: str | None = None,
) -> int:
    """Insert one audit row and return its id. Prompts are truncated defensively."""
    intent_value = intent.value if isinstance(intent, Intent) else str(intent)
    status_value = status.value if isinstance(status, AuditStatus) else str(status)
    clean_prompt = (prompt or "")[:2000]
    clean_sql = (generated_sql or "")[:8000] or None

    try:
        with audit_connection() as connection:
            result = connection.exec_driver_sql(
                "INSERT INTO ai_audit_logs (user_prompt, intent_type, generated_sql, execution_status)"
                " VALUES (%s, %s, %s, %s)",
                (clean_prompt, intent_value, clean_sql, status_value),
            )
            return int(result.lastrowid or 0)
    except Exception as exc:  # noqa: BLE001 - audit failure must be actionable, not silent
        from ..db import DatabaseUnavailable

        if isinstance(exc, DatabaseUnavailable):
            raise
        logger.error("Failed to write audit row (%s)", type(exc).__name__)
        raise ApiError(500, "INTERNAL_ERROR", "Could not record the audit log entry.") from exc


def recent_logs(
    limit: int = 20, offset: int = 0, intent: str | None = None, status: str | None = None
) -> dict:
    """Read the audit trail through the dedicated audit account."""

    where: list[str] = []
    params: list[object] = []
    if intent:
        where.append("intent_type = %s")
        params.append(intent)
    if status:
        where.append("execution_status = %s")
        params.append(status)

    clause = f" WHERE {' AND '.join(where)}" if where else ""

    with audit_connection() as connection:
        total = connection.exec_driver_sql(
            f"SELECT COUNT(*) AS total FROM ai_audit_logs{clause}", tuple(params)
        ).scalar()
        rows = connection.exec_driver_sql(
            "SELECT id, user_prompt, intent_type, generated_sql, execution_status, created_at"
            f" FROM ai_audit_logs{clause} ORDER BY id DESC LIMIT %s OFFSET %s",
            (*params, limit, offset),
        ).mappings().all()

    items = []
    for row in rows:
        created = row["created_at"]
        items.append(
            {
                "id": int(row["id"]),
                "user_prompt": row["user_prompt"],
                "intent_type": row["intent_type"],
                "generated_sql": row["generated_sql"],
                "execution_status": row["execution_status"],
                "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created),
            }
        )
    return {"total": int(total or 0), "items": items}


def purge_old_logs(retention_days: int) -> int:
    """Admin purge helper (run manually; the app accounts cannot DELETE)."""
    raise RuntimeError(
        "This must be run manually as a MySQL admin: "
        f"DELETE FROM ai_audit_logs WHERE created_at < NOW() - INTERVAL {int(retention_days)} DAY;"
    )
