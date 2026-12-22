"""Application entry point: creates the FastAPI app and registers routes."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.routes import (
    analytics,
    approvals,
    auth,
    integrations,
    knowledge,
    support,
    tickets,
)
from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import configure_logging
from app.core.middleware import request_context_middleware
from app.core.security_headers import security_headers_middleware
from app.db.session import engine
from app.services.llm_service import (
    LLMError,
    LLMNotConfiguredError,
    LLMOutputError,
    LLMUnavailableError,
)

configure_logging(get_settings().log_level, get_settings().log_json)
logger = logging.getLogger(__name__)

# Interactive API docs are a development tool; production doesn't expose them.
_docs = not get_settings().is_production

app = FastAPI(
    title="AI Customer Support Automation",
    version="0.1.0",
    description="Automates L1 customer support with AI classification, RAG and human approval.",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

# The last one added is the outermost: security headers also cover error responses.
app.middleware("http")(request_context_middleware)
app.middleware("http")(security_headers_middleware)

app.include_router(auth.router)
app.include_router(tickets.router)
app.include_router(knowledge.router)
app.include_router(approvals.router)
app.include_router(analytics.router)
app.include_router(support.router)
app.include_router(integrations.router)

# Support console (plain HTML/JS, no build step), served by the same app: no CORS needed.
app.mount("/ui", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="ui")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/ui/")


@app.get("/help", include_in_schema=False)
def help_center() -> RedirectResponse:
    """Short, shareable address for the customer help page."""
    return RedirectResponse("/ui/support.html")


@app.exception_handler(NotFoundError)
def not_found_handler(_: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
def conflict_handler(_: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


# AI failures: callers get a clear, generic message; details stay in our logs.
@app.exception_handler(LLMError)
def llm_error_handler(_: Request, exc: LLMError) -> JSONResponse:
    if isinstance(exc, LLMUnavailableError):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "AI service temporarily unavailable, please retry later"},
            headers={"Retry-After": "30"},
        )
    if isinstance(exc, LLMNotConfiguredError):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "AI service is not configured"},
        )
    if isinstance(exc, LLMOutputError):
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": "AI service returned an unusable answer"},
        )
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY, content={"detail": "AI service request failed"}
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Liveness check: confirms the API process is running."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["system"])
def readiness() -> JSONResponse:
    """Readiness check: can this instance serve traffic? (database reachable)
    Load balancers / Kubernetes stop routing to an instance that answers 503."""
    checks: dict[str, str] = {}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        logger.exception("readiness_database_failed")
        checks["database"] = "unavailable"
    key = get_settings().openai_api_key
    checks["ai"] = "configured" if key and key.get_secret_value() else "not_configured"
    ready = checks["database"] == "ok"
    return JSONResponse(
        status_code=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ready" if ready else "not_ready", "checks": checks},
    )
