import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.ticket import Ticket, TicketComment, TicketEvent, TicketPriority, TicketStatus
from app.models.user import User
from app.schemas import ticket as schemas
from app.services import tickets as service

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post("", response_model=schemas.TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    body: schemas.TicketCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Ticket:
    return service.create_ticket(db, user, body.title, body.description, body.priority)


@router.get("", response_model=schemas.TicketList)
def list_tickets(
    status_: TicketStatus | None = Query(default=None, alias="status"),
    priority: TicketPriority | None = None,
    assigned_to_me: bool = False,
    overdue: bool = False,
    limit: int = Query(default=20, ge=1, le=service.MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=100_000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    items, total = service.list_tickets(
        db,
        user,
        status=status_,
        priority=priority,
        assigned_to_me=assigned_to_me,
        overdue=overdue,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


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
