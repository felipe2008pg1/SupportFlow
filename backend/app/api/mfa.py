import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.qr import qr_rows
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas import mfa as schemas
from app.services import auth as auth_service
from app.services import mfa as service

router = APIRouter(prefix="/users", tags=["mfa"])
admin_only = require_roles(Role.ADMIN)
_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/me/mfa", response_model=schemas.MfaStatus)
def mfa_status(
    response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    response.headers.update(_NO_STORE)
    left = service.recovery_codes_left(db, user) if user.mfa_enabled else 0
    required = auth_service.mfa_required_by_policy(user)
    return {"enabled": user.mfa_enabled, "required": required, "recovery_codes_left": left}


@router.post("/me/mfa/setup", response_model=schemas.MfaSetupResponse)
def setup(
    body: schemas.MfaSetupRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    response.headers.update(_NO_STORE)
    secret, uri = service.begin_enrolment(db, user, body.password)
    return {"secret": secret, "otpauth_uri": uri, "qr_rows": qr_rows(uri)}


@router.post("/me/mfa/enable", response_model=schemas.RecoveryCodesResponse)
def enable(
    body: schemas.MfaConfirmRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    response.headers.update(_NO_STORE)
    return {"recovery_codes": service.confirm_enrolment(db, user, body.code)}


@router.post("/me/mfa/recovery-codes", response_model=schemas.RecoveryCodesResponse)
def regenerate_recovery_codes(
    body: schemas.MfaProofRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    response.headers.update(_NO_STORE)
    return {"recovery_codes": service.regenerate_recovery_codes(db, user, body.password, body.code)}


@router.post("/me/mfa/disable", status_code=status.HTTP_204_NO_CONTENT)
def disable(
    body: schemas.MfaProofRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    service.disable(db, user, body.password, body.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=_NO_STORE)


@router.post("/{user_id}/mfa/reset", status_code=status.HTTP_204_NO_CONTENT)
def admin_reset(
    user_id: uuid.UUID,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> Response:
    service.admin_reset(db, admin, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=_NO_STORE)
