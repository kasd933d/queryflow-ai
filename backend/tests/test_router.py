"""Chat orchestration tests: intent routing, guard blocking, self-correction, audit."""

from __future__ import annotations

import pytest

from app.errors import LlmError, SqlExecutionError, SqlGuardError
from app.schemas import AIDecision, AuditStatus, ChatMessage, ChatRequest, Intent
from app.services import router as router_module
from app.services import sql_guard


class StubProvider:
    """Returns scripted decisions and records the prompts it received."""

    def __init__(self, decisions: list[AIDecision | Exception]) -> None:
        self.decisions = decisions
        self.calls = 0
        self.system_prompts: list[str] = []

    provider_id = "stub"
    label = "Stub"

    def resolve_model(self, model: str | None) -> str:
        return model or "stub-model"

    def is_configured(self) -> bool:
        return True

    def generate_decision(self, system_prompt, messages, model=None):  # noqa: ARG002
        self.system_prompts.append(system_prompt)
        index = min(self.calls, len(self.decisions) - 1)
        self.calls += 1
        decision = self.decisions[index]
        if isinstance(decision, Exception):
            raise decision
        return decision


def read_decision(sql: str = "SELECT id, name FROM customers", params=None) -> AIDecision:
    return AIDecision(
        intent=Intent.READ,
        sql_query=sql,
        sql_params=list(params or []),
        natural_language_explanation="Here are the customers.",
    )


def executed(sql: str = "SELECT id, name FROM customers LIMIT 501") -> sql_guard.ExecutedQuery:
    return sql_guard.ExecutedQuery(
        columns=["id", "name"],
        rows=[[1, "Ayesha"], [2, "Bilal"]],
        truncated=False,
        executed_sql=sql,
        params=[],
        elapsed_ms=4,
    )


@pytest.fixture
def audits(monkeypatch):
    """Replace the audit writer with an in-memory recorder."""
    recorded: list[tuple[str, str, str]] = []

    def fake_log_action(prompt, intent, status, generated_sql=None, actor="system"):  # noqa: ARG001
        intent_value = intent.value if isinstance(intent, Intent) else str(intent)
        status_value = status.value if isinstance(status, AuditStatus) else str(status)
        recorded.append((prompt, intent_value, status_value))
        return len(recorded)

    monkeypatch.setattr(router_module, "log_action", fake_log_action)
    monkeypatch.setattr(router_module, "live_schema_text", lambda force=False: "customers(id, name)")
    return recorded


def install_provider(monkeypatch, decisions):
    stub = StubProvider(decisions)
    monkeypatch.setattr(router_module, "get_provider", lambda provider_id=None: stub)
    return stub


def request(message: str = "show me all customers", history=None) -> ChatRequest:
    return ChatRequest(message=message, history=history or [])


# --------------------------------------------------------------------------
# intent routing
# --------------------------------------------------------------------------
def test_clarification_returns_options_and_audits(monkeypatch, audits):
    install_provider(
        monkeypatch,
        [
            AIDecision(
                intent=Intent.AMBIGUOUS,
                clarification_question="Which time window?",
                clarification_options=["This month", "Last month"],
                natural_language_explanation="I need one more detail.",
            )
        ],
    )

    result = router_module.handle_chat(request("how are sales doing?"))

    assert result["status"] == "CLARIFICATION_NEEDED"
    assert "Which time window?" in result["assistant_message"]
    assert result["decision"]["clarification_options"] == ["This month", "Last month"]
    assert audits == [("how are sales doing?", "AMBIGUOUS", "CLARIFICATION")]


def test_unsupported_is_reported_and_audited_as_blocked(monkeypatch, audits):
    install_provider(
        monkeypatch,
        [
            AIDecision(
                intent=Intent.UNSUPPORTED,
                natural_language_explanation="Deleting rows is not supported.",
            )
        ],
    )

    result = router_module.handle_chat(request("delete every cancelled order"))

    assert result["status"] == "UNSUPPORTED"
    assert "not supported" in result["assistant_message"]
    assert audits == [("delete every cancelled order", "UNSUPPORTED", "BLOCKED")]


# --------------------------------------------------------------------------
# read path
# --------------------------------------------------------------------------
def test_read_success_returns_rows(monkeypatch, audits):
    install_provider(monkeypatch, [read_decision()])
    guarded = sql_guard.GuardedQuery(sql="SELECT id, name FROM customers LIMIT 501")
    monkeypatch.setattr(router_module.sql_guard, "validate", lambda sql, params: guarded)
    monkeypatch.setattr(
        router_module.sql_guard, "execute", lambda query: executed(query.sql)
    )

    result = router_module.handle_chat(request())

    assert result["status"] == "RESULT"
    assert result["result"]["row_count"] == 2
    assert result["result"]["self_corrected"] is False
    assert result["result"]["columns"] == ["id", "name"]
    assert audits == [("show me all customers", "READ", "SUCCESS")]


def test_guard_rejection_blocks_without_executing(monkeypatch, audits):
    install_provider(monkeypatch, [read_decision("DELETE FROM customers")])

    def reject(sql, params):  # noqa: ARG001
        raise SqlGuardError("That request would change data.")

    def must_not_run(query):  # noqa: ARG001
        raise AssertionError("execute() must not run after a guard rejection")

    monkeypatch.setattr(router_module.sql_guard, "validate", reject)
    monkeypatch.setattr(router_module.sql_guard, "execute", must_not_run)

    result = router_module.handle_chat(request())

    assert result["status"] == "ERROR"
    assert result["error"]["code"] == "QUERY_BLOCKED"
    assert result["assistant_message"] == router_module.BLOCKED_MESSAGE
    assert audits == [("show me all customers", "READ", "BLOCKED")]


def test_retryable_failure_self_corrects_once(monkeypatch, audits):
    install_provider(monkeypatch, [read_decision(), read_decision("SELECT id FROM customers")])
    guarded = sql_guard.GuardedQuery(sql="SELECT id, name FROM customers LIMIT 501")

    attempts = {"count": 0}

    def flaky_execute(query):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise SqlExecutionError(1054, "Unknown column 'nmae'", retryable=True)
        return executed(query.sql)

    monkeypatch.setattr(router_module.sql_guard, "validate", lambda sql, params: guarded)
    monkeypatch.setattr(router_module.sql_guard, "execute", flaky_execute)

    result = router_module.handle_chat(request())

    assert result["status"] == "RESULT"
    assert result["result"]["self_corrected"] is True
    assert attempts["count"] == 2
    assert audits == [("show me all customers", "READ", "SUCCESS")]


def test_non_retryable_failure_reports_query_failed(monkeypatch, audits):
    install_provider(monkeypatch, [read_decision()])
    guarded = sql_guard.GuardedQuery(sql="SELECT id FROM customers LIMIT 501")

    def fail(query):  # noqa: ARG001
        raise SqlExecutionError(1205, "Lock wait timeout", retryable=False)

    monkeypatch.setattr(router_module.sql_guard, "validate", lambda sql, params: guarded)
    monkeypatch.setattr(router_module.sql_guard, "execute", fail)

    result = router_module.handle_chat(request())

    assert result["status"] == "ERROR"
    assert result["error"]["code"] == "QUERY_FAILED"
    assert audits == [("show me all customers", "READ", "FAILED")]


def test_failed_self_correction_is_audited_once(monkeypatch, audits):
    install_provider(monkeypatch, [read_decision(), LlmError("provider down")])
    guarded = sql_guard.GuardedQuery(sql="SELECT id FROM customers LIMIT 501")

    def fail(query):  # noqa: ARG001
        raise SqlExecutionError(1064, "Syntax error", retryable=True)

    monkeypatch.setattr(router_module.sql_guard, "validate", lambda sql, params: guarded)
    monkeypatch.setattr(router_module.sql_guard, "execute", fail)

    result = router_module.handle_chat(request())

    assert result["error"]["code"] == "QUERY_FAILED"
    assert audits == [("show me all customers", "READ", "FAILED")]


def test_provider_failure_propagates_as_llm_error(monkeypatch, audits):
    install_provider(monkeypatch, [LlmError("no api key")])

    with pytest.raises(LlmError):
        router_module.handle_chat(request())

    assert audits == []


# --------------------------------------------------------------------------
# insert path
# --------------------------------------------------------------------------
def test_insert_returns_preview_and_pending_audit(monkeypatch, audits):
    install_provider(
        monkeypatch,
        [
            AIDecision(
                intent=Intent.INSERT,
                target_table="customers",
                parsed_insert_data={"name": "Zainab Khan", "email": "zainab@example.com"},
                natural_language_explanation="I will add this customer after you confirm.",
            )
        ],
    )
    captured = {}

    class FakePreview:
        missing_required_fields: list[str] = []

        def model_dump(self, mode="json"):  # noqa: ARG002
            return {
                "preview_id": "token-value",
                "target_table": captured["table"],
                "fields": [],
            }

    def fake_build_preview(table, data, audit_id):
        captured.update(table=table, data=data, audit_id=audit_id)
        return FakePreview()

    monkeypatch.setattr(router_module.insert_guard, "build_preview", fake_build_preview)

    result = router_module.handle_chat(
        request("add customer Zainab Khan zainab@example.com"), is_admin=True
    )

    assert result["status"] == "INSERT_PREVIEW"
    assert result["preview"]["target_table"] == "customers"
    assert captured["data"] == {"name": "Zainab Khan", "email": "zainab@example.com"}
    assert audits == [("add customer Zainab Khan zainab@example.com", "INSERT", "PENDING_CONFIRMATION")]


def test_a_normal_user_gets_no_insert_preview(monkeypatch, audits):
    """Self-registered accounts are read-only: the insert flow is never entered."""
    install_provider(
        monkeypatch,
        [
            AIDecision(
                intent=Intent.INSERT,
                target_table="customers",
                parsed_insert_data={"name": "Zainab Khan", "email": "zainab@example.com"},
                natural_language_explanation="I will add this customer after you confirm.",
            )
        ],
    )

    def fail_build_preview(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("a normal user must not reach the insert builder")

    monkeypatch.setattr(router_module.insert_guard, "build_preview", fail_build_preview)

    result = router_module.handle_chat(
        request("add customer Zainab Khan zainab@example.com"), is_admin=False
    )

    assert result["status"] == "UNSUPPORTED"
    assert "workspace owner" in result["assistant_message"]
    assert audits == [("add customer Zainab Khan zainab@example.com", "INSERT", "BLOCKED")]


# --------------------------------------------------------------------------
# clarification bookkeeping
# --------------------------------------------------------------------------
def test_count_clarification_turns_and_prompt_includes_limit(monkeypatch, audits):
    history = [
        ChatMessage(role="user", content="sales?", kind=None),
        ChatMessage(role="assistant", content="Which window?", kind="clarification"),
        ChatMessage(role="user", content="last month", kind=None),
        ChatMessage(role="assistant", content="Which metric?", kind="clarification"),
    ]
    assert router_module.count_clarification_turns(history) == 2

    stub = install_provider(
        monkeypatch,
        [
            AIDecision(
                intent=Intent.UNSUPPORTED,
                natural_language_explanation="Not supported.",
            )
        ],
    )

    router_module.handle_chat(ChatRequest(message="compare it", history=history))

    prompt = stub.system_prompts[0]
    assert "Clarification turns used so far: 2 of 2" in prompt
