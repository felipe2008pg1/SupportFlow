"""SLA policy and status computation.

Clock model (wall-clock, not business hours):
  due = created_at + policy window + total time spent in `waiting`.
`waiting` (ticket is blocked on the requester) pauses the clock.
"""
import enum
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.models.ticket import TicketPriority, TicketStatus

AT_RISK_FRACTION = 0.2  # "at risk" once <= 20% of the allowed window remains


@dataclass(frozen=True)
class SlaPolicy:
    response: timedelta
    resolution: timedelta


POLICIES: dict[TicketPriority, SlaPolicy] = {
    TicketPriority.CRITICAL: SlaPolicy(timedelta(minutes=15), timedelta(hours=4)),
    TicketPriority.HIGH: SlaPolicy(timedelta(hours=1), timedelta(hours=8)),
    TicketPriority.MEDIUM: SlaPolicy(timedelta(hours=4), timedelta(hours=24)),
    TicketPriority.LOW: SlaPolicy(timedelta(hours=8), timedelta(hours=72)),
}


class SlaStatus(str, enum.Enum):
    OK = "ok"
    AT_RISK = "at_risk"
    BREACHED = "breached"
    MET = "met"
    MET_LATE = "met_late"
    PAUSED = "paused"
    NOT_APPLICABLE = "not_applicable"


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def due_dates(
    created_at: datetime, priority: TicketPriority, paused_seconds: int
) -> tuple[datetime, datetime]:
    policy = POLICIES[priority]
    pause = timedelta(seconds=paused_seconds)
    created = aware(created_at)
    return created + policy.response + pause, created + policy.resolution + pause


def _status(
    now: datetime,
    created_at: datetime,
    due: datetime,
    done_at: datetime | None,
    *,
    paused: bool,
    closed: bool,
) -> SlaStatus:
    due = aware(due)
    if done_at is not None:
        return SlaStatus.MET if aware(done_at) <= due else SlaStatus.MET_LATE
    if closed:
        return SlaStatus.NOT_APPLICABLE
    if paused:
        return SlaStatus.PAUSED
    if now > due:
        return SlaStatus.BREACHED
    if due - now <= (due - aware(created_at)) * AT_RISK_FRACTION:
        return SlaStatus.AT_RISK
    return SlaStatus.OK


def compute_sla(ticket, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    paused = ticket.sla_paused_at is not None
    closed = ticket.status is TicketStatus.CLOSED
    return {
        "response_due_at": aware(ticket.sla_response_due_at),
        "resolution_due_at": aware(ticket.sla_resolution_due_at),
        "response_status": _status(
            now, ticket.created_at, ticket.sla_response_due_at, ticket.first_response_at,
            paused=paused, closed=closed,
        ),
        "resolution_status": _status(
            now, ticket.created_at, ticket.sla_resolution_due_at, ticket.resolved_at,
            paused=paused, closed=closed,
        ),
        "paused": paused,
    }
