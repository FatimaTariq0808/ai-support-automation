"""Knowledge base endpoints: manage documents, search them, ask grounded questions."""

import uuid
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.deps import KnowledgeServiceDep, RetrievalServiceDep
from app.core.auth import get_current_user, require_admin
from app.models.enums import TicketCategory
from app.models.knowledge import KnowledgeDocument
from app.schemas.knowledge import (
    AskRequest,
    DocumentCreate,
    DocumentRead,
    GroundedAnswer,
    RetrievedChunk,
    SearchRequest,
)

# Agents can search and read; only admins can change what the AI is allowed to say.
router = APIRouter(prefix="/knowledge", tags=["knowledge"], dependencies=[Depends(get_current_user)])

ALLOWED_EXTENSIONS = {".md", ".txt"}
MAX_UPLOAD_BYTES = 1_000_000  # 1 MB is plenty for a support article


def to_read(document: KnowledgeDocument) -> DocumentRead:
    return DocumentRead(
        id=document.id,
        title=document.title,
        source=document.source,
        category=document.category,
        embedding_model=document.embedding_model,
        created_at=document.created_at,
        chunk_count=len(document.chunks),
    )


@router.post(
    "/documents", response_model=DocumentRead, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def add_document(payload: DocumentCreate, service: KnowledgeServiceDep) -> DocumentRead:
    """Add (or replace, matched by `source`) a document: it is chunked and embedded."""
    return to_read(service.ingest(payload))


@router.post(
    "/documents/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def upload_document(
    service: KnowledgeServiceDep,
    file: Annotated[UploadFile, File(description="A .md or .txt file, UTF-8, max 1 MB")],
    title: Annotated[str | None, Form()] = None,
    category: Annotated[TicketCategory | None, Form()] = None,
) -> DocumentRead:
    filename = PurePath(file.filename or "").name  # drop any client-supplied path
    if PurePath(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only .md and .txt files")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File larger than 1 MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File is not UTF-8 text") from exc

    payload = DocumentCreate(
        title=title or _title_from(text) or PurePath(filename).stem.replace("_", " ").title(),
        content=text,
        source=filename,
        category=category,
    )
    return to_read(service.ingest(payload))


def _title_from(text: str) -> str | None:
    """Use the first Markdown heading ("# Title") as the document title, if present."""
    first_line = text.lstrip().split("\n", 1)[0]
    if not first_line.startswith("#"):
        return None
    return first_line.lstrip("#").strip()[:200] or None


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(service: KnowledgeServiceDep) -> list[DocumentRead]:
    return [to_read(d) for d in service.list_documents()]


@router.delete(
    "/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
def delete_document(document_id: uuid.UUID, service: KnowledgeServiceDep) -> None:
    service.delete_document(document_id)


@router.post("/search", response_model=list[RetrievedChunk])
def search(payload: SearchRequest, service: KnowledgeServiceDep) -> list[RetrievedChunk]:
    """Semantic search: finds chunks with similar meaning, not just matching words."""
    return service.search(payload.query, top_k=payload.top_k)


@router.post("/ask", response_model=GroundedAnswer)
def ask(payload: AskRequest, service: RetrievalServiceDep) -> GroundedAnswer:
    """Answer a question using only the knowledge base, with the sources used."""
    return service.answer(payload.question)
