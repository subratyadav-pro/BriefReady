from typing import Protocol

import httpx

from ..config.settings import Settings


class ProviderError(Exception):
    """Provider failure with a message safe to surface without response data."""


class ProviderConfigurationError(ProviderError):
    pass


class ProviderUnavailable(ProviderError):
    pass


class ProviderRateLimited(ProviderError):
    pass


class ProviderTimeout(ProviderError):
    pass


class InvalidProviderOutput(ProviderError):
    pass


class ProviderRefused(ProviderError):
    pass


class LLMProvider(Protocol):
    async def complete(
        self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float
    ) -> str:
        """Return one structured completion as JSON text."""


class OpenAIProvider:
    endpoint = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not settings.llm_api_key or not settings.llm_api_key.get_secret_value().strip():
            raise ProviderConfigurationError("LLM_API_KEY is required for OpenAI.")
        if not settings.llm_model.strip():
            raise ProviderConfigurationError("LLM_MODEL is required for OpenAI.")
        self._key = settings.llm_api_key
        self._model = settings.llm_model
        self._transport = transport

    async def complete(
        self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float
    ) -> str:
        payload = {
            "model": self._model,
            "store": False,
            "max_completion_tokens": 4096,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": source_data},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "requirement_extraction", "strict": True, "schema": schema},
            },
        }
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
                    json=payload,
                )
        except httpx.TimeoutException:
            raise ProviderTimeout("The LLM provider timed out.") from None
        except httpx.RequestError:
            raise ProviderUnavailable("The LLM provider could not be reached.") from None

        if response.status_code == 429:
            raise ProviderRateLimited("The LLM provider rate limit was reached.")
        if response.status_code in (401, 403):
            raise ProviderConfigurationError("The LLM provider rejected its credentials or access.")
        if not response.is_success:
            raise ProviderUnavailable("The LLM provider returned an unsuccessful response.")
        return self._completion_text(response)

    @staticmethod
    def _completion_text(response: httpx.Response) -> str:
        try:
            choice, = response.json()["choices"]
            message = choice["message"]
            if message.get("refusal") or choice["finish_reason"] == "content_filter":
                raise ProviderRefused("The LLM provider declined the extraction request.")
            if choice["finish_reason"] == "stop":
                content = message["content"]
                if isinstance(content, str) and content.strip():
                    return content
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        raise InvalidProviderOutput("The LLM provider returned an invalid completion envelope.")


def create_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider.strip().lower() == "openai":
        return OpenAIProvider(settings)
    raise ProviderConfigurationError("LLM_PROVIDER must name a supported provider.")
