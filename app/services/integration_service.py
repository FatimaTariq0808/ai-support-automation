"""Logic behind the n8n endpoints: email intake, stale approvals and the daily digest.

Kept in Python rather than in n8n so it is version-controlled, unit-tested and the same
for every workflow tool; n8n only moves data between systems and on a schedule.
"""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import TicketStatus
from app.models.ticket import Ticket
from app.repositories.ticket_repository import TicketRepository
from app.schemas.analytics import AnalyticsSummary
from app.schemas.integration import InboundEmail, StaleApproval, StaleApprovals
from app.schemas.ticket import TicketCreate
from app.services.event_service import console_url
from app.services.ticket_service import TicketService

MAX_SUBJECT = 200
MAX_DESCRIPTION = 5000


def customer_id_for(email: str) -> str:
    """A stable, pseudonymous customer ID for people who write in by email.
    The same address always maps to the same ID, without putting the address in the ID."""
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12]
    return f"email_{digest}"


def ticket_from_email(email: InboundEmail) -> TicketCreate:
    subject = " ".join(email.subject.split())[:MAX_SUBJECT]  # collapse newlines/tabs
    if len(subject) < 3:
        subject = "(no subject)"
    body = email.body.strip()[:MAX_DESCRIPTION]
    if len(body) < 10:
        body = f"{body} (short email)".strip()
    return TicketCreate(
        customer_id=customer_id_for(str(email.from_email)),
        customer_email=email.from_email,
        subject=subject,
        description=body,
    )


class IntegrationService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TicketRepository(session)
        self.tickets = TicketService(session)

    def intake_email(self, email: InboundEmail) -> tuple[Ticket, bool]:
        """Create a ticket from an email. Returns (ticket, created). Safe to call twice
        with the same message: the second call returns the existing ticket."""
        existing = self.repo.get_by_external_ref(email.message_id)
        if existing is not None:
            return existing, False
        try:
            return self.tickets.create(ticket_from_email(email), external_ref=email.message_id), True
        except IntegrityError:
            # Two deliveries raced past the check above; the unique constraint caught it.
            self.session.rollback()
            ticket = self.repo.get_by_external_ref(email.message_id)
            assert ticket is not None
            return ticket, False

    def stale_approvals(self, older_than_minutes: int, now: datetime | None = None) -> StaleApprovals:
        now = now or datetime.now(UTC)
        cutoff = now - timedelta(minutes=older_than_minutes)
        rows = self.session.scalars(
            select(Ticket)
            .where(Ticket.status == TicketStatus.AWAITING_APPROVAL, Ticket.updated_at <= cutoff)
            .order_by(Ticket.updated_at)
            .limit(50)
        ).all()
        items = [
            StaleApproval(
                ticket_id=t.id,
                subject=t.subject,
                team=t.assigned_team,
                waiting_minutes=int((now - t.updated_at).total_seconds() // 60),
                console_url=console_url(t.id),
            )
            for t in rows
        ]
        return StaleApprovals(
            count=len(items),
            older_than_minutes=older_than_minutes,
            tickets=items,
            text=stale_text(items, older_than_minutes),
        )


def _duration(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def stale_text(items: list[StaleApproval], older_than_minutes: int) -> str:
    if not items:
        return ""
    lines = [f"⏰ {len(items)} AI draft(s) waiting for approval for more than {_duration(older_than_minutes)}:"]
    lines += [
        f"• {i.subject} ({i.team or 'unassigned'}, waiting {_duration(i.waiting_minutes)}) {i.console_url}"
        for i in items[:10]
    ]
    if len(items) > 10:
        lines.append(f"…and {len(items) - 10} more.")
    return "\n".join(lines)


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{round(value * 100)}%"


def digest_text(s: AnalyticsSummary, console: str) -> str:
    period = "last 24 hours" if s.period_days == 1 else f"last {s.period_days} days"
    by_status = s.tickets_by_status
    return "\n".join([
        f"📊 Support summary ({period})",
        f"• Tickets received: {s.tickets_total}",
        f"• Answered automatically by AI: {_pct(s.automation_rate)} of {s.processed_by_ai} processed",
        f"• Escalated to specialists: {by_status.get('escalated', 0)}",
        f"• Waiting for approval now: {by_status.get('awaiting_approval', 0)}",
        f"• Drafts approved without edits: {_pct(s.draft_acceptance_rate)}",
        f"• AI calls: {s.ai_calls} ({_pct(s.ai_failure_rate)} failed), estimated cost ${s.ai_cost_usd:.2f}",
        f"Open the console: {console}",
    ])
