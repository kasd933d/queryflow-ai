"""GET /api/logs — recent AI actions from the audit table."""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..services.audit import recent_logs

router = APIRouter(tags=["logs"])

ALLOWED_INTENTS = {"AMBIGUOUS", "READ", "INSERT", "UNSUPPORTED"}
ALLOWED_STATUSES = {
    "SUCCESS",
    "FAILED",
    "BLOCKED",
    "CLARIFICATION",
    "PENDING_CONFIRMATION",
    "CANCELLED",
    "EXPIRED",
}


@router.get("/logs")
def logs(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    intent: str | None = Query(None),
    status: str | None = Query(None),
) -> dict:
    clean_intent = intent.upper() if intent and intent.upper() in ALLOWED_INTENTS else None
    clean_status = status.upper() if status and status.upper() in ALLOWED_STATUSES else None
    return recent_logs(limit=limit, offset=offset, intent=clean_intent, status=clean_status)
