"""Test doubles. FakeLLMClient is NOT an AI: it returns canned answers so we can
test our own code (prompting, guardrails, persistence, error handling) offline."""

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.schemas.classification import TicketClassification
from app.services.llm_service import EmbeddingResult, LLMUsage, StructuredResult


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
    """`result`/`error` apply to every call; `by_schema` lets one fake answer several
    different prompts (e.g. classification AND reply drafting) in the same workflow.
    A `by_schema` value may be a model, an exception, or a function of the prompt."""

    result: BaseModel | None = None
    error: Exception | None = None
    by_schema: dict[type, Any] = field(default_factory=dict)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def parse(self, *, instructions: str, input_text: str, schema: type) -> StructuredResult:
        self.calls.append({"instructions": instructions, "input_text": input_text, "schema": schema})
        answer: Any = self.by_schema.get(schema, self.error or self.result)
        if callable(answer) and not isinstance(answer, BaseModel):
            answer = answer(input_text)
        if isinstance(answer, Exception):
            raise answer
        assert answer is not None, f"FakeLLMClient has no answer for {schema.__name__}"
        return StructuredResult(
            data=answer,
            usage=LLMUsage(model="fake-model", input_tokens=850, output_tokens=120),
        )


_STOPWORDS = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "in", "on", "for", "my", "i", "it",
              "be", "can", "do", "how", "what", "with", "this", "that"}


@dataclass
class FakeEmbeddingClient:
    """Deterministic 'bag of words' embeddings: texts sharing words get similar
    vectors. Crude compared with a real model (no synonyms), but enough to test
    storage, ranking and filtering without calling OpenAI."""

    dimensions: int = 1536
    calls: list[list[str]] = field(default_factory=list)
    error: Exception | None = None

    def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls.append(texts)
        if self.error is not None:
            raise self.error
        return EmbeddingResult(
            vectors=[self._vector(t) for t in texts], model="fake-embedding", input_tokens=10 * len(texts)
        )

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if word not in _STOPWORDS:
                digest = hashlib.sha256(word.encode()).digest()
                vector[int.from_bytes(digest[:4], "big") % self.dimensions] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]
