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

    ai_provider: str = "deepseek"
    ai_model: str = "deepseek-flash"
    # Must remain false until a real atomic reservation adapter is installed.
    ai_admission_enforcement_enabled: bool = False
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    anthropic_api_key: str | None = None
    # Server-only Google Gemini Developer API credentials for future image jobs.
    gemini_api_key: str | None = None
    gemini_image_model: str = "gemini-3.1-flash-image"
    ollama_api_base: str = "http://localhost:11434"

    # Supabase Auth verifies user sessions. Never put the service-role key in the frontend.
    supabase_url: str | None = None
    # Server-only key; never expose to frontend or API responses.
    supabase_service_role_key: str | None = None
    # Dedicated server-only AES-256-GCM key (base64-encoded 32 bytes).
    # Leave unset until a secret manager / rotation procedure is configured.
    generation_payload_encryption_key: str | None = None
    # Pixel Work is deliberately disabled until a reviewed RPC migration and staging test exist.
    pixel_work_admission_enabled: bool = False
    pixel_work_budget_account_id: str | None = None
    pixel_work_payload_encryption_key: str | None = None
    pixel_work_payload_key_id: str | None = None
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
