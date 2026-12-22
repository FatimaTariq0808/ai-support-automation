"""Application settings, loaded from environment variables and the .env file."""

from functools import lru_cache
from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed configuration. Every field can be overridden by an environment variable
    with the same name (case-insensitive), e.g. POSTGRES_HOST=db."""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # a startup error must never print secrets
    )

    app_env: str = "development"

    postgres_user: str = "support_app"
    postgres_password: SecretStr = Field(default=SecretStr(""))
    postgres_db: str = "support_automation"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    # OpenAI. The key is optional at startup so the API (and the tests) run without it;
    # AI endpoints return 503 until it is set.
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-5.4-mini"
    openai_timeout_seconds: float = 30.0
    openai_max_retries: int = 2

    # Embeddings / RAG. EMBEDDING_DIMENSIONS must match the vector column (migration).
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    retrieval_top_k: int = 4
    retrieval_min_score: float = 0.3

    # Automation policy: only these low-risk categories may ever be answered without a
    # human. Money-related categories (billing, refund, subscription) are deliberately absent.
    auto_resolve_enabled: bool = True
    auto_resolve_categories: list[str] = ["account_access", "technical", "general"]

    # USD per 1M tokens [input, output], matched by model-name prefix. Check
    # https://openai.com/api/pricing when you change models; used for cost tracking only.
    llm_prices_usd_per_1m: dict[str, tuple[float, float]] = {
        "gpt-5.4-mini": (0.75, 4.50),
        "text-embedding-3-small": (0.02, 0.0),
    }

    # Logging
    log_level: str = "INFO"
    log_json: bool = True

    # Public ticket submission: max tickets per client IP per minute (simple abuse guard).
    ticket_submit_rate_per_minute: int = 10

    # Authentication (Phase 8). JWT_SECRET signs login tokens: anyone who knows it can forge
    # a login, so it must be long, random and secret. Required when APP_ENV=production.
    jwt_secret: SecretStr | None = None
    access_token_minutes: int = 8 * 60  # one working day
    login_attempts_per_minute: int = 5

    # n8n / integrations (Phase 7)
    # Key that n8n (or any trusted system) sends as X-API-Key to the /integrations endpoints.
    # Unset = integrations disabled.
    integration_api_key: SecretStr | None = None
    # Where the app sends events (ticket escalated, reply needs approval). Unset = no events.
    n8n_events_webhook_url: str | None = None
    # Shared secret sent as X-Webhook-Token so n8n can reject calls that aren't from us.
    n8n_events_token: SecretStr | None = None
    # Public address of this app, used to build links in alerts.
    public_base_url: str = "http://127.0.0.1:8000"

    # Below this model confidence, a human must review the classification.
    classification_min_confidence: float = 0.7

    @model_validator(mode="after")
    def _refuse_unsafe_production(self) -> Self:
        """Fail at startup, not after an incident: production needs real secrets."""
        if not self.is_production:
            return self
        problems = []
        if self.jwt_secret is None or len(self.jwt_secret.get_secret_value()) < 32:
            problems.append("JWT_SECRET must be at least 32 characters")
        if len(self.postgres_password.get_secret_value()) < 12:
            problems.append("POSTGRES_PASSWORD must be at least 12 characters")
        key = self.integration_api_key
        if key and key.get_secret_value() and len(key.get_secret_value()) < 32:
            problems.append("INTEGRATION_API_KEY must be at least 32 characters")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    def database_url(self, database: str | None = None) -> str:
        """SQLAlchemy URL for the psycopg (v3) driver. `database` overrides the db name,
        which the tests use to point at a separate test database."""
        return (
            f"postgresql+psycopg://{self.postgres_user}:"
            f"{self.postgres_password.get_secret_value()}@"
            f"{self.postgres_host}:{self.postgres_port}/{database or self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them (reading .env on every call would be wasteful)."""
    return Settings()
