"""Operational metrics for the dashboard."""

from pydantic import BaseModel


class AICallStats(BaseModel):
    operation: str
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    avg_latency_ms: float


class AnalyticsSummary(BaseModel):
    period_days: int
    tickets_total: int
    tickets_by_status: dict[str, int]
    tickets_by_category: dict[str, int]
    processed_by_ai: int
    routing_outcomes: dict[str, int]
    automation_rate: float | None   # auto-resolved / processed ("deflection rate")
    escalation_rate: float | None   # escalated / processed
    approval_decisions: dict[str, int]
    draft_acceptance_rate: float | None  # approved unchanged / all decisions
    ai_calls: int
    ai_failure_rate: float | None
    ai_cost_usd: float
    ai_by_operation: list[AICallStats]
