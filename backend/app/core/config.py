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

    # Agent planning endpoint is disabled until separately approved for rollout.
    agent_dispatcher_enabled: bool = False
    # Deterministic read-only code/design review endpoint; disabled until rollout approval.
    agent_review_enabled: bool = False
    pixel_preview_enabled: bool = False
    # Explicitly consented assistant memory; disabled until migration 0044 is deployed.
    assistant_memory_enabled: bool = False
    # AI accountant chat is separately disabled until owner-approved provider rollout.
    owner_accountant_enabled: bool = False
    # Separate Kati/Pixel persistent conversations require migration 0045.
    assistant_spaces_enabled: bool = False
    pixel_assistant_enabled: bool = False
    # Financial mutations stay disabled; the accountant is read-only.
    owner_finance_execution_enabled: bool = False

    ai_provider: str = "deepseek"
    ai_model: str = "deepseek-flash"
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    anthropic_api_key: str | None = None
    # Server-only Gemini Developer API settings; never expose these in frontend responses.
    gemini_api_key: str | None = None
    gemini_api_tier: str = "unverified"
    gemini_image_model: str = "gemini-3.1-flash-image"

    # Gemini TTS remains unavailable until separately approved and account-verified.
    gemini_tts_enabled: bool = False
    gemini_tts_paid_requests_enabled: bool = False
    gemini_tts_input_rate_usd_per_million: str | None = None
    gemini_tts_audio_rate_usd_per_million: str | None = None
    gemini_tts_price_version: str | None = None

    # Text-provider price schedules must be explicitly verified and configured by the owner.
    # Model matching is exact after removing a LiteLLM provider prefix.
    gemini_text_priced_model: str | None = None
    gemini_text_input_rate_usd_per_million: str | None = None
    gemini_text_output_rate_usd_per_million: str | None = None
    gemini_text_price_version: str | None = None
    anthropic_text_priced_model: str | None = None
    anthropic_text_input_rate_usd_per_million: str | None = None
    anthropic_text_output_rate_usd_per_million: str | None = None
    anthropic_text_price_version: str | None = None

    # Google Speech-to-Text stays disabled unless explicitly enabled server-side.
    google_speech_enabled: bool = False
    google_speech_paid_requests_enabled: bool = False
    google_speech_service_account_json: str | None = None
    # Must be set to the verified Google Speech v1 standard no-data-logging USD/minute rate.
    google_speech_price_usd_per_minute: str | None = None
    google_speech_price_version: str | None = None

    # Kling is intentionally disabled until finance controls, durable admission,
    # private-media transfer, polling and an isolated worker are deployed.
    kling_api_key: str | None = None
    kling_api_base_url: str = "https://api-singapore.klingai.com"
    kling_video_enabled: bool = False
    # Account-verified USD value of one Kling billing unit. Unset means no quote/admission.
    kling_unit_usd_rate: str | None = None
    # Must identify the owner-verified provider price schedule used for a quote.
    kling_price_version: str | None = None

    ollama_api_base: str = "http://localhost:11434"

    # Supabase Auth verifies user sessions. Never put the service-role key in the frontend.
    supabase_url: str | None = None
    # Server-only key; never expose to frontend or API responses.
    supabase_service_role_key: str | None = None
    # Prefer immutable Supabase auth user UUID for production admin assignment.
    owner_user_id: str | None = None
    # Transitional fallback for deployments that have not configured owner_user_id.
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
