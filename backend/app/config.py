"""Application configuration loaded from environment variables / .env.

Every secret has to come from the environment: there are no default passwords or
signing keys in the source tree, so a misconfigured deployment fails at startup
instead of running with credentials anyone can read on GitHub.
"""

import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

MIN_SECRET_LENGTH = 32
CA_TEMP_FILENAME = "queryflow-db-ca.pem"


def _normalize_pem(value: str) -> str:
    """Turn DB_SSL_CA_PEM text into a normal PEM document.

    A single-line dashboard field keeps the line breaks as the two characters
    "\\n"; base64 never contains a backslash, so unescaping them is safe. Quotes
    around the value (some dashboards keep them) are dropped.
    """
    pem = value.strip()
    if len(pem) >= 2 and pem[0] == pem[-1] and pem[0] in {'"', "'"}:
        pem = pem[1:-1].strip()
    pem = pem.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r\n", "\n")
    return pem if pem.endswith("\n") else pem + "\n"


def _write_ca_temp_file(pem: str) -> Path:
    """Write the certificate to a private file, because PyMySQL needs a path.

    `tempfile.gettempdir()` is `/tmp`, the one writable location on Vercel; the
    file is rewritten only when its content differs, so warm instances reuse it.
    """
    path = Path(tempfile.gettempdir()) / CA_TEMP_FILENAME
    try:
        current: str | None = path.read_text(encoding="utf-8")
    except OSError:
        current = None
    if current != pem:
        path.write_text(pem, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:  # Windows has no POSIX modes
            pass
    return path


class Settings(BaseSettings):
    """All runtime configuration. Values come from the environment, never the client."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    # No default on purpose: `openssl rand -hex 32`
    app_secret_key: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str = "queryflow"
    db_read_user: str = "qf_reader"
    db_read_password: str = ""
    db_write_user: str = "qf_writer"
    db_write_password: str = ""
    db_audit_user: str = "qf_audit"
    db_audit_password: str = ""
    # Public sign-up only: INSERT + SELECT on app_users. It cannot read the data
    # tables, the audit log or anything else, so a bug in the registration path
    # cannot turn into a data breach.
    db_auth_user: str = "qf_auth"
    db_auth_password: str = ""
    # Cloud MySQL (Aiven, TiDB Cloud, ...) only accepts TLS. Point DB_SSL_CA at
    # the CA certificate the provider gives you; leave it empty for local MySQL.
    db_ssl_ca: str = ""
    db_ssl_verify_identity: bool = True
    # Hosts without secret files (Vercel) store the CA certificate as a plain
    # variable instead. This text is written to a private temp file at startup
    # (Vercel's only writable directory is /tmp) and that path is used as
    # DB_SSL_CA. A single-line value with literal "\\n" escapes is accepted.
    # An explicit DB_SSL_CA always wins.
    db_ssl_ca_pem: str = ""

    # Serverless hosts run many short-lived instances, each with its own pool,
    # against a database with a hard connection cap. Keep the pools small: the
    # worst case per instance is three engines x (size + overflow).
    db_pool_size: int = 1
    db_max_overflow: int = 0
    db_pool_timeout: int = 15
    # Seconds to wait for a TCP/TLS handshake with MySQL before giving up. The
    # default keeps a frozen instance from hanging for the driver's 10 s twice
    # on a dead link.
    db_connect_timeout: int = 10

    # Used only by the admin scripts (create_user, revoke_sessions, purge, tests).
    db_admin_user: str = "root"
    db_admin_password: str = ""

    default_provider: str = "gemini"
    default_model: str = "gemini-3.5-flash-lite"
    # Per-request HTTP timeout for a provider call. Kept well below the host's
    # function limit: a slow provider must fail fast enough for the single retry
    # (at most two calls) to still fit inside it.
    llm_timeout_seconds: int = 15
    gemini_api_key: str = ""
    openai_api_key: str = ""
    groq_api_key: str = ""
    gemini_models: str = "gemini-3.5-flash-lite,gemini-3.5-flash"
    openai_models: str = "gpt-4o-mini,gpt-4o"
    groq_models: str = "llama-3.3-70b-versatile"

    max_rows: int = 500
    query_timeout_ms: int = 10000
    preview_ttl_minutes: int = 15
    clarification_max_rounds: int = 2
    history_max_messages: int = 10
    rate_limit_per_minute: int = 30
    # A separate, lower ceiling per client IP on top of the per-user one.
    rate_limit_per_ip_per_minute: int = 20
    # LLM calls per user per UTC day; 0 disables the cap.
    llm_daily_limit_per_user: int = 100
    # Self-registered accounts get a smaller share of the same provider quota.
    signup_llm_daily_limit: int = 20
    # Ceiling across every user per UTC day, so a public demo cannot drain the
    # key even when each individual user stays under their own cap. 0 disables.
    global_llm_daily_limit: int = 300

    # Public sign-up. SIGNUP_ENABLED=false closes the endpoint immediately
    # (no redeploy of anything else is needed).
    signup_enabled: bool = True
    signup_daily_limit: int = 50
    signup_rate_limit_per_hour: int = 5
    # Optional Cloudflare Turnstile; when empty the human check is skipped.
    turnstile_secret: str = ""
    audit_retention_days: int = 90
    session_ttl_minutes: int = 720

    @property
    def is_test(self) -> bool:
        return self.app_env.lower() in {"test", "testing"}

    @model_validator(mode="after")
    def _use_db_ssl_ca_pem(self) -> "Settings":
        """Materialise DB_SSL_CA_PEM into DB_SSL_CA unless a path was given."""
        if self.db_ssl_ca.strip() or not self.db_ssl_ca_pem.strip():
            return self
        pem = _normalize_pem(self.db_ssl_ca_pem)
        if "-----BEGIN CERTIFICATE-----" not in pem:
            raise ValueError(
                "DB_SSL_CA_PEM does not look like a PEM certificate; paste the whole"
                " file, from -----BEGIN CERTIFICATE----- to -----END CERTIFICATE-----."
            )
        self.db_ssl_ca = str(_write_ca_temp_file(pem))
        return self

    @model_validator(mode="after")
    def _require_secrets(self) -> "Settings":
        """Fail fast instead of silently running with an empty key or password."""
        if self.is_test:
            # Unit tests patch the database and need no MySQL account; the opt-in
            # live test reads its credentials from .env like the app does.
            return self
        required = {
            "APP_SECRET_KEY": self.app_secret_key,
            "DB_READ_PASSWORD": self.db_read_password,
            "DB_WRITE_PASSWORD": self.db_write_password,
            "DB_AUDIT_PASSWORD": self.db_audit_password,
            "DB_AUTH_PASSWORD": self.db_auth_password,
        }
        missing = [name for name, value in required.items() if not value.strip()]
        if missing:
            raise ValueError(
                "Missing required configuration: "
                + ", ".join(missing)
                + ". Copy .env.example to .env and fill them in."
            )
        if len(self.app_secret_key.strip()) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"APP_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters;"
                " generate one with `openssl rand -hex 32`."
            )
        if not self.is_development and "*" in self.cors_origins:
            raise ValueError(
                "CORS_ORIGINS must list explicit origins; '*' is not allowed outside development."
            )
        return self

    # ---- derived helpers -------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.app_env.lower() in {"development", "dev", "local", "test", "testing"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def ssl_connect_args(self) -> dict:
        """PyMySQL TLS settings; empty for a local MySQL without TLS.

        `db_ssl_ca` is either the path you configured or the temp file
        `_use_db_ssl_ca_pem` created from DB_SSL_CA_PEM.
        """
        ca = self.db_ssl_ca.strip()
        if not ca:
            return {}
        return {"ssl": {"ca": ca, "check_hostname": self.db_ssl_verify_identity}}

    def _database_url(self, user: str, password: str) -> str:
        return (
            "mysql+pymysql://"
            f"{quote_plus(user)}:{quote_plus(password)}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    @property
    def read_database_url(self) -> str:
        return self._database_url(self.db_read_user, self.db_read_password)

    @property
    def write_database_url(self) -> str:
        return self._database_url(self.db_write_user, self.db_write_password)

    @property
    def audit_database_url(self) -> str:
        return self._database_url(self.db_audit_user, self.db_audit_password)

    @property
    def auth_database_url(self) -> str:
        return self._database_url(self.db_auth_user, self.db_auth_password)

    @property
    def admin_database_url(self) -> str:
        """Full-rights connection used by the operator scripts, never by the app."""
        return self._database_url(self.db_admin_user, self.db_admin_password)

    @staticmethod
    def _model_list(value: str) -> list[str]:
        return [model.strip() for model in value.split(",") if model.strip()]

    @property
    def models_by_provider(self) -> dict[str, list[str]]:
        return {
            "gemini": self._model_list(self.gemini_models),
            "openai": self._model_list(self.openai_models),
            "groq": self._model_list(self.groq_models),
        }

    @property
    def api_keys(self) -> dict[str, str]:
        return {
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "groq": self.groq_api_key,
        }

    def provider_configured(self, provider: str) -> bool:
        # Placeholder values shipped in .env.example do not count as configured.
        key = (self.api_keys.get(provider) or "").strip()
        return bool(key) and not key.startswith("your-")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
