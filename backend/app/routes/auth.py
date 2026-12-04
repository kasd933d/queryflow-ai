"""POST /api/auth/login and GET /api/auth/me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..errors import ApiError
from ..limiter import limiter
from ..schemas import LoginRequest
from ..services.auth import SessionUser, authenticate, create_session_token, require_user

router = APIRouter(tags=["auth"])

# Deliberately tighter than the chat limit: this is the one endpoint that can be
# used to guess passwords.
LOGIN_RULE = "10/minute"


@router.post("/auth/login")
@limiter.limit(LOGIN_RULE)
def login(request: Request, payload: LoginRequest) -> dict:  # noqa: ARG001 - slowapi
    user = authenticate(payload.username, payload.password)
    if user is None:
        raise ApiError(401, "INVALID_CREDENTIALS", "Incorrect username or password.")

    token, expires_at = create_session_token(
        user.id, user.username, session_epoch=user.session_epoch
    )
    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "user": {"id": user.id, "username": user.username},
    }


@router.get("/auth/me")
def me(user: SessionUser = Depends(require_user)) -> dict:
    return {
        "user": {"id": user.id, "username": user.username},
        "expires_at": user.expires_at.isoformat(),
    }
