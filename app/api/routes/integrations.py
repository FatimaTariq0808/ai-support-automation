"""Endpoints for trusted automation tools (n8n). Every route requires X-API-Key."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status

from app.api.deps import DbSession
from app.api.routes.support import TicketProcessor, get_ticket_processor
from app.core.config import get_settings
from app.core.security import require_integration_key
from app.schemas.integration import Digest, InboundEmail, IntakeResult, StaleApprovals
from app.services.analytics_service import AnalyticsService
from app.services.integration_service import IntegrationService, digest_text

router = APIRouter(
    prefix="/integrations",
    tags=["integrations (n8n)"],
    dependencies=[Depends(require_integration_key)],
)


@router.post("/email", response_model=IntakeResult, status_code=status.HTTP_201_CREATED)
def intake_email(
    email: InboundEmail,
    db: DbSession,
    background: BackgroundTasks,
    response: Response,
    processor: Annotated[TicketProcessor, Depends(get_ticket_processor)],
) -> IntakeResult:
    """Turn a customer email into a ticket and start AI triage in the background.
    Idempotent: re-sending the same Message-ID returns the existing ticket (200)."""
    ticket, created = IntegrationService(db).intake_email(email)
    if created:
        background.add_task(processor, ticket.id)
    else:
        response.status_code = status.HTTP_200_OK
    return IntakeResult(ticket_id=ticket.id, created=created, status=ticket.status)


@router.get("/approvals/stale", response_model=StaleApprovals)
def stale_approvals(
    db: DbSession,
    older_than_minutes: Annotated[int, Query(ge=5, le=10_080)] = 60,
) -> StaleApprovals:
    """AI drafts that have waited too long for a human: for reminder workflows."""
    return IntegrationService(db).stale_approvals(older_than_minutes)


@router.get("/digest", response_model=Digest)
def digest(db: DbSession, days: Annotated[int, Query(ge=1, le=90)] = 1) -> Digest:
    """Key numbers plus a ready-to-post text, for a daily summary workflow."""
    summary = AnalyticsService(db).summary(days)
    console = f"{get_settings().public_base_url.rstrip('/')}/ui/"
    return Digest(text=digest_text(summary, console), summary=summary)
