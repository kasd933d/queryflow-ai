"""POST /api/chat — one router call, exactly one audit row."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..limiter import limiter, rate_limit_rule
from ..schemas import ChatRequest
from ..services.router import handle_chat

router = APIRouter(tags=["chat"])


@router.post("/chat")
@limiter.limit(rate_limit_rule())
def chat(request: Request, payload: ChatRequest) -> dict:  # noqa: ARG001 - slowapi needs request
    return handle_chat(payload)
