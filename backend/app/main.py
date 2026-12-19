from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from .api.errors import handle_http_error, handle_unexpected_error, handle_validation_error
from .api.routes import router
from .config.settings import Settings

settings = Settings()
settings.validate_deployment()

app = FastAPI(title="BriefReady API")
app.add_exception_handler(HTTPException, handle_http_error)
app.add_exception_handler(RequestValidationError, handle_validation_error)
app.add_exception_handler(Exception, handle_unexpected_error)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    expose_headers=["Retry-After", "X-Request-ID", "X-Analysis-Quality"],
)
app.include_router(router, prefix="/api")


@app.get("/")
def service_info() -> dict[str, str]:
    return {
        "service": "BriefReady API",
        "version": "1.0.4",
        "status": "online",
        "website": "https://briefready-flax-phi.vercel.app/",
        "health": "/api/health",
    }
