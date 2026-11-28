from datetime import date, datetime, timedelta, timezone

from sqlalchemy import ColumnElement, and_, case, func, select
from sqlalchemy.orm import Session

from app.models.ticket import Ticket, TicketPriority, TicketStatus
from app.models.user import User
from app.services.tickets import visible_to

MAX_DAYS = 365
_FINISHED = [TicketStatus.RESOLVED, TicketStatus.CLOSED]


def _count(cond: ColumnElement[bool]):
    return func.coalesce(func.sum(case((cond, 1), else_=0)), 0)


def _seconds(db: Session, end, start):
    """Portable (end - start) in seconds."""
    if db.get_bind().dialect.name == "postgresql":
        return func.extract("epoch", end - start)
    return (func.julianday(end) - func.julianday(start)) * 86400


def _sla_counts(met: int, late: int, breached: int) -> dict:
    total = met + late + breached
    return {
        "met": met,
        "met_late": late,
        "breached": breached,
        "compliance_rate": round(met / total, 4) if total else None,
    }


def summary(db: Session, user: User, days: int) -> dict:
    days = max(1, min(days, MAX_DAYS))
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    vis = visible_to(user)
    in_period = and_(vis, Ticket.created_at >= since)

    created = db.scalar(select(func.count()).select_from(Ticket).where(in_period)) or 0
    resolved = (
        db.scalar(
            select(func.count()).select_from(Ticket).where(vis, Ticket.resolved_at >= since)
        )
        or 0
    )
    open_now = (
        db.scalar(
            select(func.count()).select_from(Ticket).where(vis, Ticket.status.not_in(_FINISHED))
        )
        or 0
    )

    by_status = {s.value: 0 for s in TicketStatus}
    for status, n in db.execute(
        select(Ticket.status, func.count()).where(vis).group_by(Ticket.status)
    ):
        by_status[status.value] = n

    by_priority = {p.value: 0 for p in TicketPriority}
    for priority, n in db.execute(
        select(Ticket.priority, func.count()).where(in_period).group_by(Ticket.priority)
    ):
        by_priority[priority.value] = n

    # An SLA is "breached" only while it is still running (not paused, not finished)
    # and past due; this mirrors app.core.sla.compute_sla.
    running = and_(Ticket.status != TicketStatus.CLOSED, Ticket.sla_paused_at.is_(None))
    resp_done, res_done = Ticket.first_response_at.is_not(None), Ticket.resolved_at.is_not(None)
    row = db.execute(
        select(
            _count(and_(resp_done, Ticket.first_response_at <= Ticket.sla_response_due_at)),
            _count(and_(resp_done, Ticket.first_response_at > Ticket.sla_response_due_at)),
            _count(and_(~resp_done, running, Ticket.sla_response_due_at < now)),
            _count(and_(res_done, Ticket.resolved_at <= Ticket.sla_resolution_due_at)),
            _count(and_(res_done, Ticket.resolved_at > Ticket.sla_resolution_due_at)),
            _count(and_(~res_done, running, Ticket.sla_resolution_due_at < now)),
        ).where(in_period)
    ).one()
    sla = {
        "response": _sla_counts(*(int(v) for v in row[0:3])),
        "resolution": _sla_counts(*(int(v) for v in row[3:6])),
    }

    avg_response = db.scalar(
        select(func.avg(_seconds(db, Ticket.first_response_at, Ticket.created_at))).where(
            in_period, Ticket.first_response_at.is_not(None)
        )
    )
    avg_resolution = db.scalar(
        select(func.avg(_seconds(db, Ticket.resolved_at, Ticket.created_at))).where(
            vis, Ticket.resolved_at >= since
        )
    )

    load = dict(
        db.execute(
            select(Ticket.assignee_id, func.count())
            .where(vis, Ticket.status.not_in(_FINISHED))
            .group_by(Ticket.assignee_id)
        ).all()
    )
    people = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_([k for k in load if k is not None])))
    }
    workload = sorted(
        (
            {"assignee": people.get(k) if k is not None else None, "open_tickets": n}
            for k, n in load.items()
            if k is None or k in people
        ),
        key=lambda i: (-i["open_tickets"], i["assignee"].email if i["assignee"] else ""),
    )

    per_day = {
        str(d): n
        for d, n in db.execute(
            select(func.date(Ticket.created_at), func.count())
            .where(in_period)
            .group_by(func.date(Ticket.created_at))
        )
    }
    first_day: date = since.date()
    daily = [
        {"date": first_day + timedelta(days=i), "count": per_day.get(str(first_day + timedelta(days=i)), 0)}
        for i in range((now.date() - first_day).days + 1)
    ]

    return {
        "period_days": days,
        "generated_at": now,
        "totals": {"created": created, "resolved": resolved, "open_now": open_now},
        "by_status": by_status,
        "by_priority": by_priority,
        "sla": sla,
        "avg_first_response_seconds": float(avg_response) if avg_response is not None else None,
        "avg_resolution_seconds": float(avg_resolution) if avg_resolution is not None else None,
        "workload": workload,
        "daily_created": daily,
    }
