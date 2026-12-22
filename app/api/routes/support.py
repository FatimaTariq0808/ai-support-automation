"""Public, customer-facing endpoints used by the help-center page.

Separate from the agent API on purpose: customers get a minimal view, submissions are
rate-limited, and the AI workflow runs in the background so the customer gets an
instant confirmation instead of waiting for several AI calls.
"""

import logging
import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from pydantic import EmailStr

from app.api.deps import TicketServiceDep
from app.core.config import get_settings
from app.core.exceptions import TicketNotFoundError
from app.core.rate_limit import limit_ticket_submissions
from app.db.session import SessionLocal
from app.models.enums import TicketStatus
from app.schemas.support import PublicReply, PublicTicket
from app.schemas.ticket import TicketCreate
from app.services.approval_service import ApprovalService
from app.services.automation_service import AutomationService
from app.services.event_service import get_event_publisher
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import LLMError, get_embedding_client, get_llm_client
from app.services.usage_service import (
    TrackingEmbeddingClient,
    TrackingLLMClient,
    UsageRecorder,
)

router = APIRouter(prefix="/support", tags=["customer support (public)"])
logger = logging.getLogger(__name__)

CUSTOMER_STATUS = {
    TicketStatus.NEW: "Received",
    TicketStatus.TRIAGED: "In review",
    TicketStatus.AWAITING_APPROVAL: "In review",
    TicketStatus.ESCALATED: "With a specialist",
    TicketStatus.RESOLVED: "Answered",
    TicketStatus.CLOSED: "Closed",
}


TicketProcessor = Callable[[uuid.UUID], None]


def process_in_background(ticket_id: uuid.UUID) -> None:
    """Runs AFTER the response is sent, so it opens its own DB session and AI clients.

    Never raises: if the AI is unavailable or not configured, the ticket simply stays
    "new" and shows up in the agents' queue like any manual ticket.
    """
    session = SessionLocal()
    try:
        settings = get_settings()
        recorder = UsageRecorder(session.get_bind())
        llm = TrackingLLMClient(get_llm_client(), recorder, settings.openai_model)
        embedder = TrackingEmbeddingClient(
            get_embedding_client(), recorder, settings.openai_embedding_model
        )
        AutomationService(
            session, llm, KnowledgeService(session, embedder), get_event_publisher()
        ).process(ticket_id)
    except LLMError as exc:
        logger.warning(
            "background_processing_skipped",
            extra={"ticket_id": str(ticket_id), "reason": type(exc).__name__},
        )
    except Exception:
        logger.exception("background_processing_failed", extra={"ticket_id": str(ticket_id)})
    finally:
        session.close()


def get_ticket_processor() -> TicketProcessor:
    """A dependency so tests can swap in a processor that uses fake AI."""
    return process_in_background


@router.post(
    "/tickets",
    response_model=PublicTicket,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_ticket_submissions)],
)
def submit_ticket(
    payload: TicketCreate,
    background: BackgroundTasks,
    service: TicketServiceDep,
    processor: Annotated[TicketProcessor, Depends(get_ticket_processor)],
) -> PublicTicket:
    """Submit a ticket. AI triage starts in the background after the response is sent."""
    ticket = service.create(payload)
    background.add_task(processor, ticket.id)
    return PublicTicket(
        id=ticket.id, subject=ticket.subject, status=CUSTOMER_STATUS[ticket.status],
        created_at=ticket.created_at, replies=[],
    )


@router.get("/tickets/{ticket_id}", response_model=PublicTicket)
def ticket_status(
    ticket_id: uuid.UUID,
    email: Annotated[EmailStr, Query(description="The email used when submitting")],
    service: TicketServiceDep,
) -> PublicTicket:
    """Check a ticket's status. Requires the ticket number AND the matching email, and
    answers 404 for both 'unknown' and 'wrong email' so nothing can be probed."""
    try:
        ticket = service.get(ticket_id)
    except TicketNotFoundError:
        ticket = None
    if ticket is None or ticket.customer_email.lower() != email.lower():
        raise TicketNotFoundError(ticket_id)
    messages = ApprovalService(service.session).messages(ticket_id)
    return PublicTicket(
        id=ticket.id,
        subject=ticket.subject,
        status=CUSTOMER_STATUS[ticket.status],
        created_at=ticket.created_at,
        replies=[PublicReply(body=m.body, sent_at=m.created_at) for m in messages],
    )
