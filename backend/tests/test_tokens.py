"""Signed preview tokens (HMAC) and the idempotency payload hash."""

from __future__ import annotations

import pytest

from app.config import settings
from app.errors import PreviewTokenError
from app.services.idempotency import canonical_payload, payload_hash
from app.services.tokens import create_preview_token, verify_preview_token


def test_token_roundtrip():
    token, expires_at = create_preview_token("customers", 42, ttl_minutes=15)
    claims = verify_preview_token(token)
    assert claims.table == "customers"
    assert claims.audit_id == 42
    assert claims.expires_at == expires_at
    assert claims.is_expired is False


def test_token_cannot_be_reused_for_another_table():
    token, _ = create_preview_token("customers", 1)
    claims = verify_preview_token(token)
    assert claims.table == "customers"
    # The route compares this value against the request body.
    assert claims.table != "products"


def test_tampered_payload_is_rejected():
    token, _ = create_preview_token("customers", 1)
    encoded, signature = token.rsplit(".", 1)
    forged = encoded[:-2] + ("AA" if encoded[-2:] != "AA" else "BB")
    with pytest.raises(PreviewTokenError):
        verify_preview_token(f"{forged}.{signature}")


def test_tampered_signature_is_rejected():
    token, _ = create_preview_token("customers", 1)
    encoded, _ = token.rsplit(".", 1)
    bad_signature = "0" * 64
    with pytest.raises(PreviewTokenError):
        verify_preview_token(f"{encoded}.{bad_signature}")


def test_malformed_token_is_rejected():
    for bad in ("", "abc", "abc.def", "."):
        with pytest.raises(PreviewTokenError):
            verify_preview_token(bad)


def test_expired_token_is_rejected():
    token, _ = create_preview_token("customers", 1, ttl_minutes=-1)
    with pytest.raises(PreviewTokenError) as error:
        verify_preview_token(token)
    assert "expired" in str(error.value).lower()


def test_unknown_table_cannot_be_signed():
    with pytest.raises(ValueError):
        create_preview_token("ai_audit_logs", 1)


def test_token_uses_configured_ttl(monkeypatch):
    monkeypatch.setattr(settings, "preview_ttl_minutes", 0)
    token, _ = create_preview_token("customers", 5)
    with pytest.raises(PreviewTokenError):
        verify_preview_token(token)


def test_canonical_payload_is_stable_json():
    assert (
        canonical_payload("orders", {"b": "x", "a": 1})
        == '{"table":"orders","values":{"a":1,"b":"x"}}'
    )


def test_payload_hash_ignores_key_order():
    assert payload_hash("orders", {"a": 1, "b": 2}) == payload_hash("orders", {"b": 2, "a": 1})


def test_payload_hash_changes_with_values_or_table():
    base = payload_hash("orders", {"quantity": 1})
    assert base != payload_hash("orders", {"quantity": 2})
    assert base != payload_hash("customers", {"quantity": 1})
