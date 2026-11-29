"""Environment configuration for services/api."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


SUPPORTED_LANGUAGES = ["en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN"]


def _default_samples_dir() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "samples"
        if candidate.exists():
            return candidate
    return Path("/app/samples")


class Settings(BaseSettings):
    """Runtime settings for the deterministic business API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "retaivo-api"
    version: str = "0.1.0"
    demo_mode: str = "auto"
    default_language: str = "ta-IN"
    shop_id: str = "shop_demo"
    data_dir: Path = Path("./data")
    samples_dir: Path = _default_samples_dir()
    database_url: str | None = None
    sarvam_api_key: SecretStr | None = None
    cartesia_api_key: SecretStr | None = None

    def provider_status(self) -> dict[str, bool]:
        """Return configured boolean flags without exposing secrets."""
        has_sarvam = bool(self.sarvam_api_key and self.sarvam_api_key.get_secret_value().strip())
        has_cartesia = bool(self.cartesia_api_key and self.cartesia_api_key.get_secret_value().strip())
        return {
            "sarvam_doc_ai": has_sarvam,
            "sarvam_stt": has_sarvam,
            "sarvam_tts": has_sarvam,
            "sarvam_llm": has_sarvam,
            "cartesia_tts": has_cartesia,
        }

    @property
    def is_demo_mode(self) -> bool:
        """Resolve DEMO_MODE=auto|true|false safely without crashing on missing keys."""
        raw = self.demo_mode.strip().lower()
        if raw in {"1", "true", "yes", "on"}:
            return True
        if raw in {"0", "false", "no", "off"}:
            return False
        # DEMO_MODE=auto: enable demo mode whenever Sarvam key is absent.
        return not self.provider_status()["sarvam_doc_ai"]

    @property
    def effective_database_url(self) -> str:
        """Return SQLite database URL under data_dir unless explicitly overridden."""
        if self.database_url:
            return self.database_url
        db_path = (self.data_dir / "retaivo.db").resolve()
        return f"sqlite:///{db_path.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    """Return cached API settings."""
    return Settings()

