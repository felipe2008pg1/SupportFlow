import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas import user as schemas
from app.schemas.auth import UserOut
from app.services import users as service

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require_roles(Role.ADMIN)


@router.get("/me", response_model=UserOut)
def read_me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(
    body: schemas.PasswordChange,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    service.change_own_password(db, user, body.current_password, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: schemas.UserCreate,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> User:
    return service.create_user(db, admin, body.email, body.password, body.role)


@router.get("", response_model=schemas.UserList)
def list_users(
    role: Role | None = None,
    is_active: bool | None = None,
    q: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=20, ge=1, le=service.MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=100_000),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> dict:
    items, total = service.list_users(
        db, role=role, is_active=is_active, q=q, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID, _: User = Depends(admin_only), db: Session = Depends(get_db)
) -> User:
    return service.get_user(db, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: schemas.UserUpdate,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> User:
    return service.update_user(db, admin, user_id, body.role, body.is_active)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: uuid.UUID,
    body: schemas.PasswordReset,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> Response:
    service.admin_reset_password(db, admin, user_id, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})
