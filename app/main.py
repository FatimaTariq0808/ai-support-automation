"""Application entry point: creates the FastAPI app and registers routes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.routes import knowledge, tickets
from app.core.exceptions import ConflictError, NotFoundError
from app.services.llm_service import (
    LLMError,
    LLMNotConfiguredError,
    LLMOutputError,
    LLMUnavailableError,
)

app = FastAPI(
    title="AI Customer Support Automation",
    version="0.1.0",
    description="Automates L1 customer support with AI classification, RAG and human approval.",
)

app.include_router(tickets.router)
app.include_router(knowledge.router)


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
