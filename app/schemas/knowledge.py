"""API and LLM schemas for the knowledge base and RAG answers."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import TicketCategory

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=100_000)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    content: Content
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    category: TicketCategory | None = None


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    source: str
    category: TicketCategory | None
    embedding_model: str
    created_at: datetime
    chunk_count: int


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Question
    top_k: int = Field(default=4, ge=1, le=10)


class RetrievedChunk(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    source: str
    content: str
    score: float = Field(description="Cosine similarity, 1 = identical meaning.")


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question


class GroundedAnswerLLM(BaseModel):
    """Structured output the LLM must return when answering from documents."""

    model_config = ConfigDict(extra="forbid")

    answerable: bool = Field(
        description="True only if the provided documents contain the information needed."
    )
    answer: str = Field(max_length=2000, description="Answer based only on the documents.")
    cited_chunk_ids: list[str] = Field(description="IDs of the document chunks actually used.")


class GroundedAnswer(BaseModel):
    answerable: bool
    answer: str
    sources: list[RetrievedChunk]
    model: str | None = None
