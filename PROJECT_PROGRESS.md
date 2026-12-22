# Project Progress: AI Customer Support Automation

## Current phase
Phase 9: Portfolio (README, diagrams, screenshots, demo script done). All nine phases are built; not deployed publicly.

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

### Phase 3: LLM integration
- OpenAI SDK 3.74.1, Responses API with strict structured output (`responses.parse`)
- `LLMClient` protocol + `OpenAILLMClient`: timeouts, SDK retries with backoff,
  provider errors translated to `LLMUnavailableError` / `LLMOutputError` / `LLMNotConfiguredError`
- `TicketClassification` schema: category, priority, sentiment, can_automate,
  requires_human, injection_suspected, confidence, summary, reasoning, extracted facts
- Deterministic guardrails override the model: refunds, critical priority, low
  confidence and suspected prompt injection always require a human
- Prompt-injection defences: ticket wrapped in escaped `<ticket>` tags, explicit
  "data not instructions" rule, regex backstop
- Data minimisation: only subject + description sent to OpenAI, `store=False`
- `POST /tickets/{id}/classify`; on AI failure returns 503/502 and leaves ticket unchanged
- Token usage, model and prompt version stored with every classification
- Tests: fake LLM for app logic, real SDK + mocked HTTP for the client, optional live test

- Verified live on 2026-12-21: refund ticket classified correctly (883 in / 127 out tokens)

### Phase 4: Knowledge base and RAG
- Tables `knowledge_documents` and `knowledge_chunks` (pgvector `vector(1536)`, HNSW cosine index)
- Chunking by Markdown section/paragraph (max ~1200 chars), title + heading prefix per chunk
- OpenAI embeddings (`text-embedding-3-small`), batched, embed-before-write (no partial docs)
- Ingestion API (JSON or .md/.txt upload, 1 MB limit), re-ingest by `source` replaces
- Semantic search with similarity threshold; weak matches dropped
- Grounded answers: LLM may only use retrieved chunks, must cite chunk IDs; invented
  citations removed; no valid citation = "not in our documentation"; no LLM call when
  nothing relevant is found
- Retrieved documents wrapped in escaped `<document>` tags (injection via documents)
- 5 fictional Nimbus Cloud articles in `knowledge_base/` + `python -m scripts.seed_knowledge`
- Tests: fake bag-of-words embedder on real pgvector, fake LLM; live RAG tests opt-in

- Verified live on 2026-12-22: reset-link question answered from the right section with citations

### Phase 5: Complete support automation
- `POST /tickets/{id}/process`: classify -> early escalation check -> retrieve + draft
  reply -> route -> auto-send / approval queue / escalation (deterministic pipeline)
- Reply drafting grounded in the knowledge base, citations verified, regex safety net
  against promising refunds/credits/account changes
- Routing rules: team by category; auto-resolve only if category in allowlist
  (account_access, technical, general), low/medium priority, not negative, automatable,
  no human required, grounded and fully answered draft, no safety flags
- Critical / prompt-injection tickets escalate before any draft is written
- AI outage -> ticket escalated to a human (fallback); missing config -> 503
- Approval queue: `GET /approvals/pending`, `POST /approvals/{id}/approve` (optional
  edit), `POST /approvals/{id}/reject`; decisions stored with the original AI draft
- Append-only audit trail for every action (`GET /tickets/{id}/audit`)
- Simulated sending: replies stored in `outbound_messages` (`GET /tickets/{id}/messages`)

### Support console UI
- Plain HTML/CSS/JS in `app/static/`, served by FastAPI at `/ui` (`/` redirects there)
- Tickets list + filters, ticket detail (AI analysis, guardrails, routing reasons, draft,
  sources, simulated messages, approvals, audit trail), process/classify, status, assign
- Approval queue with approve / edit & send / reject
- New-ticket form with example scenarios (reset link, refund, hacked account, injection)
- Knowledge base: ask with sources, upload .md/.txt, list, delete
- Untrusted text rendered only as text nodes (XSS-safe), no inline handlers (tested)

### Phase 6: Evaluation and reliability
- JSON logs with request ID + ticket ID on every line; emails and `sk-` keys redacted
- Request-ID middleware (`X-Request-ID` header, 500s return the ID instead of a stack trace)
- Every AI call recorded in `llm_usage` (tokens, cost estimate, latency, failure type),
  written in its own transaction so failed calls are kept even when the request rolls back
- `/analytics/summary`: ticket counts, automation/escalation rates, draft acceptance, AI cost
- `/health/ready`: database check + AI configured flag (for load balancers)
- In-memory rate limit on ticket submission (per IP, per minute)
- Offline AI evaluation: `evals/dataset.jsonl` (20 cases incl. malicious/critical),
  `python -m evals.run` measures classification accuracy, retrieval hit@k / MRR,
  unsafe auto-resolutions and LLM-as-judge answer quality; nothing is saved to the DB

### UI upgrade (Phase 6)
- Agent console: Dashboard tab (KPIs, status and AI-decision charts, AI cost table),
  plain-English labels for statuses and reason codes, search + pagination, relative times,
  "what to do next" hint per ticket, technical details collapsed, system status dot,
  auto-refresh every 30 s, works on phone-sized screens
- Customer help page at `/help` (`/ui/support.html`): submit a request, get an instant
  confirmation; the AI pipeline runs in a background task and the reply appears on the page;
  check a request later with request number + email
- Public API `/support/tickets` exposes only a minimal customer view (no AI internals);
  wrong email and unknown ticket both return 404 so nothing can be probed

### Phase 7: n8n workflow automation
- `/integrations/*` endpoints for trusted tools, protected by `X-API-Key` (constant-time compare)
  - `POST /integrations/email`: email to ticket, idempotent via the email's Message-ID
    (`tickets.external_ref` unique column); pseudonymous `email_<hash>` customer IDs
  - `GET /integrations/approvals/stale` and `GET /integrations/digest`: data + ready-to-post text
- App to n8n events (`ticket.escalated`, `ticket.needs_approval`) after commit, with a shared
  token, 3 s timeout, one retry, never breaks processing; minimal payload (no email/message)
- Console deep links `/ui/#ticket=<id>` used in alerts
- n8n service in docker-compose (profile `n8n`), 4 workflows in `n8n/workflows/`, guide in `n8n/README.md`

### Phase 8: Production readiness
- Staff sign-in: Argon2 password hashes, signed tokens (JWT, 8 h), login rate limit
- Roles: agents work tickets; only admins change the knowledge base. Audit trail and
  approvals use the signed-in user (no `agent_id` in the request any more)
- A test calls every endpoint without a login and fails if a new one is left open
- Security headers incl. Content-Security-Policy; `/docs` off in production; the app refuses
  to start in production with weak secrets
- Dockerfile (two stages, non-root, health check, migrations on start), compose profile `app`,
  `docker-compose.prod.yml` with Caddy for HTTPS
- GitHub Actions: lint, migration check, tests on Postgres + pgvector, image build
- Not verified yet: the CI run on GitHub, the full compose stack with the pgvector image,
  a real server

### Phase 9: Portfolio
- `README.md` with diagrams, screenshots, trade-offs and known limits; `docs/DEMO.md` (5 minutes)
- First real evaluation: 0 of 20 answered automatically. Cause: sentiment, priority and
  `fully_answered` were not defined clearly in the prompts, so ordinary problems counted as negative.
  Fixed in the prompts (v2); the routing rules are unchanged. 6 cases added (angry, needs staff, easy)
- Second evaluation (26 cases): 6 of 8 suitable tickets automatic, 0 unsafe, judge score 4.73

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
- `app/schemas/classification.py`: LLM output schema
- `app/services/llm_service.py`: OpenAI wrapper and LLM error types
- `app/services/classification_service.py`: prompt, guardrails, persistence
- `tests/fakes.py`, `tests/test_classification_api.py`, `tests/test_llm_service.py`,
  `tests/test_live_openai.py` (live, opt-in)
- `pyproject.toml`: pytest configuration (markers)
- `app/models/knowledge.py`, `app/models/types.py`: knowledge tables, shared model helpers
- `app/schemas/knowledge.py`: document, search and grounded-answer schemas
- `app/services/chunking.py`, `knowledge_service.py`, `retrieval_service.py`: RAG pipeline
- `app/api/routes/knowledge.py`: `/knowledge/documents`, `/upload`, `/search`, `/ask`
- `knowledge_base/*.md`: fictional support articles; `scripts/seed_knowledge.py`: loader
- `tests/test_chunking.py`, `tests/test_knowledge_api.py`
- `app/models/audit.py`: audit events, approval records, outbound messages
- `app/schemas/response.py`, `app/schemas/approval.py`
- `app/services/response_service.py` (drafting), `escalation_service.py` (routing rules),
  `automation_service.py` (pipeline), `approval_service.py`, `audit_service.py`, `outbox_service.py`
- `app/api/routes/approvals.py`; `tests/test_automation.py`
- `app/static/index.html`, `app.js`, `styles.css`: agent console; `support.html`, `support.js`,
  `portal.css`: customer help page; `common.js`: shared helpers + labels; `tests/test_ui.py`
- `app/core/logging.py`, `middleware.py`, `rate_limit.py`: reliability plumbing
- `app/models/usage.py`, `app/services/usage_service.py`, `analytics_service.py`,
  `app/api/routes/analytics.py`, `app/schemas/analytics.py`: AI usage + dashboard data
- `app/api/routes/support.py`, `app/schemas/support.py`: public customer endpoints
- `evals/dataset.jsonl`, `metrics.py`, `run.py`: offline evaluation
- `tests/test_reliability.py`, `test_eval_metrics.py`, `test_support_portal.py`
- `app/core/security.py`, `app/api/routes/integrations.py`, `app/schemas/integration.py`,
  `app/services/integration_service.py`, `app/services/event_service.py`; `tests/test_integrations.py`
- `n8n/workflows/*.json`, `n8n/README.md`
- `app/core/auth.py`, `app/core/security_headers.py`, `app/models/user.py`, `app/schemas/auth.py`,
  `app/api/routes/auth.py`, `scripts/create_user.py`; `tests/test_auth.py`
- `Dockerfile`, `docker-entrypoint.sh`, `.dockerignore`, `docker-compose.prod.yml`, `Caddyfile`,
  `.github/workflows/ci.yml`, `DEPLOYMENT.md`

## Dependencies
- Production: fastapi[standard]==0.168.4, pydantic-settings==2.16.4,
  sqlalchemy==2.1.10, alembic==1.20.1, psycopg[binary]==3.3.10, openai==3.74.1,
  pgvector==0.5.1
- Dev: pytest==9.2.0

## Useful commands
- Activate venv: `source .venv/bin/activate`
- Install deps: `python -m pip install -r requirements-dev.txt`
- Start database: `docker compose up -d`
- Apply migrations: `alembic upgrade head`
- New migration from model changes: `alembic revision --autogenerate -m "..."`
- Run API (dev): `fastapi dev app/main.py` (UI: http://127.0.0.1:8000/ui, Swagger: /docs)
- Run tests: `python -m pytest -v` (creates `support_automation_test` automatically)
- Seed knowledge base (real embeddings): `python -m scripts.seed_knowledge`
- Live OpenAI tests (costs a few cents at most): `RUN_LIVE_LLM_TESTS=1 python -m pytest -m live -v -s`
- AI evaluation (real API, roughly 5-10 cents): `python -m evals.run` (`--no-judge`, `--limit 5`);
  report saved in `evals/reports/`
- Customer help page: http://127.0.0.1:8000/help
- Create a user: `python -m scripts.create_user NAME --role admin`
- Lint: `ruff check .`
- Everything in Docker: `docker compose --profile app up -d --build`
- n8n: `docker compose --profile n8n up -d`, then see `n8n/README.md`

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

- Default model `gpt-5.4-mini` (cheap, current, not deprecated); configurable via `OPENAI_MODEL`
- Guardrails in code, not in the prompt only: the model suggests, business rules decide
- Classification is an explicit endpoint for now; automatic pipeline comes in Phase 5
- Timestamps set in Python: Postgres `now()` is constant within a transaction

- RAG in Postgres (pgvector + HNSW) instead of a vector DB service; cosine similarity
- Retrieval threshold (`RETRIEVAL_MIN_SCORE`) to avoid feeding weak context to the LLM
- Citations are verified in code; an uncited answer is never shown as an answer

- Pipeline is a fixed sequence, not an agent: predictable, testable, auditable
- Money-related categories always need a human, whatever the AI says
- Audit details contain labels/IDs/reasons only, never message text or emails
- Sending is simulated (outbox table) until a real provider is connected

- UI without a frontend framework or build step: one origin, no CORS, nothing extra
  to install; a React app would be the next step only if the UI grows a lot

- Background tasks (FastAPI `BackgroundTasks`) instead of a job queue: enough for one
  server; a queue (e.g. Redis/RQ or n8n) is the upgrade if processing must survive restarts
- Rate limiter is in memory: fine for one instance, needs Redis with several instances
- Cost is an estimate from a price table in settings; the provider's bill is the truth

- n8n moves data and runs schedules; business rules stay in Python (tested, versioned)
- n8n reads secrets from env vars (single user); n8n credentials for a shared instance
- Idempotent intake via a unique constraint, not just a check: safe under concurrent retries

- JWT in sessionStorage, not a cookie: no CSRF handling needed; the strict CSP and text-only
  rendering guard against scripts that could steal it. User is re-read from the DB on every
  request, so deactivation is immediate
- One server with Docker Compose, not Kubernetes: matches the load and is easy to explain

## Outstanding issues
- Background processing is lost if the server restarts mid-task (ticket stays "new", agents see it)

## Next step
- Check that the first CI run on GitHub is green
- Optional: deploy (`DEPLOYMENT.md`), connect a real email provider
