from functools import lru_cache
from pathlib import Path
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
    openai_api_key: str | None = None
    deepseek_api_key: str | None = None
    anthropic_api_key: str | None = None
    # Server-only Gemini Developer API settings; never expose these in frontend responses.
    gemini_api_key: str | None = None
    gemini_api_tier: str = "unverified"
    gemini_image_model: str = "gemini-3.1-flash-image"
    ollama_api_base: str = "http://localhost:11434"

    # Supabase Auth verifies user sessions. Never put the service-role key in the frontend.
    supabase_url: str | None = None
    # Server-only key; never expose to frontend or API responses.
    supabase_service_role_key: str | None = None
    # Prefer immutable Supabase auth user UUID for production admin assignment.
    owner_user_id: str | None = None
    # Transitional fallback for deployments that have not configured owner_user_id.
    owner_email: str | None = None
    # Explicitly disabled by default; enabling financial mutations requires a separate release approval.
    owner_finance_execution_enabled: bool = False
    owner_accountant_enabled: bool = False

    # Optional private memory/knowledge services. All remain dormant by default.
    mem0_enabled: bool = False
    mem0_base_url: str | None = None
    mem0_api_key: str | None = None
    graphiti_enabled: bool = False
    graphiti_mcp_url: str | None = None
    graphiti_api_key: str | None = None
    graphify_index_path: str | None = str(Path(__file__).resolve().parents[2] / "data" / "graphify-runtime-index.json.gz.b64")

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
