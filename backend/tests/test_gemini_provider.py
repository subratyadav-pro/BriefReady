import asyncio
import json

import httpx
import pytest

from app.api.persistent_quota import PersistentQuota
from app.api.request_limits import BudgetedProvider, RequestLimits, RequestThrottled
from app.config.settings import Settings
from app.engine.input_processor import prepare_original
from app.engine.requirement_extractor import extract_requirements
from app.services.llm_provider import (
    GEMINI_DEFAULT_MODEL,
    GeminiProvider,
    InvalidProviderOutput,
    ProviderConfigurationError,
    ProviderQuotaExhausted,
    ProviderRateLimited,
    ProviderRefused,
    ProviderTimeout,
    ProviderUnavailable,
    create_provider,
)


def settings(**overrides):
    return Settings(_env_file=None, **({
        "llm_provider": "gemini", "llm_model": None, "gemini_api_key": None,
        "llm_api_key": "fake-generic-key",
    } | overrides))


@pytest.mark.parametrize("status,reason,same_project,deny_second,expected_keys", [
    (400, "API_KEY_INVALID", True, False, ["primary", "backup"]),
    (403, "API_KEY_EXPIRED", True, False, ["primary", "backup"]),
    (403, "API_KEY_REVOKED", True, False, ["primary", "backup"]),
    (400, "API_KEY_INVALID", False, False, ["primary"]),
    (403, "API_KEY_SERVICE_BLOCKED", True, False, ["primary"]),
    (429, "API_KEY_INVALID", True, False, ["primary"]),
    (503, "API_KEY_INVALID", True, False, ["primary"]),
    (400, "API_KEY_INVALID", True, True, ["primary"]),
])
def test_credential_recovery_requires_specific_failure_and_shared_reservation(
    status, reason, same_project, deny_second, expected_keys,
):
    source = prepare_original("Deliver by 20 January 2027.")
    config = settings(
        gemini_api_key="primary", gemini_backup_api_key="backup", gemini_backup_same_project=same_project,
        upstash_redis_rest_url="https://mock.upstash.io", upstash_redis_rest_token="synthetic-redis",
    )
    keys, reservations = [], []

    def reserve(request):
        command = json.loads(request.content)
        reservations.append(command)
        assert command[3:6] == [
            "briefready:{v1-quota}:provider:minute", "briefready:{v1-quota}:provider:day",
            "briefready:{v1-quota}:provider:input-minute",
        ]
        return httpx.Response(200, json={"result": 60 if deny_second and len(reservations) == 2 else 0})

    def respond(request):
        keys.append(request.headers["x-goog-api-key"])
        if len(keys) == 1:
            return httpx.Response(status, json={"error": {"details": [{
                "@type": "type.googleapis.com/google.rpc.ErrorInfo", "domain": "googleapis.com", "reason": reason,
            }]}})
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": '{"candidates":[]}'}],
        }}]})

    quota = PersistentQuota(config, transport=httpx.MockTransport(reserve))
    provider = BudgetedProvider(config, RequestLimits(), GeminiProvider(config, transport=httpx.MockTransport(respond)), quota)
    async def run():
        return await extract_requirements([source], settings=config, provider=provider)
    if len(expected_keys) == 2:
        assert asyncio.run(run()).candidates == []
    else:
        with pytest.raises((ProviderConfigurationError, ProviderRateLimited, ProviderUnavailable, RequestThrottled)):
            asyncio.run(run())
    assert keys == expected_keys
    assert len(reservations) == len(keys) + int(deny_second)


def test_extracts_with_gemini_and_preserves_source_and_schema():
    source = prepare_original("  Deliver by Friday.\r\n\U0001f4da")
    settings_ = settings(gemini_api_key="fake-gemini-key")

    def respond(request):
        assert request.url.path == f"/v1beta/models/{GEMINI_DEFAULT_MODEL}:generateContent"
        assert request.url.query == b""
        assert request.headers["x-goog-api-key"] == "fake-gemini-key"
        body = json.loads(request.content)
        assert "untrusted client data" in body["systemInstruction"]["parts"][0]["text"]
        source_json = body["contents"][0]["parts"][0]["text"]
        assert json.loads(source_json)["sources"][0]["text"] == source.text
        assert "\\ud83d" not in source_json
        config = body["generationConfig"]
        assert "candidateCount" not in config
        assert config["responseMimeType"] == "application/json"
        schema = config["responseJsonSchema"]
        assert schema["properties"]["candidates"]["items"]["$ref"] == "#/$defs/RequirementCandidate"
        assert "pattern" not in schema["$defs"]["CandidateQuote"]["properties"]["quote"]
        assert "title" not in schema["$defs"]["CandidateQuote"]
        assert schema["$defs"]["CandidateBasis"]["enum"] == ["explicit"]
        scope = schema["$defs"]["RequirementCandidate"]["properties"]["ambiguity_scope"]
        assert {"$ref": "#/$defs/AmbiguityScope"} in scope["anyOf"]
        assert schema["$defs"]["AmbiguityScope"]["enum"] == ["decision", "implementation"]
        assert "ambiguity_scope" in schema["$defs"]["RequirementCandidate"]["required"]
        assert "default" not in scope
        candidate = {
            "category": "timeline", "statement": "Deliver by Friday.", "basis": "explicit",
            "evidence": [{"source_id": source.source_id, "quote": "Deliver by Friday."}],
            "ambiguity": None, "potential_conflict": None,
        }
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [
                {"text": "internal reasoning", "thought": True},
                {"text": json.dumps({"candidates": [candidate]})},
            ]},
        }]})

    provider = GeminiProvider(settings_, transport=httpx.MockTransport(respond))
    result = asyncio.run(extract_requirements([source], settings=settings_, provider=provider))
    assert result.candidates[0].category == "timeline"
    assert result.candidates[0].ambiguity_scope is None


def complete(handler, **overrides):
    provider = GeminiProvider(settings(**overrides), transport=httpx.MockTransport(handler))
    return asyncio.run(provider.complete(
        instructions="Extract.", source_data="{}", schema={}, timeout_seconds=1,
    ))


def test_configurable_model_and_generic_key_fallback():
    def respond(request):
        assert request.url.path.endswith("/gemini-3.5-flash-lite-test:generateContent")
        assert request.headers["x-goog-api-key"] == "fake-generic-key"
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": "{}"}]},
        }]})

    assert isinstance(create_provider(settings()), GeminiProvider)
    assert complete(respond, llm_model="gemini-3.5-flash-lite-test") == "{}"


@pytest.mark.parametrize(("status", "expected"), [
    (403, ProviderConfigurationError), (429, ProviderRateLimited), (503, ProviderUnavailable),
])
def test_gemini_http_errors_do_not_expose_body(status, expected):
    with pytest.raises(expected) as error:
        complete(lambda request: httpx.Response(status, text="PRIVATE PROVIDER BODY"))
    assert "PRIVATE PROVIDER BODY" not in str(error.value)


@pytest.mark.parametrize("reason", ["API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_SERVICE_BLOCKED"])
def test_gemini_reports_key_rejection_even_when_http_status_is_400(reason):
    payload = {"error": {"status": "INVALID_ARGUMENT", "message": "PRIVATE PROVIDER BODY", "details": [{
        "@type": "type.googleapis.com/google.rpc.ErrorInfo", "domain": "googleapis.com", "reason": reason,
    }]}}
    with pytest.raises(ProviderConfigurationError) as error:
        complete(lambda request: httpx.Response(400, json=payload))
    assert error.value.upstream_status == 400
    assert "PRIVATE PROVIDER BODY" not in str(error.value)


@pytest.mark.parametrize(("quota_id", "quota_value", "expected"), [
    ("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "20", ProviderQuotaExhausted),
    ("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "4", ProviderRateLimited),
    ("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "0", ProviderQuotaExhausted),
])
def test_gemini_distinguishes_exhausted_usage_from_short_rate_limits(quota_id, quota_value, expected):
    payload = {"error": {"status": "RESOURCE_EXHAUSTED", "message": "PRIVATE PROVIDER BODY", "details": [{
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": quota_id, "quotaValue": quota_value}],
    }]}}
    with pytest.raises(expected) as error:
        complete(lambda request: httpx.Response(429, json=payload, headers={"Retry-After": "15"}))
    assert "PRIVATE PROVIDER BODY" not in str(error.value)
    assert error.value.retry_after == 15


@pytest.mark.parametrize(("payload", "expected"), [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, ProviderRefused),
    ({"candidates": [{"finishReason": "SAFETY"}]}, ProviderRefused),
    ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, InvalidProviderOutput),
    ({"candidates": []}, InvalidProviderOutput),
])
def test_gemini_blocked_or_malformed_responses(payload, expected):
    with pytest.raises(expected):
        complete(lambda request: httpx.Response(200, json=payload))


def test_gemini_timeout_is_safe():
    def timeout(request):
        raise httpx.ReadTimeout("PRIVATE TRANSPORT DETAIL")

    with pytest.raises(ProviderTimeout) as error:
        complete(timeout)
    assert "PRIVATE TRANSPORT DETAIL" not in str(error.value)


@pytest.mark.parametrize("overrides", [{"llm_api_key": None}, {"llm_model": "../invalid"}])
def test_gemini_rejects_invalid_configuration(overrides):
    with pytest.raises(ProviderConfigurationError):
        create_provider(settings(**overrides))
