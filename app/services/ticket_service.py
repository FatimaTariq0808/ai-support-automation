"""Ticket business logic: creation, status workflow, assignment."""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import (
    InvalidStatusTransitionError,
    TicketClosedError,
    TicketNotFoundError,
)
from app.models.enums import TicketStatus
from app.models.ticket import Ticket
from app.repositories.ticket_repository import TicketRepository
from app.schemas.ticket import TicketAssignment, TicketCreate
from app.services import audit_service

# Allowed status changes. Anything not listed is rejected, so a ticket can't,
# for example, jump from "closed" back to "new".
ALLOWED_TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.NEW: {TicketStatus.TRIAGED, TicketStatus.ESCALATED, TicketStatus.CLOSED},
    TicketStatus.TRIAGED: {
        TicketStatus.AWAITING_APPROVAL,
        TicketStatus.ESCALATED,
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED,
    },
    TicketStatus.AWAITING_APPROVAL: {
        TicketStatus.RESOLVED,
        TicketStatus.ESCALATED,
        TicketStatus.CLOSED,
    },
    TicketStatus.ESCALATED: {TicketStatus.AWAITING_APPROVAL, TicketStatus.RESOLVED, TicketStatus.CLOSED},
    TicketStatus.RESOLVED: {TicketStatus.CLOSED, TicketStatus.ESCALATED},  # customer re-opens
    TicketStatus.CLOSED: set(),
}


class TicketService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.tickets = TicketRepository(session)

    def create(self, data: TicketCreate, external_ref: str | None = None) -> Ticket:
        ticket = Ticket(**data.model_dump(), status=TicketStatus.NEW, external_ref=external_ref)
        self.tickets.add(ticket)
        audit_service.record(
            self.session, ticket_id=ticket.id, actor=audit_service.SYSTEM, action="ticket_created"
        )
        self.session.commit()
        return ticket

    def get(self, ticket_id: uuid.UUID) -> Ticket:
        ticket = self.tickets.get(ticket_id)
        if ticket is None:
            raise TicketNotFoundError(ticket_id)
        return ticket

    def change_status(
        self, ticket: Ticket, new_status: TicketStatus, *, actor: str, reason: str | None = None
    ) -> None:
        """Validate and apply a status change plus its audit event. Does not commit,
        so callers can combine it with other changes in one transaction."""
        if new_status not in ALLOWED_TRANSITIONS[ticket.status]:
            raise InvalidStatusTransitionError(ticket.status, new_status)
        audit_service.record(
            self.session,
            ticket_id=ticket.id,
            actor=actor,
            action="status_changed",
            details={"from": ticket.status, "to": new_status, "reason": reason},
        )
        ticket.status = new_status

    def update_status(
        self, ticket_id: uuid.UUID, new_status: TicketStatus, *, actor: str = audit_service.SYSTEM
    ) -> Ticket:
        ticket = self.get(ticket_id)
        self.change_status(ticket, new_status, actor=actor)
        self.session.commit()
        self.session.refresh(ticket)
        return ticket

    def assign(
        self, ticket_id: uuid.UUID, assignment: TicketAssignment, *, actor: str = audit_service.SYSTEM
    ) -> Ticket:
        ticket = self.get(ticket_id)
        if ticket.status == TicketStatus.CLOSED:
            raise TicketClosedError(ticket_id)
        ticket.assigned_team = assignment.team
        ticket.assigned_agent = assignment.agent_id
        audit_service.record(
            self.session,
            ticket_id=ticket.id,
            actor=actor,
            action="assigned",
            details={"team": assignment.team, "agent_id": assignment.agent_id},
        )
        self.session.commit()
        self.session.refresh(ticket)
        return ticket
