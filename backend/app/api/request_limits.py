"""Process-local request admission and provider quota protection."""

from collections import OrderedDict, deque
from contextlib import contextmanager
from hashlib import sha256
import json
from math import ceil
from threading import Lock
from time import monotonic

from ..config.settings import Settings
from ..services.llm_provider import LLMProvider, create_provider
from .persistent_quota import INPUT_BUDGET_OFFSET, PersistentQuota, QuotaUnavailable

MINUTE = 60
DAY = 86_400
MAX_TRACKED_CLIENTS = 4_096


class RequestThrottled(Exception):
    def __init__(self, code: str, message: str, retry_after: int):
        super().__init__(message)
        self.code = code
        self.retry_after = max(1, retry_after)


class InputBudgetExceeded(Exception):
    """One request cannot fit in BriefReady's configured input window."""


def _expire(events: deque[float], cutoff: float) -> None:
    while events and events[0] <= cutoff:
        events.popleft()


def _wait(events: deque[float], limit: int, window: int, now: float) -> int:
    if len(events) < limit:
        return 0
    return max(0, ceil(events[-limit] + window - now))


class RequestLimits:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = Lock()
        self._clients: OrderedDict[str, deque[float]] = OrderedDict()
        self._active: set[tuple[str, str, bytes]] = set()
        self._provider: deque[float] = deque()
        self._provider_inputs: deque[tuple[float, int]] = deque()

    @contextmanager
    def request(self, client: str, operation: str, body: str, settings: Settings):
        key = (client, operation, sha256(body.encode()).digest())
        with self._lock:
            now = self._clock()
            if key in self._active:
                raise RequestThrottled("duplicate_submission", "This submission is already being processed.", 1)
            # The order reflects the most recent admitted request from each client.
            while self._clients:
                first = next(iter(self._clients.values()))
                if first[-1] > now - MINUTE:
                    break
                self._clients.popitem(last=False)

            events = self._clients.get(client)
            if events is None:
                if len(self._clients) == MAX_TRACKED_CLIENTS:
                    first = next(iter(self._clients.values()))
                    raise RequestThrottled(
                        "client_rate_limited", "This service is busy. Try again shortly.",
                        ceil(first[-1] + MINUTE - now),
                    )
                events = self._clients[client] = deque()
            _expire(events, now - MINUTE)
            if delay := _wait(events, settings.rate_limit_client_per_minute, MINUTE, now):
                raise RequestThrottled("client_rate_limited", "Too many requests from this connection.", delay)
            events.append(now)
            self._clients.move_to_end(client)
            self._active.add(key)

        try:
            yield
        finally:
            with self._lock:
                self._active.remove(key)

    def provider_attempt(self, settings: Settings, input_cost: int) -> None:
        with self._lock:
            now = self._clock()
            _expire(self._provider, now - DAY)
            minute = _wait(self._provider, settings.rate_limit_provider_per_minute, MINUTE, now)
            day = _wait(self._provider, settings.rate_limit_provider_per_day, DAY, now)
            while self._provider_inputs and self._provider_inputs[0][0] <= now - MINUTE:
                self._provider_inputs.popleft()
            active_cost = sum(cost for _, cost in self._provider_inputs)
            excess = input_cost + active_cost - settings.rate_limit_provider_input_tokens_per_minute
            input_wait = 0
            for timestamp, cost in self._provider_inputs:
                if excess <= 0:
                    break
                excess -= cost
                input_wait = ceil(timestamp + MINUTE - now)
            if day:
                raise provider_limit(-max(day, minute, input_wait))
            if input_wait and input_wait >= minute:
                raise provider_limit(INPUT_BUDGET_OFFSET + input_wait)
            if minute:
                raise provider_limit(minute)
            self._provider.append(now)
            self._provider_inputs.append((now, input_cost))


def provider_limit(wait: int) -> RequestThrottled:
    if wait > INPUT_BUDGET_OFFSET:
        return RequestThrottled(
            "app_ai_input_rate_limited", "BriefReady reached its short-term limit for text sent to AI.",
            wait - INPUT_BUDGET_OFFSET,
        )
    if wait < 0:
        return RequestThrottled("app_ai_quota_exhausted", "BriefReady reached its daily analysis allowance.", -wait)
    return RequestThrottled("app_ai_rate_limited", "BriefReady is limiting live checks for a short time.", wait)


class BudgetedProvider:
    def __init__(self, settings: Settings, limits: RequestLimits, provider: LLMProvider | None,
                 persistent: PersistentQuota | None = None):
        self._settings = settings
        self._limits = limits
        self._provider = provider
        self._attempts = 0
        self._persistent = persistent

    def recover_credential(self) -> bool:
        recover = getattr(self._provider, "recover_credential", None)
        return bool(recover and recover())

    async def complete(self, *, instructions: str, source_data: str, schema: dict, timeout_seconds: float) -> str:
        if self._attempts >= self._settings.llm_max_attempts:
            raise RequestThrottled("app_ai_rate_limited", "This check reached its analysis request limit.", 1)
        if self._settings.briefready_env == "production" and self._persistent is None:
            raise QuotaUnavailable
        # Budget prompt, source JSON (including history or repair text), and schema.
        # UTF-8 bytes plus framing headroom are a conservative local estimate.
        input_cost = 256 + len(json.dumps(
            [instructions, source_data, schema], ensure_ascii=False,
        ).encode("utf-8"))
        if input_cost > self._settings.rate_limit_provider_input_tokens_per_minute:
            raise InputBudgetExceeded
        if self._provider is None:
            self._provider = create_provider(self._settings)
        if self._persistent is None:
            self._limits.provider_attempt(self._settings, input_cost)
        elif wait := await self._persistent.provider_wait(input_cost):
            raise provider_limit(wait)
        self._attempts += 1
        return await self._provider.complete(
            instructions=instructions, source_data=source_data, schema=schema, timeout_seconds=timeout_seconds,
        )
