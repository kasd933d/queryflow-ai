"""Pydantic models shared by the API and the LLM layer."""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import settings

TargetTable = Literal["customers", "products", "orders"]


# --------------------------------------------------------------------------
# LLM structured output
# --------------------------------------------------------------------------
class Intent(str, Enum):
    AMBIGUOUS = "AMBIGUOUS"
    READ = "READ"
    INSERT = "INSERT"
    UNSUPPORTED = "UNSUPPORTED"


class AuditStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CLARIFICATION = "CLARIFICATION"
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class AIDecision(BaseModel):
    intent: Intent
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list, max_length=4)
    target_table: TargetTable | None = None
    parsed_insert_data: dict[str, str | int | float | None] = Field(default_factory=dict)
    missing_required_fields: list[str] = Field(default_factory=list)
    sql_query: str | None = None
    sql_params: list[str | int | float] = Field(default_factory=list)
    natural_language_explanation: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_consistency(self) -> "AIDecision":
        intent = self.intent
        if intent == Intent.AMBIGUOUS:
            if not self.clarification_question or not (2 <= len(self.clarification_options) <= 4):
                raise ValueError("AMBIGUOUS needs a question and 2-4 options")
            if self.sql_query or self.parsed_insert_data:
                raise ValueError("AMBIGUOUS must not carry SQL or insert data")
        elif intent == Intent.READ:
            if not self.sql_query:
                raise ValueError("READ needs sql_query")
            if self.target_table or self.parsed_insert_data:
                raise ValueError("READ must not carry insert data")
        elif intent == Intent.INSERT:
            if not self.target_table:
                raise ValueError("INSERT needs target_table")
            if self.missing_required_fields and not self.clarification_question:
                raise ValueError("missing fields need a clarification_question")
        else:  # UNSUPPORTED
            if self.sql_query or self.parsed_insert_data:
                raise ValueError("UNSUPPORTED must not carry SQL or insert data")
        return self


def _coerce_scalar(value: Any) -> str | int | float | None:
    if value is None or isinstance(value, (str, int, float)):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, dict) and "value" in value:
        return _coerce_scalar(value["value"])
    return str(value)


def coerce_decision_payload(payload: dict) -> dict:
    """Normalise provider output differences before validation.

    Some providers reject free-form objects in a JSON schema, so they are asked
    for `parsed_insert_data` as a list of `{column, value}` pairs. Both shapes
    are accepted here; the public `AIDecision` shape stays unchanged.
    """
    data = dict(payload or {})

    # Models sometimes echo INSERT-only fields on a READ reply. Those fields are
    # never used for a read, and rejecting the reply cost a second full provider
    # call (the invalid-output retry), which doubled the answer time. Drop them
    # instead; the checks that matter (READ needs sql_query) still apply.
    intent = str(data.get("intent") or "").strip().upper()
    if intent in {"READ", "AMBIGUOUS", "UNSUPPORTED"}:
        data["parsed_insert_data"] = {}
        data["target_table"] = None

    raw_insert = data.get("parsed_insert_data")
    if isinstance(raw_insert, list):
        pairs: dict[str, Any] = {}
        for item in raw_insert:
            if isinstance(item, dict):
                column = item.get("column") or item.get("name") or item.get("key")
                if column:
                    pairs[str(column).strip()] = item.get("value")
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                pairs[str(item[0]).strip()] = item[1]
        data["parsed_insert_data"] = pairs
    elif isinstance(raw_insert, str):
        try:
            parsed = json.loads(raw_insert)
            data["parsed_insert_data"] = parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            data["parsed_insert_data"] = {}
    elif raw_insert is None:
        data["parsed_insert_data"] = {}

    if isinstance(data.get("parsed_insert_data"), dict):
        data["parsed_insert_data"] = {
            str(key).strip(): _coerce_scalar(value)
            for key, value in data["parsed_insert_data"].items()
            if str(key).strip()
        }

    raw_params = data.get("sql_params")
    if raw_params is None:
        data["sql_params"] = []
    elif isinstance(raw_params, str):
        try:
            loaded = json.loads(raw_params)
        except ValueError:
            loaded = []
        data["sql_params"] = loaded if isinstance(loaded, list) else []
    elif isinstance(raw_params, list):
        data["sql_params"] = [_coerce_scalar(value) for value in raw_params]

    raw_options = data.get("clarification_options")
    if isinstance(raw_options, str):
        data["clarification_options"] = [raw_options]
    elif raw_options is None:
        data["clarification_options"] = []

    raw_missing = data.get("missing_required_fields")
    if isinstance(raw_missing, str):
        data["missing_required_fields"] = [raw_missing]
    elif raw_missing is None:
        data["missing_required_fields"] = []

    for key in ("clarification_question", "target_table", "sql_query"):
        if isinstance(data.get(key), str) and not data[key].strip():
            data[key] = None

    return data


# --------------------------------------------------------------------------
# API request models
# --------------------------------------------------------------------------
class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)
    kind: Literal["clarification", "result", "preview"] | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list)
    provider: Literal["gemini", "openai", "groq"] | None = None
    model: str | None = Field(default=None, max_length=120)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        if len(cleaned) > 2000:
            raise ValueError("message must be at most 2000 characters")
        return cleaned

    @field_validator("history")
    @classmethod
    def history_within_limit(cls, value: list[ChatMessage]) -> list[ChatMessage]:
        limit = settings.history_max_messages
        return value[-limit:] if len(value) > limit else value


class ExecuteInsertRequest(BaseModel):
    preview_id: str = Field(min_length=10, max_length=2048)
    target_table: Literal["customers", "products", "orders"]
    values: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=8, max_length=128)


class CancelInsertRequest(BaseModel):
    preview_id: str = Field(min_length=10, max_length=2048)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class RegisterRequest(BaseModel):
    """Public sign-up: a normal user only, never a role.

    `email` is optional (see services/signup.py for why) and `website` is a
    honeypot that a browser leaves empty.
    """

    username: str = Field(min_length=3, max_length=30)
    email: str | None = Field(default=None, max_length=150)
    password: str = Field(min_length=10, max_length=200)
    turnstile_token: str | None = Field(default=None, max_length=2048)
    website: str = Field(default="", max_length=200)

    @field_validator("username")
    @classmethod
    def username_shape(cls, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_PATTERN.match(cleaned):
            raise ValueError(
                "Use 3-30 characters: letters, digits and underscores only."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def email_shape(cls, value: str | None) -> str | None:
        cleaned = (value or "").strip().lower()
        if not cleaned:
            return None
        if not EMAIL_PATTERN.match(cleaned):
            raise ValueError("Enter a valid email address, for example name@example.com.")
        return cleaned


# --------------------------------------------------------------------------
# Preview / result payloads
# --------------------------------------------------------------------------
class ColumnInfo(BaseModel):
    name: str
    data_type: str
    column_type: str
    is_nullable: bool
    key: str = ""
    default: str | None = None
    extra: str = ""
    references: str | None = None


class InsertField(BaseModel):
    column: str
    label: str
    value: str | int | float | None = None
    sql_type: str
    required: bool = False
    max_length: int | None = None
    options: list[str] | None = None
    read_only: bool = False
    error: str | None = None
    input_type: str = "text"


class InsertPreview(BaseModel):
    preview_id: str
    target_table: TargetTable
    fields: list[InsertField]
    missing_required_fields: list[str] = Field(default_factory=list)
    sql_preview: str
    expires_at: str


class ResultPayload(BaseModel):
    columns: list[str]
    rows: list[list[str | int | float | None]]
    row_count: int
    truncated: bool
    executed_sql: str
    params: list[str | int | float]
    self_corrected: bool = False
    elapsed_ms: int


class ErrorBody(BaseModel):
    code: str
    message: str
