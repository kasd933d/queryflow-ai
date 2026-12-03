"""POST /api/chat — one router call, exactly one audit row."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..limiter import limiter, rate_limit_rule
from ..schemas import ChatRequest
from ..services.auth import SessionUser, require_user
from ..services.router import handle_chat

router = APIRouter(tags=["chat"])


@router.post("/chat")
@limiter.limit(rate_limit_rule())
def chat(
    request: Request,  # noqa: ARG001 - slowapi needs request
    payload: ChatRequest,
    user: SessionUser = Depends(require_user),
) -> dict:
    return handle_chat(payload, actor=user.username)
