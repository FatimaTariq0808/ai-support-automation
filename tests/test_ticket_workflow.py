"""Pure unit tests for the status workflow rules (no database, no HTTP)."""

from app.models.enums import TicketStatus
from app.services.ticket_service import ALLOWED_TRANSITIONS


def test_every_status_has_transition_rules() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(TicketStatus)


def test_closed_is_final() -> None:
    assert ALLOWED_TRANSITIONS[TicketStatus.CLOSED] == set()


def test_new_tickets_cannot_skip_to_resolved() -> None:
    """A ticket must be triaged (or escalated) before anyone can resolve it."""
    assert TicketStatus.RESOLVED not in ALLOWED_TRANSITIONS[TicketStatus.NEW]
