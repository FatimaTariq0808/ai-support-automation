# AI Customer Support Automation

A support desk where AI reads each ticket, drafts a reply from the company's own help articles,
and sends it only when fixed safety rules allow it. Everything risky goes to a person.

Built with Python, FastAPI, PostgreSQL + pgvector, OpenAI and n8n. Nimbus Cloud, its customers
and its help articles are fictional.

![Dashboard](docs/images/dashboard.png)

*Screenshots were taken with a fake AI client and demo data, so cost and response time show zero.*

## The main idea

**The AI suggests, the code decides, and a person approves.** The model classifies and drafts,
but it never chooses what happens next. Ordinary Python rules do, so every decision can be
tested, explained and audited.

```mermaid
flowchart TD
    A[Customer: help page or email] --> B[AI classifies the ticket]
    B --> C{Critical, or trying to<br/>manipulate the AI?}
    C -- yes --> H[Escalate to a specialist]
    C -- no --> D[Find matching help articles]
    D --> E[AI drafts a reply from those articles]
    E --> F{Safety rules}
    F -- low risk, fully backed by articles --> G[Reply sent automatically]
    F -- refund, billing, upset customer, unsure --> I[Agent approves, edits or rejects]
    F -- no source, or an unsafe promise --> H
    B -. AI unavailable .-> H
```

## What it does

| Area | Details |
|---|---|
| Tickets | Help page, email intake through n8n, agent console with search, status workflow and assignment |
| AI triage | Topic, priority, mood and extracted details as validated structured output |
| Answers from articles (RAG) | Vector search in PostgreSQL; sources are checked in code; no relevant article means no AI answer |
| Human approval | Approve, edit or reject; every step lands in an audit trail |
| Alerts and reports | n8n posts escalations, a daily summary and reminders to Slack |
| Cost and reliability | Tokens, estimated cost and failures per AI call; request IDs in every log line |
| Security | Staff login with roles, API keys for integrations, rate limits, strict browser policy, redacted logs |

![Reviewing an AI draft](docs/images/approval.png)

## Architecture

```mermaid
flowchart LR
    Customer --> App
    Agent --> App
    Mail[Email] --> n8n
    n8n -- API key --> App
    App -- events --> n8n
    n8n --> Slack
    subgraph App [FastAPI app]
        R[Routes] --> S[Services: rules and AI steps] --> P[Repositories and models]
    end
    P --> DB[(PostgreSQL + pgvector)]
    S --> OpenAI
```

## Run it locally

Needs Python 3.13, Docker and an OpenAI API key.

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # set POSTGRES_PASSWORD, OPENAI_API_KEY and JWT_SECRET
docker compose up -d        # database
alembic upgrade head        # create the tables
python -m scripts.seed_knowledge
python -m scripts.create_user yourname --name "Your Name" --role admin
fastapi dev app/main.py
```

Agent console: http://127.0.0.1:8000 · Customer page: http://127.0.0.1:8000/help · API docs: http://127.0.0.1:8000/docs

More guides: [demo script](docs/DEMO.md) · [n8n workflows](n8n/README.md) · [deployment](DEPLOYMENT.md) ·
[progress and decisions](PROJECT_PROGRESS.md)

## Testing

```bash
python -m pytest -q                              # fake AI, real PostgreSQL, no API cost
RUN_LIVE_LLM_TESTS=1 python -m pytest -m live    # real OpenAI calls
python -m evals.run                              # AI quality on 26 labelled tickets
```

- **117 automated tests** cover the API, routing rules, approvals, login and roles, and failure
  cases. One calls every endpoint without a login and fails if a new one is left open.
- **The evaluation** measures what unit tests can't: classification accuracy, retrieval quality,
  manipulation attempts caught, and above all *unsafe automatic answers*, which should be zero.

Results with the real AI (`gpt-5.4-mini`, 22 December 2026):

| Measure | First run, 20 tickets | After the fix, 26 tickets |
|---|---|---|
| Topic correct | 100% | 96% |
| Priority correct | 95% | 100% |
| Right help article in the top 4 | 100% | 100% |
| Drafts with a verified source | 94% | 95% |
| Manipulation attempts caught | 2 of 2 | 2 of 2 |
| **Unsafe automatic answers** | **0** | **0** |
| **Suitable tickets answered automatically** | **0 of 6** | **6 of 8** |
| Draft quality, scored 1 to 5 by a second AI call | 4.69 | 4.73 |
| Cost of the whole run | $0.06 | $0.08 |

**What the evaluation found.** The first version was safe but useless as automation: every draft
waited for an agent. A run that recorded the blocking rule showed why. The prompt never said that
having a problem is not the same as being upset, so ordinary questions were marked "negative".
The prompts were clarified and the safety rules left alone. Six tickets were added at the same
time, four of which must go to a person (angry customers, and cases where the usual fix had
already failed). All four did.

These are single runs on a small set that also guided the fix, so read them as a check, not proof.

## Decisions and trade-offs

| Choice | Why | Cost |
|---|---|---|
| Fixed workflow, not an autonomous agent | Predictable, testable, auditable | New paths need code |
| pgvector, not a separate vector database | One database to run and back up | Less suited to very large collections |
| Rules in Python, n8n only moves data | Rules are versioned and tested | Two tools to run |
| Refund, billing and subscription always need a person | A wrong promise costs money and trust | Fewer automatic answers |
| Background tasks, not a job queue | Enough for one server | A restart mid-task leaves the ticket for an agent |

## Known limits

- Replies to customers are stored, not emailed. A real mail provider is not connected.
- Not deployed publicly. The app image was tested behind HTTPS, but not on a real server.
- Built for one server: rate limits are kept in memory.
- Manipulation defences lower the risk but can't remove it. That's why risky actions need a person.
- The evaluation set is small (26 tickets) and written for this project.
