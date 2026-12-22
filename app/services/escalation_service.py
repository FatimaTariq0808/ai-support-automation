"""Routing: decides, with plain deterministic rules, what happens to a ticket.

The AI provides signals (category, priority, confidence, a grounded draft); this module
makes the decision. Every rule that blocks automation is recorded as a reason.
"""

from dataclasses import dataclass

from app.core.config import get_settings
from app.models.enums import (
    RoutingOutcome,
    Sentiment,
    SupportTeam,
    TicketCategory,
    TicketPriority,
)
from app.schemas.classification import TicketClassification
from app.services.response_service import DraftResult

TEAM_BY_CATEGORY: dict[TicketCategory, SupportTeam] = {
    TicketCategory.BILLING: SupportTeam.BILLING,
    TicketCategory.REFUND: SupportTeam.BILLING,
    TicketCategory.SUBSCRIPTION: SupportTeam.BILLING,
    TicketCategory.TECHNICAL: SupportTeam.TECHNICAL,
    TicketCategory.ACCOUNT_ACCESS: SupportTeam.ACCOUNTS,
    TicketCategory.GENERAL: SupportTeam.GENERAL,
}


@dataclass(frozen=True)
class RoutingDecision:
    outcome: RoutingOutcome
    team: SupportTeam
    reasons: list[str]


def needs_immediate_escalation(c: TicketClassification) -> list[str]:
    """Cases where we don't even draft a reply: a human must look first."""
    reasons = []
    if c.priority == TicketPriority.CRITICAL:
        reasons.append("critical_priority")
    if c.injection_suspected:
        reasons.append("prompt_injection_suspected")
    return reasons


def route(c: TicketClassification, draft: DraftResult | None) -> RoutingDecision:
    team = TEAM_BY_CATEGORY[c.category]

    escalate = needs_immediate_escalation(c) or _draft_problems(draft)
    if escalate:
        return RoutingDecision(RoutingOutcome.ESCALATE, team, escalate)

    blockers = _automation_blockers(c, draft)
    if blockers:
        return RoutingDecision(RoutingOutcome.NEEDS_APPROVAL, team, blockers)
    return RoutingDecision(RoutingOutcome.AUTO_RESOLVE, team, ["all_auto_resolve_rules_passed"])


def _draft_problems(draft: DraftResult | None) -> list[str]:
    if draft is None:
        return ["no_draft"]
    problems = []
    if not draft.grounded:
        problems.append("draft_not_grounded_in_knowledge_base")
    if "unsafe_promise" in draft.safety_flags:
        problems.append("draft_contains_unsafe_promise")
    return problems


def _automation_blockers(c: TicketClassification, draft: DraftResult | None) -> list[str]:
    settings = get_settings()
    blockers = []
    if not settings.auto_resolve_enabled:
        blockers.append("auto_resolve_disabled")
    if c.category not in settings.auto_resolve_categories:
        blockers.append(f"category_{c.category}_requires_approval")
    if c.requires_human:
        blockers.append("classification_requires_human")
    if not c.can_automate:
        blockers.append("classification_not_automatable")
    if c.priority not in (TicketPriority.LOW, TicketPriority.MEDIUM):
        blockers.append(f"priority_{c.priority}")
    if c.sentiment == Sentiment.NEGATIVE:
        blockers.append("negative_sentiment")
    if draft is not None and not draft.fully_answered:
        blockers.append("draft_not_fully_answered")
    if draft is not None and draft.safety_flags:
        blockers.extend(f"flag_{f}" for f in draft.safety_flags)
    return blockers
