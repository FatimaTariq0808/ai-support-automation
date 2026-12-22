"""Phase 6: request IDs, logging hygiene, error handling, rate limiting, usage/cost
tracking and analytics."""

import json
import logging
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select

from app.api.deps import get_ticket_service, get_tracked_llm
from app.core.auth import get_current_user
from app.core.logging import JsonFormatter, redact
from app.main import app
from app.models.usage import LLMUsageRecord
from app.schemas.classification import TicketClassification
from app.services.llm_service import LLMUnavailableError
from app.services.usage_service import (
    TrackingLLMClient,
    UsageRecorder,
    estimate_cost_usd,
)
from tests.fakes import FakeLLMClient
from tests.test_automation import RESET_TICKET, ai, low_risk, submit_and_process  # noqa: F401


def test_every_response_has_a_request_id(client: TestClient) -> None:
    generated = client.get("/health").headers["X-Request-ID"]
    assert len(generated) == 32

    assert client.get("/health", headers={"X-Request-ID": "n8n-run-42"}).headers["X-Request-ID"] == "n8n-run-42"
    # A malicious or malformed incoming ID is replaced, not echoed back into logs.
    bad = client.get("/health", headers={"X-Request-ID": "x" * 200}).headers["X-Request-ID"]
    assert bad != "x" * 200


def test_logs_redact_emails_and_api_keys() -> None:
    assert redact("mail jane.doe@example.com key sk-abcdefghijklmnop") == (
        "mail [REDACTED_EMAIL] key [REDACTED_KEY]"
    )
    record = logging.LogRecord("t", logging.INFO, "", 0, "user %s", ("bob@example.com",), None)
    line = json.loads(JsonFormatter().format(record))
    assert line["msg"] == "user [REDACTED_EMAIL]"
    assert line["level"] == "INFO"


def test_unexpected_errors_return_generic_500_with_request_id() -> None:
    def broken() -> None:
        raise RuntimeError("database password is hunter2")

    app.dependency_overrides[get_ticket_service] = broken
    app.dependency_overrides[get_current_user] = lambda: None
    try:
        response = TestClient(app, raise_server_exceptions=False).get("/tickets")
    finally:
        app.dependency_overrides.pop(get_ticket_service)
        app.dependency_overrides.pop(get_current_user)

    assert response.status_code == 500
    assert response.json()["detail"] == "Internal server error"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert "hunter2" not in response.text


def test_readiness_checks_database(client: TestClient) -> None:
    body = client.get("/health/ready").json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"


def test_ticket_submission_is_rate_limited(client: TestClient) -> None:
    statuses = [client.post("/tickets", json=RESET_TICKET).status_code for _ in range(11)]
    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429


def test_cost_estimate_uses_model_prefix() -> None:
    assert estimate_cost_usd("gpt-5.4-mini-2026-03-17", 1_000_000, 1_000_000) == pytest.approx(5.25)
    assert estimate_cost_usd("text-embedding-3-small", 1_000_000, 0) == pytest.approx(0.02)
    assert estimate_cost_usd("unknown-model", 1000, 1000) == 0.0


def test_ai_usage_is_tracked_per_operation(client: TestClient, ai: FakeLLMClient) -> None:
    submit_and_process(client)

    summary = client.get("/analytics/summary").json()

    operations = {o["operation"]: o for o in summary["ai_by_operation"]}
    assert {"classification", "reply_draft", "embedding"} <= set(operations)
    assert operations["classification"]["input_tokens"] == 850
    assert summary["ai_failure_rate"] == 0
    assert summary["automation_rate"] == 1.0


def test_failed_ai_calls_are_recorded_even_when_work_is_rolled_back(
    client: TestClient, ai: FakeLLMClient, engine: Engine
) -> None:
    """In production the recorder uses its own connection, so its row survives the
    business rollback. Reproduce that here with a real, separately committed connection."""
    app.dependency_overrides[get_tracked_llm] = lambda: TrackingLLMClient(
        ai, UsageRecorder(engine), "fake-model"
    )
    ai.by_schema[TicketClassification] = LLMUnavailableError("timeout")
    try:
        ticket = submit_and_process(client)
        with engine.begin() as conn:
            rows = conn.execute(
                select(LLMUsageRecord.success, LLMUsageRecord.error_type).where(
                    LLMUsageRecord.ticket_id == uuid.UUID(ticket["id"])
                )
            ).all()
            conn.execute(delete(LLMUsageRecord).where(LLMUsageRecord.ticket_id == uuid.UUID(ticket["id"])))
    finally:
        app.dependency_overrides.pop(get_tracked_llm)

    assert ticket["status"] == "escalated"  # the work itself was rolled back + escalated
    assert rows == [(False, "LLMUnavailableError")]  # ...but the failed call is on record


def test_analytics_rates(client: TestClient, ai: FakeLLMClient) -> None:
    submit_and_process(client)  # auto-resolved
    ai.by_schema[TicketClassification] = low_risk(priority="critical")
    submit_and_process(client)  # escalated
    ai.by_schema[TicketClassification] = low_risk(category="refund")
    waiting: dict[str, Any] = submit_and_process(client)  # awaiting approval
    client.post(f"/approvals/{waiting['id']}/approve", json={})

    s = client.get("/analytics/summary").json()

    assert s["processed_by_ai"] == 3
    assert s["routing_outcomes"] == {"auto_resolve": 1, "escalate": 1, "needs_approval": 1}
    assert s["automation_rate"] == pytest.approx(0.333)
    assert s["escalation_rate"] == pytest.approx(0.333)
    assert s["approval_decisions"] == {"approved": 1}
    assert s["draft_acceptance_rate"] == 1.0
