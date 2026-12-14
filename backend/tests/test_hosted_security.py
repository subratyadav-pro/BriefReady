import asyncio
import json
from collections import defaultdict
from hashlib import sha256

import httpx
import pytest

from app.api import routes
from app.api.persistent_quota import PersistentQuota, RESERVE
from app.api.request_limits import RequestLimits
from app.config.settings import Settings
from app.main import app


CODE_ONE = "synthetic-demo-access-one" * 2
CODE_TWO = "synthetic-demo-access-two" * 2
ORIGIN = "https://synthetic-demo.upstash.io"


def auth(code):
    return {"Authorization": f"Bearer {code}"}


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
        limits = list(map(int, command[5 + count::2]))
        windows = list(map(int, command[4 + count::2]))
        async with self.lock:
            self.commands.append(keys)
            if self.unavailable:
                return httpx.Response(503, json={"error": "synthetic-quota-token"})
            delay = max((window for key, window, limit in zip(keys, windows, limits, strict=True)
                         if self.counts[key] >= limit), default=0)
            if not delay:
                for key in keys:
                    self.counts[key] += 1
            return httpx.Response(200, json={"result": delay})


@pytest.fixture
def hosted(monkeypatch):
    settings = Settings(
        _env_file=None, briefready_env="production", allowed_origins="https://briefready.example.org",
        llm_provider="gemini", gemini_api_key="synthetic-provider-value", llm_max_attempts=1,
        snapshot_signing_key="synthetic-signing-value-for-production-tests",
        access_code_sha256=",".join(sha256(code.encode()).hexdigest() for code in (CODE_ONE, CODE_TWO)),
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


def test_unapproved_direct_requests_never_reach_store_or_provider(hosted):
    _, store, called = hosted

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            assert (await client.get("/api/health")).status_code == 200
            for route, data in [("analyze", {"request_text": "Build a portfolio website."}), ("refine", {})]:
                response = await client.post(f"/api/{route}", json=data, headers={"Origin": "https://briefready.example.org"})
                assert response.status_code == 401
                assert response.json()["error"]["code"] == "access_code_required"
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."},
                                         headers=auth("x" * 48) | {"X-Forwarded-For": "203.0.113.50"})
            assert response.status_code == 401

    asyncio.run(run())
    assert not store.commands and not called


def test_shared_admission_and_provider_limits_survive_restart_and_concurrent_clients(hosted, monkeypatch):
    _, store, called = hosted

    async def run():
        body = {"request_text": "Build a portfolio website."}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json=body, headers=auth(CODE_ONE))
            assert response.status_code == 200
            snapshot = response.json()
            monkeypatch.setattr(routes, "request_limits", RequestLimits())
            edits = [{"requirement_id": "decision:deliverables", "review_status": "verified"}]
            assert (await client.post("/api/refine", json={"previous": snapshot, "edits": edits})).status_code == 401
            refined = await client.post("/api/refine", json={"previous": snapshot, "edits": edits}, headers=auth(CODE_ONE))
            assert refined.status_code == 200 and refined.json()["revision"] == 2
            responses = await asyncio.gather(*(
                client.post("/api/analyze", json={"request_text": f"{body['request_text']} Run {n}."},
                            headers=auth(CODE_ONE if n % 2 else CODE_TWO)) for n in range(6)
            ))
            assert sorted(response.status_code for response in responses) == [200] * 3 + [429] * 3

    asyncio.run(run())
    assert len(called) == 4
    assert store.counts["briefready:{v1-quota}:provider:day"] == 4


def test_one_code_cannot_reset_its_quota_with_a_spoofed_client_ip(hosted, monkeypatch):
    settings, store, called = hosted
    settings.rate_limit_client_per_minute = 1

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            body = {"request_text": "Build a portfolio website."}
            assert (await client.post("/api/analyze", json=body, headers=auth(CODE_ONE))).status_code == 200
            monkeypatch.setattr(routes, "request_limits", RequestLimits())
            failed = await client.post("/api/analyze", json=body, headers=auth(CODE_ONE) | {"X-Forwarded-For": "192.0.2.15"})
            assert failed.status_code == 429
            assert (await client.post("/api/analyze", json=body, headers=auth(CODE_TWO))).status_code == 200

    asyncio.run(run())
    assert len(called) == 2
    assert len([key for key in store.counts if ":client:" in key]) == 2
    assert not any(CODE_ONE in key or CODE_TWO in key for key in store.counts)


def test_quota_storage_failure_is_sanitized_and_fails_closed(hosted):
    _, store, called = hosted
    store.unavailable = True

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://backend.example.org") as client:
            response = await client.post("/api/analyze", json={"request_text": "Build a portfolio website."}, headers=auth(CODE_ONE))
            assert response.status_code == 503 and response.json()["error"]["code"] == "quota_unavailable"
            for secret in (CODE_ONE, "synthetic-provider-value", "synthetic-quota-token", ORIGIN):
                assert secret not in response.text

    asyncio.run(run())
    assert not called
