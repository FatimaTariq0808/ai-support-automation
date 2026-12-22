"""Load the fictional support articles in knowledge_base/ into the database.

Usage (from the project root, venv active, database running, migrations applied):

    python -m scripts.seed_knowledge

Safe to re-run: documents are matched by file name and replaced. Uses the real
OpenAI embeddings API (a few thousand tokens, well under one cent).
"""

from pathlib import Path

from app.db.session import SessionLocal
from app.models.enums import TicketCategory
from app.schemas.knowledge import DocumentCreate
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import get_embedding_client

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"

CATEGORIES = {
    "refund_policy.md": TicketCategory.REFUND,
    "subscription_plans.md": TicketCategory.SUBSCRIPTION,
    "account_recovery.md": TicketCategory.ACCOUNT_ACCESS,
    "billing_faq.md": TicketCategory.BILLING,
    "sync_troubleshooting.md": TicketCategory.TECHNICAL,
}


def main() -> None:
    with SessionLocal() as session:
        service = KnowledgeService(session, get_embedding_client())
        for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").strip()
            document = service.ingest(
                DocumentCreate(
                    title=title, content=text, source=path.name, category=CATEGORIES.get(path.name)
                )
            )
            print(f"ingested {path.name}: {len(document.chunks)} chunks")


if __name__ == "__main__":
    main()
