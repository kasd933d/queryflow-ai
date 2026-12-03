"""Append-only audit logging (one new row per state change)."""

from __future__ import annotations

import logging
import re

from ..db import audit_connection
from ..errors import ApiError
from ..schemas import AuditStatus, Intent

logger = logging.getLogger(__name__)

AUDIT_TABLE = "ai_audit_logs"

# Audit rows hold raw prompts, so the obvious identifiers are masked before the
# write. Prompts are display-only, so over-redacting an ID-shaped number is the
# safe direction. Emails are masked first so the phone pattern never sees them.
_PII_PATTERNS = (
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (
        re.compile(
            r"(?<![\w+])(?:\+\d[\d\s().-]{7,}\d"
            r"|(?:\(\d{3}\)|\d{3,4})[\s.-]?\d{3,4}[\s.-]?\d{3,4})(?![\w])"
        ),
        "[phone]",
    ),
)


def redact_pii(text: str) -> str:
    """Mask email addresses and phone numbers in free text."""
    for pattern, placeholder in _PII_PATTERNS:
        text = pattern.sub(placeholder, text)
    return text


def log_action(
    prompt: str,
    intent: Intent | str,
    status: AuditStatus | str,
    generated_sql: str | None = None,
    actor: str = "system",
) -> int:
    """Insert one audit row and return its id. PII is masked, then truncated."""
    intent_value = intent.value if isinstance(intent, Intent) else str(intent)
    status_value = status.value if isinstance(status, AuditStatus) else str(status)
    clean_prompt = redact_pii(prompt or "")[:2000]
    clean_sql = redact_pii(generated_sql or "")[:8000] or None

    try:
        with audit_connection() as connection:
            result = connection.exec_driver_sql(
                "INSERT INTO ai_audit_logs"
                " (user_prompt, intent_type, generated_sql, execution_status, app_user)"
                " VALUES (%s, %s, %s, %s, %s)",
                (clean_prompt, intent_value, clean_sql, status_value, (actor or "system")[:64]),
            )
            return int(result.lastrowid or 0)
    except Exception as exc:  # noqa: BLE001 - audit failure must be actionable, not silent
        from ..db import DatabaseUnavailable

        if isinstance(exc, DatabaseUnavailable):
            raise
        logger.error("Failed to write audit row (%s)", type(exc).__name__)
        raise ApiError(500, "INTERNAL_ERROR", "Could not record the audit log entry.") from exc


def recent_logs(
    limit: int = 20,
    offset: int = 0,
    intent: str | None = None,
    status: str | None = None,
    actor: str | None = None,
) -> dict:
    """Read the audit trail through the dedicated audit account.

    `actor` scopes the feed to one signed-in user; internal callers may omit it.
    """

    where: list[str] = []
    params: list[object] = []
    if actor:
        where.append("app_user = %s")
        params.append(actor)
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
            "SELECT id, user_prompt, intent_type, generated_sql, execution_status, app_user, created_at"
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
                "app_user": row["app_user"],
                "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created),
            }
        )
    return {"total": int(total or 0), "items": items}


def purge_old_logs(connection, retention_days: int, dry_run: bool = False) -> int:
    """Delete audit rows older than the retention window.

    `connection` must belong to an admin account: every app account is denied
    DELETE on the audit table, so the caller supplies the connection (see
    `scripts/purge_audit_logs.py`). Returns the number of rows matched/deleted.
    """
    days = max(int(retention_days), 1)
    where = " WHERE created_at < NOW() - INTERVAL %s DAY"
    if dry_run:
        total = connection.exec_driver_sql(
            f"SELECT COUNT(*) FROM {AUDIT_TABLE}{where}", (days,)
        ).scalar()
        return int(total or 0)
    result = connection.exec_driver_sql(f"DELETE FROM {AUDIT_TABLE}{where}", (days,))
    return int(result.rowcount or 0)
