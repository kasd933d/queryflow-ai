"""POST /api/auth/login, POST /api/auth/register and GET /api/auth/me."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request

from ..config import settings
from ..errors import ApiError
from ..limiter import client_ip, limiter
from ..schemas import LoginRequest, RegisterRequest
from ..services import signup
from ..services.auth import SessionUser, authenticate, create_session_token, require_user

router = APIRouter(tags=["auth"])
logger = logging.getLogger(__name__)

# Deliberately tighter than the chat limit: this is the one endpoint that can be
# used to guess passwords.
LOGIN_RULE = "10/minute"


def signup_rate_limit_rule() -> str:
    """Per-IP sign-up budget, read on each request so SIGNUP_RATE_LIMIT_PER_HOUR works."""
    per_hour = int(settings.signup_rate_limit_per_hour)
    if per_hour <= 0:
        return "1000000/hour"
    return f"{per_hour}/hour"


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


@router.post("/auth/register", status_code=201)
@limiter.limit(signup_rate_limit_rule, key_func=client_ip)
def register(request: Request, payload: RegisterRequest) -> dict:
    """Create a normal account and sign it in with the same token shape as login."""
    signup.ensure_signup_allowed()

    if payload.website.strip():
        # Honeypot: a browser never fills this hidden field. Answer like any
        # other rejected form and create nothing.
        logger.info("Sign-up honeypot triggered from %s", client_ip(request))
        raise ApiError(
            400,
            "SIGNUP_REJECTED",
            "The form could not be submitted. Please try again.",
        )

    signup.verify_turnstile(payload.turnstile_token, client_ip(request))
    user_id, username = signup.create_account(
        payload.username, payload.email, payload.password
    )
    token, expires_at = create_session_token(user_id, username, session_epoch=0)
    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "user": {"id": user_id, "username": username},
    }


@router.get("/auth/me")
def me(user: SessionUser = Depends(require_user)) -> dict:
    return {
        "user": {"id": user.id, "username": user.username},
        "expires_at": user.expires_at.isoformat(),
    }
