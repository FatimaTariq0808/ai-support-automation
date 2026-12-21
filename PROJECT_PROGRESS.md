# Project Progress: AI Customer Support Automation

## Current phase
Phase 2: Backend foundations (complete). Next: Phase 3, LLM integration.

## Working mode
Since Phase 2, Claude writes and tests the code; Fatima reviews it and asks about
concepts. Each chunk ends with a concepts list.

## Completed
### Phase 1: Environment
- macOS 27.2.1 (arm64), Homebrew, Python 3.13.18 in `.venv`
- Docker 29.3.1 / Compose v5.1.1; PostgreSQL 17.12 + pgvector 1.0.0 in Docker (`support-db`)
- Git repo `main`, private GitHub repo `FatimaTariq0808/ai-support-automation`
- First FastAPI app with `GET /health` and a pytest test

### Phase 2: Backend foundations
- Typed settings from `.env` (pydantic-settings), secrets as `SecretStr`
- SQLAlchemy 2 ORM, sync engine + psycopg 3 driver, one session per request
- `Ticket` model: UUID id, customer fields, category/priority/status enums,
  AI classification (JSONB), AI response, assigned team/agent, timestamps
- Alembic migrations: (1) enable pgvector, (2) create `tickets` table
- Layered code: routes -> service -> repository -> model
- Endpoints: create, get, list (filters + pagination), update status, assign
- Status workflow enforced in the service (invalid transitions -> 409)
- Domain exceptions mapped to HTTP codes in one place (`app/main.py`)
- 20 tests against a real Postgres test DB, each test rolled back

## Files
- `app/main.py`: app, routers, exception handlers, `/health`
- `app/core/config.py`: settings; `app/core/exceptions.py`: domain errors
- `app/db/base.py`: declarative base + constraint naming convention
- `app/db/session.py`: engine, session factory, `get_db` dependency
- `app/models/enums.py`, `app/models/ticket.py`: ORM model and enums
- `app/schemas/ticket.py`: Pydantic request/response models
- `app/repositories/ticket_repository.py`: queries only
- `app/services/ticket_service.py`: business rules (workflow, assignment)
- `app/api/deps.py`, `app/api/routes/tickets.py`: dependencies and endpoints
- `alembic.ini`, `alembic/env.py`, `alembic/versions/*`: migrations
- `tests/conftest.py`: test DB, migrations, rollback-per-test fixtures
- `tests/test_tickets_api.py`, `tests/test_ticket_workflow.py`, `tests/test_health.py`

## Dependencies
- Production: fastapi[standard]==0.168.4, pydantic-settings==2.16.4,
  sqlalchemy==2.1.10, alembic==1.20.1, psycopg[binary]==3.3.10
- Dev: pytest==9.2.0

## Useful commands
- Activate venv: `source .venv/bin/activate`
- Install deps: `python -m pip install -r requirements-dev.txt`
- Start database: `docker compose up -d`
- Apply migrations: `alembic upgrade head`
- New migration from model changes: `alembic revision --autogenerate -m "..."`
- Run API (dev): `fastapi dev app/main.py` (Swagger: http://127.0.0.1:8000/docs)
- Run tests: `python -m pytest -v` (creates `support_automation_test` automatically)

## Key decisions
- Python 3.13, PostgreSQL 17, pgvector in Postgres (no separate vector DB)
- Sync SQLAlchemy: simpler sessions and tests; FastAPI runs sync endpoints in a
  thread pool. Revisit only if concurrency needs it.
- Enums stored as VARCHAR + CHECK constraint, not native Postgres ENUM: adding a
  value is a plain migration
- UUID ticket IDs: not guessable/enumerable in URLs
- `extra="forbid"` on input schemas: clients can't set status, AI fields, etc.
- Tests hit a real Postgres (not SQLite): JSONB, constraints and SQL behave as in prod
- Business rules raise domain exceptions; only `main.py` knows HTTP status codes

## Outstanding issues
- No authentication yet (planned: Phase 8, roles agent/admin)
- No audit log yet (planned with approvals, Phase 5)

## Next step
Phase 3: OpenAI API key setup, LLM service, structured classification output, mocked tests.
