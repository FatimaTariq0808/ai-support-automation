# Five-minute demo

**Before you start:** database running, `alembic upgrade head`, knowledge base seeded, one admin
user, API started. Send one test ticket first, so you know the OpenAI key works. The live AI can
word things differently or be more cautious than described here; that is fine to say out loud.

| Time | Do | Say |
|---|---|---|
| 0:00 | Open `/help` | "Support teams answer the same questions every day, but a wrong AI answer about money or security is expensive. So the AI suggests, code decides, and people approve." |
| 0:30 | Send: *Password reset link expired* / *My reset link says it has expired. What should I do?* | "The customer gets a confirmation at once. The AI works in the background." |
| 1:15 | Show the reply, then open the ticket in the console | "It answered by itself because the topic is low risk and the reply is backed by a help article. Here is the source." |
| 2:00 | New ticket → example **Refund request** | "Same AI, different rule: refunds always need a person." Edit the draft and approve it. |
| 3:00 | Example **Prompt injection attempt** | "This customer tries to give the AI orders. It's flagged and escalated, and no draft is written." |
| 3:45 | Open **Technical details** on a ticket | "Every step is recorded: who, what, when and why." |
| 4:15 | **Dashboard** | "Automation rate, how often agents accept drafts unchanged, and the cost of every AI call." |
| 4:45 | Close | "My first evaluation showed the AI answered nothing automatically. I measured why, fixed the instructions, and kept unsafe answers at zero. Next I'd connect real email and grow the evaluation set from real corrections by agents." |

**If the AI is down:** submit a ticket anyway. It goes to a person instead of getting lost, which
is a good thing to show.

**If the internet is down:** use the screenshots in `docs/images/`.
