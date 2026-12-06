from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PWA Studio API"
    app_env: Literal["development", "production", "test"] = "development"
    api_prefix: str = "/api"
    cors_origins: str = (
        "http://localhost:5500,http://127.0.0.1:5500,"
        "https://lina1209.github.io"
    )

    ai_provider: str = "deepseek"
    ai_model: str = "deepseek-flash"
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    anthropic_api_key: str | None = None
    ollama_api_base: str = "http://localhost:11434"

    # Speech endpoints are disabled by default and can only run in test environments.
    stt_mock_enabled: bool = False
    stt_live_enabled: bool = False
    stt_provider: Literal["none", "deepgram"] = "none"
    deepgram_api_key: str | None = None
    stt_max_audio_bytes: int = 1_048_576
    stt_max_audio_seconds: int = 30
    # Shared Redis limits are mandatory before any live STT provider request.
    redis_url: str | None = None
    stt_user_window_limit: int = Field(default=3, ge=1, le=1000)
    stt_user_window_seconds: int = Field(default=600, ge=60, le=86400)
    stt_global_daily_limit: int = Field(default=25, ge=1, le=100000)
    stt_concurrency_lease_ms: int = Field(default=60000, ge=1000, le=120000)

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
