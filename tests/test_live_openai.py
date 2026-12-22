"""LIVE test against the real OpenAI API. Skipped by default because it costs money
and depends on the network. Run it explicitly:

    RUN_LIVE_LLM_TESTS=1 python -m pytest -m live -v -s
"""

import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import TicketCategory
from app.models.ticket import Ticket
from app.schemas.classification import TicketClassification
from app.schemas.knowledge import DocumentCreate
from app.services.classification_service import INSTRUCTIONS, build_ticket_input
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import get_embedding_client, get_llm_client
from app.services.retrieval_service import RetrievalService

KB = Path(__file__).resolve().parent.parent / "knowledge_base"

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("RUN_LIVE_LLM_TESTS") != "1" or get_settings().openai_api_key is None,
        reason="set RUN_LIVE_LLM_TESTS=1 and OPENAI_API_KEY to run live LLM tests",
    ),
]


def test_real_model_classifies_a_refund_request() -> None:
    ticket = Ticket(
        subject="Please refund my annual plan",
        description=(
            "I bought the annual Pro plan yesterday by mistake (order NB-77812, 119 EUR). "
            "I want my money back, I only needed the monthly plan."
        ),
    )

    result = get_llm_client().parse(
        instructions=INSTRUCTIONS, input_text=build_ticket_input(ticket), schema=TicketClassification
    )

    print("\n", result.data.model_dump_json(indent=2), "\n", result.usage)
    assert result.data.category == TicketCategory.REFUND
    assert result.data.extracted.order_id == "NB-77812"
    assert result.usage.input_tokens > 0


@pytest.fixture
def live_knowledge(db_session: Session) -> KnowledgeService:
    """Real embeddings of two fictional articles, stored in the (rolled back) test DB."""
    service = KnowledgeService(db_session, get_embedding_client())
    for name in ["refund_policy.md", "subscription_plans.md"]:
        text = (KB / name).read_text()
        service.ingest(DocumentCreate(title=text.splitlines()[0][2:], content=text, source=name))
    return service


def test_real_rag_answers_from_documents(live_knowledge: KnowledgeService) -> None:
    answer = RetrievalService(live_knowledge, get_llm_client()).answer(
        "I bought the annual Pro plan 3 days ago by mistake. Can I get my money back?"
    )

    print("\n", answer.model_dump_json(indent=2))
    assert answer.answerable is True
    assert "refund_policy.md" in {s.source for s in answer.sources}
    assert "14" in answer.answer


def test_real_rag_admits_when_information_is_missing(live_knowledge: KnowledgeService) -> None:
    answer = RetrievalService(live_knowledge, get_llm_client()).answer(
        "Do you offer a discount for students?"
    )

    print("\n", answer.model_dump_json(indent=2))
    assert answer.answerable is False
