import asyncio
import json

import httpx
import pytest

from app.config.settings import Settings
from app.services.llm_provider import (
    InvalidProviderOutput,
    OpenAIProvider,
    ProviderConfigurationError,
    ProviderRateLimited,
    ProviderRefused,
    ProviderTimeout,
    ProviderUnavailable,
    create_provider,
)


TEST_SCHEMA = {
    "type": "object",
    "properties": {"candidates": {"type": "array", "items": {"type": "string"}}},
    "required": ["candidates"],
    "additionalProperties": False,
}


def settings(**values):
    return Settings(_env_file=None, **({"llm_api_key": "mock-test-key"} | values))


def provider_for(handler, **values):
    return OpenAIProvider(settings(**values), transport=httpx.MockTransport(handler))


def complete(provider):
    return asyncio.run(provider.complete(
        instructions="Extract requirements.", source_data='{"sources":[]}',
        schema=TEST_SCHEMA, timeout_seconds=1,
    ))


def test_openai_sends_configured_model_and_strict_schema():
    def respond(request):
        assert request.url == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer mock-test-key"
        body = json.loads(request.content)
        assert body["model"] == "configured-model"
        assert body["store"] is False
        assert [message["role"] for message in body["messages"]] == ["system", "user"]
        schema = body["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert schema["schema"] == TEST_SCHEMA
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": '{"candidates":[]}'},
        }]})

    assert complete(provider_for(respond, llm_model="configured-model")) == '{"candidates":[]}'


@pytest.mark.parametrize(("status", "error"), [
    (401, ProviderConfigurationError), (403, ProviderConfigurationError),
    (429, ProviderRateLimited), (503, ProviderUnavailable),
])
def test_http_failures_are_safe_and_not_retried(status, error):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(status, text="PRIVATE PROVIDER BODY")

    with pytest.raises(error) as raised:
        complete(provider_for(respond))
    assert len(calls) == 1
    assert "PRIVATE PROVIDER BODY" not in str(raised.value)


@pytest.mark.parametrize(("exception", "expected"), [
    (httpx.ReadTimeout, ProviderTimeout), (httpx.ConnectError, ProviderUnavailable),
])
def test_transport_failures(exception, expected):
    def respond(request):
        raise exception("PRIVATE TRANSPORT DETAIL")

    with pytest.raises(expected) as raised:
        complete(provider_for(respond))
    assert "PRIVATE TRANSPORT DETAIL" not in str(raised.value)


@pytest.mark.parametrize("body", [
    b"unparseable", b'{"choices":[]}',
    b'{"choices":[{"finish_reason":"length","message":{"content":"partial"}}]}',
    b'{"choices":[{"finish_reason":"stop","message":{"content":42}}]}',
])
def test_malformed_response_envelopes(body):
    with pytest.raises(InvalidProviderOutput):
        complete(provider_for(lambda request: httpx.Response(200, content=body)))


def test_explicit_provider_refusal_is_distinct():
    payload = {"choices": [{"finish_reason": "stop", "message": {"refusal": "PRIVATE REFUSAL"}}]}
    with pytest.raises(ProviderRefused) as raised:
        complete(provider_for(lambda request: httpx.Response(200, json=payload)))
    assert "PRIVATE REFUSAL" not in str(raised.value)


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_key_fails_locally(key):
    with pytest.raises(ProviderConfigurationError, match="LLM_API_KEY"):
        create_provider(settings(llm_provider="openai", llm_api_key=key))


def test_unsupported_provider_fails_locally():
    with pytest.raises(ProviderConfigurationError, match="LLM_PROVIDER"):
        create_provider(settings(llm_provider="unconfigured"))
