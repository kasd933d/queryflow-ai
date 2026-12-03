"""GET /api/health and GET /api/models for the header."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..config import settings
from ..db import health_check
from ..llm.base import provider_catalog
from ..services.auth import SessionUser, require_user

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    database = health_check()
    if not database["connected"]:
        status = "down"
    elif database.get("audit_connected") is False:
        status = "degraded"
    else:
        status = "ok"
    return {"status": status, "database": database}


@router.get("/models")
def models(user: SessionUser = Depends(require_user)) -> dict:  # noqa: ARG001
    catalog = provider_catalog()
    configured = [provider for provider in catalog if provider["configured"]]

    provider_id = settings.default_provider
    if not any(provider["id"] == provider_id and provider["configured"] for provider in catalog):
        provider_id = configured[0]["id"] if configured else settings.default_provider

    provider_entry = next((p for p in catalog if p["id"] == provider_id), None)
    models_for_provider = provider_entry["models"] if provider_entry else []
    model = settings.default_model
    if models_for_provider and model not in models_for_provider:
        model = models_for_provider[0]

    return {
        "default": {"provider": provider_id, "model": model},
        "providers": catalog,
    }
