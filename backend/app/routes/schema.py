"""GET /api/schema — live INFORMATION_SCHEMA introspection."""

from __future__ import annotations

from fastapi import APIRouter

from ..services.schema_service import get_schema

router = APIRouter(tags=["schema"])


@router.get("/schema")
def schema(force: bool = False) -> dict:
    return get_schema(force=force)
