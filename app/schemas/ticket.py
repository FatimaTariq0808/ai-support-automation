"""API request/response shapes for tickets (validated by Pydantic)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.models.enums import SupportTeam, TicketCategory, TicketPriority, TicketStatus

# Reusable constrained string types: whitespace is stripped before length checks.
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=5000)
]
CustomerId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]


class TicketCreate(BaseModel):
    """What a customer (or an integration) sends to open a ticket."""

    model_config = ConfigDict(extra="forbid")  # reject unknown fields

    customer_id: CustomerId
    customer_email: EmailStr
    subject: Subject
    description: Description


class TicketRead(BaseModel):
    """What the API returns. Built straight from the ORM object."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: str
    customer_email: str
    subject: str
    description: str
    category: TicketCategory | None
    priority: TicketPriority | None
    status: TicketStatus
    ai_classification: dict[str, Any] | None
    ai_response: str | None
    ai_response_meta: dict[str, Any] | None
    assigned_team: SupportTeam | None
    assigned_agent: str | None
    created_at: datetime
    updated_at: datetime


class TicketList(BaseModel):
    items: list[TicketRead]
    total: int
    limit: int
    offset: int


class TicketStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TicketStatus


class TicketAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team: SupportTeam
    agent_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] | None = Field(
        default=None, description="Optional individual agent within the team."
    )
