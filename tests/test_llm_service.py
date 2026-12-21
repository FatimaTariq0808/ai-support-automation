"""Tests for OpenAILLMClient using the REAL OpenAI SDK with a mocked HTTP layer.

No request leaves the machine: httpx2.MockTransport answers instead of OpenAI. This
checks that we call the SDK correctly, parse its responses, and translate its errors.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.schemas.classification import TicketClassification
from app.services.llm_service import (
    LLMNotConfiguredError,
    LLMOutputError,
    LLMUnavailableError,
    OpenAILLMClient,
)
from tests.fakes import make_classification


def responses_api_body(output_text: str) -> dict[str, Any]:
    """Minimal Responses API payload with one assistant message."""
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1766000000,
        "status": "completed",
        "model": "gpt-test",
        "output": [
            {
                "type": "message",
                "id": "msg_test",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": output_text, "annotations": []}],
            }
        ],
        "parallel_tool_calls": False,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 900,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 150,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 1050,
        },
    }


def make_client(handler: Callable[[httpx2.Request], httpx2.Response]) -> OpenAILLMClient:
    return OpenAILLMClient(
        api_key="sk-test-not-real",
        model="gpt-test",
        timeout_seconds=5,
        max_retries=0,  # fail fast in tests
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def call(client: OpenAILLMClient) -> Any:
    return client.parse(instructions="classify", input_text="<ticket>x</ticket>", schema=TicketClassification)


def test_parses_structured_output_and_usage() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.update(json.loads(request.content))
        return httpx2.Response(200, json=responses_api_body(make_classification().model_dump_json()))

    result = call(make_client(handler))

    assert result.data.category == "billing"
    assert result.usage.input_tokens == 900 and result.usage.output_tokens == 150
    # We asked for a strict JSON schema and told OpenAI not to store the data.
    assert sent["text"]["format"]["type"] == "json_schema"
    assert sent["text"]["format"]["strict"] is True
    assert sent["store"] is False


def test_invalid_model_output_raises_output_error() -> None:
    bad = make_classification().model_dump() | {"priority": "urgent!!"}

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=responses_api_body(json.dumps(bad)))

    with pytest.raises(LLMOutputError):
        call(make_client(handler))


def test_refusal_raises_output_error() -> None:
    body = responses_api_body("")
    body["output"][0]["content"] = [{"type": "refusal", "refusal": "I can't help with that."}]

    with pytest.raises(LLMOutputError):
        call(make_client(lambda request: httpx2.Response(200, json=body)))


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [(429, LLMUnavailableError), (500, LLMUnavailableError), (401, LLMNotConfiguredError)],
)
def test_http_errors_are_translated(status_code: int, expected: type[Exception]) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status_code, json={"error": {"message": "nope", "type": "x"}})

    with pytest.raises(expected):
        call(make_client(handler))


def test_timeout_is_translated() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("too slow", request=request)

    with pytest.raises(LLMUnavailableError):
        call(make_client(handler))


def test_no_credits_is_not_treated_as_temporary() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            429,
            json={
                "error": {
                    "message": "You have no credits remaining.",
                    "type": "insufficient_quota",
                    "code": "insufficient_quota",
                }
            },
        )

    with pytest.raises(LLMNotConfiguredError):
        call(make_client(handler))
