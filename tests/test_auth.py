"""Login, tokens, roles and production safety checks (no shortcuts: real tokens)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core import auth
from app.core.config import Settings
from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from app.services.llm_service import get_embedding_client
from scripts.create_user import create_user
from tests.fakes import FakeEmbeddingClient

PASSWORD = "correct-horse-battery"

PUBLIC_PATHS = {"/", "/help", "/health", "/health/ready", "/auth/token",
                "/support/tickets", "/support/tickets/{ticket_id}"}


@pytest.fixture
def agent(db_session: Session) -> User:
    return create_user(db_session, "Sam", "Sam", UserRole.AGENT, PASSWORD)


@pytest.fixture
def admin(db_session: Session) -> User:
    return create_user(db_session, "fatima", "Fatima", UserRole.ADMIN, PASSWORD)


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/auth/token", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_and_me(anon_client: TestClient, agent: User) -> None:
    headers = login(anon_client, "SAM")  # usernames are case-insensitive
    me = anon_client.get("/auth/me", headers=headers).json()
    assert me["username"] == "sam" and me["role"] == "agent"
    assert "password" not in str(me)
    assert agent.password_hash.startswith("$argon2id$")


def test_wrong_password_and_unknown_user_look_the_same(anon_client: TestClient, agent: User) -> None:
    wrong = anon_client.post("/auth/token", data={"username": "sam", "password": "nope"})
    unknown = anon_client.post("/auth/token", data={"username": "ghost", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_attempts_are_rate_limited(anon_client: TestClient) -> None:
    codes = [
        anon_client.post("/auth/token", data={"username": "x", "password": "y"}).status_code
        for _ in range(6)
    ]
    assert codes == [401] * 5 + [429]


def test_every_endpoint_is_protected_unless_listed_as_public(anon_client: TestClient) -> None:
    """Catches a new route that someone forgets to protect."""
    schema = app.openapi()["paths"]
    checked = 0
    for path, operations in schema.items():
        if path in PUBLIC_PATHS:
            continue
        url = path.replace("{ticket_id}", str(uuid.uuid4())).replace(
            "{document_id}", str(uuid.uuid4())
        )
        for method in operations:
            code = anon_client.request(method, url).status_code
            # 503: integrations are switched off when no API key is configured
            allowed = {401, 503} if path.startswith("/integrations") else {401}
            assert code in allowed, f"{method.upper()} {path} answered {code} without a login"
            checked += 1
    assert checked >= 18


def test_tampered_expired_and_unsigned_tokens_are_rejected(
    anon_client: TestClient, agent: User
) -> None:
    def token(key: str, minutes: int, algorithm: str = "HS256") -> str:
        exp = datetime.now(UTC) + timedelta(minutes=minutes)
        return jwt.encode({"sub": str(agent.id), "exp": exp}, key, algorithm=algorithm)

    bad = [token("x" * 40, 5), token(auth._signing_key(), -1), token("", 5, "none"), "garbage"]
    for value in bad:
        response = anon_client.get("/tickets", headers={"Authorization": f"Bearer {value}"})
        assert response.status_code == 401


def test_deactivated_user_loses_access_immediately(
    anon_client: TestClient, db_session: Session, agent: User
) -> None:
    headers = login(anon_client, "sam")
    assert anon_client.get("/tickets", headers=headers).status_code == 200
    agent.is_active = False
    db_session.commit()
    assert anon_client.get("/tickets", headers=headers).status_code == 401
    form = {"username": "sam", "password": PASSWORD}
    assert anon_client.post("/auth/token", data=form).status_code == 401


def test_only_admins_change_the_knowledge_base(
    anon_client: TestClient, agent: User, admin: User
) -> None:
    app.dependency_overrides[get_embedding_client] = lambda: FakeEmbeddingClient()
    url = f"/knowledge/documents/{uuid.uuid4()}"
    agent_headers = login(anon_client, "sam")
    assert anon_client.get("/knowledge/documents", headers=agent_headers).status_code == 200
    assert anon_client.delete(url, headers=agent_headers).status_code == 403
    assert anon_client.post("/knowledge/documents", json={}, headers=agent_headers).status_code == 403
    files = {"file": ("a.md", b"# A")}
    upload = anon_client.post("/knowledge/documents/upload", files=files, headers=agent_headers)
    assert upload.status_code == 403
    assert anon_client.delete(url, headers=login(anon_client, "fatima")).status_code == 404


def test_actions_are_recorded_under_the_signed_in_user(
    anon_client: TestClient, agent: User
) -> None:
    headers = login(anon_client, "sam")
    ticket = anon_client.post("/tickets", headers=headers, json={
        "customer_id": "c1", "customer_email": "a@example.com",
        "subject": "Question", "description": "How do I change my plan?",
    }).json()
    anon_client.patch(f"/tickets/{ticket['id']}/assignment", headers=headers, json={"team": "billing"})
    events = anon_client.get(f"/tickets/{ticket['id']}/audit", headers=headers).json()
    assert events[-1]["action"] == "assigned" and events[-1]["actor"] == "agent:sam"


def test_production_refuses_weak_settings() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, app_env="production", jwt_secret="short", postgres_password="x")
    assert "JWT_SECRET" in str(error.value) and "POSTGRES_PASSWORD" in str(error.value)
    Settings(_env_file=None, app_env="production", jwt_secret="s" * 32,
             postgres_password="long-enough-password", integration_api_key=None)


def test_security_headers(anon_client: TestClient) -> None:
    page = anon_client.get("/ui/")
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert page.headers["X-Frame-Options"] == "DENY"
    assert anon_client.get("/tickets").headers["Cache-Control"] == "no-store"


def test_create_user_validates_input(db_session: Session, agent: User) -> None:
    with pytest.raises(ValueError, match="already exists"):
        create_user(db_session, "sam", "Sam", UserRole.AGENT, PASSWORD)
    with pytest.raises(ValueError, match="at least 12"):
        create_user(db_session, "new", "New", UserRole.AGENT, "short")
