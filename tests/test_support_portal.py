"""Customer-facing /support endpoints and agent-console search."""

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes import support
from app.main import app
from app.services.automation_service import AutomationService
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import LLMNotConfiguredError
from tests.fakes import FakeEmbeddingClient, FakeLLMClient
from tests.test_automation import RESET_TICKET, ai  # noqa: F401  (fixture re-use)


@pytest.fixture
def fake_processor(db_session: Session, ai: FakeLLMClient) -> Iterator[None]:  # noqa: F811
    """Run the real automation pipeline in the background task, but with fake AI."""

    def process(ticket_id: uuid.UUID) -> None:
        knowledge = KnowledgeService(db_session, FakeEmbeddingClient())
        AutomationService(db_session, ai, knowledge).process(ticket_id)

    app.dependency_overrides[support.get_ticket_processor] = lambda: process
    yield
    app.dependency_overrides.pop(support.get_ticket_processor, None)


def test_submit_returns_immediately_then_ai_answers_in_background(
    client: TestClient, fake_processor: None
) -> None:
    created = client.post("/support/tickets", json=RESET_TICKET)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "Received"
    assert set(body) == {"id", "subject", "status", "created_at", "replies"}  # nothing internal

    # TestClient runs background tasks before returning, so the pipeline has finished.
    view = client.get(
        f"/support/tickets/{body['id']}", params={"email": RESET_TICKET["customer_email"].upper()}
    )
    assert view.status_code == 200
    assert view.json()["status"] == "Answered"
    assert "reset link" in view.json()["replies"][0]["body"]


def test_status_lookup_requires_matching_email(client: TestClient) -> None:
    ticket_id = client.post("/tickets", json=RESET_TICKET).json()["id"]

    wrong = client.get(f"/support/tickets/{ticket_id}", params={"email": "someone@example.com"})
    unknown = client.get(f"/support/tickets/{uuid.uuid4()}", params={"email": "a@example.com"})

    assert wrong.status_code == unknown.status_code == 404  # indistinguishable on purpose


def test_background_failure_leaves_ticket_for_humans(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def not_configured() -> None:
        raise LLMNotConfiguredError("OPENAI_API_KEY is not set")

    monkeypatch.setattr(support, "SessionLocal", lambda: Session(bind=db_session.get_bind()))
    monkeypatch.setattr(support, "get_llm_client", not_configured)

    created = client.post("/support/tickets", json=RESET_TICKET)

    assert created.status_code == 201  # the customer is never blocked by an AI outage
    ticket = client.get(f"/tickets/{created.json()['id']}").json()
    assert ticket["status"] == "new"


def test_agent_search_matches_subject_description_and_customer(client: TestClient) -> None:
    client.post("/tickets", json=RESET_TICKET)
    client.post(
        "/tickets",
        json=RESET_TICKET
        | {"customer_id": "cust_9", "subject": "Invoice question", "description": "Charged 100% twice"},
    )

    def subjects(q: str) -> list[str]:
        return [t["subject"] for t in client.get("/tickets", params={"q": q}).json()["items"]]

    assert subjects("password") == ["Password reset link expired"]
    assert subjects("CUST_9") == ["Invoice question"]
    assert subjects("100%") == ["Invoice question"]
    assert subjects("%") == ["Invoice question"]  # wildcard characters are matched literally
    assert subjects("nothing-like-this") == []
