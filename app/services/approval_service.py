"""Human-in-the-loop: support agents approve, edit or reject AI-drafted replies."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models.audit import ApprovalRecord, OutboundMessage
from app.models.enums import ApprovalDecision, TicketStatus
from app.models.ticket import Ticket
from app.services import audit_service, outbox_service
from app.services.ticket_service import TicketService

REVIEWABLE = (TicketStatus.AWAITING_APPROVAL, TicketStatus.ESCALATED)


class ApprovalService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.tickets = TicketService(session)

    def pending(self, limit: int = 50) -> list[Ticket]:
        return list(
            self.session.scalars(
                select(Ticket)
                .where(Ticket.status == TicketStatus.AWAITING_APPROVAL)
                .order_by(Ticket.created_at)  # oldest first: fair queue
                .limit(limit)
            )
        )

    def _reviewable(self, ticket_id: uuid.UUID) -> Ticket:
        ticket = self.tickets.get(ticket_id)
        if ticket.status not in REVIEWABLE:
            raise ConflictError(f"Ticket in status '{ticket.status}' has nothing to review")
        if not ticket.ai_response:
            raise ConflictError("Ticket has no AI draft to review")
        return ticket

    def approve(self, ticket_id: uuid.UUID, agent_id: str, edited_response: str | None) -> Ticket:
        ticket = self._reviewable(ticket_id)
        actor = audit_service.agent_actor(agent_id)
        final = edited_response or ticket.ai_response
        assert final is not None
        decision = ApprovalDecision.EDITED if edited_response else ApprovalDecision.APPROVED

        self.session.add(
            ApprovalRecord(
                ticket_id=ticket.id,
                agent_id=agent_id,
                decision=decision,
                ai_draft=ticket.ai_response or "",
                final_response=final,
            )
        )
        audit_service.record(
            self.session, ticket_id=ticket.id, actor=actor, action="reply_approved",
            details={"decision": decision},
        )
        outbox_service.send_reply(self.session, ticket, final, sent_by=actor)
        ticket.assigned_agent = agent_id
        self.tickets.change_status(ticket, TicketStatus.RESOLVED, actor=actor, reason=decision)
        self.session.commit()
        self.session.refresh(ticket)
        return ticket

    def reject(self, ticket_id: uuid.UUID, agent_id: str, reason: str) -> Ticket:
        ticket = self._reviewable(ticket_id)
        actor = audit_service.agent_actor(agent_id)
        self.session.add(
            ApprovalRecord(
                ticket_id=ticket.id,
                agent_id=agent_id,
                decision=ApprovalDecision.REJECTED,
                ai_draft=ticket.ai_response or "",
                reason=reason,
            )
        )
        audit_service.record(
            self.session, ticket_id=ticket.id, actor=actor, action="reply_rejected",
            details={"reason": reason},
        )
        ticket.assigned_agent = agent_id
        if ticket.status != TicketStatus.ESCALATED:
            self.tickets.change_status(ticket, TicketStatus.ESCALATED, actor=actor, reason="draft_rejected")
        self.session.commit()
        self.session.refresh(ticket)
        return ticket

    def history(self, ticket_id: uuid.UUID) -> list[ApprovalRecord]:
        self.tickets.get(ticket_id)
        return list(
            self.session.scalars(
                select(ApprovalRecord)
                .where(ApprovalRecord.ticket_id == ticket_id)
                .order_by(ApprovalRecord.created_at)
            )
        )

    def messages(self, ticket_id: uuid.UUID) -> list[OutboundMessage]:
        self.tickets.get(ticket_id)
        return list(
            self.session.scalars(
                select(OutboundMessage)
                .where(OutboundMessage.ticket_id == ticket_id)
                .order_by(OutboundMessage.created_at)
            )
        )
