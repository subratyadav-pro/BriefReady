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
from ..services.llm_provider import LLMProvider, ProviderError, ProviderRateLimited, ProviderTimeout
from ..services.refinement_service import refine_analysis
from ..services.snapshot_integrity import SnapshotIntegrityError, SnapshotSigner
from .errors import ANALYSIS_ERRORS, error_response

logger = logging.getLogger(__name__)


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
            except ProviderRateLimited:
                return error_response(429)
            except ProviderTimeout:
                return error_response(504)
            except ProviderError:
                return error_response(502)
            except Exception:
                logger.error("An unexpected API request failure occurred.")
                return error_response(500)

        return limit_body


def get_settings() -> Settings:
    return Settings()


def get_provider() -> LLMProvider | None:
    """Default to the configured adapter and allow tests to inject a provider."""
    return None


router = APIRouter(route_class=LimitedBodyRoute)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/analyze", response_model=Analysis, responses=ANALYSIS_ERRORS)
async def analyze(
    request: AnalyzeRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
) -> Analysis:
    history = ClarificationHistory((prepare_original(request.request_text),))
    analysis = await build_analysis(history, settings=settings, provider=provider)
    return SnapshotSigner(settings).sign(analysis)


@router.post("/refine", response_model=Analysis, responses=ANALYSIS_ERRORS)
async def refine(
    request: RefineRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
) -> Analysis:
    signer = SnapshotSigner(settings)
    signer.verify(request.previous)
    return signer.sign(await refine_analysis(request, settings=settings, provider=provider))
