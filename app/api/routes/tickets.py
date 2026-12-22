"""Ticket HTTP endpoints. Thin: parse input, call the service, shape the output."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    ApprovalServiceDep,
    AutomationServiceDep,
    ClassificationServiceDep,
    DbSession,
    TicketServiceDep,
)
from app.core.auth import CurrentUser, get_current_user
from app.core.rate_limit import limit_ticket_submissions
from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.schemas.approval import ApprovalRecordRead, AuditEventRead, OutboundMessageRead
from app.schemas.ticket import (
    TicketAssignment,
    TicketCreate,
    TicketList,
    TicketRead,
    TicketStatusUpdate,
)
from app.services import audit_service
from app.services.audit_service import agent_actor

# Staff only: every route needs a signed-in user (agent or admin).
router = APIRouter(prefix="/tickets", tags=["tickets"], dependencies=[Depends(get_current_user)])


@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_ticket_submissions)],
)
def create_ticket(payload: TicketCreate, service: TicketServiceDep) -> TicketRead:
    """Submit a new support ticket."""
    return TicketRead.model_validate(service.create(payload))


@router.get("", response_model=TicketList)
def list_tickets(
    service: TicketServiceDep,
    status_filter: Annotated[TicketStatus | None, Query(alias="status")] = None,
    category: TicketCategory | None = None,
    priority: TicketPriority | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Search subject/text/customer")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketList:
    """List tickets, newest first, with optional filters and pagination."""
    items, total = service.tickets.list(
        status=status_filter,
        category=category,
        priority=priority,
        search=q.strip() if q else None,
        limit=limit,
        offset=offset,
    )
    return TicketList(
        items=[TicketRead.model_validate(t) for t in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{ticket_id}", response_model=TicketRead)
def get_ticket(ticket_id: uuid.UUID, service: TicketServiceDep) -> TicketRead:
    return TicketRead.model_validate(service.get(ticket_id))


@router.patch("/{ticket_id}/status", response_model=TicketRead)
def update_ticket_status(
    ticket_id: uuid.UUID, payload: TicketStatusUpdate, service: TicketServiceDep, user: CurrentUser
) -> TicketRead:
    """Move a ticket through its workflow. Invalid transitions return 409."""
    actor = agent_actor(user.username)
    return TicketRead.model_validate(service.update_status(ticket_id, payload.status, actor=actor))


@router.patch("/{ticket_id}/assignment", response_model=TicketRead)
def assign_ticket(
    ticket_id: uuid.UUID, payload: TicketAssignment, service: TicketServiceDep, user: CurrentUser
) -> TicketRead:
    """Assign a ticket to a support team and, optionally, an individual agent."""
    actor = agent_actor(user.username)
    return TicketRead.model_validate(service.assign(ticket_id, payload, actor=actor))


@router.post("/{ticket_id}/classify", response_model=TicketRead)
def classify_ticket(ticket_id: uuid.UUID, service: ClassificationServiceDep) -> TicketRead:
    """Run AI classification (category, priority, sentiment, automation/escalation flags,
    extracted facts). Business guardrails are applied on top of the model's answer.
    Returns 503 if the AI service is unavailable; the ticket is then left unchanged."""
    return TicketRead.model_validate(service.classify(ticket_id))


@router.post("/{ticket_id}/process", response_model=TicketRead)
def process_ticket(ticket_id: uuid.UUID, service: AutomationServiceDep) -> TicketRead:
    """Run the full L1 workflow: classify, retrieve knowledge, draft a reply and route
    the ticket (auto-resolve only low-risk cases, otherwise approval or escalation).
    If the AI is unavailable, the ticket is escalated to a human instead."""
    return TicketRead.model_validate(service.process(ticket_id))


@router.get("/{ticket_id}/audit", response_model=list[AuditEventRead])
def ticket_audit_trail(
    ticket_id: uuid.UUID, db: DbSession, service: TicketServiceDep
) -> list[AuditEventRead]:
    service.get(ticket_id)  # 404 if unknown
    return [AuditEventRead.model_validate(e) for e in audit_service.list_for_ticket(db, ticket_id)]


@router.get("/{ticket_id}/approvals", response_model=list[ApprovalRecordRead])
def ticket_approvals(ticket_id: uuid.UUID, service: ApprovalServiceDep) -> list[ApprovalRecordRead]:
    return [ApprovalRecordRead.model_validate(a) for a in service.history(ticket_id)]


@router.get("/{ticket_id}/messages", response_model=list[OutboundMessageRead])
def ticket_messages(ticket_id: uuid.UUID, service: ApprovalServiceDep) -> list[OutboundMessageRead]:
    """Replies 'sent' to the customer. SIMULATED: stored here, never actually emailed."""
    return [OutboundMessageRead.model_validate(m) for m in service.messages(ticket_id)]
