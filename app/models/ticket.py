"""Ticket ORM model (the `tickets` table)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import SupportTeam, TicketCategory, TicketPriority, TicketStatus
from app.models.types import str_enum, utcnow


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_email: Mapped[str] = mapped_column(String(320))
    # ID from the source system (e.g. an email's Message-ID). Unique, so a message that is
    # delivered twice creates only one ticket (idempotency).
    external_ref: Mapped[str | None] = mapped_column(String(255), unique=True, default=None)
    subject: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)

    category: Mapped[TicketCategory | None] = mapped_column(str_enum(TicketCategory))
    priority: Mapped[TicketPriority | None] = mapped_column(str_enum(TicketPriority))
    status: Mapped[TicketStatus] = mapped_column(
        str_enum(TicketStatus), default=TicketStatus.NEW, index=True
    )

    # Raw, validated AI output (filled in Phase 3) and the suggested reply (Phase 5).
    ai_classification: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ai_response: Mapped[str | None] = mapped_column(Text)
    # Draft metadata: sources used, safety flags, routing decision, model and tokens.
    ai_response_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    assigned_team: Mapped[SupportTeam | None] = mapped_column(str_enum(SupportTeam))
    assigned_agent: Mapped[str | None] = mapped_column(String(64))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
