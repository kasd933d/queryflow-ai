"""Application configuration loaded from environment variables / .env.

Every secret has to come from the environment: there are no default passwords or
signing keys in the source tree, so a misconfigured deployment fails at startup
instead of running with credentials anyone can read on GitHub.
"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

MIN_SECRET_LENGTH = 32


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
    # Cloud MySQL (Aiven, TiDB Cloud, ...) only accepts TLS. Point DB_SSL_CA at
    # the CA certificate the provider gives you; leave it empty for local MySQL.
    db_ssl_ca: str = ""
    db_ssl_verify_identity: bool = True

    # Used only by the admin scripts (create_user, revoke_sessions, purge, tests).
    db_admin_user: str = "root"
    db_admin_password: str = ""

    default_provider: str = "gemini"
    default_model: str = "gemini-3.5-flash-lite"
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
    audit_retention_days: int = 90
    session_ttl_minutes: int = 720

    @property
    def is_test(self) -> bool:
        return self.app_env.lower() in {"test", "testing"}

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
        """PyMySQL TLS settings; empty for a local MySQL without TLS."""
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
