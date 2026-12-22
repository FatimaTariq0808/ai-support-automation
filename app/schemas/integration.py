"""Payloads exchanged with trusted integrations (n8n)."""

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.analytics import AnalyticsSummary


class InboundEmail(BaseModel):
    """A customer email, as n8n's email trigger delivers it."""

    model_config = ConfigDict(extra="ignore")  # email triggers send many extra fields

    message_id: str = Field(min_length=1, max_length=255, description="Email Message-ID header")
    from_email: EmailStr
    subject: str = Field(default="", max_length=1000)
    body: str = Field(max_length=50_000)


class IntakeResult(BaseModel):
    ticket_id: uuid.UUID
    created: bool  # False = this email was already turned into a ticket (duplicate delivery)
    status: str


class StaleApproval(BaseModel):
    ticket_id: uuid.UUID
    subject: str
    team: str | None
    waiting_minutes: int
    console_url: str


class StaleApprovals(BaseModel):
    count: int
    older_than_minutes: int
    tickets: list[StaleApproval]
    text: str  # ready-to-post message, empty when count is 0


class Digest(BaseModel):
    text: str
    summary: AnalyticsSummary
