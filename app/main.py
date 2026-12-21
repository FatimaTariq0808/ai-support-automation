"""Application entry point: creates the FastAPI app and registers routes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.routes import tickets
from app.core.exceptions import ConflictError, NotFoundError

app = FastAPI(
    title="AI Customer Support Automation",
    version="0.1.0",
    description="Automates L1 customer support with AI classification, RAG and human approval.",
)

app.include_router(tickets.router)


@app.exception_handler(NotFoundError)
def not_found_handler(_: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
def conflict_handler(_: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Liveness check: confirms the API process is running."""
    return {"status": "ok"}
