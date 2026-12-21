"""API tests for ticket management (real database, no AI involved yet)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient


def make_ticket(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {
        "customer_id": "cust_1001",
        "customer_email": "jane.doe@example.com",
        "subject": "Charged twice this month",
        "description": "I see two charges of 29.99 EUR on my card for December.",
    } | overrides
    response = client.post("/tickets", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_ticket_returns_new_ticket(client: TestClient) -> None:
    ticket = make_ticket(client, subject="  Charged twice  ")

    assert uuid.UUID(ticket["id"])
    assert ticket["status"] == "new"
    assert ticket["subject"] == "Charged twice"  # whitespace stripped
    assert ticket["category"] is None  # filled by AI classification in Phase 3
    assert ticket["assigned_team"] is None
    assert ticket["created_at"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("customer_email", "not-an-email"),
        ("subject", "hi"),
        ("description", "too short"),
        ("customer_id", "bad id; DROP TABLE"),
    ],
)
def test_create_ticket_rejects_invalid_input(client: TestClient, field: str, value: str) -> None:
    payload = {
        "customer_id": "cust_1001",
        "customer_email": "jane.doe@example.com",
        "subject": "Charged twice",
        "description": "I see two charges on my card for December.",
        field: value,
    }
    response = client.post("/tickets", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


def test_create_ticket_rejects_unknown_fields(client: TestClient) -> None:
    """Clients must not be able to set server-controlled fields like status."""
    response = client.post(
        "/tickets",
        json={
            "customer_id": "cust_1001",
            "customer_email": "jane.doe@example.com",
            "subject": "Charged twice",
            "description": "I see two charges on my card for December.",
            "status": "resolved",
        },
    )
    assert response.status_code == 422


def test_get_ticket(client: TestClient) -> None:
    created = make_ticket(client)

    response = client.get(f"/tickets/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_get_unknown_ticket_returns_404(client: TestClient) -> None:
    response = client.get(f"/tickets/{uuid.uuid4()}")
    assert response.status_code == 404


def test_get_ticket_with_malformed_id_returns_422(client: TestClient) -> None:
    response = client.get("/tickets/123")
    assert response.status_code == 422


def test_list_tickets_filters_and_paginates(client: TestClient) -> None:
    first = make_ticket(client, subject="First ticket")
    make_ticket(client, subject="Second ticket")
    third = make_ticket(client, subject="Third ticket")
    client.patch(f"/tickets/{first['id']}/status", json={"status": "escalated"})

    page = client.get("/tickets", params={"limit": 2}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["items"][0]["id"] == third["id"]  # newest first

    escalated = client.get("/tickets", params={"status": "escalated"}).json()
    assert escalated["total"] == 1
    assert escalated["items"][0]["id"] == first["id"]


def test_list_tickets_rejects_out_of_range_limit(client: TestClient) -> None:
    assert client.get("/tickets", params={"limit": 1000}).status_code == 422


def test_valid_status_transition(client: TestClient) -> None:
    ticket = make_ticket(client)

    response = client.patch(f"/tickets/{ticket['id']}/status", json={"status": "triaged"})

    assert response.status_code == 200
    assert response.json()["status"] == "triaged"


def test_invalid_status_transition_returns_409(client: TestClient) -> None:
    ticket = make_ticket(client)
    client.patch(f"/tickets/{ticket['id']}/status", json={"status": "closed"})

    response = client.patch(f"/tickets/{ticket['id']}/status", json={"status": "new"})

    assert response.status_code == 409
    assert "closed" in response.json()["detail"]


def test_assign_ticket(client: TestClient) -> None:
    ticket = make_ticket(client)

    response = client.patch(
        f"/tickets/{ticket['id']}/assignment", json={"team": "billing", "agent_id": "agent_42"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["assigned_team"] == "billing"
    assert body["assigned_agent"] == "agent_42"


def test_cannot_assign_closed_ticket(client: TestClient) -> None:
    ticket = make_ticket(client)
    client.patch(f"/tickets/{ticket['id']}/status", json={"status": "closed"})

    response = client.patch(f"/tickets/{ticket['id']}/assignment", json={"team": "billing"})

    assert response.status_code == 409


def test_assign_rejects_unknown_team(client: TestClient) -> None:
    ticket = make_ticket(client)
    response = client.patch(f"/tickets/{ticket['id']}/assignment", json={"team": "sales"})
    assert response.status_code == 422
