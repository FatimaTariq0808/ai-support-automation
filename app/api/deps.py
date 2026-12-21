"""Shared FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.classification_service import ClassificationService
from app.services.llm_service import LLMClient, get_llm_client
from app.services.ticket_service import TicketService

DbSession = Annotated[Session, Depends(get_db)]


def get_ticket_service(db: DbSession) -> TicketService:
    return TicketService(db)


TicketServiceDep = Annotated[TicketService, Depends(get_ticket_service)]


def get_classification_service(
    db: DbSession, llm: Annotated[LLMClient, Depends(get_llm_client)]
) -> ClassificationService:
    return ClassificationService(db, llm)


ClassificationServiceDep = Annotated[ClassificationService, Depends(get_classification_service)]
