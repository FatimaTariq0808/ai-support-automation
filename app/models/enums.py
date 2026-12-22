"""Ticket enumerations, shared by ORM models and API schemas."""

from enum import StrEnum


class TicketCategory(StrEnum):
    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNT_ACCESS = "account_access"
    REFUND = "refund"
    SUBSCRIPTION = "subscription"
    GENERAL = "general"


class TicketPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TicketStatus(StrEnum):
    NEW = "new"                              # just submitted, not analysed yet
    TRIAGED = "triaged"                      # AI classification done
    AWAITING_APPROVAL = "awaiting_approval"  # AI draft waiting for a human
    ESCALATED = "escalated"                  # handed to a human team
    RESOLVED = "resolved"                    # answer sent
    CLOSED = "closed"                        # final


class SupportTeam(StrEnum):
    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNTS = "accounts"
    GENERAL = "general"


class Sentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"          # sent as drafted
    EDITED = "edited"              # sent after the agent changed it
    REJECTED = "rejected"          # not sent; ticket goes to a human team


class RoutingOutcome(StrEnum):
    AUTO_RESOLVE = "auto_resolve"            # low-risk, grounded: sent automatically
    NEEDS_APPROVAL = "needs_approval"        # draft waits for an agent
    ESCALATE = "escalate"                    # straight to a human team, no AI reply


class UserRole(StrEnum):
    AGENT = "agent"   # works tickets: review, approve, assign
    ADMIN = "admin"   # everything an agent can do + manage the knowledge base
