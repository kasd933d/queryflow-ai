"""AIDecision consistency validation and provider payload normalisation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import AIDecision, coerce_decision_payload


def test_valid_ambiguous_decision():
    decision = AIDecision.model_validate(
        {
            "intent": "AMBIGUOUS",
            "clarification_question": "What should 'best customer' mean?",
            "clarification_options": ["Highest total spend", "Most orders"],
            "natural_language_explanation": "Two interpretations are possible.",
        }
    )
    assert decision.intent.value == "AMBIGUOUS"
    assert len(decision.clarification_options) == 2


def test_ambiguous_requires_question():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "AMBIGUOUS",
                "clarification_options": ["A", "B"],
                "natural_language_explanation": "Why not.",
            }
        )


def test_ambiguous_requires_at_least_two_options():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "AMBIGUOUS",
                "clarification_question": "Which one?",
                "clarification_options": ["Only one"],
                "natural_language_explanation": "Ambiguous.",
            }
        )


def test_ambiguous_cannot_exceed_four_options():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "AMBIGUOUS",
                "clarification_question": "Which one?",
                "clarification_options": ["A", "B", "C", "D", "E"],
                "natural_language_explanation": "Too many options.",
            }
        )


def test_ambiguous_must_not_carry_sql():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "AMBIGUOUS",
                "clarification_question": "Which one?",
                "clarification_options": ["A", "B"],
                "sql_query": "SELECT 1 FROM customers",
                "natural_language_explanation": "Ambiguous.",
            }
        )


def test_read_requires_sql():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {"intent": "READ", "natural_language_explanation": "Here you go."}
        )


def test_read_must_not_carry_insert_data():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "READ",
                "sql_query": "SELECT * FROM customers",
                "parsed_insert_data": {"name": "x"},
                "natural_language_explanation": "Rows.",
            }
        )


def test_read_must_not_carry_target_table():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "READ",
                "sql_query": "SELECT * FROM customers",
                "target_table": "customers",
                "natural_language_explanation": "Rows.",
            }
        )


def test_valid_read_decision():
    decision = AIDecision.model_validate(
        {
            "intent": "READ",
            "sql_query": "SELECT * FROM customers WHERE city = %s",
            "sql_params": ["Karachi"],
            "natural_language_explanation": "Lists Karachi customers.",
        }
    )
    assert decision.sql_params == ["Karachi"]


def test_insert_requires_target_table():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "INSERT",
                "parsed_insert_data": {"name": "Sara"},
                "natural_language_explanation": "Add a customer.",
            }
        )


def test_insert_target_table_must_be_whitelisted():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "INSERT",
                "target_table": "ai_audit_logs",
                "natural_language_explanation": "Nope.",
            }
        )


def test_insert_missing_fields_need_question():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "INSERT",
                "target_table": "customers",
                "parsed_insert_data": {"name": "Omar"},
                "missing_required_fields": ["email"],
                "natural_language_explanation": "Missing email.",
            }
        )


def test_insert_with_missing_fields_and_question_is_valid():
    decision = AIDecision.model_validate(
        {
            "intent": "INSERT",
            "target_table": "customers",
            "parsed_insert_data": {"name": "Omar"},
            "missing_required_fields": ["email"],
            "clarification_question": "What is Omar's email?",
            "natural_language_explanation": "Missing email.",
        }
    )
    assert decision.missing_required_fields == ["email"]


def test_unsupported_must_not_carry_sql():
    with pytest.raises(ValidationError):
        AIDecision.model_validate(
            {
                "intent": "UNSUPPORTED",
                "sql_query": "DELETE FROM orders",
                "natural_language_explanation": "Not supported.",
            }
        )


def test_unsupported_valid_decision():
    decision = AIDecision.model_validate(
        {
            "intent": "UNSUPPORTED",
            "natural_language_explanation": "I can only add new records one at a time.",
        }
    )
    assert decision.intent.value == "UNSUPPORTED"


def test_explanation_must_not_be_empty():
    with pytest.raises(ValidationError):
        AIDecision.model_validate({"intent": "UNSUPPORTED", "natural_language_explanation": ""})


def test_insert_data_pairs_are_converted_to_a_dict():
    payload = coerce_decision_payload(
        {
            "intent": "INSERT",
            "target_table": "customers",
            "parsed_insert_data": [
                {"column": "name", "value": "Sara Ahmed"},
                {"column": "email", "value": "sara@test.com"},
            ],
            "natural_language_explanation": "Add Sara.",
        }
    )
    decision = AIDecision.model_validate(payload)
    assert decision.parsed_insert_data == {"name": "Sara Ahmed", "email": "sara@test.com"}


def test_read_reply_with_insert_fields_is_normalised_not_retried():
    """A provider that echoes INSERT fields on a READ must not cost a retry."""
    payload = coerce_decision_payload(
        {
            "intent": "READ",
            "target_table": "orders",
            "parsed_insert_data": [{"column": "status", "value": "delivered"}],
            "sql_query": "SELECT COUNT(*) FROM orders WHERE status = %s",
            "sql_params": ["delivered"],
            "natural_language_explanation": "Counts delivered orders.",
        }
    )
    decision = AIDecision.model_validate(payload)
    assert decision.parsed_insert_data == {}
    assert decision.target_table is None
    assert decision.sql_params == ["delivered"]


def test_string_params_are_coerced_to_a_list():
    payload = coerce_decision_payload(
        {
            "intent": "READ",
            "sql_query": "SELECT * FROM customers WHERE city = %s",
            "sql_params": '["Karachi"]',
            "natural_language_explanation": "Karachi customers.",
        }
    )
    decision = AIDecision.model_validate(payload)
    assert decision.sql_params == ["Karachi"]


def test_blank_strings_become_none():
    payload = coerce_decision_payload(
        {
            "intent": "UNSUPPORTED",
            "clarification_question": "   ",
            "target_table": "",
            "natural_language_explanation": "Nothing to do.",
        }
    )
    decision = AIDecision.model_validate(payload)
    assert decision.clarification_question is None
    assert decision.target_table is None
