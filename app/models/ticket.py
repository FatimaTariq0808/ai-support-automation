"""Ticket ORM model (the `tickets` table)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, Enum, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import SupportTeam, TicketCategory, TicketPriority, TicketStatus


def _str_enum(enum_cls: type) -> Enum:
    """Store enums as VARCHAR + CHECK constraint instead of a native Postgres ENUM type,
    so adding a value later is a simple migration."""
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_email: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)

    category: Mapped[TicketCategory | None] = mapped_column(_str_enum(TicketCategory))
    priority: Mapped[TicketPriority | None] = mapped_column(_str_enum(TicketPriority))
    status: Mapped[TicketStatus] = mapped_column(
        _str_enum(TicketStatus), default=TicketStatus.NEW, index=True
    )

    # Raw, validated AI output (filled in Phase 3) and the suggested reply (Phase 5).
    ai_classification: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ai_response: Mapped[str | None] = mapped_column(Text)

    assigned_team: Mapped[SupportTeam | None] = mapped_column(_str_enum(SupportTeam))
    assigned_agent: Mapped[str | None] = mapped_column(String(64))

    # Timestamps are set in Python (unique per row, even inside one transaction, where
    # Postgres now() returns the same value); the server default covers raw SQL inserts.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )
