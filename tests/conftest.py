"""Shared pytest fixtures.

Tests run against a real PostgreSQL database named `<POSTGRES_DB>_test` (created
automatically on the same server as the dev database). Migrations run once per test
session, and every test runs inside a transaction that is rolled back afterwards,
so tests are isolated and leave no data behind.
"""

from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app
from app.services.event_service import NullEventPublisher, get_event_publisher

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _ensure_database_exists(name: str) -> None:
    settings = get_settings()
    with psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        dbname="postgres",
        autocommit=True,  # CREATE DATABASE can't run inside a transaction
    ) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    settings = get_settings()
    test_db = f"{settings.postgres_db}_test"
    url = settings.database_url(test_db)
    _ensure_database_exists(test_db)

    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    alembic_cfg.attributes["database_url"] = url
    command.upgrade(alembic_cfg, "head")

    test_engine = create_engine(url)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """A session whose work is always rolled back. `commit()` inside the app only
    releases a SAVEPOINT, so the outer transaction can still undo everything."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    # Never send real events to n8n from tests, even if .env configures a webhook URL.
    app.dependency_overrides[get_event_publisher] = NullEventPublisher
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    """Each test starts with an empty ticket-submission rate limiter."""
    rate_limit.reset()
