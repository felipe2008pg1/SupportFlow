from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas.analytics import AnalyticsSummary
from app.services import analytics as service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
def summary(
    response: Response,
    days: int = Query(default=30, ge=1, le=service.MAX_DAYS),
    user: User = Depends(require_roles(Role.TECHNICIAN, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return service.summary(db, user, days)
