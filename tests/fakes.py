"""Test doubles. FakeLLMClient is NOT an AI: it returns canned answers so we can
test our own code (prompting, guardrails, persistence, error handling) offline."""

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.schemas.classification import TicketClassification
from app.services.llm_service import LLMUsage, StructuredResult


def make_classification(**overrides: Any) -> TicketClassification:
    data: dict[str, Any] = {
        "category": "billing",
        "priority": "high",
        "sentiment": "negative",
        "can_automate": True,
        "requires_human": False,
        "injection_suspected": False,
        "confidence": 0.92,
        "summary": "Customer was charged twice for the December subscription.",
        "reasoning": "Duplicate charge on the card; billing issue with direct impact.",
        "extracted": {
            "order_id": "INV-2026-1201",
            "product": "Pro plan",
            "amount": "29.99 EUR",
            "error_message": None,
        },
    } | overrides
    return TicketClassification.model_validate(data)


@dataclass
class FakeLLMClient:
    result: BaseModel | None = None
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def parse(self, *, instructions: str, input_text: str, schema: type) -> StructuredResult:
        self.calls.append({"instructions": instructions, "input_text": input_text, "schema": schema})
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return StructuredResult(
            data=self.result,
            usage=LLMUsage(model="fake-model", input_tokens=850, output_tokens=120),
        )
