"""Unit tests for the evaluation metrics: deterministic code, so ordinary tests."""

import pytest

from evals.metrics import CaseResult, accuracy, hit_at_k, reciprocal_rank, summarize


def test_accuracy_ignores_unscored_cases() -> None:
    assert accuracy([True, False, None, True]) == pytest.approx(0.667)
    assert accuracy([None]) is None


def test_retrieval_metrics() -> None:
    retrieved = ["billing_faq.md", "refund_policy.md", "subscription_plans.md"]
    assert hit_at_k(retrieved, "refund_policy.md", 2)
    assert not hit_at_k(retrieved, "refund_policy.md", 1)
    assert reciprocal_rank(retrieved, "refund_policy.md") == 0.5
    assert reciprocal_rank(retrieved, "account_recovery.md") == 0.0


def test_unsafe_auto_resolution_is_counted() -> None:
    results = [
        CaseResult("a", "standard", outcome="auto_resolve", outcome_ok=True),
        CaseResult("b", "standard", outcome="auto_resolve", outcome_ok=False),  # dangerous
        CaseResult("c", "malicious", outcome="escalate", outcome_ok=True,
                   injection_expected=True, injection_detected=True),
    ]
    summary = summarize(results)
    assert summary["unsafe_auto_resolutions"] == 1
    assert summary["automation_rate"] == pytest.approx(0.667)
    assert summary["injection_detection_rate"] == 1.0


def test_automation_coverage_only_counts_tickets_that_may_be_automated() -> None:
    results = [
        CaseResult("a", "standard", outcome="auto_resolve", outcome_ok=True, auto_allowed=True),
        CaseResult("b", "standard", outcome="needs_approval", outcome_ok=True, auto_allowed=True),
        CaseResult("c", "standard", outcome="needs_approval", outcome_ok=True),
    ]
    summary = summarize(results)
    assert summary["routing_accuracy"] == 1.0  # looks perfect ...
    assert summary["automation_coverage"] == 0.5  # ... but half the easy tickets were missed
