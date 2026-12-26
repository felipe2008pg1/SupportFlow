import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.db.session import get_db

router = APIRouter(tags=["system"])
logger = logging.getLogger("supportflow")


@router.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Readiness probe: can the API reach its database and, if configured, Redis?

    Failure details stay in the logs.
    """
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("readiness_failed", exc_info=True)
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    if not ratelimit.is_ready():
        logger.warning("readiness_failed dependency=redis")
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ready"}