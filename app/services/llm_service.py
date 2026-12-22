"""Thin wrapper around the OpenAI SDK.

Why a wrapper?
- The rest of the app depends on the small `LLMClient` protocol, not on OpenAI, so
  tests can plug in a fake and the provider can be swapped later.
- All provider errors are translated into three of our own exception types.
- Token usage is returned with every result (cost tracking builds on this in Phase 6).
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, Protocol, TypeVar

import httpx2
import openai
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base class for LLM problems."""


class LLMNotConfiguredError(LLMError):
    """Missing or rejected API key, or no credits left: an operator must fix it,
    so retrying won't help."""


class LLMUnavailableError(LLMError):
    """Temporary problem (timeout, network, rate limit, provider outage): retry later."""


class LLMOutputError(LLMError):
    """The model answered, but not with usable output (refusal, truncated, invalid)."""


@dataclass(frozen=True)
class LLMUsage:
    model: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class StructuredResult(Generic[T]):
    data: T
    usage: LLMUsage


@contextmanager
def translate_openai_errors() -> Iterator[None]:
    """Turn OpenAI SDK exceptions into our own LLM error types."""
    try:
        yield
    except (openai.APITimeoutError, openai.APIConnectionError) as exc:
        raise LLMUnavailableError("LLM request timed out or could not connect") from exc
    except openai.RateLimitError as exc:
        # OpenAI uses HTTP 429 for two different things: a temporary rate limit
        # (retry later) and an empty account balance (needs a human).
        if exc.code == "insufficient_quota" or "credits" in exc.message.lower():
            raise LLMNotConfiguredError("LLM account has no credits or quota left") from exc
        raise LLMUnavailableError("LLM rate limit exceeded") from exc
    except openai.InternalServerError as exc:
        raise LLMUnavailableError("LLM provider error") from exc
    except openai.AuthenticationError as exc:
        raise LLMNotConfiguredError("LLM API key was rejected") from exc
    except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as exc:
        raise LLMOutputError("LLM output was truncated or filtered") from exc
    except ValidationError as exc:
        raise LLMOutputError("LLM output did not match the expected schema") from exc
    except openai.APIStatusError as exc:
        raise LLMError(f"LLM request rejected with HTTP {exc.status_code}") from exc


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model: str
    input_tokens: int


class EmbeddingClient(Protocol):
    """Turns texts into vectors (lists of numbers) that capture their meaning."""

    dimensions: int

    def embed(self, texts: list[str]) -> EmbeddingResult: ...


class LLMClient(Protocol):
    """Anything with this method can be used as the app's LLM (real or fake)."""

    def parse(self, *, instructions: str, input_text: str, schema: type[T]) -> StructuredResult[T]: ...


class OpenAILLMClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self.model = model
        # The SDK retries timeouts, connection errors, 429 and 5xx itself, with
        # exponential backoff that honours the provider's Retry-After header.
        self._client = openai.OpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    def parse(self, *, instructions: str, input_text: str, schema: type[T]) -> StructuredResult[T]:
        started = time.perf_counter()
        with translate_openai_errors():
            response = self._client.responses.parse(
                model=self.model,
                instructions=instructions,
                input=input_text,
                text_format=schema,
                store=False,  # don't keep customer data on the provider side
                max_output_tokens=2000,
            )

        parsed = response.output_parsed
        if parsed is None:
            raise LLMOutputError("LLM returned no structured output (possibly a refusal)")

        usage = LLMUsage(
            model=response.model,
            input_tokens=response.usage.input_tokens if response.usage else 0,
            output_tokens=response.usage.output_tokens if response.usage else 0,
        )
        # Metadata only: never log prompts, ticket text or customer data.
        logger.info(
            "llm_call model=%s input_tokens=%d output_tokens=%d duration_ms=%d",
            usage.model,
            usage.input_tokens,
            usage.output_tokens,
            (time.perf_counter() - started) * 1000,
        )
        return StructuredResult(data=parsed, usage=usage)


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    if settings.openai_api_key is None or not settings.openai_api_key.get_secret_value():
        raise LLMNotConfiguredError("OPENAI_API_KEY is not set")
    return OpenAILLMClient(
        api_key=settings.openai_api_key.get_secret_value(),
        model=settings.openai_model,
        timeout_seconds=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )


class OpenAIEmbeddingClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        dimensions: int,
        timeout_seconds: float,
        max_retries: int,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self._client = openai.OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries, http_client=http_client
        )

    def embed(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(vectors=[], model=self.model, input_tokens=0)
        with translate_openai_errors():
            response = self._client.embeddings.create(
                model=self.model, input=texts, dimensions=self.dimensions
            )
        vectors = [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
        logger.info(
            "embedding_call model=%s texts=%d input_tokens=%d",
            self.model,
            len(texts),
            response.usage.prompt_tokens,
        )
        return EmbeddingResult(vectors=vectors, model=self.model, input_tokens=response.usage.prompt_tokens)


@lru_cache
def get_embedding_client() -> EmbeddingClient:
    settings = get_settings()
    if settings.openai_api_key is None or not settings.openai_api_key.get_secret_value():
        raise LLMNotConfiguredError("OPENAI_API_KEY is not set")
    return OpenAIEmbeddingClient(
        api_key=settings.openai_api_key.get_secret_value(),
        model=settings.openai_embedding_model,
        dimensions=settings.embedding_dimensions,
        timeout_seconds=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )
