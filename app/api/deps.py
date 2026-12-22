"""Shared FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.approval_service import ApprovalService
from app.services.automation_service import AutomationService
from app.services.classification_service import ClassificationService
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import (
    EmbeddingClient,
    LLMClient,
    get_embedding_client,
    get_llm_client,
)
from app.services.retrieval_service import RetrievalService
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


def get_knowledge_service(
    db: DbSession, embedder: Annotated[EmbeddingClient, Depends(get_embedding_client)]
) -> KnowledgeService:
    return KnowledgeService(db, embedder)


KnowledgeServiceDep = Annotated[KnowledgeService, Depends(get_knowledge_service)]


def get_retrieval_service(
    knowledge: KnowledgeServiceDep, llm: Annotated[LLMClient, Depends(get_llm_client)]
) -> RetrievalService:
    return RetrievalService(knowledge, llm)


RetrievalServiceDep = Annotated[RetrievalService, Depends(get_retrieval_service)]


def get_automation_service(
    db: DbSession,
    knowledge: KnowledgeServiceDep,
    llm: Annotated[LLMClient, Depends(get_llm_client)],
) -> AutomationService:
    return AutomationService(db, llm, knowledge)


AutomationServiceDep = Annotated[AutomationService, Depends(get_automation_service)]


def get_approval_service(db: DbSession) -> ApprovalService:
    return ApprovalService(db)


ApprovalServiceDep = Annotated[ApprovalService, Depends(get_approval_service)]
