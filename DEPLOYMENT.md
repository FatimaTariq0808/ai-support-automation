# Deployment

One Linux server with Docker, a domain, and four containers: Caddy (HTTPS), the app,
PostgreSQL, and optionally n8n. That fits a demo or a small team.

```
browser ──HTTPS──▶ Caddy ──▶ app ──▶ PostgreSQL
                              └────▶ OpenAI
```

## First deployment

1. Point your domain's DNS A record at the server. Open ports 80 and 443 only (plus SSH).
2. Install Docker and Git on the server and clone the repository.
3. `cp .env.example .env`, then set at least:

   | Variable | Value |
   |---|---|
   | `DOMAIN` | your domain, e.g. `support.example.com` |
   | `POSTGRES_PASSWORD` | long random value (12+ characters; letters, digits, `-` and `_` only) |
   | `JWT_SECRET` | `openssl rand -hex 32` |
   | `INTEGRATION_API_KEY`, `N8N_EVENTS_TOKEN` | `openssl rand -hex 32` each |
   | `OPENAI_API_KEY` | your key, with a monthly spending limit set at OpenAI |

   The app refuses to start in production with a missing or short secret.
4. Start it. Migrations run automatically:
   ```
   docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile app up -d --build
   ```
5. Create the first admin and load the help articles:
   ```
   docker compose exec app python -m scripts.create_user yourname --name "Your Name" --role admin
   docker compose exec app python -m scripts.seed_knowledge
   ```
6. Check `https://your-domain/health/ready`, then sign in at `https://your-domain/`.

## Operating it

- **Update:** `git pull`, then the command from step 4.
- **Logs:** `docker compose logs -f app`. Search for the `request_id` shown in an error message.
- **Backup (schedule daily, copy it off the server):**
  `docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > backup.dump`
- **Someone leaves:** `docker compose exec app python -m scripts.create_user sam --deactivate`
- **A key leaks:** replace it in `.env` and run step 4 again. A new `JWT_SECRET` signs everyone out.

## Known limits

- Emails to customers are simulated (stored in the database), not sent.
- One app process: rate limits are in memory. More instances need Redis.
- AI processing runs inside the app. After a restart mid-task the ticket stays "new" for an agent.
- No password reset by email and no two-factor login; an admin resets passwords by script.
