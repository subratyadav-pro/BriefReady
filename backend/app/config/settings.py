from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    allowed_origins: str = (
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:4173,http://localhost:4173"
    )

    llm_provider: str = "openai"
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30.0, gt=0, le=45)

    llm_max_attempts: int = Field(default=2, ge=1, le=2)
    snapshot_signing_key: SecretStr | None = Field(default=None, min_length=32)
    rate_limit_client_per_minute: int = Field(default=30, ge=1, le=10_000)
    rate_limit_provider_per_minute: int = Field(default=10, ge=1, le=10_000)
    rate_limit_provider_per_day: int = Field(default=100, ge=1, le=100_000)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]
