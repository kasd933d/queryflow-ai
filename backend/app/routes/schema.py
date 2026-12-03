"""GET /api/schema — live INFORMATION_SCHEMA introspection."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..services.auth import SessionUser, require_user
from ..services.schema_service import get_schema

router = APIRouter(tags=["schema"])


@router.get("/schema")
def schema(force: bool = False, user: SessionUser = Depends(require_user)) -> dict:  # noqa: ARG001
    return get_schema(force=force)
