"""Schemas for human approval, audit trail and simulated outbox."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models.enums import ApprovalDecision

AgentId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: AgentId  # replaced by the authenticated user in Phase 8
    edited_response: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=5000)]
        | None
    ) = None


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: AgentId
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class ApprovalRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    agent_id: str
    decision: ApprovalDecision
    ai_draft: str
    final_response: str | None
    reason: str | None
    created_at: datetime


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID | None
    actor: str
    action: str
    details: dict[str, Any]
    created_at: datetime


class OutboundMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    to_email: str
    subject: str
    body: str
    sent_by: str
    created_at: datetime
