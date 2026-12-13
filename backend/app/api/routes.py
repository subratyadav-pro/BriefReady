import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config.settings import Settings
from ..engine.clarification_history import ClarificationHistory
from ..engine.input_processor import prepare_original
from ..schemas.analysis import MAX_BODY_BYTES, Analysis
from ..schemas.requests import AnalyzeRequest, RefineRequest
from ..services.analysis_service import build_analysis
from ..services.llm_provider import (
    InvalidProviderOutput, LLMProvider, ProviderError, ProviderPayloadTooLarge, ProviderRateLimited,
    ProviderRefused, ProviderRequestRejected, ProviderTimeout,
)
from ..services.refinement_service import refine_analysis
from ..services.snapshot_integrity import SnapshotIntegrityError, SnapshotSigner
from .errors import ANALYSIS_ERRORS, error_response
from .request_limits import BudgetedProvider, RequestLimits, RequestThrottled

logger = logging.getLogger(__name__)

PROVIDER_FAILURES = {
    ProviderRateLimited: (429, None),
    ProviderTimeout: (504, None),
    InvalidProviderOutput: (502, ("provider_invalid_output", "The analysis provider returned an invalid result.")),
    ProviderPayloadTooLarge: (502, ("provider_payload_too_large", "The analysis provider could not process the request size.")),
    ProviderRequestRejected: (502, ("provider_request_rejected", "The analysis provider rejected the request. Check the backend model configuration.")),
    ProviderRefused: (502, ("provider_refused", "The analysis provider declined to process the request.")),
}
SAFE_PROVIDER_STAGES = {"transport", "envelope", "output_limit", "schema", "evidence", "conflict"}


class LimitedBodyRoute(APIRoute):
    def get_route_handler(self):
        handle_request = super().get_route_handler()

        async def limit_body(request: Request):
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
                return await handle_request(Request(request.scope, receive_limited))
            except (StarletteHTTPException, RequestValidationError):
                raise
            except SnapshotIntegrityError:
                return error_response(400)
            except RequestThrottled as exc:
                return error_response(429, {"Retry-After": str(exc.retry_after)}, detail=(exc.code, str(exc)))
            except ProviderError as exc:
                status, detail = PROVIDER_FAILURES.get(type(exc), (502, None))
                logger.warning(
                    "Provider failure operation=%s kind=%s stage=%s upstream_status=%s",
                    self.name, type(exc).__name__,
                    exc.stage if exc.stage in SAFE_PROVIDER_STAGES else "unspecified",
                    exc.upstream_status if type(exc.upstream_status) is int else None,
                )
                delay = exc.retry_after
                headers = {"Retry-After": str(delay)} if type(delay) is int and 1 <= delay <= 3600 else None
                return error_response(status, headers, detail=detail)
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


def client_host(request: Request) -> str:
    return request.client.host if request.client else "unknown"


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
) -> Analysis:
    with limits.request(client_host(http_request), "analyze", request.model_dump_json(), settings):
        history = ClarificationHistory((prepare_original(request.request_text),))
        budgeted = BudgetedProvider(settings, limits, provider)
        analysis = await build_analysis(history, settings=settings, provider=budgeted)
        return SnapshotSigner(settings).sign(analysis)


@router.post("/refine", response_model=Analysis, responses=ANALYSIS_ERRORS)
async def refine(
    request: RefineRequest,
    http_request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
    limits: Annotated[RequestLimits, Depends(get_request_limits)],
) -> Analysis:
    with limits.request(client_host(http_request), "refine", request.model_dump_json(), settings):
        signer = SnapshotSigner(settings)
        signer.verify(request.previous)
        budgeted = BudgetedProvider(settings, limits, provider)
        return signer.sign(await refine_analysis(request, settings=settings, provider=budgeted))
