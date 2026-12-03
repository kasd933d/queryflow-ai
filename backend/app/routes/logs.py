"""GET /api/logs — recent AI actions from the audit table, for the signed-in user."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..services.audit import recent_logs
from ..services.auth import SessionUser, require_user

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
    user: SessionUser = Depends(require_user),
) -> dict:
    clean_intent = intent.upper() if intent and intent.upper() in ALLOWED_INTENTS else None
    clean_status = status.upper() if status and status.upper() in ALLOWED_STATUSES else None
    # Scoped to the caller: another user's prompts are not readable through here.
    return recent_logs(
        limit=limit,
        offset=offset,
        intent=clean_intent,
        status=clean_status,
        actor=user.username,
    )
