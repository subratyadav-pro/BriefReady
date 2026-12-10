from fastapi import APIRouter, HTTPException, Request
from fastapi.routing import APIRoute

from ..schemas.analysis import MAX_BODY_BYTES, Analysis
from ..schemas.requests import AnalyzeRequest, RefineRequest
from .errors import ANALYSIS_ERRORS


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

            return await handle_request(Request(request.scope, receive_limited))

        return limit_body


router = APIRouter(route_class=LimitedBodyRoute)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/analyze", response_model=Analysis, responses=ANALYSIS_ERRORS)
def analyze(request: AnalyzeRequest) -> Analysis:
    """Validate a new request. A successful Analysis is reserved for a later phase."""
    raise HTTPException(status_code=501)


@router.post("/refine", response_model=Analysis, responses=ANALYSIS_ERRORS)
def refine(request: RefineRequest) -> Analysis:
    """Validate refinement input. Reanalysis is reserved for a later phase."""
    raise HTTPException(status_code=501)
