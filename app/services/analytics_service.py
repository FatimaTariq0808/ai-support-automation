"""Aggregates operational metrics with plain SQL GROUP BYs (no extra infrastructure)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import ApprovalRecord
from app.models.ticket import Ticket
from app.models.usage import LLMUsageRecord
from app.schemas.analytics import AICallStats, AnalyticsSummary


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


class AnalyticsService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def summary(self, days: int = 30) -> AnalyticsSummary:
        since = datetime.now(UTC) - timedelta(days=days)
        recent = Ticket.created_at >= since

        by_status = dict(
            self.session.execute(
                select(Ticket.status, func.count()).where(recent).group_by(Ticket.status)
            ).all()
        )
        by_category = dict(
            self.session.execute(
                select(Ticket.category, func.count())
                .where(recent, Ticket.category.is_not(None))
                .group_by(Ticket.category)
            ).all()
        )
        outcome = Ticket.ai_response_meta["routing"]["outcome"].astext
        outcomes = dict(
            self.session.execute(
                select(outcome, func.count())
                .where(recent, Ticket.ai_response_meta.is_not(None))
                .group_by(outcome)
            ).all()
        )
        processed = sum(outcomes.values())

        decisions = dict(
            self.session.execute(
                select(ApprovalRecord.decision, func.count())
                .where(ApprovalRecord.created_at >= since)
                .group_by(ApprovalRecord.decision)
            ).all()
        )

        usage_rows = self.session.execute(
            select(
                LLMUsageRecord.operation,
                func.count(),
                func.count().filter(LLMUsageRecord.success.is_(False)),
                func.coalesce(func.sum(LLMUsageRecord.input_tokens), 0),
                func.coalesce(func.sum(LLMUsageRecord.output_tokens), 0),
                func.coalesce(func.sum(LLMUsageRecord.cost_usd), 0),
                func.coalesce(func.avg(LLMUsageRecord.latency_ms), 0),
            )
            .where(LLMUsageRecord.created_at >= since)
            .group_by(LLMUsageRecord.operation)
            .order_by(LLMUsageRecord.operation)
        ).all()
        ai_ops = [
            AICallStats(
                operation=op, calls=calls, failures=failures, input_tokens=int(tin),
                output_tokens=int(tout), cost_usd=round(float(cost), 6),
                avg_latency_ms=round(float(latency), 1),
            )
            for op, calls, failures, tin, tout, cost, latency in usage_rows
        ]
        ai_calls = sum(o.calls for o in ai_ops)

        return AnalyticsSummary(
            period_days=days,
            tickets_total=sum(by_status.values()),
            tickets_by_status={str(k): v for k, v in by_status.items()},
            tickets_by_category={str(k): v for k, v in by_category.items()},
            processed_by_ai=processed,
            routing_outcomes=outcomes,
            automation_rate=_rate(outcomes.get("auto_resolve", 0), processed),
            escalation_rate=_rate(outcomes.get("escalate", 0), processed),
            approval_decisions={str(k): v for k, v in decisions.items()},
            draft_acceptance_rate=_rate(decisions.get("approved", 0), sum(decisions.values())),
            ai_calls=ai_calls,
            ai_failure_rate=_rate(sum(o.failures for o in ai_ops), ai_calls),
            ai_cost_usd=round(sum(o.cost_usd for o in ai_ops), 6),
            ai_by_operation=ai_ops,
        )
