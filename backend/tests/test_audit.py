"""Audit redaction and retention purge tests (no MySQL needed)."""

from __future__ import annotations

import contextlib

from app.schemas import AuditStatus, Intent
from app.services import audit


class FakeResult:
    def __init__(self, rowcount: int = 0, scalar: int = 0, lastrowid: int = 0) -> None:
        self.rowcount = rowcount
        self._scalar = scalar
        self.lastrowid = lastrowid

    def scalar(self):
        return self._scalar


class FakeConnection:
    def __init__(self, rowcount: int = 0, scalar: int = 0) -> None:
        self.calls: list[tuple[str, tuple | None]] = []
        self._rowcount = rowcount
        self._scalar = scalar

    def exec_driver_sql(self, sql, params=None):
        self.calls.append((sql, params))
        return FakeResult(rowcount=self._rowcount, scalar=self._scalar, lastrowid=7)


def test_redact_pii_masks_emails_and_phone_numbers():
    text = "Email ayesha.khan@example.com or call +92 300 1234567, alt: (555) 123-4567."

    redacted = audit.redact_pii(text)

    assert "ayesha.khan@example.com" not in redacted
    assert "1234567" not in redacted
    assert "555" not in redacted
    assert redacted.count("[email]") == 1
    assert redacted.count("[phone]") == 2


def test_redact_pii_leaves_ordinary_prompts_alone():
    text = "Show the 5 most expensive products under 19.99, ordered by price, with id 42."

    assert audit.redact_pii(text) == text


def test_log_action_redacts_before_writing(monkeypatch):
    connection = FakeConnection()

    @contextlib.contextmanager
    def fake_audit_connection():
        yield connection

    monkeypatch.setattr(audit, "audit_connection", fake_audit_connection)

    result = audit.log_action(
        "Add customer with email new.person@example.com and phone 0300 1234567.",
        Intent.INSERT,
        AuditStatus.PENDING_CONFIRMATION,
        generated_sql="INSERT INTO customers (email) VALUES ('new.person@example.com')",
        actor="sara",
    )

    assert result == 7
    sql, params = connection.calls[0]
    assert sql.startswith("INSERT INTO ai_audit_logs")
    assert "app_user" in sql
    prompt, _, stored_sql, _, stored_actor = params
    assert "new.person@example.com" not in prompt
    assert "1234567" not in prompt
    assert "[email]" in prompt and "[phone]" in prompt
    assert "new.person@example.com" not in stored_sql
    assert stored_actor == "sara"


def test_purge_dry_run_counts_without_deleting():
    connection = FakeConnection(scalar=12)

    affected = audit.purge_old_logs(connection, 90, dry_run=True)

    assert affected == 12
    sql, params = connection.calls[0]
    assert sql.startswith("SELECT COUNT(*) FROM ai_audit_logs")
    assert params == (90,)


def test_purge_deletes_rows_older_than_the_window():
    connection = FakeConnection(rowcount=4)

    affected = audit.purge_old_logs(connection, 30)

    assert affected == 4
    sql, params = connection.calls[0]
    assert sql.startswith("DELETE FROM ai_audit_logs")
    assert "INTERVAL %s DAY" in sql
    assert params == (30,)
