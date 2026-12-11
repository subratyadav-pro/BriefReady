import re
from typing import Protocol

import httpx

from ..config.settings import Settings


class ProviderError(Exception):
    """Provider failure with a message safe to surface without response data."""

    def __init__(
        self, message: str, *, upstream_status: int | None = None,
        stage: str | None = None, retry_after: int | None = None,
    ):
        super().__init__(message)
        self.upstream_status = upstream_status
        self.stage = stage
        self.retry_after = retry_after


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


class ProviderPayloadTooLarge(ProviderError):
    pass


class ProviderRequestRejected(ProviderError):
    pass


class LLMProvider(Protocol):
    async def complete(
        self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float
    ) -> str:
        """Return one structured completion as JSON text."""


GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"


class OpenAIProvider:
    endpoint = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not settings.llm_api_key or not settings.llm_api_key.get_secret_value().strip():
            raise ProviderConfigurationError("LLM_API_KEY is required for OpenAI.")
        model = settings.llm_model if settings.llm_model is not None else "gpt-4o-mini"
        if not model.strip():
            raise ProviderConfigurationError("LLM_MODEL is required for OpenAI.")
        self._key = settings.llm_api_key
        self._model = model.strip()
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
        response = await post_completion(
            self.endpoint, {"Authorization": f"Bearer {self._key.get_secret_value()}"},
            payload, timeout_seconds=timeout_seconds, transport=self._transport,
        )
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
        raise InvalidProviderOutput("The LLM provider returned an invalid completion envelope.", stage="envelope")


async def post_completion(
    endpoint: str, headers: dict[str, str], payload: dict, *, timeout_seconds: float,
    transport: httpx.AsyncBaseTransport | None, trust_env: bool = True,
) -> httpx.Response:
    try:
        async with httpx.AsyncClient(
            transport=transport, timeout=timeout_seconds, trust_env=trust_env
        ) as client:
            response = await client.post(endpoint, headers=headers, json=payload)
    except httpx.TimeoutException:
        raise ProviderTimeout("The LLM provider timed out.", stage="transport") from None
    except httpx.RequestError:
        raise ProviderUnavailable("The LLM provider could not be reached.", stage="transport") from None

    status = response.status_code
    delay = response.headers.get("Retry-After", "")
    retry_after = int(delay) if re.fullmatch(r"[0-9]{1,4}", delay) else None
    if retry_after is not None and not 1 <= retry_after <= 3600:
        retry_after = None
    if status == 429:
        raise ProviderRateLimited(
            "The LLM provider rate limit was reached.", upstream_status=status, retry_after=retry_after,
        )
    if status in (408, 504):
        raise ProviderTimeout("The LLM provider timed out.", upstream_status=status)
    if status == 413:
        raise ProviderPayloadTooLarge("The LLM provider rejected the payload size.", upstream_status=status)
    if status in (401, 403):
        raise ProviderConfigurationError("The LLM provider rejected access.", upstream_status=status)
    if status in (400, 404, 422):
        raise ProviderRequestRejected("The LLM provider rejected the request.", upstream_status=status)
    if status == 503:
        raise ProviderUnavailable(
            "The LLM provider is temporarily unavailable.", upstream_status=status, retry_after=retry_after,
        )
    if not response.is_success:
        raise ProviderUnavailable("The LLM provider returned an HTTP error.", upstream_status=status)
    return response


def gemini_schema(schema: dict) -> dict:
    # String regex and length constraints are enforced by the local Pydantic model.
    result = {key: value for key, value in schema.items() if key not in {"pattern", "minLength", "title"}}
    for key in ("properties", "$defs"):
        if key in result:
            result[key] = {name: gemini_schema(node) for name, node in result[key].items()}
    if "items" in result:
        result["items"] = gemini_schema(result["items"])
    if "anyOf" in result:
        result["anyOf"] = [gemini_schema(node) for node in result["anyOf"]]
    return result


class GeminiProvider:
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models"
    refusal_reasons = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
                       "MODEL_ARMOR", "IMAGE_SAFETY"}

    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        key = settings.gemini_api_key if settings.gemini_api_key is not None else settings.llm_api_key
        if not key or not key.get_secret_value().strip():
            raise ProviderConfigurationError("GEMINI_API_KEY or LLM_API_KEY is required for Gemini.")
        model = settings.llm_model.strip() if settings.llm_model is not None else GEMINI_DEFAULT_MODEL
        if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]*", model):
            raise ProviderConfigurationError("LLM_MODEL must be a Gemini model ID.")
        self._key = key
        self._model = model
        self._transport = transport

    async def complete(
        self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float
    ) -> str:
        payload = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": source_data}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": gemini_schema(schema),
                "maxOutputTokens": 4096,
            },
        }
        response = await post_completion(
            f"{self.endpoint}/{self._model}:generateContent",
            {"x-goog-api-key": self._key.get_secret_value()}, payload,
            timeout_seconds=timeout_seconds, transport=self._transport, trust_env=False,
        )
        return self._completion_text(response)

    @classmethod
    def _completion_text(cls, response: httpx.Response) -> str:
        try:
            body = response.json()
            if body.get("promptFeedback", {}).get("blockReason"):
                raise ProviderRefused("Gemini declined the extraction request.")
            candidate, = body["candidates"]
            reason = candidate["finishReason"]
            if reason in cls.refusal_reasons:
                raise ProviderRefused("Gemini declined the extraction request.")
            if reason == "MAX_TOKENS":
                raise InvalidProviderOutput("Gemini stopped before completing the response.", stage="output_limit")
            if reason == "STOP":
                parts = candidate["content"]["parts"]
                text = "".join(part["text"] for part in parts if not part.get("thought"))
                if text.strip():
                    return text
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        raise InvalidProviderOutput("Gemini returned an invalid completion envelope.", stage="envelope")


def create_provider(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.strip().lower()
    if provider == "openai":
        return OpenAIProvider(settings)
    if provider == "gemini":
        return GeminiProvider(settings)
    raise ProviderConfigurationError("LLM_PROVIDER must name a supported provider.")
