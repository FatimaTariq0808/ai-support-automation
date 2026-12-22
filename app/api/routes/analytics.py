"""Operational metrics: automation/deflection, escalation, approvals, AI cost and failures."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.schemas.analytics import AnalyticsSummary
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
def summary(db: DbSession, days: Annotated[int, Query(ge=1, le=365)] = 30) -> AnalyticsSummary:
    return AnalyticsService(db).summary(days)
