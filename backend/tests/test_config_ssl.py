"""DB_SSL_CA_PEM support for hosts without secret files (Vercel: /tmp is all we get)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

PEM = (
    "-----BEGIN CERTIFICATE-----\n"
    "MIIFazCCA1OgAwIBAgIURXhhbXBsZUNlcnRpZmljYXRlRm9yUXVlcnlGbG93\n"
    "-----END CERTIFICATE-----\n"
)


def _settings(**overrides) -> Settings:
    values = {"app_env": "test", "db_ssl_ca": "", "db_ssl_ca_pem": ""}
    values.update(overrides)
    # _env_file=None keeps the developer's real .env out of the unit test.
    return Settings(_env_file=None, **values)


def test_pem_text_is_written_to_a_file_and_used_for_tls():
    settings = _settings(db_ssl_ca_pem=PEM)

    ca_path = Path(settings.db_ssl_ca)
    assert ca_path.is_file()
    # The temp directory is /tmp on a serverless host.
    assert ca_path.parent == Path(tempfile.gettempdir())
    assert ca_path.read_text(encoding="utf-8") == PEM
    assert settings.ssl_connect_args == {
        "ssl": {"ca": str(ca_path), "check_hostname": True}
    }


def test_single_line_pem_with_escaped_newlines_is_accepted():
    settings = _settings(db_ssl_ca_pem=PEM.strip().replace("\n", "\\n"))

    text = Path(settings.db_ssl_ca).read_text(encoding="utf-8")
    assert text == PEM


def test_explicit_ca_path_still_wins_over_pem_text():
    settings = _settings(db_ssl_ca="deploy-secrets/ca.pem", db_ssl_ca_pem=PEM)

    assert settings.db_ssl_ca == "deploy-secrets/ca.pem"
    assert settings.ssl_connect_args["ssl"]["ca"] == "deploy-secrets/ca.pem"


def test_invalid_pem_text_fails_fast():
    with pytest.raises(ValidationError, match="DB_SSL_CA_PEM"):
        _settings(db_ssl_ca_pem="not a certificate")


def test_no_ca_means_no_tls_arguments():
    assert _settings().ssl_connect_args == {}
