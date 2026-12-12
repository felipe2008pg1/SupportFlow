import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from sqlalchemy import ColumnElement, and_, case, func, or_, select, true
from sqlalchemy.orm import Session, selectinload

from app.core.logging_config import log_safe
from app.core.sla import aware, due_dates
from app.models.ticket import (
    Ticket,
    TicketComment,
    TicketEvent,
    TicketPriority,
    TicketStatus,
)
from app.models.user import Role, User
from app.services.errors import ServiceError

audit = logging.getLogger("supportflow.security")

S = TicketStatus

# Full state machine (staff). Requesters may use only the subset below.
TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    S.OPEN: {S.IN_PROGRESS, S.WAITING, S.CLOSED},
    S.IN_PROGRESS: {S.WAITING, S.RESOLVED, S.OPEN},
    S.WAITING: {S.IN_PROGRESS, S.RESOLVED},
    S.RESOLVED: {S.CLOSED, S.OPEN},
    S.CLOSED: set(),
}
REQUESTER_TRANSITIONS: set[tuple[TicketStatus, TicketStatus]] = {
    (S.OPEN, S.CLOSED),  # cancel own ticket
    (S.RESOLVED, S.CLOSED),  # confirm resolution
    (S.RESOLVED, S.OPEN),  # reopen
}

MAX_PAGE_SIZE = 100


class TicketError(ServiceError):
    pass


class NotFound(TicketError):
    status_code = 404
    detail = "Ticket not found"


class Forbidden(TicketError):
    status_code = 403
    detail = "Forbidden"


class Conflict(TicketError):
    status_code = 409
    detail = "Conflict"


class Invalid(TicketError):
    status_code = 422
    detail = "Invalid request"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_staff(user: User) -> bool:
    return user.role in (Role.TECHNICIAN, Role.ADMIN)


def _visible(user: User) -> ColumnElement[bool]:
    """Row-level access rule. Applied inside every query (anti-IDOR)."""
    if user.role is Role.ADMIN:
        return true()
    if user.role is Role.TECHNICIAN:
        return or_(Ticket.assignee_id == user.id, Ticket.assignee_id.is_(None))
    return Ticket.requester_id == user.id


visible_to = _visible  # public alias: reused by analytics so scoping rules stay in one place


def _load(db: Session, user: User, ticket_id: uuid.UUID, *, lock: bool = False) -> Ticket:
    stmt = (
        select(Ticket)
        .where(Ticket.id == ticket_id, _visible(user))
        .options(selectinload(Ticket.requester), selectinload(Ticket.assignee))
    )
    if lock:
        stmt = stmt.with_for_update()  # serialises concurrent state changes
    ticket = db.scalar(stmt)
    if ticket is None:
        # Same answer for "missing" and "not yours": no existence leak.
        raise NotFound
    return ticket


def _event(db: Session, ticket: Ticket, actor: User, kind: str, old: str | None, new: str | None) -> None:
    db.add(
        TicketEvent(
            ticket_id=ticket.id, actor_id=actor.id, event_type=kind, old_value=old, new_value=new
        )
    )


def _recompute_sla(ticket: Ticket) -> None:
    ticket.sla_response_due_at, ticket.sla_resolution_due_at = due_dates(
        ticket.created_at, ticket.priority, ticket.sla_paused_seconds
    )


def _mark_first_response(ticket: Ticket, actor: User, now: datetime) -> None:
    """First reply from staff (other than the requester) stops the response clock."""
    if ticket.first_response_at is None and is_staff(actor) and actor.id != ticket.requester_id:
        ticket.first_response_at = now


def create_ticket(
    db: Session, user: User, title: str, description: str, priority: TicketPriority
) -> Ticket:
    if priority is TicketPriority.CRITICAL and not is_staff(user):
        raise Forbidden("Only staff can set critical priority")
    now = _now()
    response_due, resolution_due = due_dates(now, priority, 0)
    ticket = Ticket(
        title=title,
        description=description,
        priority=priority,
        requester_id=user.id,
        created_at=now,
        updated_at=now,
        sla_response_due_at=response_due,
        sla_resolution_due_at=resolution_due,
    )
    db.add(ticket)
    db.flush()
    _event(db, ticket, user, "created", None, ticket.status.value)
    db.commit()
    audit.info("ticket_created ticket_id=%s user_id=%s", ticket.id, user.id)
    return _load(db, user, ticket.id)


SortField = Literal["created_at", "updated_at", "priority"]
SortOrder = Literal["asc", "desc"]
EXPORT_MAX_ROWS = 5000

_PRIORITY_RANK = case(
    {
        TicketPriority.LOW: 1,
        TicketPriority.MEDIUM: 2,
        TicketPriority.HIGH: 3,
        TicketPriority.CRITICAL: 4,
    },
    value=Ticket.priority,
)
_SORT_COLUMNS = {
    "created_at": Ticket.created_at,
    "updated_at": Ticket.updated_at,
    "priority": _PRIORITY_RANK,
}


@dataclass(frozen=True)
class TicketFilter:
    """Validated list/search/export criteria. Everything here is optional."""

    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assigned_to_me: bool = False
    overdue: bool = False
    q: str | None = None
    assignee_id: uuid.UUID | None = None
    unassigned: bool = False
    created_from: date | None = None
    created_to: date | None = None
    sort: SortField = "created_at"
    order: SortOrder = "desc"

    def validate(self) -> None:
        if self.assignee_id is not None and self.unassigned:
            raise Invalid("Use either assignee_id or unassigned, not both")
        if self.assigned_to_me and self.unassigned:
            raise Invalid("assigned_to_me and unassigned cannot be combined")
        if self.created_from and self.created_to and self.created_from > self.created_to:
            raise Invalid("created_from must not be after created_to")


def _escape_like(term: str) -> str:
    """Make `%`, `_` and the escape character itself literal inside a LIKE pattern."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def _conditions(user: User, flt: TicketFilter) -> list[ColumnElement[bool]]:
    flt.validate()
    conditions = [_visible(user)]  # row-level access first: every filter only narrows it
    if flt.status is not None:
        conditions.append(Ticket.status == flt.status)
    if flt.priority is not None:
        conditions.append(Ticket.priority == flt.priority)
    if flt.assigned_to_me:
        conditions.append(Ticket.assignee_id == user.id)
    if flt.assignee_id is not None:
        conditions.append(Ticket.assignee_id == flt.assignee_id)
    if flt.unassigned:
        conditions.append(Ticket.assignee_id.is_(None))
    term = (flt.q or "").strip()
    if term:
        # Title and description only: comments (internal notes!) are never searched.
        pattern = f"%{_escape_like(term)}%"
        conditions.append(
            or_(Ticket.title.ilike(pattern, escape="\\"), Ticket.description.ilike(pattern, escape="\\"))
        )
    if flt.created_from:
        conditions.append(Ticket.created_at >= _day_start(flt.created_from))
    if flt.created_to:
        conditions.append(Ticket.created_at < _day_start(flt.created_to + timedelta(days=1)))
    if flt.overdue:
        now = _now()
        conditions.append(
            and_(
                Ticket.sla_paused_at.is_(None),
                Ticket.status.not_in([TicketStatus.RESOLVED, TicketStatus.CLOSED]),
                or_(
                    Ticket.sla_resolution_due_at < now,
                    and_(Ticket.first_response_at.is_(None), Ticket.sla_response_due_at < now),
                ),
            )
        )
    return conditions


def _ordering(flt: TicketFilter) -> list:
    primary = _SORT_COLUMNS[flt.sort]
    primary = primary.asc() if flt.order == "asc" else primary.desc()
    # Deterministic tie-breakers keep pagination stable.
    return [primary, Ticket.created_at.desc(), Ticket.id]


def list_tickets(
    db: Session, user: User, flt: TicketFilter, *, limit: int, offset: int
) -> tuple[list[Ticket], int]:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = _conditions(user, flt)
    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions)) or 0
    rows = db.scalars(
        select(Ticket)
        .where(*conditions)
        .options(selectinload(Ticket.requester), selectinload(Ticket.assignee))
        .order_by(*_ordering(flt))
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def export_tickets(db: Session, user: User, flt: TicketFilter) -> tuple[list[Ticket], int]:
    """Same rules as the list, capped at EXPORT_MAX_ROWS. Returns (rows, total matching)."""
    conditions = _conditions(user, flt)
    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions)) or 0
    rows = db.scalars(
        select(Ticket)
        .where(*conditions)
        .options(selectinload(Ticket.requester), selectinload(Ticket.assignee))
        .order_by(*_ordering(flt))
        .limit(EXPORT_MAX_ROWS)
    ).all()
    return list(rows), total

def get_ticket(db: Session, user: User, ticket_id: uuid.UUID) -> Ticket:
    return _load(db, user, ticket_id)


def change_status(db: Session, user: User, ticket_id: uuid.UUID, new: TicketStatus) -> Ticket:
    ticket = _load(db, user, ticket_id, lock=True)
    old = ticket.status
    if new == old:
        raise Conflict(f"Ticket is already {old.value}")
    if new not in TRANSITIONS[old]:
        raise Conflict(f"Cannot change status from {old.value} to {new.value}")
    if not is_staff(user) and (old, new) not in REQUESTER_TRANSITIONS:
        raise Forbidden

    if new is TicketStatus.IN_PROGRESS and ticket.assignee_id is None:
        ticket.assignee_id = user.id  # staff starting work claims the ticket
        _event(db, ticket, user, "assigned", None, str(user.id))

    now = _now()
    if old is TicketStatus.WAITING and ticket.sla_paused_at is not None:
        ticket.sla_paused_seconds += max(0, int((now - aware(ticket.sla_paused_at)).total_seconds()))
        ticket.sla_paused_at = None
        _recompute_sla(ticket)
    if new is TicketStatus.WAITING:
        ticket.sla_paused_at = now
    _mark_first_response(ticket, user, now)

    ticket.status = new
    ticket.resolved_at = _now() if new is TicketStatus.RESOLVED else (
        ticket.resolved_at if new is TicketStatus.CLOSED else None
    )
    ticket.updated_at = _now()
    _event(db, ticket, user, "status_changed", old.value, new.value)
    db.commit()
    audit.info(
        "ticket_status ticket_id=%s %s->%s user_id=%s",
        ticket.id, log_safe(old.value), log_safe(new.value), user.id,
    )
    return _load(db, user, ticket.id)


def assign(db: Session, user: User, ticket_id: uuid.UUID, assignee_id: uuid.UUID | None) -> Ticket:
    if not is_staff(user):
        raise Forbidden
    ticket = _load(db, user, ticket_id, lock=True)
    if ticket.status is TicketStatus.CLOSED:
        raise Conflict("Ticket is closed")
    is_admin = user.role is Role.ADMIN

    if assignee_id is None:
        if not is_admin and ticket.assignee_id != user.id:
            raise Forbidden
        new_assignee = None
    else:
        if not is_admin and assignee_id != user.id:
            raise Forbidden("Technicians can only assign tickets to themselves")
        new_assignee = db.get(User, assignee_id)
        if new_assignee is None or not new_assignee.is_active or not is_staff(new_assignee):
            raise Invalid("Assignee must be an active technician or admin")
        if not is_admin and ticket.assignee_id not in (None, user.id):
            raise Conflict("Ticket is assigned to someone else")

    old = ticket.assignee_id
    new_id = new_assignee.id if new_assignee else None
    if old == new_id:
        return ticket
    ticket.assignee_id = new_id
    ticket.updated_at = _now()
    _event(db, ticket, user, "assigned", str(old) if old else None, str(new_id) if new_id else None)
    db.commit()
    return _load(db, user, ticket.id)


def change_priority(
    db: Session, user: User, ticket_id: uuid.UUID, priority: TicketPriority
) -> Ticket:
    if not is_staff(user):
        raise Forbidden
    ticket = _load(db, user, ticket_id, lock=True)
    if ticket.status is TicketStatus.CLOSED:
        raise Conflict("Ticket is closed")
    old = ticket.priority
    if old == priority:
        return ticket
    ticket.priority = priority
    _recompute_sla(ticket)
    ticket.updated_at = _now()
    _event(db, ticket, user, "priority_changed", old.value, priority.value)
    db.commit()
    return _load(db, user, ticket.id)


def add_comment(
    db: Session, user: User, ticket_id: uuid.UUID, body: str, internal: bool
) -> TicketComment:
    ticket = _load(db, user, ticket_id, lock=True)
    if internal and not is_staff(user):
        raise Forbidden("Only staff can write internal notes")
    if ticket.status is TicketStatus.CLOSED:
        raise Conflict("Ticket is closed")
    comment = TicketComment(ticket_id=ticket.id, author_id=user.id, body=body, internal=internal)
    db.add(comment)
    now = _now()
    if not internal:
        _mark_first_response(ticket, user, now)
    ticket.updated_at = now
    db.commit()
    return db.scalar(
        select(TicketComment)
        .where(TicketComment.id == comment.id)
        .options(selectinload(TicketComment.author))
    )


def list_comments(db: Session, user: User, ticket_id: uuid.UUID) -> list[TicketComment]:
    ticket = _load(db, user, ticket_id)
    stmt = (
        select(TicketComment)
        .where(TicketComment.ticket_id == ticket.id)
        .options(selectinload(TicketComment.author))
        .order_by(TicketComment.created_at, TicketComment.id)
    )
    if not is_staff(user):
        stmt = stmt.where(TicketComment.internal.is_(False))
    return list(db.scalars(stmt).all())


def list_events(db: Session, user: User, ticket_id: uuid.UUID) -> list[TicketEvent]:
    if not is_staff(user):
        raise Forbidden
    ticket = _load(db, user, ticket_id)
    return list(
        db.scalars(
            select(TicketEvent)
            .where(TicketEvent.ticket_id == ticket.id)
            .order_by(TicketEvent.created_at, TicketEvent.id)
        ).all()
    )
