"""Application configuration loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """All runtime configuration. Values come from the environment, never the client."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_secret_key: str = "dev-insecure-secret-change-me"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str = "queryflow"
    db_read_user: str = "qf_reader"
    db_read_password: str = "REDACTED-reader-password"
    db_write_user: str = "qf_writer"
    db_write_password: str = "REDACTED-writer-password"
    db_audit_user: str = "qf_audit"
    db_audit_password: str = "REDACTED-audit-password"

    default_provider: str = "gemini"
    default_model: str = "gemini-2.5-flash"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    groq_api_key: str = ""
    gemini_models: str = "gemini-2.5-flash,gemini-2.5-pro"
    openai_models: str = "gpt-4o-mini,gpt-4o"
    groq_models: str = "llama-3.3-70b-versatile"

    max_rows: int = 500
    query_timeout_ms: int = 10000
    preview_ttl_minutes: int = 15
    clarification_max_rounds: int = 2
    history_max_messages: int = 10
    rate_limit_per_minute: int = 30
    audit_retention_days: int = 90
    session_ttl_minutes: int = 720

    # ---- derived helpers -------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.app_env.lower() in {"development", "dev", "local"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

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
        key = self.api_keys.get(provider, "") or ""
        # Placeholder values shipped in .env.example do not count as configured.
        if not key or key.startswith("your-"):
            return False
        return True


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
