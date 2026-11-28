from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.ticket import UserBrief


class Totals(BaseModel):
    created: int
    resolved: int
    open_now: int


class SlaCounts(BaseModel):
    met: int
    met_late: int
    breached: int
    compliance_rate: float | None  # met / (met + met_late + breached); null when no data


class SlaSummary(BaseModel):
    response: SlaCounts
    resolution: SlaCounts


class WorkloadItem(BaseModel):
    assignee: UserBrief | None  # null = unassigned
    open_tickets: int


class DailyCount(BaseModel):
    date: date
    count: int


class AnalyticsSummary(BaseModel):
    period_days: int
    generated_at: datetime
    totals: Totals
    by_status: dict[str, int]
    by_priority: dict[str, int]
    sla: SlaSummary
    avg_first_response_seconds: float | None
    avg_resolution_seconds: float | None
    workload: list[WorkloadItem]
    daily_created: list[DailyCount]
