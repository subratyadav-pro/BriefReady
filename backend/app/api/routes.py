import logging
from hmac import digest
import os
from ipaddress import ip_address, ip_network
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config.settings import Settings
from ..engine.clarification_history import ClarificationHistory
from ..engine.input_processor import prepare_original
from ..schemas.analysis import MAX_BODY_BYTES, Analysis
from ..schemas.requests import AnalyzeRequest, RefineRequest
from ..services.analysis_service import (
    COVERAGE_WARNING, INCOMPLETE_WARNING, UnusableAnalysis, build_analysis, quota_limited_analysis,
)
from ..services.llm_provider import (
    GeminiCredentialRejected, InvalidProviderOutput, LLMProvider, ProviderConfigurationError, ProviderError, ProviderPayloadTooLarge,
    ProviderQuotaExhausted, ProviderRateLimited,
    ProviderRefused, ProviderRequestRejected, ProviderTimeout, ProviderUnavailable,
)
from ..services.refinement_service import refine_analysis
from ..services.snapshot_integrity import SnapshotIntegrityError, SnapshotSigner
from .errors import ANALYSIS_ERRORS, error_response
from .persistent_quota import PersistentQuota, QuotaUnavailable
from .request_limits import BudgetedProvider, InputBudgetExceeded, RequestLimits, RequestThrottled

logger = logging.getLogger(__name__)
trace_logger = logging.getLogger("uvicorn.error.briefready.requests")

PROVIDER_FAILURES = {
    ProviderConfigurationError: (502, ("provider_configuration_error", "Live AI setup needs attention.")),
    GeminiCredentialRejected: (502, ("provider_configuration_error", "Live AI setup needs attention.")),
    ProviderRateLimited: (429, ("provider_rate_limited", "The AI provider is limiting requests temporarily.")),
    ProviderQuotaExhausted: (429, ("provider_quota_exhausted", "The AI provider reported that its usage quota was reached.")),
    ProviderTimeout: (504, None),
    InvalidProviderOutput: (502, ("provider_invalid_output", "The analysis provider returned an invalid result.")),
    UnusableAnalysis: (502, ("analysis_unusable", "We could not verify enough of this request to make a project plan.")),
    ProviderPayloadTooLarge: (502, ("provider_payload_too_large", "The analysis provider could not process the request size.")),
    ProviderRequestRejected: (502, ("provider_request_rejected", "The analysis provider rejected the request. Check the backend model configuration.")),
    ProviderRefused: (502, ("provider_refused", "The analysis provider declined to process the request.")),
}
SAFE_PROVIDER_STAGES = {"transport", "envelope", "output_limit", "schema", "evidence", "conflict", "coverage", "references"}


class LimitedBodyRoute(APIRoute):
    def get_route_handler(self):
        handle_request = super().get_route_handler()

        async def limit_body(request: Request):
            request.state.request_id = str(uuid4())
            receive = request.receive
            received = 0

            async def receive_limited():
                nonlocal received
                message = await receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > MAX_BODY_BYTES:
                        raise HTTPException(status_code=413)
                return message

            try:
                response = await handle_request(Request(request.scope, receive_limited))
                response.headers["X-Request-ID"] = request.state.request_id
                if quality := getattr(request.state, "analysis_quality", None):
                    response.headers["X-Analysis-Quality"] = quality
                return response
            except (StarletteHTTPException, RequestValidationError):
                raise
            except SnapshotIntegrityError:
                return error_response(400)
            except InputBudgetExceeded:
                return error_response(413, {"X-Request-ID": request.state.request_id}, detail=(
                    "app_ai_input_too_large", "This request is too large for BriefReady to analyze in one check.",
                ))
            except RequestThrottled as exc:
                logger.info("Application limit operation=%s code=%s retry_after=%d request_id=%s",
                            self.name, exc.code, exc.retry_after, request.state.request_id)
                return error_response(429, {"Retry-After": str(exc.retry_after), "X-Request-ID": request.state.request_id},
                                      detail=(exc.code, str(exc)))
            except QuotaUnavailable:
                logger.warning("Production quota storage unavailable request_id=%s", request.state.request_id)
                return error_response(503, {"X-Request-ID": request.state.request_id})
            except ProviderError as exc:
                status, detail = PROVIDER_FAILURES.get(type(exc), (502, None))
                if isinstance(exc, ProviderUnavailable) and exc.upstream_status == 503:
                    status = 503
                    detail = ("provider_unavailable", "Live AI is temporarily unavailable. Try again later.")
                logger.warning(
                    "Provider failure operation=%s kind=%s stage=%s upstream_status=%s request_id=%s",
                    self.name, type(exc).__name__,
                    exc.stage if exc.stage in SAFE_PROVIDER_STAGES else "unspecified",
                    exc.upstream_status if type(exc.upstream_status) is int else None,
                    request.state.request_id,
                )
                delay = exc.retry_after
                headers = {"Retry-After": str(delay)} if type(delay) is int and 1 <= delay <= 86_400 else None
                return error_response(status, {**(headers or {}), "X-Request-ID": request.state.request_id,
                                               "X-Analysis-Quality": "failed"}, detail=detail)
            except Exception:
                logger.error("An unexpected API request failure occurred.")
                return error_response(500)

        return limit_body


def get_settings() -> Settings:
    return Settings()


def get_provider() -> LLMProvider | None:
    """Default to the configured adapter and allow tests to inject a provider."""
    return None


request_limits = RequestLimits()


def get_request_limits() -> RequestLimits:
    return request_limits


def client_identity(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> str:
    address = request.client.host if request.client else "unknown"
    if settings.briefready_env != "production":
        return address
    # Render appends the visitor address. Ignore any caller-supplied prefix.
    if os.environ.get("RENDER") == "true" and (chain := request.headers.getlist("x-forwarded-for")):
        address = chain[-1].rsplit(",", 1)[-1].strip()
    try:
        ip = ip_address(address)
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        address = str(ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        address = "unknown"
    key = settings.snapshot_signing_key.get_secret_value().encode()
    return digest(key, address.encode(), "sha256").hex()


async def admit_client(
    client_id: str, settings: Settings,
) -> PersistentQuota | None:
    if settings.briefready_env == "production":
        quota = PersistentQuota(settings)
        if wait := await quota.client_wait(client_id):
            raise RequestThrottled("client_rate_limited", "Too many requests from this connection.", wait)
        return quota
    return None


def record_response_quality(request: Request, analysis: Analysis) -> None:
    quality = "partial" if {COVERAGE_WARNING, INCOMPLETE_WARNING}.intersection(analysis.warnings) else "completed"
    request.state.analysis_quality = quality
    trace_logger.info("Analysis response request_id=%s analysis_id=%s revision=%d quality=%s",
                      request.state.request_id, analysis.analysis_id, analysis.revision, quality)


router = APIRouter(route_class=LimitedBodyRoute)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/analyze", response_model=Analysis, responses=ANALYSIS_ERRORS)
async def analyze(
    request: AnalyzeRequest,
    http_request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
    limits: Annotated[RequestLimits, Depends(get_request_limits)],
    client_id: Annotated[str, Depends(client_identity)],
) -> Analysis:
    with limits.request(client_id, "analyze", request.model_dump_json(), settings):
        quota = await admit_client(client_id, settings)
        history = ClarificationHistory((prepare_original(request.request_text),))
        trace_logger.info("Analysis started request_id=%s source_id=%s characters=%d", http_request.state.request_id,
                    history.sources[0].source_id, len(request.request_text))
        budgeted = BudgetedProvider(settings, limits, provider, quota)
        try:
            analysis = await build_analysis(history, settings=settings, provider=budgeted)
        except (ProviderQuotaExhausted, RequestThrottled) as exc:
            internal = isinstance(exc, RequestThrottled)
            if not settings.limited_analysis_enabled or (internal and exc.code != "app_ai_quota_exhausted"):
                raise
            analysis = quota_limited_analysis(history, internal=internal)
            if analysis is None:
                raise
            logger.info("Quota fallback source=%s retry_after=%s request_id=%s",
                        "application" if internal else "gemini", exc.retry_after, http_request.state.request_id)
        record_response_quality(http_request, analysis)
        return SnapshotSigner(settings).sign(analysis)


@router.post("/refine", response_model=Analysis, responses=ANALYSIS_ERRORS)
async def refine(
    request: RefineRequest,
    http_request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
    limits: Annotated[RequestLimits, Depends(get_request_limits)],
    client_id: Annotated[str, Depends(client_identity)],
) -> Analysis:
    with limits.request(client_id, "refine", request.model_dump_json(), settings):
        signer = SnapshotSigner(settings)
        signer.verify(request.previous)
        quota = await admit_client(client_id, settings)
        budgeted = BudgetedProvider(settings, limits, provider, quota)
        analysis = signer.sign(await refine_analysis(request, settings=settings, provider=budgeted))
        record_response_quality(http_request, analysis)
        return analysis
