import os
from pathlib import Path
import re
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

HTTPS_ORIGIN = re.compile(r"https://(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+", re.I)


UPSTASH_ORIGIN = re.compile(r"https://[a-z0-9-]+\.upstash\.io", re.I)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    briefready_env: Literal["local", "production"] = "local"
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
    access_code_sha256: SecretStr | None = None
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: SecretStr | None = None
    rate_limit_client_per_minute: int = Field(default=30, ge=1, le=10_000)
    rate_limit_provider_per_minute: int = Field(default=10, ge=1, le=10_000)
    rate_limit_provider_per_day: int = Field(default=100, ge=1, le=100_000)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def access_digests(self) -> tuple[str, ...]:
        raw = self.access_code_sha256.get_secret_value() if self.access_code_sha256 else ""
        return tuple(item.strip().lower() for item in raw.split(",") if item.strip())

    def validate_deployment(self) -> None:
        if self.briefready_env != "production":
            if os.environ.get("RENDER", "").casefold() == "true":
                raise RuntimeError("Set BRIEFREADY_ENV=production when running on Render.")
            return
        if not self.cors_origins or any(not HTTPS_ORIGIN.fullmatch(origin) for origin in self.cors_origins):
            raise RuntimeError("Set ALLOWED_ORIGINS to exact HTTPS origins without wildcards, paths or ports.")
        if self.snapshot_signing_key is None:
            raise RuntimeError("Set a persistent SNAPSHOT_SIGNING_KEY before starting production.")
        if self.llm_provider.strip().casefold() != "gemini" or not (
            self.gemini_api_key and self.gemini_api_key.get_secret_value().strip()
        ):
            raise RuntimeError("Set LLM_PROVIDER=gemini and provide the server-side GEMINI_API_KEY for production.")
        if not 1 <= len(self.access_digests) <= 32 or any(
            not re.fullmatch(r"[a-f0-9]{64}", digest) for digest in self.access_digests
        ):
            raise RuntimeError("Set ACCESS_CODE_SHA256 to the SHA-256 hashes of one to 32 demo access codes.")
        if not UPSTASH_ORIGIN.fullmatch(self.upstash_redis_rest_url) or not (
            self.upstash_redis_rest_token and self.upstash_redis_rest_token.get_secret_value().strip()
        ):
            raise RuntimeError("Set UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN for persistent quotas.")
