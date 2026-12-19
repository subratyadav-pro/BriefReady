import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.request_limits import RequestLimits, RequestThrottled
from app.api.routes import get_provider, get_request_limits, get_settings
from app.config.settings import Settings
from app.main import app
from app.services.llm_provider import ProviderRateLimited


class ControlledProvider:
    calls = 0
    output = '{"candidates":[]}'
    upstream_error = None
    blocked = False

    async def complete(self, **kwargs):
        self.calls += 1
        if self.blocked:
            self.started.set()
            await self.release.wait()
        if self.upstream_error is not None:
            raise self.upstream_error
        return self.output(**kwargs) if callable(self.output) else self.output


@pytest.fixture
def controls(monkeypatch):
    clock = [0.0]
    settings = Settings(_env_file=None, rate_limit_client_per_minute=3,
                        rate_limit_provider_per_minute=3, rate_limit_provider_per_day=4,
                        snapshot_signing_key=None, llm_max_attempts=2)
    provider = ControlledProvider()
    limits = RequestLimits(clock=lambda: clock[0])
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    monkeypatch.setitem(app.dependency_overrides, get_request_limits, lambda: limits)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    return clock, settings, provider


def client(host="203.0.113.10"):
    return AsyncClient(transport=ASGITransport(app=app, client=(host, 1234)), base_url="http://testserver")


async def analyze(http, text="Build a portfolio website.", **kwargs):
    return await http.post("/api/analyze", json={"request_text": text}, **kwargs)


def test_per_client_limit_covers_both_endpoints_and_ignores_spoofed_headers(controls):
    clock, settings, provider = controls
    settings.rate_limit_provider_per_day = 20

    async def scenario():
        async with client() as http, client("203.0.113.11") as other:
            first = await analyze(http)
            assert first.status_code == 200
            snapshot = first.json()
            edit = {"requirement_id": snapshot["requirements"][0]["id"], "review_status": "verified"}
            payload = {"previous": snapshot, "edits": [edit]}
            assert (await http.post("/api/refine", json=payload)).status_code == 200
            assert (await http.post("/api/refine", json=payload)).status_code == 200
            response = await analyze(http, headers={"X-Forwarded-For": "203.0.113.12"})
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "client_rate_limited"
            assert response.headers["Retry-After"] == "60"
            assert (await http.get("/api/health")).status_code == 200
            assert (await analyze(other)).status_code == 200
            clock[0] += 60
            assert (await http.post("/api/refine", json=payload)).status_code == 200
            assert provider.calls == 2

    asyncio.run(scenario())


def test_provider_budget_counts_repairs_and_keeps_local_refinement_available(controls):
    clock, settings, provider = controls
    settings.rate_limit_provider_per_day = 2

    def grounded_output(*, source_data, **kwargs):
        source, = json.loads(source_data)["sources"]
        return json.dumps({"candidates": [{
            "category": "deliverables", "statement": source["text"], "basis": "explicit",
            "ambiguity": None, "potential_conflict": None,
            "evidence": [{"source_id": source["source_id"], "quote": source["text"]}],
        }]})

    provider.output = grounded_output

    async def scenario():
        async with client() as http, client("203.0.113.11") as other:
            first = await analyze(http)
            assert first.status_code == 200
            snapshot = first.json()
            provider.output = 'invalid JSON'
            response = await analyze(other)
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "app_ai_quota_exhausted"
            assert response.headers["Retry-After"] == "86400"
            assert provider.calls == 2
            deadline = next(item for item in snapshot["requirements"] if item["id"].endswith(":delivery_deadline"))
            linked = {"requirement_id": deadline["id"], "answer": "Deliver by 2027-01-15."}
            result = await http.post("/api/refine", json={"previous": snapshot, "answers": [linked]})
            assert result.status_code == 200
            assert result.json()["revision"] == 2
            assert provider.calls == 2
            clock[0] += 86_400
            provider.output = '{"candidates":[]}'
            assert (await analyze(other)).status_code == 200

    asyncio.run(scenario())


def test_inflight_duplicate_and_parallel_provider_budget_are_atomic(controls):
    _, settings, provider = controls
    settings.rate_limit_provider_per_minute = 1

    async def scenario():
        provider.started, provider.release = asyncio.Event(), asyncio.Event()
        provider.blocked = True
        async with client() as http, client("203.0.113.11") as other:
            first = asyncio.create_task(analyze(http))
            try:
                await asyncio.wait_for(provider.started.wait(), timeout=2)
                duplicate, parallel = await asyncio.gather(analyze(http), analyze(other))
                assert duplicate.status_code == parallel.status_code == 429
                assert duplicate.json()["error"]["code"] == "duplicate_submission"
                assert duplicate.headers["Retry-After"] == "1"
                assert parallel.json()["error"]["code"] == "app_ai_rate_limited"
                assert provider.calls == 1
            finally:
                provider.release.set()
                result = await first
            assert result.status_code == 200
            assert (await analyze(http)).json()["error"]["code"] == "app_ai_rate_limited"

    asyncio.run(scenario())


def test_upstream_rate_limit_code_remains_distinct(controls):
    _, _, provider = controls
    provider.upstream_error = ProviderRateLimited("Test upstream limit.", retry_after=7)

    async def scenario():
        async with client() as http:
            response = await analyze(http)
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "provider_rate_limited"
            assert response.headers["Retry-After"] == "7"

    asyncio.run(scenario())


def test_input_budget_window_releases_only_after_enough_weight_expires(controls):
    clock, settings, _ = controls
    limits = RequestLimits(clock=lambda: clock[0])
    settings.rate_limit_provider_input_tokens_per_minute = 1000
    limits.provider_attempt(settings, 200)
    clock[0] += 15
    limits.provider_attempt(settings, 600)
    with pytest.raises(RequestThrottled) as blocked:
        limits.provider_attempt(settings, 500)
    assert blocked.value.code == "app_ai_input_rate_limited"
    assert blocked.value.retry_after == 60
    clock[0] += 60
    limits.provider_attempt(settings, 500)
