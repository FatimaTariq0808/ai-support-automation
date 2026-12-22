"""Human approval queue for AI-drafted replies."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import ApprovalServiceDep
from app.schemas.approval import ApproveRequest, RejectRequest
from app.schemas.ticket import TicketRead

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("/pending", response_model=list[TicketRead])
def pending_approvals(
    service: ApprovalServiceDep, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[TicketRead]:
    """Tickets whose AI draft is waiting for an agent, oldest first."""
    return [TicketRead.model_validate(t) for t in service.pending(limit)]


@router.post("/{ticket_id}/approve", response_model=TicketRead)
def approve(ticket_id: uuid.UUID, payload: ApproveRequest, service: ApprovalServiceDep) -> TicketRead:
    """Send the AI draft (optionally edited by the agent) and resolve the ticket."""
    return TicketRead.model_validate(
        service.approve(ticket_id, payload.agent_id, payload.edited_response)
    )


@router.post("/{ticket_id}/reject", response_model=TicketRead)
def reject(ticket_id: uuid.UUID, payload: RejectRequest, service: ApprovalServiceDep) -> TicketRead:
    """Discard the AI draft; the ticket stays with a human team."""
    return TicketRead.model_validate(service.reject(ticket_id, payload.agent_id, payload.reason))
