"""Import every model here so Alembic's autogenerate sees all tables."""

from app.models.ticket import Ticket

__all__ = ["Ticket"]
