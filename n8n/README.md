# n8n workflows

n8n handles the "plumbing" around the support app: getting emails in, telling people when
they're needed, and sending scheduled reports. The decisions themselves (classification,
routing, safety rules) stay in the Python app, where they are tested.

| Workflow | Trigger | What it does |
|---|---|---|
| `01-email-intake.json` | New email (IMAP) or test webhook | Turns a customer email into a ticket via `POST /integrations/email`. Sending the same email twice creates one ticket. |
| `02-escalation-alerts.json` | Event from the app | Posts to Slack when a ticket is escalated or an AI reply needs approval. Rejects calls without the right token. |
| `03-daily-summary.json` | Every day 08:00 | Posts the key numbers of the last 24 hours to Slack. |
| `04-stale-approval-reminder.json` | Hourly, 09:00 to 18:00 on weekdays | Reminds the team about AI drafts that have waited more than 2 hours. |

## How it connects

```
customer email ──▶ n8n ──X-API-Key──▶ app /integrations/email ──▶ AI pipeline
                                                                    │
Slack ◀── n8n ◀──X-Webhook-Token── app event (escalated / needs approval)
Slack ◀── n8n (schedule) ──X-API-Key──▶ app /integrations/digest, /approvals/stale
```

## Setup (local)

1. In `.env`, set `INTEGRATION_API_KEY` and `N8N_EVENTS_TOKEN` to two random values:
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Optionally add a Slack incoming-webhook URL as `SLACK_WEBHOOK_URL`.
2. Start n8n: `docker compose --profile n8n up -d`. Then open http://localhost:5678 and create the
   owner account (it stays on your machine).
3. Import and publish the workflows:
   ```
   docker compose exec n8n n8n import:workflow --separate --input=/workflows
   docker compose exec n8n n8n list:workflow
   docker compose exec n8n n8n publish:workflow --id=<id>   # once for each ID
   docker compose restart n8n
   ```
4. Restart the API (`fastapi dev app/main.py`) so it picks up the new `.env` values.

## Try it

Send a simulated email (no mailbox needed):

```
curl -X POST http://localhost:5678/webhook/inbound-email -H 'Content-Type: application/json' \
  -d '{"from":"Maria <maria@example.com>","subject":"Refund please","textPlain":"I was charged twice for order NB-11223, please refund one.","messageId":"<test-1@example.com>"}'
```

The ticket appears in the console. A refund needs approval, so an alert goes to Slack
(or shows up under Executions in n8n if Slack isn't set up). To run the scheduled workflows
now, open them in n8n and click **Execute workflow**.

To read a real mailbox, open "Support: email intake", add IMAP credentials to the
**New customer email (IMAP)** node and enable it.

## Design choices

- **Secrets come from environment variables** (`$env`). That's simple for one person. A shared
  n8n would use n8n credentials so workflow editors can't read every secret.
- **Events are best effort.** If n8n is down, the app logs the failure and carries on. The
  hourly reminder still catches drafts that are waiting. A guaranteed delivery queue (an
  "outbox") is the upgrade if alerts become critical.
- **Payloads are minimal.** Alerts contain the subject, labels and a console link, never the
  customer's email address or message.
