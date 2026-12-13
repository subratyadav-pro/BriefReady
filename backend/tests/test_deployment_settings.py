import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def production(**overrides):
    defaults = {
        "briefready_env": "production",
        "allowed_origins": "https://briefready-demo.vercel.app",
        "llm_provider": "gemini",
        "gemini_api_key": "synthetic-configuration-value",
        "snapshot_signing_key": "synthetic-signing-value-for-validation",
    }
    return Settings(_env_file=None, **(defaults | overrides))


def test_production_accepts_exact_https_origins_and_local_retains_loopback():
    settings = production(allowed_origins="https://briefready-demo.vercel.app, https://demo.example.org")
    settings.validate_deployment()
    assert settings.cors_origins == ["https://briefready-demo.vercel.app", "https://demo.example.org"]
    local = Settings(_env_file=None, briefready_env="local")
    local.validate_deployment()
    assert "http://127.0.0.1:5173" in local.cors_origins


@pytest.mark.parametrize("origin", ["*", "http://127.0.0.1:5173", "https://*.example.org", "https://example.org/path"])
def test_production_rejects_non_exact_https_origins(origin):
    with pytest.raises(RuntimeError, match="exact HTTPS origins"):
        production(allowed_origins=origin).validate_deployment()


def test_production_requires_server_provider_credential_and_persistent_signing():
    with pytest.raises(RuntimeError, match="SNAPSHOT_SIGNING_KEY"):
        production(snapshot_signing_key=None).validate_deployment()
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        production(gemini_api_key=None).validate_deployment()


def test_invalid_secret_value_is_omitted_from_startup_error():
    with pytest.raises(ValidationError) as error:
        production(snapshot_signing_key="short-secret")
    assert "short-secret" not in str(error.value)
