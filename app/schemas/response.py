"""Structured output for AI-drafted customer replies."""

from pydantic import BaseModel, ConfigDict, Field


class DraftReplyLLM(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str = Field(max_length=3000, description="The email reply to the customer.")
    fully_answered: bool = Field(
        description="True only if the documents fully answer the customer's issue."
    )
    cited_chunk_ids: list[str] = Field(description="IDs of the documents used for the reply.")
