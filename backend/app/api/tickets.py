import logging
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.ticket import Ticket, TicketComment, TicketEvent, TicketPriority, TicketStatus
from app.models.user import Role, User
from app.schemas import ticket as schemas
from app.services import export as export_service
from app.services import tickets as service

router = APIRouter(prefix="/tickets", tags=["tickets"])
audit = logging.getLogger("supportflow.security")
staff_only = require_roles(Role.TECHNICIAN, Role.ADMIN)


def ticket_filter(
    status_: TicketStatus | None = Query(default=None, alias="status"),
    priority: TicketPriority | None = None,
    assigned_to_me: bool = False,
    overdue: bool = False,
    q: str | None = Query(default=None, max_length=100),
    assignee_id: uuid.UUID | None = None,
    unassigned: bool = False,
    created_from: date | None = None,
    created_to: date | None = None,
    sort: service.SortField = "created_at",
    order: service.SortOrder = "desc",
) -> service.TicketFilter:
    """Query-string criteria shared by the list and the CSV export."""
    return service.TicketFilter(
        status=status_,
        priority=priority,
        assigned_to_me=assigned_to_me,
        overdue=overdue,
        q=q,
        assignee_id=assignee_id,
        unassigned=unassigned,
        created_from=created_from,
        created_to=created_to,
        sort=sort,
        order=order,
    )


@router.post("", response_model=schemas.TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    body: schemas.TicketCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.create_ticket(db, user, body.title, body.description, body.priority)


@router.get("", response_model=schemas.TicketList)
def list_tickets(
    flt: service.TicketFilter = Depends(ticket_filter),
    limit: int = Query(default=20, ge=1, le=service.MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=100_000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    items, total = service.list_tickets(db, user, flt, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# Declared before "/{ticket_id}" so "export.csv" is never parsed as an id.
@router.get("/export.csv")
def export_tickets_csv(
    flt: service.TicketFilter = Depends(ticket_filter),
    user: User = Depends(staff_only),
    db: Session = Depends(get_db),
) -> Response:
    rows, total = service.export_tickets(db, user, flt)
    audit.info("tickets_exported user_id=%s rows=%s total=%s", user.id, len(rows), total)
    body = ("\ufeff" + export_service.tickets_to_csv(rows)).encode("utf-8")  # BOM: Excel reads UTF-8
    day = datetime.now(timezone.utc).date().isoformat()
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="tickets-{day}.csv"',
            "Cache-Control": "no-store",
            "X-Total-Count": str(total),
            "X-Export-Truncated": "true" if total > len(rows) else "false",
        },
    )


@router.get("/{ticket_id}", response_model=schemas.TicketOut)
def get_ticket(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.get_ticket(db, user, ticket_id)


@router.patch("/{ticket_id}", response_model=schemas.TicketOut)
def update_priority(
    ticket_id: uuid.UUID,
    body: schemas.TicketPriorityUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.change_priority(db, user, ticket_id, body.priority)


@router.post("/{ticket_id}/status", response_model=schemas.TicketOut)
def update_status(
    ticket_id: uuid.UUID,
    body: schemas.TicketStatusUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.change_status(db, user, ticket_id, body.status)


@router.post("/{ticket_id}/assign", response_model=schemas.TicketOut)
def assign_ticket(
    ticket_id: uuid.UUID,
    body: schemas.TicketAssign,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.assign(db, user, ticket_id, body.assignee_id)


@router.post(
    "/{ticket_id}/comments",
    response_model=schemas.CommentOut,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    ticket_id: uuid.UUID,
    body: schemas.CommentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketComment:
    return service.add_comment(db, user, ticket_id, body.body, body.internal)


@router.get("/{ticket_id}/comments", response_model=list[schemas.CommentOut])
def list_comments(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TicketComment]:
    return service.list_comments(db, user, ticket_id)


@router.get("/{ticket_id}/events", response_model=list[schemas.EventOut])
def list_events(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TicketEvent]:
    return service.list_events(db, user, ticket_id)
