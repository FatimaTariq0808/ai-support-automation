# Project Progress: AI Customer Support Automation

## Current phase
Phase 1: Environment and installation (complete)

## Completed
### Phase 1
- [x] Inspected environment: macOS 27.2.1, Apple Silicon (arm64), Homebrew 7.0.20
- [x] Installed Python 3.13.18 via Homebrew (system Python 3.9 left untouched)
- [x] Created virtual environment `.venv` (Python 3.13.18)
- [x] Verified Docker 29.3.1 / Compose v5.1.1 run containers
- [x] Initialised Git (branch `main`, repo-local identity with GitHub noreply email)
- [x] Created private GitHub repo `ai-support-automation`, remote `origin`
- [x] PostgreSQL 17.12 + pgvector 1.0.0 running in Docker (`support-db`)
- [x] Created package structure under `app/` and `tests/`
- [x] Installed FastAPI and ran the first app (`GET /health`, Swagger at `/docs`)
- [x] First automated test with pytest + TestClient (passing, and verified it can fail)

## Files created
- `.gitignore`: ignores `.venv/`, `.env`, caches
- `.env.example`: placeholder config (committed)
- `.env`: real secrets (NOT committed)
- `docker-compose.yml`: PostgreSQL + pgvector service, localhost-only port, named volume
- `requirements.txt`: production dependencies (pinned)
- `requirements-dev.txt`: production + test dependencies
- `app/main.py`: FastAPI app and `/health` endpoint
- `tests/test_health.py`: health endpoint test
- `app/**/__init__.py`, `tests/__init__.py`: package markers
- `PROJECT_PROGRESS.md`: this file

## Dependencies installed
- System: Python 3.13 (Homebrew), gh CLI
- Production: fastapi[standard]==0.168.4 (brings pydantic 2.14.4, uvicorn 0.58.0)
- Dev: pytest==9.2.0

## Configuration
- PostgreSQL: user `support_app`, db `support_automation`, port 127.0.0.1:5432
- pgvector: available, not yet enabled (will be enabled in a migration)

## Useful commands
- Activate venv: `source .venv/bin/activate`
- Start database: `docker compose up -d`
- Run API (dev): `fastapi dev app/main.py`
- Run tests: `python -m pytest -v`

## Outstanding issues
- None

## Key decisions
- Python 3.13 over newest release: mature package support, security fixes until 2029
- PostgreSQL 17 over 18: well tested with pgvector; avoids 18's Docker data-dir change
- pgvector instead of a separate vector DB: one database to run and back up
- Standard `venv` + `pip` instead of Poetry/uv: learn the fundamentals first
- FastAPI pinned exactly: it is still 0.x, minor releases may break
- `/health` is liveness only for now; DB readiness check comes later

## Next step
Phase 2: Python fundamentals for this project, then CRUD endpoints for tickets.
