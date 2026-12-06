"""Chat orchestration: router -> guard -> MySQL -> audit."""

from __future__ import annotations

import logging
import time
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
INSERT_ADMIN_ONLY_MESSAGE = (
    "Adding records is limited to the workspace owner on this demo, so your account"
    " is read-only. I can still answer questions about the existing data."
)
QUERY_FAILED_MESSAGE = (
    "I validated the query but MySQL could not run it. Please rephrase the question or try again."
)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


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
    payload: ChatRequest,
    decision: AIDecision,
    provider,
    model: str,
    actor: str,
    marks: dict[str, int] | None = None,
) -> dict[str, Any]:
    marks = marks if marks is not None else {}

    started = time.perf_counter()
    try:
        guarded = sql_guard.validate(decision.sql_query, decision.sql_params)
    except SqlGuardError:
        audit_id = log_action(
            payload.message, Intent.READ, AuditStatus.BLOCKED, decision.sql_query, actor=actor
        )
        return _error_result(decision, BLOCKED_MESSAGE, "QUERY_BLOCKED", audit_id)
    marks["guard_ms"] = _ms(started)

    started = time.perf_counter()
    try:
        executed = sql_guard.execute(guarded)
    except SqlExecutionError as exc:
        marks["db_ms"] = _ms(started)
        if exc.retryable:
            correction_started = time.perf_counter()
            corrected = _attempt_self_correction(
                payload, provider, model, guarded.sql, str(exc)
            )
            marks["llm_ms"] = marks.get("llm_ms", 0) + _ms(correction_started)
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
    marks["db_ms"] = _ms(started)

    audit_started = time.perf_counter()
    audit_id = log_action(
        payload.message, Intent.READ, AuditStatus.SUCCESS, executed.executed_sql, actor=actor
    )
    marks["audit_ms"] = _ms(audit_started)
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


def handle_chat(
    payload: ChatRequest, actor: str = "system", is_admin: bool = False
) -> dict[str, Any]:
    """Full request flow. Raises LlmError / DatabaseUnavailable for HTTP mapping.

    `actor` is the signed-in username and is recorded on every audit row.
    `is_admin` decides whether the insert flow is reachable at all; it comes from
    the database on every request, never from the client. The per-step timings
    are logged once per request, which is how a slow answer is attributed to the
    model, the database or the host instead of guessed at.
    """
    started = time.perf_counter()
    marks: dict[str, int] = {}
    try:
        return _handle_chat(payload, actor, marks, is_admin)
    finally:
        marks["total_ms"] = _ms(started)
        logger.info(
            "chat timing %s",
            " ".join(f"{name}={value}ms" for name, value in marks.items()),
        )


def _handle_chat(
    payload: ChatRequest, actor: str, marks: dict[str, int], is_admin: bool
) -> dict[str, Any]:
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
    schema_started = time.perf_counter()
    system_prompt = build_system_prompt(live_schema_text(), settings.clarification_max_rounds)
    marks["schema_ms"] = _ms(schema_started)
    system_prompt += (
        f"\nClarification turns used so far: {rounds_used} of "
        f"{settings.clarification_max_rounds}. If the limit is reached, decide and state "
        "your assumption instead of asking again.\n"
    )

    messages = build_router_messages(payload.history, payload.message)
    llm_started = time.perf_counter()
    decision = provider.generate_decision(system_prompt, messages, model)
    marks["llm_ms"] = _ms(llm_started)

    if decision.intent == Intent.AMBIGUOUS:
        audit_started = time.perf_counter()
        audit_id = log_action(
            payload.message, Intent.AMBIGUOUS, AuditStatus.CLARIFICATION, actor=actor
        )
        marks["audit_ms"] = _ms(audit_started)
        question = decision.clarification_question or ""
        return {
            "status": "CLARIFICATION_NEEDED",
            "decision": _decision_json(decision),
            "assistant_message": f"{decision.natural_language_explanation}\n\n{question}".strip(),
            "audit_log_id": audit_id,
        }

    if decision.intent == Intent.UNSUPPORTED:
        audit_started = time.perf_counter()
        audit_id = log_action(
            payload.message, Intent.UNSUPPORTED, AuditStatus.BLOCKED, actor=actor
        )
        marks["audit_ms"] = _ms(audit_started)
        return {
            "status": "UNSUPPORTED",
            "decision": _decision_json(decision),
            "assistant_message": decision.natural_language_explanation,
            "audit_log_id": audit_id,
        }

    if decision.intent == Intent.INSERT:
        if not is_admin:
            audit_started = time.perf_counter()
            audit_id = log_action(
                payload.message,
                Intent.INSERT,
                AuditStatus.BLOCKED,
                decision.sql_query,
                actor=actor,
            )
            marks["audit_ms"] = _ms(audit_started)
            return {
                "status": "UNSUPPORTED",
                "decision": _decision_json(decision),
                "assistant_message": INSERT_ADMIN_ONLY_MESSAGE,
                "audit_log_id": audit_id,
            }
        return _run_insert(payload, decision, actor)

    return _run_read(payload, decision, provider, model, actor, marks)


__all__ = [
    "handle_chat",
    "count_clarification_turns",
    "BLOCKED_MESSAGE",
    "INSERT_ADMIN_ONLY_MESSAGE",
]
