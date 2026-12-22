"""Writes audit events. Callers add the event to their session and commit it together
with the change it describes, so the audit trail can't drift from the data."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent

SYSTEM = "system"
AI = "ai"


def agent_actor(agent_id: str) -> str:
    return f"agent:{agent_id}"


def record(
    session: Session,
    *,
    ticket_id: uuid.UUID | None,
    actor: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Never put customer message text or emails in `details`: IDs, labels and reasons only."""
    event = AuditEvent(ticket_id=ticket_id, actor=actor, action=action, details=details or {})
    session.add(event)
    return event


def list_for_ticket(session: Session, ticket_id: uuid.UUID) -> list[AuditEvent]:
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.ticket_id == ticket_id)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        )
    )
