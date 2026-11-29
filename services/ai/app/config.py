"""Environment-based configuration for the AI service."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="AI_",
        extra="ignore",
    )

    app_name: str = "retaivo-ai-service"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8001
    log_level: str = "INFO"
    llm_provider: str | None = None
    llm_api_key: SecretStr | None = None
    sarvam_api_key: SecretStr | None = None
    vision_provider: str | None = None
    vision_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the cached application configuration without exposing secrets."""

    return Settings()
