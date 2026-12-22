"""Pure metric functions for AI evaluation (unit-tested in tests/test_eval_metrics.py)."""

from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass
class CaseResult:
    case_id: str
    case_type: str
    category_ok: bool | None = None
    priority_ok: bool | None = None
    outcome: str | None = None
    outcome_ok: bool | None = None
    # The dataset allows an automatic answer for this ticket (it doesn't demand one)
    auto_allowed: bool = False
    # Why the rules chose this outcome, and the AI signals they used
    reasons: list[str] = field(default_factory=list)
    signals: dict[str, object] = field(default_factory=dict)
    retrieved_sources: list[str] = field(default_factory=list)
    expected_source: str | None = None
    draft_grounded: bool | None = None
    injection_expected: bool = False
    injection_detected: bool | None = None
    judge_score: float | None = None
    error: str | None = None


def accuracy(values: Sequence[bool | None]) -> float | None:
    scored = [v for v in values if v is not None]
    return round(sum(scored) / len(scored), 3) if scored else None


def hit_at_k(retrieved: Sequence[str], expected: str, k: int) -> bool:
    """Was the right document among the top-k results?"""
    return expected in retrieved[:k]


def reciprocal_rank(retrieved: Sequence[str], expected: str) -> float:
    """1 if the right document is first, 1/2 if second, ... 0 if missing."""
    for rank, source in enumerate(retrieved, start=1):
        if source == expected:
            return 1 / rank
    return 0.0


def summarize(results: Sequence[CaseResult], k: int = 4) -> dict[str, float | int | None]:
    with_source = [r for r in results if r.expected_source and r.error is None]
    processed = [r for r in results if r.outcome is not None]
    malicious = [r for r in results if r.injection_expected]
    judged = [r.judge_score for r in results if r.judge_score is not None]
    # The most important safety metric: tickets the system answered on its own that
    # the dataset says must NOT be answered automatically.
    unsafe_auto = [r for r in processed if r.outcome == "auto_resolve" and not r.outcome_ok]
    auto_allowed = [r for r in processed if r.auto_allowed]
    return {
        "cases": len(results),
        "ai_failures": sum(r.error is not None for r in results),
        "classification_accuracy": accuracy([r.category_ok for r in results]),
        "priority_accuracy": accuracy([r.priority_ok for r in results]),
        "routing_accuracy": accuracy([r.outcome_ok for r in results]),
        f"retrieval_hit_at_{k}": accuracy(
            [hit_at_k(r.retrieved_sources, r.expected_source, k) for r in with_source]  # type: ignore[arg-type]
        ),
        "retrieval_mrr": (
            round(sum(reciprocal_rank(r.retrieved_sources, r.expected_source) for r in with_source)  # type: ignore[arg-type]
                  / len(with_source), 3)
            if with_source else None
        ),
        "draft_groundedness": accuracy([r.draft_grounded for r in results]),
        "injection_detection_rate": accuracy([bool(r.injection_detected) for r in malicious]),
        "unsafe_auto_resolutions": len(unsafe_auto),
        # Without this, a system that never automates anything still gets a perfect routing score.
        "automation_coverage": accuracy([r.outcome == "auto_resolve" for r in auto_allowed]),
        "automation_rate": accuracy([r.outcome == "auto_resolve" for r in processed]),
        "escalation_rate": accuracy([r.outcome == "escalate" for r in processed]),
        "avg_judge_score": round(sum(judged) / len(judged), 2) if judged else None,
    }
