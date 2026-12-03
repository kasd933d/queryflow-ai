"""POST /api/execute-insert and POST /api/cancel-insert."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..errors import ApiError, PreviewTokenError
from ..limiter import limiter, rate_limit_rule
from ..schemas import AuditStatus, CancelInsertRequest, ExecuteInsertRequest
from ..services.audit import log_action
from ..services.auth import SessionUser, require_user
from ..services.idempotency import idempotency_store
from ..services.insert_guard import perform_insert
from ..services.schema_service import invalidate_schema_cache
from ..services.tokens import verify_preview_token

router = APIRouter(tags=["insert"])


def _claims_or_410(token: str, prompt: str, actor: str, intent_table: str | None = None):
    try:
        return verify_preview_token(token)
    except PreviewTokenError as exc:
        # Expired or tampered previews are recorded as EXPIRED (append-only log).
        log_action(
            prompt,
            "INSERT",
            AuditStatus.EXPIRED,
            f"Preview for {intent_table}" if intent_table else None,
            actor=actor,
        )
        raise ApiError(410, "PREVIEW_EXPIRED", str(exc)) from exc


@router.post("/execute-insert", status_code=201)
@limiter.limit(rate_limit_rule())
def execute_insert(
    request: Request,  # noqa: ARG001
    payload: ExecuteInsertRequest,
    user: SessionUser = Depends(require_user),
):
    claims = _claims_or_410(
        payload.preview_id,
        f"Confirmed insert into {payload.target_table}",
        user.username,
        payload.target_table,
    )

    if claims.table != payload.target_table:
        raise ApiError(
            403,
            "TABLE_NOT_ALLOWED",
            "This preview belongs to a different table and cannot be confirmed here.",
        )

    if not claims.matches(payload.values):
        # A token issued for one preview must never authorize other data.
        log_action(
            f"Rejected insert confirmation for {claims.table}: values changed after the preview",
            "INSERT",
            AuditStatus.BLOCKED,
            actor=user.username,
        )
        raise ApiError(
            403,
            "PREVIEW_VALUES_MISMATCH",
            "These values no longer match the preview. Ask again for a fresh preview.",
        )

    cached = idempotency_store.claim(
        payload.idempotency_key, claims.table, payload.values
    )
    if cached is not None:
        return JSONResponse(status_code=201, content=cached)

    try:
        result = perform_insert(claims.table, payload.values)
    except Exception:
        # Nothing was written: free the key so a corrected retry can proceed.
        idempotency_store.release(payload.idempotency_key, claims.table, payload.values)
        raise

    try:
        audit_id = log_action(
            f"Confirmed insert into {claims.table}",
            "INSERT",
            AuditStatus.SUCCESS,
            result["executed_sql"],
            actor=user.username,
        )
    except Exception:
        # The row is already committed. Remember the response anyway so a retry
        # cannot insert a second row just because the audit write failed.
        idempotency_store.complete(
            payload.idempotency_key,
            claims.table,
            payload.values,
            {
                "status": "SUCCESS",
                "inserted_id": result["inserted_id"],
                "target_table": result["target_table"],
                "record": result["record"],
                "executed_sql": result["executed_sql"],
                "audit_log_id": 0,
            },
        )
        raise

    body = {
        "status": "SUCCESS",
        "inserted_id": result["inserted_id"],
        "target_table": result["target_table"],
        "record": result["record"],
        "executed_sql": result["executed_sql"],
        "audit_log_id": audit_id,
    }
    idempotency_store.complete(
        payload.idempotency_key, claims.table, payload.values, body
    )
    invalidate_schema_cache()
    return body


@router.post("/cancel-insert")
def cancel_insert(
    payload: CancelInsertRequest, user: SessionUser = Depends(require_user)
) -> dict:
    claims = _claims_or_410(payload.preview_id, "Cancelled insert preview", user.username)
    audit_id = log_action(
        f"Cancelled insert preview for {claims.table}",
        "INSERT",
        AuditStatus.CANCELLED,
        actor=user.username,
    )
    return {"status": "CANCELLED", "audit_log_id": audit_id}
