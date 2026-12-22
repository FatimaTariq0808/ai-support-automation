"""Records cost, latency and failures of every AI call.

`TrackingLLMClient` / `TrackingEmbeddingClient` wrap the real (or fake) clients using
the decorator pattern: same interface, plus a usage record per call. Records are written
in their OWN transaction, so a failed AI call is still recorded even when the business
transaction is rolled back, and a tracking problem never breaks the main flow.
"""

import logging
import time
import uuid
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy import Connection, Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import request_id_var, ticket_id_var
from app.models.usage import LLMUsageRecord
from app.services.llm_service import (
    EmbeddingClient,
    EmbeddingResult,
    LLMClient,
    LLMError,
    StructuredResult,
)

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

OPERATION_BY_SCHEMA = {
    "TicketClassification": "classification",
    "DraftReplyLLM": "reply_draft",
    "GroundedAnswerLLM": "rag_answer",
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = get_settings().llm_prices_usd_per_1m
    # Longest matching prefix: "gpt-5.4-mini-2026-03-17" -> "gpt-5.4-mini"
    match = max((name for name in prices if model.startswith(name)), key=len, default=None)
    if match is None:
        return 0.0
    input_price, output_price = prices[match]
    return round((input_tokens * input_price + output_tokens * output_price) / 1_000_000, 6)


class UsageRecorder:
    def __init__(self, bind: Engine | Connection) -> None:
        self.bind = bind

    def record(
        self,
        *,
        operation: str,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int,
        success: bool,
        error_type: str | None = None,
    ) -> None:
        ticket_id = ticket_id_var.get()
        cost = estimate_cost_usd(model, input_tokens, output_tokens)
        record = LLMUsageRecord(
            operation=operation,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            latency_ms=latency_ms,
            success=success,
            error_type=error_type,
            ticket_id=uuid.UUID(ticket_id) if ticket_id else None,
            request_id=request_id_var.get(),
        )
        try:
            with Session(bind=self.bind, join_transaction_mode="create_savepoint") as session:
                session.add(record)
                session.commit()
        except Exception:  # tracking must never break ticket handling
            logger.exception("usage_record_failed")
        logger.info(
            "ai_call",
            extra={
                "operation": operation,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost,
                "latency_ms": latency_ms,
                "success": success,
                "error_type": error_type,
            },
        )


class TrackingLLMClient:
    def __init__(self, inner: LLMClient, recorder: UsageRecorder, model_hint: str) -> None:
        self.inner = inner
        self.recorder = recorder
        self.model_hint = model_hint

    def parse(self, *, instructions: str, input_text: str, schema: type[T]) -> StructuredResult[T]:
        operation = OPERATION_BY_SCHEMA.get(schema.__name__, schema.__name__)
        started = time.perf_counter()
        try:
            result = self.inner.parse(instructions=instructions, input_text=input_text, schema=schema)
        except LLMError as exc:
            self.recorder.record(
                operation=operation, model=self.model_hint, success=False,
                latency_ms=_ms(started), error_type=type(exc).__name__,
            )
            raise
        self.recorder.record(
            operation=operation, model=result.usage.model, success=True, latency_ms=_ms(started),
            input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens,
        )
        return result


class TrackingEmbeddingClient:
    def __init__(self, inner: EmbeddingClient, recorder: UsageRecorder, model_hint: str) -> None:
        self.inner = inner
        self.recorder = recorder
        self.model_hint = model_hint
        self.dimensions = inner.dimensions

    def embed(self, texts: list[str]) -> EmbeddingResult:
        started = time.perf_counter()
        try:
            result = self.inner.embed(texts)
        except LLMError as exc:
            self.recorder.record(
                operation="embedding", model=self.model_hint, success=False,
                latency_ms=_ms(started), error_type=type(exc).__name__,
            )
            raise
        self.recorder.record(
            operation="embedding", model=result.model, success=True,
            latency_ms=_ms(started), input_tokens=result.input_tokens,
        )
        return result


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
