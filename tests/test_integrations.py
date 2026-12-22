"""n8n integration: API-key auth, email intake, events, reminders and digest."""

import json
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes import support
from app.core.config import get_settings
from app.main import app
from app.models.ticket import Ticket
from app.schemas.classification import TicketClassification
from app.schemas.integration import InboundEmail
from app.services.automation_service import AutomationService
from app.services.event_service import (
    TICKET_ESCALATED,
    TICKET_NEEDS_APPROVAL,
    WebhookEventPublisher,
    get_event_publisher,
)
from app.services.integration_service import customer_id_for, ticket_from_email
from app.services.knowledge_service import KnowledgeService
from tests.fakes import FakeEmbeddingClient, FakeLLMClient, make_classification
from tests.test_automation import RESET_TICKET, ai, low_risk  # noqa: F401

KEY = "test-integration-key"
HEADERS = {"X-API-Key": KEY}
EMAIL = {
    "message_id": "<abc123@mail.example.com>",
    "from_email": "Pat.Doe@example.com",
    "subject": "Reset link\n expired",
    "body": "Hi, my password reset link says it has expired. Can you help?",
}


class RecordingPublisher:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def publish(self, event_type: str, data: dict[str, Any]) -> None:
        self.events.append((event_type, data))


@pytest.fixture
def integration_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("INTEGRATION_API_KEY", KEY)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def events(client: TestClient) -> Iterator[RecordingPublisher]:
    publisher = RecordingPublisher()
    app.dependency_overrides[get_event_publisher] = lambda: publisher
    yield publisher
    app.dependency_overrides.pop(get_event_publisher, None)


@pytest.fixture
def no_processing() -> Iterator[list[uuid.UUID]]:
    queued: list[uuid.UUID] = []
    app.dependency_overrides[support.get_ticket_processor] = lambda: queued.append
    yield queued
    app.dependency_overrides.pop(support.get_ticket_processor, None)


# --- authentication ---------------------------------------------------------------


def test_integrations_disabled_without_configured_key(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INTEGRATION_API_KEY", "")
    get_settings.cache_clear()
    try:
        assert client.get("/integrations/digest", headers=HEADERS).status_code == 503
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
def test_wrong_or_missing_key_is_rejected(
    client: TestClient, integration_key: None, headers: dict[str, str]
) -> None:
    assert client.get("/integrations/digest", headers=headers).status_code == 401


# --- email intake -----------------------------------------------------------------


def test_email_becomes_ticket_and_is_queued_for_ai(
    client: TestClient, integration_key: None, no_processing: list[uuid.UUID]
) -> None:
    response = client.post("/integrations/email", json=EMAIL, headers=HEADERS)

    assert response.status_code == 201
    body = response.json()
    assert body["created"] is True and body["status"] == "new"
    assert no_processing == [uuid.UUID(body["ticket_id"])]
    ticket = client.get(f"/tickets/{body['ticket_id']}").json()
    assert ticket["subject"] == "Reset link expired"
    assert ticket["customer_id"] == customer_id_for("pat.doe@example.com")


def test_same_email_delivered_twice_creates_one_ticket(
    client: TestClient, integration_key: None, no_processing: list[uuid.UUID]
) -> None:
    first = client.post("/integrations/email", json=EMAIL, headers=HEADERS).json()
    second = client.post("/integrations/email", json=EMAIL, headers=HEADERS)

    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["ticket_id"] == first["ticket_id"]
    assert len(no_processing) == 1  # the AI runs once, not twice
    assert client.get("/tickets").json()["total"] == 1


def test_messy_emails_are_normalised() -> None:
    ticket = ticket_from_email(
        InboundEmail(message_id="m1", from_email="a@example.com", subject="", body="help")
    )
    assert ticket.subject == "(no subject)"
    assert ticket.description == "help (short email)"
    assert customer_id_for(" A@Example.com ") == customer_id_for("a@example.com")


# --- events to n8n ----------------------------------------------------------------


def test_escalation_and_approval_publish_events(
    client: TestClient, ai: FakeLLMClient, events: RecordingPublisher  # noqa: F811
) -> None:
    hacked = client.post("/tickets", json=RESET_TICKET | {"subject": "Account hacked"}).json()
    ai.by_schema[TicketClassification] = make_classification(category="account_access", priority="critical")
    client.post(f"/tickets/{hacked['id']}/process")

    refund = client.post("/tickets", json=RESET_TICKET | {"subject": "Refund please"}).json()
    ai.by_schema[TicketClassification] = low_risk(category="refund")
    client.post(f"/tickets/{refund['id']}/process")

    resolved = client.post("/tickets", json=RESET_TICKET).json()
    ai.by_schema[TicketClassification] = low_risk()
    client.post(f"/tickets/{resolved['id']}/process")

    assert [e[0] for e in events.events] == [TICKET_ESCALATED, TICKET_NEEDS_APPROVAL]  # none for resolved
    escalated = events.events[0][1]
    assert escalated["ticket_id"] == hacked["id"]
    assert escalated["console_url"].endswith(f"/ui/#ticket={hacked['id']}")
    assert "critical_priority" in escalated["reasons"]
    assert RESET_TICKET["customer_email"] not in json.dumps(events.events)  # no personal data


def test_webhook_publisher_sends_token_and_never_raises() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    WebhookEventPublisher("http://n8n.test/hook", "s3cret", transport=httpx.MockTransport(handler)).publish(
        TICKET_ESCALATED, {"ticket_id": "1"}
    )
    assert seen[0].headers["X-Webhook-Token"] == "s3cret"
    assert json.loads(seen[0].content)["type"] == TICKET_ESCALATED

    attempts: list[int] = []

    def failing(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.ConnectError("n8n is down")

    WebhookEventPublisher("http://n8n.test/hook", None, transport=httpx.MockTransport(failing)).publish(
        TICKET_ESCALATED, {}
    )  # must not raise
    assert len(attempts) == 2  # one retry


# --- reminders and digest ---------------------------------------------------------


def test_stale_approvals_lists_only_old_drafts(
    client: TestClient, db_session: Session, integration_key: None, ai: FakeLLMClient  # noqa: F811
) -> None:
    ai.by_schema[TicketClassification] = low_risk(category="refund")
    ids = []
    for subject in ["Old refund", "New refund"]:
        ticket = client.post("/tickets", json=RESET_TICKET | {"subject": subject}).json()
        client.post(f"/tickets/{ticket['id']}/process")
        ids.append(ticket["id"])
    old = db_session.get(Ticket, uuid.UUID(ids[0]))
    assert old is not None
    old.updated_at = datetime.now(timezone.utc) - timedelta(hours=3)
    db_session.flush()

    body = client.get("/integrations/approvals/stale?older_than_minutes=60", headers=HEADERS).json()

    assert body["count"] == 1
    assert body["tickets"][0]["subject"] == "Old refund"
    assert body["tickets"][0]["waiting_minutes"] >= 180
    assert "Old refund" in body["text"] and "New refund" not in body["text"]


def test_digest_has_numbers_and_ready_text(client: TestClient, integration_key: None) -> None:
    client.post("/tickets", json=RESET_TICKET)
    body = client.get("/integrations/digest?days=1", headers=HEADERS).json()
    assert body["summary"]["tickets_total"] == 1
    assert body["text"].startswith("📊 Support summary (last 24 hours)")
    assert "Tickets received: 1" in body["text"]


def test_background_processor_publishes_events(
    db_session: Session, events: RecordingPublisher  # noqa: F811
) -> None:
    """AutomationService publishes after processing regardless of the entry point."""
    from app.services.ticket_service import TicketService
    from app.schemas.ticket import TicketCreate

    ticket = TicketService(db_session).create(TicketCreate(**RESET_TICKET))
    llm = FakeLLMClient(by_schema={TicketClassification: make_classification(priority="critical")})
    AutomationService(db_session, llm, KnowledgeService(db_session, FakeEmbeddingClient()), events).process(ticket.id)
    assert events.events[0][0] == TICKET_ESCALATED
