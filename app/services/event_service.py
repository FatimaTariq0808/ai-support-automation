"""Tells outside systems (n8n) when something needs people's attention.

Events are sent AFTER the database commit, are best-effort (a short timeout, one retry)
and never break ticket processing: if n8n is down, the ticket is still in the agents'
queue and the stale-approval check picks it up later.

Payloads are minimal: IDs, labels and the subject, never the customer's email or message.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.models.enums import TicketStatus
from app.models.ticket import Ticket

logger = logging.getLogger(__name__)

TICKET_ESCALATED = "ticket.escalated"
TICKET_NEEDS_APPROVAL = "ticket.needs_approval"

EVENT_BY_STATUS = {
    TicketStatus.ESCALATED: TICKET_ESCALATED,
    TicketStatus.AWAITING_APPROVAL: TICKET_NEEDS_APPROVAL,
}


class EventPublisher(Protocol):
    def publish(self, event_type: str, data: dict[str, Any]) -> None: ...


class NullEventPublisher:
    """Used when no webhook URL is configured."""

    def publish(self, event_type: str, data: dict[str, Any]) -> None:
        return None


class WebhookEventPublisher:
    def __init__(
        self,
        url: str,
        token: str | None,
        *,
        timeout_seconds: float = 3.0,
        attempts: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = url
        self.headers = {"X-Webhook-Token": token} if token else {}
        self.timeout = timeout_seconds
        self.attempts = attempts
        self.transport = transport  # tests inject a fake transport

    def publish(self, event_type: str, data: dict[str, Any]) -> None:
        event = {
            "id": str(uuid.uuid4()),  # lets the receiver ignore an event it already handled
            "type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            for attempt in range(1, self.attempts + 1):
                try:
                    response = client.post(self.url, json=event, headers=self.headers)
                    response.raise_for_status()
                    logger.info("event_sent", extra={"event_type": event_type, "event_id": event["id"]})
                    return
                except httpx.HTTPError as exc:
                    logger.warning(
                        "event_send_failed",
                        extra={"event_type": event_type, "attempt": attempt, "error": type(exc).__name__},
                    )
        # Not raised: the ticket is safely stored; alerts are a convenience on top.


def get_event_publisher() -> EventPublisher:
    settings = get_settings()
    if not settings.n8n_events_webhook_url:
        return NullEventPublisher()
    token = settings.n8n_events_token.get_secret_value() if settings.n8n_events_token else None
    return WebhookEventPublisher(settings.n8n_events_webhook_url, token)


def console_url(ticket_id: uuid.UUID) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/ui/#ticket={ticket_id}"


def ticket_event_data(ticket: Ticket) -> dict[str, Any]:
    routing = (ticket.ai_response_meta or {}).get("routing", {})
    return {
        "ticket_id": str(ticket.id),
        "subject": ticket.subject,
        "status": ticket.status,
        "category": ticket.category,
        "priority": ticket.priority,
        "team": ticket.assigned_team,
        "reasons": routing.get("reasons", []),
        "console_url": console_url(ticket.id),
    }


def publish_for_ticket(publisher: EventPublisher, ticket: Ticket) -> None:
    """Send the event that matches the ticket's new state, if any."""
    event_type = EVENT_BY_STATUS.get(TicketStatus(ticket.status))
    if event_type:
        publisher.publish(event_type, ticket_event_data(ticket))
