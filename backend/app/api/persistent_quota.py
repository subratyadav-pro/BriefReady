"""Atomic rolling quotas in the shared production Redis database."""

from uuid import uuid4

import httpx

from ..config.settings import Settings


# Check and record all windows together. The Redis clock is shared across
# backend instances, cold starts, and deployments.
# Return zero for admission, a positive wait for throttling, or a negative
# wait for the daily limit so the API can distinguish the two without a second read.
RESERVE = """
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
local retry = 0
local daily_exhausted = false
for i, key in ipairs(KEYS) do
    local window = tonumber(ARGV[i * 2]) * 1000
    local limit = tonumber(ARGV[i * 2 + 1])
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
    local count = redis.call('ZCARD', key)
    if count >= limit then
        local release = redis.call('ZRANGE', key, count - limit, count - limit, 'WITHSCORES')
        retry = math.max(retry, math.ceil((tonumber(release[2]) + window - now) / 1000))
        if window == 86400000 then daily_exhausted = true end
    end
end
if daily_exhausted then return -retry end
if retry > 0 then return retry end
for i, key in ipairs(KEYS) do
    redis.call('ZADD', key, now, ARGV[1])
    redis.call('EXPIRE', key, tonumber(ARGV[i * 2]) + 1)
end
return 0
"""

PREFIX = "briefready:{v1-quota}:"


class QuotaUnavailable(Exception):
    """Persistent admission cannot be verified, so provider work is disallowed."""


class PersistentQuota:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    async def _reserve(self, *windows: tuple[str, int, int]) -> int:
        token = self.settings.upstash_redis_rest_token
        if token is None:
            raise QuotaUnavailable
        command = ["EVAL", RESERVE, str(len(windows)), *(PREFIX + key for key, _, _ in windows), uuid4().hex]
        command.extend(str(n) for _, seconds, limit in windows for n in (seconds, limit))
        try:
            async with httpx.AsyncClient(timeout=3.0, trust_env=False, transport=self.transport) as client:
                response = await client.post(
                    self.settings.upstash_redis_rest_url + "/",
                    headers={"Authorization": "Bearer " + token.get_secret_value()},
                    json=command,
                )
                response.raise_for_status()
                body = response.json()
                wait = body.get("result") if isinstance(body, dict) else None
                if type(wait) is not int or not -86_400 <= wait <= 86_400 or "error" in body:
                    raise QuotaUnavailable
                return wait
        except (httpx.HTTPError, ValueError):
            raise QuotaUnavailable from None

    async def client_wait(self, client_id: str) -> int:
        wait = await self._reserve((f"client:{client_id}", 60, self.settings.rate_limit_client_per_minute))
        if wait < 0:
            raise QuotaUnavailable
        return wait

    async def provider_wait(self) -> int:
        return await self._reserve(
            ("provider:minute", 60, self.settings.rate_limit_provider_per_minute),
            ("provider:day", 86_400, self.settings.rate_limit_provider_per_day),
        )
