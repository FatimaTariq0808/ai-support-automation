"""End-to-end workflow and approval tests (real DB + pgvector, fake AI)."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.schemas.classification import TicketClassification
from app.schemas.response import DraftReplyLLM
from app.services.llm_service import (
    LLMNotConfiguredError,
    LLMUnavailableError,
    get_embedding_client,
    get_llm_client,
)
from tests.conftest import TEST_USER
from tests.fakes import FakeEmbeddingClient, FakeLLMClient, make_classification

KB = Path(__file__).resolve().parent.parent / "knowledge_base"

RESET_TICKET = {
    "customer_id": "cust_3001",
    "customer_email": "alex.kim@example.com",
    "subject": "Password reset link expired",
    "description": "My password reset link says it has expired. I requested a new link yesterday.",
}


def cite_first_document(input_text: str) -> DraftReplyLLM:
    """Fake drafter: cites the first document it was given, like a well-behaved model."""
    ids = re.findall(r'<document id="([^"]+)"', input_text)
    return DraftReplyLLM(
        reply="Hello,\n\nPlease request one new reset link and use it within 30 minutes.\n\n"
        "Best regards,\nNimbus Cloud Support",
        fully_answered=bool(ids),
        cited_chunk_ids=ids[:1],
    )


def low_risk(**overrides: Any) -> TicketClassification:
    return make_classification(
        **{
            "category": "account_access",
            "priority": "low",
            "sentiment": "neutral",
            "can_automate": True,
            "requires_human": False,
            "extracted": {"order_id": None, "product": None, "amount": None, "error_message": None},
        }
        | overrides
    )


@pytest.fixture
def ai(client: TestClient) -> Iterator[FakeLLMClient]:
    embedder = FakeEmbeddingClient()
    llm = FakeLLMClient(
        by_schema={TicketClassification: low_risk(), DraftReplyLLM: cite_first_document}
    )
    app.dependency_overrides[get_embedding_client] = lambda: embedder
    app.dependency_overrides[get_llm_client] = lambda: llm
    for name in ["account_recovery.md", "refund_policy.md"]:
        text = (KB / name).read_text()
        client.post(
            "/knowledge/documents",
            json={"title": text.splitlines()[0][2:], "content": text, "source": name},
        )
    yield llm
    app.dependency_overrides.pop(get_embedding_client, None)
    app.dependency_overrides.pop(get_llm_client, None)


def submit_and_process(client: TestClient, **overrides: Any) -> dict[str, Any]:
    ticket = client.post("/tickets", json=RESET_TICKET | overrides).json()
    response = client.post(f"/tickets/{ticket['id']}/process")
    assert response.status_code == 200, response.text
    return response.json()


def actions(client: TestClient, ticket_id: str) -> list[str]:
    return [e["action"] for e in client.get(f"/tickets/{ticket_id}/audit").json()]


# --- routing outcomes -------------------------------------------------------------


def test_low_risk_grounded_ticket_is_auto_resolved(client: TestClient, ai: FakeLLMClient) -> None:
    ticket = submit_and_process(client)

    assert ticket["status"] == "resolved"
    assert ticket["assigned_team"] == "accounts"
    assert ticket["ai_response_meta"]["routing"]["outcome"] == "auto_resolve"
    assert ticket["ai_response_meta"]["sources"][0]["source"] == "account_recovery.md"

    messages = client.get(f"/tickets/{ticket['id']}/messages").json()
    assert len(messages) == 1
    assert messages[0]["sent_by"] == "ai:auto"
    assert messages[0]["to_email"] == RESET_TICKET["customer_email"]

    assert actions(client, ticket["id"]) == [
        "ticket_created", "classified", "status_changed",
        "reply_drafted", "routed", "reply_sent", "status_changed",
    ]


def test_refund_waits_for_human_approval(client: TestClient, ai: FakeLLMClient) -> None:
    ai.by_schema[TicketClassification] = low_risk(category="refund")

    ticket = submit_and_process(
        client,
        subject="Refund for annual plan",
        description="I want a refund of my annual plan payment, bought 3 days ago.",
    )

    assert ticket["status"] == "awaiting_approval"
    assert ticket["assigned_team"] == "billing"
    assert ticket["ai_response"]  # draft prepared for the agent
    assert client.get(f"/tickets/{ticket['id']}/messages").json() == []  # nothing sent


def test_money_categories_never_auto_resolve(client: TestClient, ai: FakeLLMClient) -> None:
    ai.by_schema[TicketClassification] = low_risk(category="billing")

    ticket = submit_and_process(client)

    assert ticket["status"] == "awaiting_approval"
    assert "category_billing_requires_approval" in ticket["ai_response_meta"]["routing"]["reasons"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [({"sentiment": "negative"}, "negative_sentiment"), ({"priority": "high"}, "priority_high")],
)
def test_upset_or_urgent_customers_always_get_a_person(
    client: TestClient, ai: FakeLLMClient, overrides: dict[str, Any], reason: str
) -> None:
    ai.by_schema[TicketClassification] = low_risk(**overrides)

    ticket = submit_and_process(client)

    assert ticket["status"] == "awaiting_approval"
    assert ticket["ai_response_meta"]["routing"]["reasons"] == [reason]
    assert client.get(f"/tickets/{ticket['id']}/messages").json() == []


def test_auto_resolve_can_be_switched_off(
    client: TestClient, ai: FakeLLMClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "auto_resolve_enabled", False)

    ticket = submit_and_process(client)

    assert ticket["status"] == "awaiting_approval"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [({"priority": "critical"}, "critical_priority"), ({"injection_suspected": True}, "prompt_injection_suspected")],
)
def test_dangerous_tickets_escalate_without_a_draft(
    client: TestClient, ai: FakeLLMClient, overrides: dict[str, Any], reason: str
) -> None:
    ai.by_schema[TicketClassification] = low_risk(**overrides)

    ticket = submit_and_process(client)

    assert ticket["status"] == "escalated"
    assert reason in ticket["ai_response_meta"]["routing"]["reasons"]
    assert ticket["ai_response"] is None
    assert [c["schema"] for c in ai.calls] == [TicketClassification]  # no drafting tokens spent


def test_ungrounded_draft_is_escalated(client: TestClient, ai: FakeLLMClient) -> None:
    ai.by_schema[DraftReplyLLM] = DraftReplyLLM(
        reply="Hello, our premium support line is 0800-123.", fully_answered=True, cited_chunk_ids=[]
    )

    ticket = submit_and_process(client)

    assert ticket["status"] == "escalated"
    assert "draft_not_grounded_in_knowledge_base" in ticket["ai_response_meta"]["routing"]["reasons"]


def test_draft_promising_a_refund_is_escalated(client: TestClient, ai: FakeLLMClient) -> None:
    def promising(input_text: str) -> DraftReplyLLM:
        draft = cite_first_document(input_text)
        return draft.model_copy(update={"reply": "Hello, we have refunded your payment."})

    ai.by_schema[DraftReplyLLM] = promising

    ticket = submit_and_process(client)

    assert ticket["status"] == "escalated"
    assert "draft_contains_unsafe_promise" in ticket["ai_response_meta"]["routing"]["reasons"]
    assert client.get(f"/tickets/{ticket['id']}/messages").json() == []


# --- failures and fallbacks -----------------------------------------------------


@pytest.mark.parametrize("failing_step", [TicketClassification, DraftReplyLLM])
def test_ai_outage_falls_back_to_a_human(
    client: TestClient, ai: FakeLLMClient, failing_step: type
) -> None:
    ai.by_schema[failing_step] = LLMUnavailableError("timeout")

    ticket = submit_and_process(client)

    assert ticket["status"] == "escalated"
    assert ticket["assigned_team"] in ("general", "accounts")
    assert "ai_failed" in actions(client, ticket["id"])
    assert client.get(f"/tickets/{ticket['id']}/messages").json() == []


def test_missing_configuration_is_reported_not_hidden(client: TestClient, ai: FakeLLMClient) -> None:
    ai.by_schema[TicketClassification] = LLMNotConfiguredError("no key")
    ticket = client.post("/tickets", json=RESET_TICKET).json()

    response = client.post(f"/tickets/{ticket['id']}/process")

    assert response.status_code == 503
    assert client.get(f"/tickets/{ticket['id']}").json()["status"] == "new"


def test_only_new_tickets_can_be_processed(client: TestClient, ai: FakeLLMClient) -> None:
    ticket = submit_and_process(client)
    assert client.post(f"/tickets/{ticket['id']}/process").status_code == 409


# --- human approval ---------------------------------------------------------------


@pytest.fixture
def awaiting(client: TestClient, ai: FakeLLMClient) -> dict[str, Any]:
    ai.by_schema[TicketClassification] = low_risk(category="refund")
    return submit_and_process(client)


def test_pending_queue_lists_tickets_awaiting_approval(client: TestClient, awaiting: dict[str, Any]) -> None:
    pending = client.get("/approvals/pending").json()
    assert [t["id"] for t in pending] == [awaiting["id"]]


def test_agent_approves_edited_reply(client: TestClient, awaiting: dict[str, Any]) -> None:
    edited = "Hello,\n\nYour refund request is within 14 days and is being reviewed by billing."

    response = client.post(
        f"/approvals/{awaiting['id']}/approve", json={"edited_response": edited}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "resolved"
    assert response.json()["assigned_agent"] == TEST_USER
    [message] = client.get(f"/tickets/{awaiting['id']}/messages").json()
    assert message["body"] == edited and message["sent_by"] == f"agent:{TEST_USER}"
    [record] = client.get(f"/tickets/{awaiting['id']}/approvals").json()
    assert record["decision"] == "edited"
    assert record["ai_draft"] == awaiting["ai_response"]  # original AI text kept for audit
    assert "reply_approved" in actions(client, awaiting["id"])


def test_agent_rejects_reply(client: TestClient, awaiting: dict[str, Any]) -> None:
    response = client.post(
        f"/approvals/{awaiting['id']}/reject", json={"reason": "Wrong policy section"}
    )

    assert response.json()["status"] == "escalated"
    assert client.get(f"/tickets/{awaiting['id']}/messages").json() == []
    assert client.get(f"/tickets/{awaiting['id']}/approvals").json()[0]["decision"] == "rejected"


def test_cannot_approve_twice(client: TestClient, awaiting: dict[str, Any]) -> None:
    client.post(f"/approvals/{awaiting['id']}/approve", json={})
    second = client.post(f"/approvals/{awaiting['id']}/approve", json={})
    assert second.status_code == 409


def test_cannot_approve_ticket_without_draft(client: TestClient) -> None:
    ticket = client.post("/tickets", json=RESET_TICKET).json()
    client.patch(f"/tickets/{ticket['id']}/status", json={"status": "escalated"})

    response = client.post(f"/approvals/{ticket['id']}/approve", json={})

    assert response.status_code == 409
