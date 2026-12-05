import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.logging_config import log_safe
from app.core.security import hash_password, verify_password
from app.models.ticket import Ticket, TicketEvent, TicketStatus
from app.models.user import Role, User
from app.services import auth as auth_service
from app.services.errors import Conflict, Forbidden, Invalid, NotFound, TooManyRequests

audit = logging.getLogger("supportflow.security")

MAX_PAGE_SIZE = 100
STAFF = (Role.TECHNICIAN, Role.ADMIN)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_user(db: Session, actor: User, email: str, password: str, role: Role) -> User:
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise Conflict("Email already registered")
    user = User(email=email, hashed_password=hash_password(password), role=role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # lost a race with a concurrent create
        db.rollback()
        raise Conflict("Email already registered") from None
    audit.info("user_created user_id=%s role=%s actor_id=%s", user.id, log_safe(role.value), actor.id)
    return user


def list_users(
    db: Session,
    *,
    role: Role | None,
    is_active: bool | None,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[User], int]:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = []
    if role is not None:
        conditions.append(User.role == role)
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))
    if q:
        conditions.append(func.lower(User.email).contains(q.strip().lower(), autoescape=True))
    total = db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    rows = db.scalars(
        select(User).where(*conditions).order_by(User.created_at.desc(), User.id).limit(limit).offset(offset)
    ).all()
    return list(rows), total


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def _lock_active_admins(db: Session) -> list[uuid.UUID]:
    # Fixed ordering => concurrent admin changes serialise instead of deadlocking.
    return list(
        db.scalars(
            select(User.id)
            .where(User.role == Role.ADMIN, User.is_active.is_(True))
            .order_by(User.id)
            .with_for_update()
        ).all()
    )


def _release_assignments(db: Session, actor: User, target: User) -> None:
    tickets = db.scalars(
        select(Ticket)
        .where(Ticket.assignee_id == target.id, Ticket.status != TicketStatus.CLOSED)
        .with_for_update()
    ).all()
    for ticket in tickets:
        ticket.assignee_id = None
        ticket.updated_at = _now()
        db.add(
            TicketEvent(
                ticket_id=ticket.id,
                actor_id=actor.id,
                event_type="assigned",
                old_value=str(target.id),
                new_value=None,
            )
        )


def update_user(
    db: Session, actor: User, user_id: uuid.UUID, role: Role | None, is_active: bool | None
) -> User:
    admin_ids = _lock_active_admins(db)
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise NotFound("User not found")
    if target.id == actor.id:
        raise Forbidden("You cannot change your own role or status")

    new_role = role if role is not None else target.role
    new_active = is_active if is_active is not None else target.is_active
    if new_role == target.role and new_active == target.is_active:
        return target

    was_staff = target.role in STAFF and target.is_active
    stays_admin = new_role is Role.ADMIN and new_active
    if target.role is Role.ADMIN and target.is_active and not stays_admin:
        if not any(i != target.id for i in admin_ids):
            raise Conflict("Cannot remove the last active administrator")

    old_role, old_active = target.role, target.is_active
    target.role, target.is_active = new_role, new_active
    target.updated_at = _now()

    lost_access = old_active and not new_active
    lost_staff = was_staff and not (new_role in STAFF and new_active)
    if lost_access or old_role is not new_role:
        auth_service.revoke_all_sessions(db, target.id)  # force re-login with new privileges
    if lost_staff:
        _release_assignments(db, actor, target)
    db.commit()
    audit.info(
        "user_updated user_id=%s role=%s->%s active=%s->%s actor_id=%s",
        target.id, log_safe(old_role.value), log_safe(new_role.value),
        log_safe(old_active), log_safe(new_active), actor.id,
    )
    return target


def change_own_password(db: Session, user: User, current: str, new: str) -> None:
    key = f"pwchange|{user.id}"
    wait = ratelimit.password_change.retry_after(key)
    if wait:
        raise TooManyRequests(headers={"Retry-After": str(wait)})
    if not verify_password(current, user.hashed_password):
        ratelimit.password_change.register_failure(key)
        audit.warning("password_change_failed user_id=%s", user.id)
        raise Invalid("Current password is incorrect")
    if verify_password(new, user.hashed_password):
        raise Invalid("New password must be different from the current one")
    ratelimit.password_change.reset(key)
    user.hashed_password = hash_password(new)
    user.updated_at = _now()
    auth_service.revoke_all_sessions(db, user.id)
    db.commit()
    audit.info("password_changed user_id=%s", user.id)


def admin_reset_password(db: Session, actor: User, user_id: uuid.UUID, new: str) -> None:
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise NotFound("User not found")
    target.hashed_password = hash_password(new)
    target.updated_at = _now()
    auth_service.revoke_all_sessions(db, target.id)
    db.commit()
    audit.info("password_reset user_id=%s actor_id=%s", target.id, actor.id)
