from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PWA Studio API"
    app_env: Literal["development", "production", "test"] = "development"
    api_prefix: str = "/api"
    cors_origins: str = (
        "http://localhost:5500,http://127.0.0.1:5500,"
        "https://lina1209.github.io"
    )

    agent_dispatcher_enabled: bool = False
    agent_review_enabled: bool = False
    pixel_preview_enabled: bool = False
    assistant_memory_enabled: bool = False
    owner_accountant_enabled: bool = False
    assistant_spaces_enabled: bool = False
    pixel_assistant_enabled: bool = False
    owner_finance_execution_enabled: bool = False

    ai_provider: str = "deepseek"
    ai_model: str = "deepseek-flash"
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    anthropic_api_key: str | None = None
    # Gemini Developer API key is used by supported Developer API features only.
    gemini_api_key: str | None = None
    gemini_api_tier: str = "unverified"
    gemini_image_model: str = "gemini-3.1-flash-image"

    # Gemini 3.8 TTS is a Gemini Enterprise / Vertex AI Platform integration.
    # Keep service-account credentials server-side and disabled by default.
    gemini_tts_enabled: bool = False
    gemini_tts_paid_requests_enabled: bool = False
    gemini_tts_service_account_json: str | None = None
    gemini_tts_project_id: str | None = None
    gemini_tts_location: str = "global"
    gemini_tts_input_rate_usd_per_million: str | None = None
    gemini_tts_audio_rate_usd_per_million: str | None = None
    gemini_tts_price_version: str | None = None

    gemini_text_priced_model: str | None = None
    gemini_text_input_rate_usd_per_million: str | None = None
    gemini_text_output_rate_usd_per_million: str | None = None
    gemini_text_price_version: str | None = None
    anthropic_text_priced_model: str | None = None
    anthropic_text_input_rate_usd_per_million: str | None = None
    anthropic_text_output_rate_usd_per_million: str | None = None
    anthropic_text_price_version: str | None = None

    google_speech_enabled: bool = False
    google_speech_paid_requests_enabled: bool = False
    google_speech_service_account_json: str | None = None
    google_speech_price_usd_per_minute: str | None = None
    google_speech_price_version: str | None = None

    kling_api_key: str | None = None
    kling_api_base_url: str = "https://api-singapore.klingai.com"
    kling_video_enabled: bool = False
    kling_unit_usd_rate: str | None = None
    kling_price_version: str | None = None

    ollama_api_base: str = "http://localhost:11434"

    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    owner_user_id: str | None = None
    owner_email: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
