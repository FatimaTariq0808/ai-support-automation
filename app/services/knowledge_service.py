"""Knowledge base: ingestion (chunk + embed + store) and similarity search."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.schemas.knowledge import DocumentCreate, RetrievedChunk
from app.services.chunking import chunk_text
from app.services.llm_service import EmbeddingClient


class DocumentNotFoundError(NotFoundError):
    def __init__(self, document_id: object) -> None:
        super().__init__(f"Document {document_id} not found")


class KnowledgeService:
    def __init__(self, session: Session, embedder: EmbeddingClient) -> None:
        self.session = session
        self.embedder = embedder

    def ingest(self, data: DocumentCreate) -> KnowledgeDocument:
        """Chunk and embed a document. A document with the same `source` is replaced,
        so re-running the seed script doesn't create duplicates."""
        chunks = chunk_text(data.title, data.content)
        # Embed first: if the API fails, nothing in the database has changed yet.
        embedded = self.embedder.embed(chunks)

        existing = self.session.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.source == data.source)
        )
        if existing is not None:
            self.session.delete(existing)
            self.session.flush()

        document = KnowledgeDocument(
            title=data.title,
            source=data.source,
            category=data.category,
            content=data.content,
            embedding_model=embedded.model,
            chunks=[
                KnowledgeChunk(chunk_index=i, content=text, embedding=vector)
                for i, (text, vector) in enumerate(zip(chunks, embedded.vectors, strict=True))
            ],
        )
        self.session.add(document)
        self.session.commit()
        self.session.refresh(document)
        return document

    def list_documents(self) -> list[KnowledgeDocument]:
        return list(
            self.session.scalars(
                select(KnowledgeDocument)
                .options(selectinload(KnowledgeDocument.chunks))
                .order_by(KnowledgeDocument.title)
            )
        )

    def get_document(self, document_id: uuid.UUID) -> KnowledgeDocument:
        document = self.session.get(KnowledgeDocument, document_id)
        if document is None:
            raise DocumentNotFoundError(document_id)
        return document

    def delete_document(self, document_id: uuid.UUID) -> None:
        self.session.delete(self.get_document(document_id))
        self.session.commit()

    def search(
        self, query: str, *, top_k: int | None = None, min_score: float | None = None
    ) -> list[RetrievedChunk]:
        """Return the chunks whose meaning is closest to the query.

        Cosine distance (pgvector `<=>`) is 0 for identical direction and 2 for
        opposite; we report similarity = 1 - distance. Weak matches below
        `min_score` are dropped: better no context than misleading context.
        """
        settings = get_settings()
        top_k = top_k or settings.retrieval_top_k
        min_score = settings.retrieval_min_score if min_score is None else min_score

        query_vector = self.embedder.embed([query]).vectors[0]
        distance = KnowledgeChunk.embedding.cosine_distance(query_vector).label("distance")
        rows = self.session.execute(
            select(KnowledgeChunk, KnowledgeDocument, distance)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .order_by(distance)
            .limit(top_k)
        ).all()

        results = [
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=document.id,
                document_title=document.title,
                source=document.source,
                content=chunk.content,
                score=round(1 - float(dist), 4),
            )
            for chunk, document, dist in rows
        ]
        return [r for r in results if r.score >= min_score]
