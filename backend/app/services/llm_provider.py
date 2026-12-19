from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
from math import ceil
import re
from typing import Protocol

import httpx
from pydantic import ValidationError

from ..config.settings import Settings
from .indexed_extraction import INDEXED_INSTRUCTIONS, IndexedInput, IndexedOutput

logger = logging.getLogger("uvicorn.error.briefready.provider")
GEMINI_OUTPUT_TOKENS = 4096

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


class GeminiCredentialRejected(ProviderConfigurationError):
    """Gemini explicitly rejected the primary key as invalid or expired."""


class ProviderUnavailable(ProviderError):
    pass


class ProviderRateLimited(ProviderError):
    pass


class ProviderQuotaExhausted(ProviderError):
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
    transport: httpx.AsyncBaseTransport | None, trust_env: bool = True, gemini: bool = False,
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
    retry_after = _retry_after(response.headers.get("Retry-After"))
    if status == 429:
        if gemini and _gemini_daily_quota(response):
            raise ProviderQuotaExhausted("The Gemini usage quota was reached.", upstream_status=status,
                                         retry_after=retry_after)
        raise ProviderRateLimited(
            "The LLM provider rate limit was reached.", upstream_status=status, retry_after=retry_after,
        )
    if status in (408, 504):
        raise ProviderTimeout("The LLM provider timed out.", upstream_status=status)
    if status == 413:
        raise ProviderPayloadTooLarge("The LLM provider rejected the payload size.", upstream_status=status)
    if gemini and status in (400, 401, 403) and _gemini_key_rejected(response, recoverable_only=True):
        raise GeminiCredentialRejected("Gemini rejected the credential.", upstream_status=status, retry_after=retry_after)
    if status in (401, 403) or (gemini and status == 400 and _gemini_key_rejected(response)):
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


def _retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    if re.fullmatch(r"[0-9]{1,9}", value.strip()):
        return int(value)
    try:
        instant = parsedate_to_datetime(value)
        if instant.tzinfo is not None:
            return max(0, ceil((instant - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        pass
    # A supplied but unusable hint must not trigger a premature retry.
    return 86_401


def _gemini_error_details(response: httpx.Response, detail_type: str, *, status: str | None = None) -> list[dict]:
    try:
        envelope = response.json()
    except ValueError:
        return []
    error = envelope.get("error") if isinstance(envelope, dict) else None
    if not isinstance(error, dict) or (status is not None and error.get("status") != status):
        return []
    details = error.get("details")
    if not isinstance(details, list):
        return []
    return [detail for detail in details if isinstance(detail, dict) and detail.get("@type") == detail_type]


def _gemini_key_rejected(response: httpx.Response, *, recoverable_only: bool = False) -> bool:
    reasons = {"API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_REVOKED"}
    if not recoverable_only:
        reasons.update(("API_KEY_SERVICE_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED"))
    return any(
        detail.get("domain") == "googleapis.com"
        and detail.get("reason") in reasons
        for detail in _gemini_error_details(response, "type.googleapis.com/google.rpc.ErrorInfo")
    )


def _gemini_daily_quota(response: httpx.Response) -> bool:
    for detail in _gemini_error_details(
        response, "type.googleapis.com/google.rpc.QuotaFailure", status="RESOURCE_EXHAUSTED",
    ):
        violations = detail.get("violations")
        for violation in violations if isinstance(violations, list) else ():
            if isinstance(violation, dict) and (
                violation.get("quotaValue") in (0, "0")
                or any("perday" in str(violation.get(field, "")).casefold()
                       for field in ("quotaId", "quotaMetric"))
            ):
                return True
    return False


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


def _compact_gemini_extraction(schema: dict) -> dict:
    """Use the first verbatim citation as the statement on the Gemini wire."""
    schema = gemini_schema(schema)
    candidate = schema.get("$defs", {}).get("RequirementCandidate")
    if candidate is not None:
        candidate["properties"].pop("statement", None)
        candidate["required"] = [key for key in candidate["required"] if key != "statement"]
        # Only explicitly stated decisions can reconstruct a statement from a source quote.
        schema["$defs"]["CandidateBasis"]["enum"] = ["explicit"]
    return schema


def _restore_gemini_statements(raw: str) -> str:
    try:
        body = json.loads(raw)
        candidates = body["candidates"]
        if not isinstance(candidates, list):
            return raw
        for candidate in candidates:
            if candidate.get("basis") == "explicit" and "statement" not in candidate:
                candidate["statement"] = candidate["evidence"][0]["quote"]
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        # Leave malformed payloads for the strict, provider-independent validator.
        return raw
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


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
        backup = settings.gemini_backup_api_key
        self._backup = backup if (
            settings.gemini_backup_same_project and backup and backup.get_secret_value().strip() and backup != key
        ) else None
        self._model = model
        self._transport = transport

    def recover_credential(self) -> bool:
        if self._backup is None:
            return False
        self._key, self._backup = self._backup, None
        return True

    async def complete(
        self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float
    ) -> str:
        compact = "RequirementCandidate" in schema.get("$defs", {})
        indexed = IndexedInput.prepare(source_data) if compact else None
        response_schema = _compact_gemini_extraction(schema)
        if indexed:
            instructions = INDEXED_INSTRUCTIONS
            source_data = indexed.data
            response_schema = gemini_schema(IndexedOutput.model_json_schema())
        elif compact:
            instructions += (
                "\nFor this schema, omit the statement property. Return only explicitly stated decisions. "
                "Put the candidate's exact standalone statement in its first evidence quote. "
                "For a contradiction, add the opposing source quote as additional evidence."
            )
        payload = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": source_data}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": response_schema,
                "maxOutputTokens": GEMINI_OUTPUT_TOKENS,
            },
        }
        response = await post_completion(
            f"{self.endpoint}/{self._model}:generateContent",
            {"x-goog-api-key": self._key.get_secret_value()}, payload,
            timeout_seconds=timeout_seconds, transport=self._transport, trust_env=False, gemini=True,
        )
        try:
            raw = self._completion_text(response)
            if indexed:
                return indexed.expand(raw)
        except InvalidProviderOutput as exc:
            if not indexed or exc.stage == "output_limit":
                raise
            raise InvalidProviderOutput("Invalid indexed completion.", stage="references") from None
        except (ValidationError, ValueError, KeyError):
            raise InvalidProviderOutput("Invalid indexed references.", stage="references") from None
        return _restore_gemini_statements(raw) if compact else raw

    @classmethod
    def _completion_text(cls, response: httpx.Response) -> str:
        try:
            body = response.json()
            if body.get("promptFeedback", {}).get("blockReason"):
                raise ProviderRefused("Gemini declined the extraction request.")
            candidate, = body["candidates"]
            reason = candidate["finishReason"]
            usage = body.get("usageMetadata")
            if not isinstance(usage, dict):
                usage = {}
            counts = tuple(usage.get(key) for key in (
                "promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount",
            ))
            outcome = reason if reason in ("STOP", "MAX_TOKENS") else "other"
            logger.info("Gemini completion finish=%s budget=%d prompt=%s output=%s thinking=%s", outcome,
                        GEMINI_OUTPUT_TOKENS, *(count if type(count) is int else None for count in counts))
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
