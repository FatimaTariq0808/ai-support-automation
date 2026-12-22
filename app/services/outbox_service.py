"""SIMULATED sending. Replies are written to the `outbound_messages` table instead of
being emailed, so the whole flow can be demonstrated safely with fictional data."""

from sqlalchemy.orm import Session

from app.models.audit import OutboundMessage
from app.models.ticket import Ticket
from app.services import audit_service


def send_reply(session: Session, ticket: Ticket, body: str, *, sent_by: str) -> OutboundMessage:
    message = OutboundMessage(
        ticket_id=ticket.id,
        to_email=ticket.customer_email,
        subject=f"Re: {ticket.subject}"[:250],
        body=body,
        sent_by=sent_by,
    )
    session.add(message)
    session.flush()
    audit_service.record(
        session,
        ticket_id=ticket.id,
        actor=sent_by,
        action="reply_sent",
        details={"message_id": str(message.id), "simulated": True},
    )
    return message
