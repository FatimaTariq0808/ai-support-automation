"""LIVE test against the real OpenAI API. Skipped by default because it costs money
and depends on the network. Run it explicitly:

    RUN_LIVE_LLM_TESTS=1 python -m pytest -m live -v -s
"""

import os

import pytest

from app.core.config import get_settings
from app.models.enums import TicketCategory
from app.models.ticket import Ticket
from app.schemas.classification import TicketClassification
from app.services.classification_service import INSTRUCTIONS, build_ticket_input
from app.services.llm_service import get_llm_client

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
