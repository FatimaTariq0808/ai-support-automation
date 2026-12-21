"""Domain exceptions. Services raise these; app/main.py maps them to HTTP responses,
so business code never imports FastAPI."""


class DomainError(Exception):
    """Base class for expected business errors."""


class NotFoundError(DomainError):
    """Mapped to HTTP 404."""


class ConflictError(DomainError):
    """The request is valid but conflicts with the current state. Mapped to HTTP 409."""


class TicketNotFoundError(NotFoundError):
    def __init__(self, ticket_id: object) -> None:
        super().__init__(f"Ticket {ticket_id} not found")


class InvalidStatusTransitionError(ConflictError):
    def __init__(self, current: str, requested: str) -> None:
        super().__init__(f"Cannot change status from '{current}' to '{requested}'")


class TicketClosedError(ConflictError):
    def __init__(self, ticket_id: object) -> None:
        super().__init__(f"Ticket {ticket_id} is closed and cannot be changed")
