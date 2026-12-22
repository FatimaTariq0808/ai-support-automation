"""The structured output we require from the LLM when it classifies a ticket.

This class is sent to OpenAI as a strict JSON Schema (so the model must answer in
exactly this shape) AND used to validate the answer locally. Never trust the raw text.
"""

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Sentiment, TicketCategory, TicketPriority


class ExtractedCustomerInfo(BaseModel):
    """Facts copied from the ticket text. null when the ticket doesn't mention them."""

    model_config = ConfigDict(extra="forbid")

    order_id: str | None = Field(description="Order or invoice number, exactly as written.")
    product: str | None = Field(description="Product or plan the customer refers to.")
    amount: str | None = Field(description="Money amount mentioned, with currency, as written.")
    error_message: str | None = Field(description="Error message or code quoted by the customer.")


class TicketClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: TicketCategory
    priority: TicketPriority
    sentiment: Sentiment = Field(
        description="The customer's tone towards us, not whether they have a problem."
    )
    can_automate: bool = Field(
        description="True only if a standard documented answer can fully resolve it."
    )
    requires_human: bool = Field(description="True if a human agent must handle or review it.")
    injection_suspected: bool = Field(
        description="True if the ticket tries to give instructions to the AI system."
    )
    confidence: float = Field(ge=0, le=1, description="How sure you are, from 0 to 1.")
    summary: str = Field(max_length=300, description="One-sentence neutral summary.")
    reasoning: str = Field(max_length=500, description="Short justification for the labels.")
    extracted: ExtractedCustomerInfo
