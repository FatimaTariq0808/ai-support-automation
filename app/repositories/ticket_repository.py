"""Database access for tickets. Only queries live here: no business rules."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.models.ticket import Ticket


class TicketRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, ticket: Ticket) -> Ticket:
        self.session.add(ticket)
        self.session.flush()  # sends the INSERT so defaults (id, timestamps) are populated
        self.session.refresh(ticket)
        return ticket

    def get(self, ticket_id: uuid.UUID) -> Ticket | None:
        return self.session.get(Ticket, ticket_id)

    def get_by_external_ref(self, external_ref: str) -> Ticket | None:
        return self.session.scalar(select(Ticket).where(Ticket.external_ref == external_ref))

    def list(
        self,
        *,
        status: TicketStatus | None = None,
        category: TicketCategory | None = None,
        priority: TicketPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Ticket], int]:
        """Return one page of tickets (newest first) and the total matching count."""
        query = select(Ticket)
        if status is not None:
            query = query.where(Ticket.status == status)
        if category is not None:
            query = query.where(Ticket.category == category)
        if priority is not None:
            query = query.where(Ticket.priority == priority)
        if search:
            # Escape LIKE wildcards so "%" or "_" typed by a user match literally.
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            query = query.where(
                or_(
                    Ticket.subject.ilike(pattern, escape="\\"),
                    Ticket.description.ilike(pattern, escape="\\"),
                    Ticket.customer_id.ilike(pattern, escape="\\"),
                )
            )

        total = self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        items = self.session.scalars(
            query.order_by(Ticket.created_at.desc(), Ticket.id).limit(limit).offset(offset)
        ).all()
        return list(items), total
