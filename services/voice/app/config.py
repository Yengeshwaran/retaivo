"""Environment configuration for services/voice."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


SUPPORTED_LANGUAGES = ("en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN")

# Bulbul v4 Flash expects persona IDs, not the short speaker names used by
# Bulbul v2/v3. These IDs are pinned to documented personas; the language
# passed to TTS remains the authority for text normalisation and synthesis.
# Sarvam documents that a v4 persona may be used with any supported language,
# so the Kannada fallback deliberately uses the documented default persona
# until it is auditioned with a live provider account.
BULBUL_V4_VOICES = {
    "en-IN": "dev_en_conversational",
    "hi-IN": "aditya_hi_conversational",
    "ta-IN": "gokul_ta_narration",
    "te-IN": "kavitha_te_narration",
    "kn-IN": "shubh_en_narration_gentle",
}


class Settings(BaseSettings):
    """Runtime settings for the voice orchestration service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "retaivo-voice"
    demo_mode: str = "auto"
    default_language: str = "ta-IN"
    api_base_url: str = "http://api:8000"
    shop_id: str = "shop_demo"
    transport_mode: str = "websocket"  # websocket | smallwebrtc
    ice_servers: str = ""
    sarvam_api_key: SecretStr | None = None
    cartesia_api_key: SecretStr | None = None

    def provider_status(self) -> dict[str, bool]:
        """Return configured boolean flags only; never expose keys."""
        has_sarvam = bool(self.sarvam_api_key and self.sarvam_api_key.get_secret_value().strip())
        has_cartesia = bool(self.cartesia_api_key and self.cartesia_api_key.get_secret_value().strip())
        return {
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
        providers = self.provider_status()
        return not (providers["sarvam_stt"] and providers["sarvam_tts"])


@lru_cache
def get_settings() -> Settings:
    """Return cached voice settings."""
    return Settings()

