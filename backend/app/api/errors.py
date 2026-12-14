from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from ..schemas.analysis import MAX_ANSWER_CHARACTERS, MAX_ANSWERS, MAX_REQUEST_CHARACTERS


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


ERRORS = {
    400: ("invalid_snapshot", "Use an unchanged analysis snapshot returned by this server."),
    401: ("access_code_required", "Enter a valid demo access code."),
    413: ("body_too_large", "The JSON request body must be at most 128 KiB."),
    422: (
        "validation_error",
        f"Check required fields and references. Request text must contain 1 to "
        f"{MAX_REQUEST_CHARACTERS:,} characters and answers 1 to "
        f"{MAX_ANSWER_CHARACTERS:,}, with no more than {MAX_ANSWERS} answers per session. "
        "Whitespace-only text is invalid.",
    ),
    429: ("rate_limited", "Too many requests. Try again later."),
    500: ("internal_error", "An unexpected error occurred."),
    502: ("provider_unavailable", "The analysis provider did not return a usable response."),
    503: ("quota_unavailable", "Live analysis is temporarily unavailable. Try again later."),
    504: ("provider_timeout", "The analysis provider timed out."),
}

ANALYSIS_ERRORS = {
    status: {"model": ErrorResponse, "description": message}
    for status, (_, message) in ERRORS.items()
}


def error_response(
    status: int, headers: dict[str, str] | None = None, *,
    detail: tuple[str, str] | None = None,
) -> JSONResponse:
    code, message = detail or ERRORS.get(status, ("http_error", "The request could not be completed."))
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return error_response(exc.status_code, exc.headers)


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(422)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return error_response(500)
