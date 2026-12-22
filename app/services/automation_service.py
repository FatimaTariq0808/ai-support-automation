"""The end-to-end L1 workflow for one ticket:

    classify -> (escalate early?) -> retrieve + draft -> route -> auto-send | approval | escalate

A fixed, deterministic sequence (not an autonomous agent): every run takes the same
steps, each step is audited, and the AI never decides on its own what happens next.
"""

import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.core.logging import ticket_id_var
from app.models.enums import RoutingOutcome, SupportTeam, TicketStatus
from app.models.ticket import Ticket
from app.schemas.classification import TicketClassification
from app.services import audit_service, outbox_service
from app.services.classification_service import ClassificationService
from app.services.escalation_service import (
    TEAM_BY_CATEGORY,
    RoutingDecision,
    needs_immediate_escalation,
    route,
)
from app.services.event_service import (
    EventPublisher,
    NullEventPublisher,
    publish_for_ticket,
)
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import LLMClient, LLMError, LLMNotConfiguredError
from app.services.response_service import PROMPT_VERSION, DraftResult, ResponseService
from app.services.ticket_service import TicketService

logger = logging.getLogger(__name__)


class AutomationService:
    def __init__(
        self,
        session: Session,
        llm: LLMClient,
        knowledge: KnowledgeService,
        events: EventPublisher | None = None,
    ) -> None:
        self.session = session
        self.events = events or NullEventPublisher()
        self.tickets = TicketService(session)
        self.classifier = ClassificationService(session, llm)
        self.responder = ResponseService(knowledge, llm)

    def process(self, ticket_id: uuid.UUID) -> Ticket:
        token = ticket_id_var.set(str(ticket_id))  # links logs + AI usage to this ticket
        try:
            ticket = self._process(ticket_id)
            # After the commit: alert people (via n8n) if the ticket now needs them.
            publish_for_ticket(self.events, ticket)
            return ticket
        finally:
            ticket_id_var.reset(token)

    def _process(self, ticket_id: uuid.UUID) -> Ticket:
        ticket = self.tickets.get(ticket_id)
        if ticket.status != TicketStatus.NEW:
            raise ConflictError(f"Only new tickets can be processed (status is '{ticket.status}')")

        try:
            ticket = self.classifier.classify(ticket.id)
            assert ticket.ai_classification is not None
            classification = TicketClassification.model_validate(ticket.ai_classification["result"])

            early = needs_immediate_escalation(classification)
            if early:
                team = TEAM_BY_CATEGORY[classification.category]
                decision = RoutingDecision(RoutingOutcome.ESCALATE, team, early)
                return self._apply(ticket, decision, draft=None)

            draft = self.responder.draft(ticket)
            return self._apply(ticket, route(classification, draft), draft=draft)

        except LLMNotConfiguredError:
            raise  # an operator must fix configuration: surface it as an error
        except LLMError as exc:
            # Fallback: the AI is down, but the customer must not be stuck. A human picks it up.
            self.session.rollback()
            return self._fallback_to_human(ticket.id, reason=type(exc).__name__)

    def _apply(self, ticket: Ticket, decision: RoutingDecision, draft: DraftResult | None) -> Ticket:
        ticket.assigned_team = decision.team
        meta: dict[str, Any] = {
            "routing": {"outcome": decision.outcome, "team": decision.team, "reasons": decision.reasons}
        }
        if draft is not None:
            ticket.ai_response = draft.reply
            meta |= {
                "prompt_version": PROMPT_VERSION,
                "fully_answered": draft.fully_answered,
                "safety_flags": draft.safety_flags,
                "sources": [
                    {"chunk_id": str(s.chunk_id), "source": s.source, "score": s.score}
                    for s in draft.sources
                ],
                "model": draft.usage.model if draft.usage else None,
                "input_tokens": draft.usage.input_tokens if draft.usage else 0,
                "output_tokens": draft.usage.output_tokens if draft.usage else 0,
            }
            audit_service.record(
                self.session, ticket_id=ticket.id, actor=audit_service.AI, action="reply_drafted",
                details={"sources": len(draft.sources), "safety_flags": draft.safety_flags},
            )
        ticket.ai_response_meta = meta
        audit_service.record(
            self.session, ticket_id=ticket.id, actor=audit_service.SYSTEM, action="routed",
            details=meta["routing"],
        )

        if decision.outcome == RoutingOutcome.AUTO_RESOLVE and draft is not None:
            outbox_service.send_reply(self.session, ticket, draft.reply, sent_by="ai:auto")
            self.tickets.change_status(ticket, TicketStatus.RESOLVED, actor=audit_service.SYSTEM,
                                       reason="auto_resolved")
        elif decision.outcome == RoutingOutcome.NEEDS_APPROVAL:
            self.tickets.change_status(ticket, TicketStatus.AWAITING_APPROVAL,
                                       actor=audit_service.SYSTEM, reason="approval_required")
        else:
            self.tickets.change_status(ticket, TicketStatus.ESCALATED, actor=audit_service.SYSTEM,
                                       reason=", ".join(decision.reasons))

        self.session.commit()
        self.session.refresh(ticket)
        logger.info("ticket_routed ticket_id=%s outcome=%s", ticket.id, decision.outcome)
        return ticket

    def _fallback_to_human(self, ticket_id: uuid.UUID, reason: str) -> Ticket:
        ticket = self.tickets.get(ticket_id)
        audit_service.record(
            self.session, ticket_id=ticket.id, actor=audit_service.SYSTEM, action="ai_failed",
            details={"error": reason},
        )
        if ticket.assigned_team is None:
            ticket.assigned_team = SupportTeam.GENERAL
        if ticket.status in (TicketStatus.NEW, TicketStatus.TRIAGED):
            self.tickets.change_status(ticket, TicketStatus.ESCALATED, actor=audit_service.SYSTEM,
                                       reason="ai_unavailable")
        self.session.commit()
        self.session.refresh(ticket)
        logger.warning("ticket_ai_fallback ticket_id=%s error=%s", ticket.id, reason)
        return ticket

