import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, StringConstraints
from typing_extensions import Annotated

from app.core.sla import SlaStatus
from app.models.ticket import TicketPriority, TicketStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
CommentBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketCreate(_Strict):
    title: Title
    description: Description
    priority: TicketPriority = TicketPriority.MEDIUM


class TicketPriorityUpdate(_Strict):
    priority: TicketPriority


class TicketStatusUpdate(_Strict):
    status: TicketStatus


class TicketAssign(_Strict):
    assignee_id: uuid.UUID | None


class CommentCreate(_Strict):
    body: CommentBody
    internal: bool = False


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str


class SlaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    response_due_at: datetime
    resolution_due_at: datetime
    response_status: SlaStatus
    resolution_status: SlaStatus
    paused: bool


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str
    status: TicketStatus
    priority: TicketPriority
    requester: UserBrief
    assignee: UserBrief | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    first_response_at: datetime | None
    sla: SlaOut


class TicketList(BaseModel):
    items: list[TicketOut]
    total: int
    limit: int
    offset: int


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author: UserBrief
    body: str
    internal: bool
    created_at: datetime


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_id: uuid.UUID
    event_type: str
    old_value: str | None
    new_value: str | None
    created_at: datetime


