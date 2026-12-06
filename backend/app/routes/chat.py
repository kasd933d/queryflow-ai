"""POST /api/chat — one router call, exactly one audit row."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..limiter import client_ip, ip_rate_limit_rule, limiter, rate_limit_rule
from ..schemas import ChatRequest
from ..services.auth import SessionUser, require_user
from ..services.quota import consume_daily_quota
from ..services.router import handle_chat

router = APIRouter(tags=["chat"])


@router.post("/chat")
@limiter.limit(ip_rate_limit_rule(), key_func=client_ip)
@limiter.limit(rate_limit_rule())
def chat(
    request: Request,  # noqa: ARG001 - slowapi needs request
    payload: ChatRequest,
    user: SessionUser = Depends(require_user),
) -> dict:
    # Every chat call spends provider credits, so it is capped per user per day
    # and across every user per day, even when the per-minute limits would
    # allow it. A self-registered account has the smaller share.
    consume_daily_quota(user.username, is_admin=user.is_admin)
    return handle_chat(payload, actor=user.username, is_admin=user.is_admin)
