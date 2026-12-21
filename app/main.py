"""Application entry point: creates the FastAPI app and registers routes."""

from fastapi import FastAPI

app = FastAPI(
    title="AI Customer Support Automation",
    version="0.1.0",
    description="Automates L1 customer support with AI classification, RAG and human approval.",
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Liveness check: confirms the API process is running."""
    return {"status": "ok"}