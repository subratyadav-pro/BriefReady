import asyncio
import json
from collections import defaultdict

import httpx
import pytest

from app.api import routes
from app.api.persistent_quota import INPUT_BUDGET_OFFSET, PersistentQuota, RESERVE
from app.api.request_limits import RequestLimits
from app.config.settings import Settings
from app.main import app
from app.services.llm_provider import ProviderQuotaExhausted, ProviderUnavailable


ORIGIN = "https://synthetic-demo.upstash.io"


class SharedRestStore:
    """Fake REST transport shared across independent backend and quota objects."""

    def __init__(self):
        self.counts = defaultdict(int)
        self.commands = []
        self.unavailable = False
        self.lock = asyncio.Lock()

    async def respond(self, request):
        assert str(request.url) == ORIGIN + "/"
        assert request.headers["authorization"] == "Bearer synthetic-quota-token"
        command = json.loads(request.content)
        assert command[:2] == ["EVAL", RESERVE]
        count = int(command[2])
        keys = command[3:3 + count]
        limits = list(map(int, command[5 + count:-1:2]))
        windows = list(map(int, command[4 + count:-1:2]))
        input_cost = int(command[-1])
        weights = [1] * count
        if input_cost:
            assert keys[-1].endswith(":provider:input-minute")
            weights[-1] = input_cost
        async with self.lock:
            self.commands.append(keys)
            if self.unavailable:
                return httpx.Response(503, json={"error": "synthetic-quota-token"})
            denied = [window for key, window, limit, weight in zip(keys, windows, limits, weights, strict=True)
                      if self.counts[key] + weight > limit]
            delay = max(denied, default=0)
            if 86_400 in denied:
                delay = -delay
            elif input_cost and self.counts[keys[-1]] + input_cost > limits[-1]:
                delay += INPUT_BUDGET_OFFSET
            if not delay:
                for key, weight in zip(keys, weights, strict=True):
                    self.counts[key] += weight
            return httpx.Response(200, json={"result": delay})


@pytest.fixture
def hosted(monkeypatch):
    settings = Settings(
        _env_file=None, briefready_env="production", allowed_origins="https://briefready.example.org",
        llm_provider="gemini", gemini_api_key="synthetic-provider-value", llm_max_attempts=1,
        snapshot_signing_key="synthetic-signing-value-for-production-tests",
        upstash_redis_rest_url=ORIGIN, upstash_redis_rest_token="synthetic-quota-token",
        rate_limit_client_per_minute=8, rate_limit_provider_per_minute=4, rate_limit_provider_per_day=4,
    )
    settings.validate_deployment()
    store = SharedRestStore()
    called = []

    class Provider:
        async def complete(self, *, source_data, **kwargs):
            called.append(1)
            source = json.loads(source_data)["sources"][0]
            quote = "Build a portfolio website."
            return json.dumps({"candidates": [{"statement": quote, "category": "deliverables", "basis": "explicit",
                                              "ambiguity": None, "potential_conflict": None,
                                              "evidence": [{"source_id": source["source_id"], "quote": quote}]}]})

    monkeypatch.setitem(app.dependency_overrides, routes.get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, routes.get_provider, Provider)
    monkeypatch.setattr(routes, "request_limits", RequestLimits())
    monkeypatch.setattr(routes, "PersistentQuota",
                        lambda config: PersistentQuota(config, transport=httpx.MockTransport(store.respond)))
    return settings, store, called


def test_shared_admission_and_provider_limits_survive_restart_and_concurrent_clients(hosted, monkeypatch):
    _, store, called = hosted

    async def run():
        monkeypatch.setenv("RENDER", "true")
        body = {"request_text": "Build a portfolio website."}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json=body)
            assert response.status_code == 200
            snapshot = response.json()
            monkeypatch.setattr(routes, "request_limits", RequestLimits())
            edits = [{"requirement_id": "decision:deliverables", "review_status": "verified"}]
            refined = await client.post("/api/refine", json={"previous": snapshot, "edits": edits})
            assert refined.status_code == 200 and refined.json()["revision"] == 2
            responses = await asyncio.gather(*(
                client.post("/api/analyze", json={"request_text": f"{body['request_text']} Run {n}."},
                            headers={"X-Forwarded-For": f"203.0.113.{n + 1}"}) for n in range(6)
            ))
            assert sorted(response.status_code for response in responses) == [200] * 3 + [429] * 3
            for denied in (result for result in responses if result.status_code == 429):
                assert denied.json()["error"]["code"] == "app_ai_quota_exhausted"
                assert denied.headers["Retry-After"] == "86400"
            assert refined.json()["analysis_id"] == snapshot["analysis_id"]

    asyncio.run(run())
    assert len(called) == 4
    assert store.counts["briefready:{v1-quota}:provider:day"] == 4


def test_render_client_cannot_reset_quota_by_spoofing_forwarded_prefix(hosted, monkeypatch):
    settings, store, called = hosted
    settings.rate_limit_client_per_minute = 1
    monkeypatch.setenv("RENDER", "true")

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            body = {"request_text": "Build a portfolio website."}
            assert (await client.post("/api/analyze", json=body, headers={"X-Forwarded-For": "203.0.113.10"})).status_code == 200
            monkeypatch.setattr(routes, "request_limits", RequestLimits())
            failed = await client.post("/api/analyze", json=body, headers={"X-Forwarded-For": "192.0.2.15, 203.0.113.10"})
            assert failed.status_code == 429
            assert failed.json()["error"]["code"] == "client_rate_limited"
            assert (await client.post("/api/analyze", json=body, headers={"X-Forwarded-For": "203.0.113.11"})).status_code == 200

    asyncio.run(run())
    assert len(called) == 2
    assert len([key for key in store.counts if ":client:" in key]) == 2
    assert not any("203.0.113." in key for key in store.counts)


def test_quota_storage_failure_is_sanitized_and_fails_closed(hosted):
    _, store, called = hosted
    store.unavailable = True
    settings = hosted[0]
    settings.limited_analysis_enabled = True

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."})
            assert response.status_code == 503 and response.json()["error"]["code"] == "quota_unavailable"
            for secret in ("synthetic-provider-value", "synthetic-quota-token", ORIGIN):
                assert secret not in response.text

    asyncio.run(run())
    assert not called


def test_weighted_input_budget_is_shared_and_rejection_does_not_spend_request_slots(hosted):
    settings, store, _ = hosted
    settings.rate_limit_provider_input_tokens_per_minute = 1000

    async def run():
        first = PersistentQuota(settings, transport=httpx.MockTransport(store.respond))
        second = PersistentQuota(settings, transport=httpx.MockTransport(store.respond))
        results = await asyncio.gather(first.provider_wait(600), second.provider_wait(600))
        assert sorted(results) == [0, INPUT_BUDGET_OFFSET + 60]
        assert store.counts == {
            "briefready:{v1-quota}:provider:minute": 1,
            "briefready:{v1-quota}:provider:day": 1,
            "briefready:{v1-quota}:provider:input-minute": 600,
        }
        assert await second.provider_wait(400) == 0
        assert await first.provider_wait(1) == INPUT_BUDGET_OFFSET + 60

    asyncio.run(run())


def test_shared_input_budget_has_its_own_retry_code(hosted):
    settings, store, calls = hosted
    store.counts["briefready:{v1-quota}:provider:input-minute"] = settings.rate_limit_provider_input_tokens_per_minute

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."})
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "app_ai_input_rate_limited"
            assert response.headers["Retry-After"] == "60"
            assert response.headers["X-Request-ID"]

    asyncio.run(run())
    assert not calls


def test_single_request_above_input_allowance_never_reaches_provider(hosted):
    settings, store, calls = hosted
    settings.rate_limit_provider_input_tokens_per_minute = 1

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."})
            assert response.status_code == 413
            assert response.json()["error"]["code"] == "app_ai_input_too_large"

    asyncio.run(run())
    assert not calls
    assert len(store.commands) == 1 and ":client:" in store.commands[0][0]


def test_upstream_quota_basic_plan_identifies_gemini_as_the_source(hosted, monkeypatch):
    settings, _, calls = hosted
    settings.limited_analysis_enabled = True

    class DailyLimit:
        async def complete(self, **kwargs):
            calls.append(1)
            raise ProviderQuotaExhausted("Synthetic quota exhaustion.", upstream_status=429)

    monkeypatch.setitem(app.dependency_overrides, routes.get_provider, DailyLimit)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."})
            assert response.status_code == 200
            assert response.headers["X-Analysis-Quality"] == "partial"
            assert any(w.startswith("AI usage limit reached. Gemini") for w in response.json()["warnings"])
            settings.limited_analysis_enabled = False
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."})
            assert response.status_code == 429 and response.json()["error"]["code"] == "provider_quota_exhausted"

    asyncio.run(run())
    assert len(calls) == 2


@pytest.mark.parametrize("with_budget", [False, True])
def test_retry_must_reserve_a_second_provider_slot(hosted, monkeypatch, with_budget):
    settings, store, calls = hosted
    settings.llm_max_attempts = 2
    settings.llm_retry_transient = True
    settings.limited_analysis_enabled = True
    settings.rate_limit_provider_per_day = 1

    class FailingProvider:
        async def complete(self, **kwargs):
            calls.append(1)
            raise ProviderUnavailable("Synthetic unavailable.", upstream_status=503, retry_after=0)

    monkeypatch.setitem(app.dependency_overrides, routes.get_provider, FailingProvider)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            text = ("Build a portfolio website. Fixed development budget: INR 25,000."
                    if with_budget else "Weather around the harbor is usually mild.")
            response = await client.post("/api/analyze", json={"request_text": text})
            if with_budget:
                assert response.status_code == 200
                assert response.headers["X-Analysis-Quality"] == "partial"
                plan = response.json()
                assert any(warning.startswith("AI usage limit reached.") for warning in plan["warnings"])
                budget = next(item for item in plan["requirements"] if item["id"] == "decision:budget")
                assert budget["status"] == "confirmed"
                assert all(text[span["start"]:span["end"]] == span["quote"] for span in budget["evidence"])
                assert plan["snapshot_token"]
            else:
                assert response.status_code == 429
                assert response.json()["error"]["code"] == "app_ai_quota_exhausted"

    asyncio.run(run())
    assert len(calls) == 1
    assert sum(any(key.endswith(":provider:day") for key in command) for command in store.commands) == 2


def test_deterministic_refinement_uses_client_admission_but_no_exhausted_provider_quota(hosted):
    settings, store, called = hosted
    settings.rate_limit_provider_per_day = 1

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website. Deliver ASAP."})
            assert response.status_code == 200
            previous = response.json()
            question = next(q for q in previous["questions"] if q["requirement_id"] == "decision:delivery_deadline")
            answer = {"requirement_id": question["requirement_id"], "question_id": question["id"]}
            commands = len(store.commands)
            simple = await client.post("/api/refine", json={"previous": previous, "answers": [
                answer | {"answer": "Deliver by 26 February 2027. Keep the current scope unchanged."},
            ]})
            assert simple.status_code == 200 and simple.json()["revision"] == 2
            assert len(called) == 1 and len(store.commands) == commands + 1
            assert any(":client:" in key for key in store.commands[-1])
            complex_result = await client.post("/api/refine", json={"previous": previous, "answers": [
                answer | {"answer": "Deliver by 26 February 2027 if the board approves."},
            ]})
            assert complex_result.status_code == 429
            assert complex_result.json()["error"]["code"] == "app_ai_quota_exhausted"
            assert len(called) == 1
            tampered = simple.json() | {"brief": "Changed after signing"}
            rejection = await client.post("/api/refine", json={"previous": tampered, "edits": [
                {"requirement_id": "decision:deliverables", "review_status": "verified"},
            ]})
            assert rejection.status_code == 400

    asyncio.run(run())
