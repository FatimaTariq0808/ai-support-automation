"""Import every model here so Alembic's autogenerate sees all tables."""

from app.models.audit import ApprovalRecord, AuditEvent, OutboundMessage
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.ticket import Ticket
from app.models.usage import LLMUsageRecord
from app.models.user import User

__all__ = [
    "ApprovalRecord",
    "AuditEvent",
    "KnowledgeChunk",
    "KnowledgeDocument",
    "LLMUsageRecord",
    "OutboundMessage",
    "Ticket",
    "User",
]
