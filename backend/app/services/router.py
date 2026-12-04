"""Chat orchestration: router -> guard -> MySQL -> audit."""

from __future__ import annotations

import logging
from typing import Any

from ..config import settings
from ..db import DatabaseUnavailable
from ..errors import ApiError, LlmError, SqlExecutionError, SqlGuardError
from ..llm import get_provider
from ..llm.prompts import build_correction_messages, build_router_messages, build_system_prompt
from ..schemas import AIDecision, AuditStatus, ChatRequest, Intent
from . import insert_guard, sql_guard
from .audit import log_action
from .schema_service import live_schema_text

logger = logging.getLogger(__name__)

BLOCKED_MESSAGE = "That request would change data, and QueryFlow AI only runs read-only queries."
QUERY_FAILED_MESSAGE = (
    "I validated the query but MySQL could not run it. Please rephrase the question or try again."
)


def count_clarification_turns(history) -> int:
    return sum(1 for item in history if getattr(item, "kind", None) == "clarification")


def _decision_json(decision: AIDecision) -> dict:
    return decision.model_dump(mode="json")


def _error_result(
    decision: AIDecision, message: str, code: str, audit_id: int
) -> dict[str, Any]:
    return {
        "status": "ERROR",
        "decision": _decision_json(decision),
        "assistant_message": message,
        "error": {"code": code, "message": message},
        "audit_log_id": audit_id,
    }


def _result_payload(
    executed: sql_guard.ExecutedQuery, self_corrected: bool
) -> dict[str, Any]:
    return {
        "columns": executed.columns,
        "rows": executed.rows,
        "row_count": len(executed.rows),
        "truncated": executed.truncated,
        "executed_sql": executed.executed_sql,
        "params": [sql_guard.serialize_value(value) for value in executed.params],
        "self_corrected": self_corrected,
        "elapsed_ms": executed.elapsed_ms,
    }


def _attempt_self_correction(
    payload: ChatRequest,
    provider,
    model: str,
    failed_sql: str,
    error_text: str,
) -> sql_guard.ExecutedQuery | None:
    """One correction attempt. Returns None on any failure (never raises SQL errors)."""
    system_prompt = build_system_prompt(
        live_schema_text(), settings.clarification_max_rounds
    )
    messages = build_correction_messages(payload.message, failed_sql, error_text)
    try:
        corrected = provider.generate_decision(system_prompt, messages, model)
    except LlmError:
        return None

    if corrected.intent != Intent.READ or not corrected.sql_query:
        return None

    try:
        guarded = sql_guard.validate(corrected.sql_query, corrected.sql_params)
    except SqlGuardError:
        return None

    try:
        return sql_guard.execute(guarded)
    except SqlExecutionError:
        return None


def _run_read(
    payload: ChatRequest, decision: AIDecision, provider, model: str, actor: str
) -> dict[str, Any]:
    try:
        guarded = sql_guard.validate(decision.sql_query, decision.sql_params)
    except SqlGuardError:
        audit_id = log_action(
            payload.message, Intent.READ, AuditStatus.BLOCKED, decision.sql_query, actor=actor
        )
        return _error_result(decision, BLOCKED_MESSAGE, "QUERY_BLOCKED", audit_id)

    try:
        executed = sql_guard.execute(guarded)
    except SqlExecutionError as exc:
        if exc.retryable:
            corrected = _attempt_self_correction(
                payload, provider, model, guarded.sql, str(exc)
            )
            if corrected is not None:
                audit_id = log_action(
                    payload.message,
                    Intent.READ,
                    AuditStatus.SUCCESS,
                    corrected.executed_sql,
                    actor=actor,
                )
                return {
                    "status": "RESULT",
                    "decision": _decision_json(decision),
                    "assistant_message": decision.natural_language_explanation,
                    "result": _result_payload(corrected, self_corrected=True),
                    "audit_log_id": audit_id,
                }
        audit_id = log_action(
            payload.message, Intent.READ, AuditStatus.FAILED, decision.sql_query, actor=actor
        )
        return _error_result(decision, QUERY_FAILED_MESSAGE, "QUERY_FAILED", audit_id)

    audit_id = log_action(
        payload.message, Intent.READ, AuditStatus.SUCCESS, executed.executed_sql, actor=actor
    )
    return {
        "status": "RESULT",
        "decision": _decision_json(decision),
        "assistant_message": decision.natural_language_explanation,
        "result": _result_payload(executed, self_corrected=False),
        "audit_log_id": audit_id,
    }


def _run_insert(payload: ChatRequest, decision: AIDecision, actor: str) -> dict[str, Any]:
    table = decision.target_table or ""
    audit_id = log_action(
        payload.message,
        Intent.INSERT,
        AuditStatus.PENDING_CONFIRMATION,
        decision.sql_query,
        actor=actor,
    )
    preview = insert_guard.build_preview(table, decision.parsed_insert_data, audit_id)

    message = decision.natural_language_explanation
    if preview.missing_required_fields:
        still_needed = ", ".join(preview.missing_required_fields)
        ask = decision.clarification_question or f"I still need: {still_needed}."
        message = f"{message}\n\n{ask}"

    return {
        "status": "INSERT_PREVIEW",
        "decision": _decision_json(decision),
        "assistant_message": message,
        "preview": preview.model_dump(mode="json"),
        "audit_log_id": audit_id,
    }


def handle_chat(payload: ChatRequest, actor: str = "system") -> dict[str, Any]:
    """Full request flow. Raises LlmError / DatabaseUnavailable for HTTP mapping.

    `actor` is the signed-in username and is recorded on every audit row.
    """
    provider = get_provider(payload.provider)
    if not provider.is_configured():
        # A missing key is an operator setup problem, not a provider outage: say so
        # plainly and do not offer a Retry that can never succeed.
        env_var = f"{provider.provider_id.upper()}_API_KEY"
        raise ApiError(
            status_code=503,
            code="PROVIDER_NOT_CONFIGURED",
            message=(
                f"{provider.label} is selected, but {env_var} is not set in the "
                ".env file at the project root. Add it and restart the backend."
            ),
        )
    model = provider.resolve_model(payload.model)

    rounds_used = count_clarification_turns(payload.history)
    system_prompt = build_system_prompt(live_schema_text(), settings.clarification_max_rounds)
    system_prompt += (
        f"\nClarification turns used so far: {rounds_used} of "
        f"{settings.clarification_max_rounds}. If the limit is reached, decide and state "
        "your assumption instead of asking again.\n"
    )

    messages = build_router_messages(payload.history, payload.message)
    decision = provider.generate_decision(system_prompt, messages, model)

    if decision.intent == Intent.AMBIGUOUS:
        audit_id = log_action(
            payload.message, Intent.AMBIGUOUS, AuditStatus.CLARIFICATION, actor=actor
        )
        question = decision.clarification_question or ""
        return {
            "status": "CLARIFICATION_NEEDED",
            "decision": _decision_json(decision),
            "assistant_message": f"{decision.natural_language_explanation}\n\n{question}".strip(),
            "audit_log_id": audit_id,
        }

    if decision.intent == Intent.UNSUPPORTED:
        audit_id = log_action(
            payload.message, Intent.UNSUPPORTED, AuditStatus.BLOCKED, actor=actor
        )
        return {
            "status": "UNSUPPORTED",
            "decision": _decision_json(decision),
            "assistant_message": decision.natural_language_explanation,
            "audit_log_id": audit_id,
        }

    if decision.intent == Intent.INSERT:
        return _run_insert(payload, decision, actor)

    return _run_read(payload, decision, provider, model, actor)


__all__ = ["handle_chat", "count_clarification_turns", "BLOCKED_MESSAGE"]
