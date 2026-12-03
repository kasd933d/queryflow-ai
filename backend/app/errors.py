"""Domain errors and their HTTP representation."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException


class ApiError(HTTPException):
    """HTTP error carrying the PRD's `{error: {code, message}, fields?}` body."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        body: dict[str, Any] = {"error": {"code": code, "message": message}}
        if fields:
            body["fields"] = fields
        super().__init__(status_code=status_code, detail=body, headers=headers)
        self.code = code
        self.message = message
        self.fields = fields or {}


class LlmError(RuntimeError):
    """Provider failed, timed out, or returned unusable output twice."""


class SqlGuardError(RuntimeError):
    """The SQL Guard rejected a model-produced statement."""

    def __init__(self, reason: str, code: str = "QUERY_BLOCKED") -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class SqlExecutionError(RuntimeError):
    """MySQL rejected a query that passed the guard."""

    def __init__(self, code: int | None, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class PreviewTokenError(RuntimeError):
    """Preview token is missing, tampered with, or expired."""


class AuthError(RuntimeError):
    """A session token is missing, tampered with, or expired."""
