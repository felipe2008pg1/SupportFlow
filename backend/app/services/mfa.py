import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.core import crypto, ratelimit, totp
from app.core.config import get_settings
from app.core.security import verify_password
from app.models.mfa import MfaRecoveryCode
from app.models.user import User
from app.services import auth as auth_service
from app.services.errors import Conflict, Forbidden, Invalid, NotFound, TooManyRequests

audit = logging.getLogger("supportflow.security")

RECOVERY_CODE_COUNT = 10
_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
_RECOVERY_LEN = 16  # 16 base32 chars = 80 bits


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize(code: str) -> str:
    return code.strip().replace(" ", "").replace("-", "").upper()


def _hash_recovery(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("ascii", "ignore")).hexdigest()


def _new_recovery_code() -> str:
    raw = "".join(secrets.choice(_B32) for _ in range(_RECOVERY_LEN))
    return "-".join(raw[i : i + 4] for i in range(0, _RECOVERY_LEN, 4))


def _lock(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise NotFound("User not found")
    return user


def _limit_key(user_id: uuid.UUID) -> str:
    return f"mfa|{user_id}"


def _ensure_not_limited(user_id: uuid.UUID) -> None:
    wait = ratelimit.mfa_attempts.retry_after(_limit_key(user_id))
    if wait:
        audit.warning("mfa_rate_limited user_id=%s", user_id)
        raise TooManyRequests(headers={"Retry-After": str(wait)})


def _register_failure(user_id: uuid.UUID, reason: str) -> None:
    ratelimit.mfa_attempts.register_failure(_limit_key(user_id))
    audit.warning("mfa_failed user_id=%s reason=%s", user_id, reason)


def _claim_step(db: Session, user: User, step: int) -> bool:
    """Atomically record `step` as used; False if it (or a later one) was already accepted."""
    result = db.execute(
        update(User)
        .where(User.id == user.id, or_(User.mfa_last_step.is_(None), User.mfa_last_step < step))
        .values(mfa_last_step=step)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def _consume_recovery_code(db: Session, user: User, normalized: str) -> bool:
    result = db.execute(
        update(MfaRecoveryCode)
        .where(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.code_hash == _hash_recovery(normalized),
            MfaRecoveryCode.used_at.is_(None),
        )
        .values(used_at=_now())
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def verify_second_factor(db: Session, user: User, code: str) -> bool:
    """Check a TOTP code or a recovery code for an MFA-enabled user.

    Raises TooManyRequests when the per-user attempt budget is spent. Returns
    False on a wrong/replayed code (failure is counted). Commits on success.
    """
    _ensure_not_limited(user.id)
    ok = False
    normalized = _normalize(code)
    if user.mfa_enabled and user.mfa_secret_enc:
        if len(normalized) == totp.DIGITS and normalized.isdigit():
            try:
                secret = crypto.decrypt(user.mfa_secret_enc)
            except crypto.DecryptionError:
                audit.error("mfa_secret_undecryptable user_id=%s", user.id)
                secret = None
            step = totp.match_step(secret, normalized) if secret else None
            ok = step is not None and _claim_step(db, user, step)
        elif len(normalized) == _RECOVERY_LEN and all(c in _B32 for c in normalized):
            ok = _consume_recovery_code(db, user, normalized)
    if not ok:
        db.rollback()
        _register_failure(user.id, "bad_code")
        return False
    db.commit()
    ratelimit.mfa_attempts.reset(_limit_key(user.id))
    return True


def _check_password(user: User, password: str) -> None:
    if not verify_password(password, user.hashed_password):
        _register_failure(user.id, "bad_password")
        raise Invalid("Current password is incorrect")


def _issue_recovery_codes(db: Session, user: User) -> list[str]:
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    codes = [_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
    db.add_all(
        MfaRecoveryCode(user_id=user.id, code_hash=_hash_recovery(_normalize(c))) for c in codes
    )
    return codes


def begin_enrolment(
    db: Session, current: User, password: str | None, *, password_verified: bool = False
) -> tuple[str, str]:
    """Start enrolment. `password_verified` is set only by the forced-enrolment login path,
    where the password was just checked by /auth/login and proven by the enrolment token."""
    user = _lock(db, current.id)
    if user.mfa_enabled:
        raise Conflict("MFA is already enabled")
    _ensure_not_limited(user.id)
    if not password_verified:
        _check_password(user, password or "")
    secret = totp.generate_secret()
    user.mfa_secret_enc = crypto.encrypt(secret)
    user.mfa_last_step = None
    db.commit()
    audit.info("mfa_enrolment_started user_id=%s", user.id)
    uri = totp.provisioning_uri(secret, user.email, get_settings().mfa_issuer)
    return secret, uri


def confirm_enrolment(db: Session, current: User, code: str) -> list[str]:
    user = _lock(db, current.id)
    if user.mfa_enabled:
        raise Conflict("MFA is already enabled")
    if not user.mfa_secret_enc:
        raise Invalid("Start MFA setup first")
    _ensure_not_limited(user.id)
    try:
        secret = crypto.decrypt(user.mfa_secret_enc)
    except crypto.DecryptionError:
        raise Invalid("Start MFA setup again") from None
    step = totp.match_step(secret, _normalize(code))
    if step is None:
        db.rollback()
        _register_failure(user.id, "bad_enrolment_code")
        raise Invalid("Invalid code")
    user.mfa_enabled = True
    user.mfa_last_step = step
    codes = _issue_recovery_codes(db, user)
    db.commit()
    ratelimit.mfa_attempts.reset(_limit_key(user.id))
    audit.info("mfa_enabled user_id=%s", user.id)
    return codes


def _require_enabled_and_proof(db: Session, current: User, password: str, code: str) -> User:
    user = _lock(db, current.id)
    if not user.mfa_enabled:
        raise Conflict("MFA is not enabled")
    _ensure_not_limited(user.id)
    _check_password(user, password)
    if not verify_second_factor(db, user, code):
        raise Invalid("Invalid code")
    # verify_second_factor committed and released the row lock: take it again.
    return _lock(db, user.id)


def clear_mfa(db: Session, user: User) -> None:
    """Remove all MFA state and revoke sessions (does not commit)."""
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_last_step = None
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    auth_service.revoke_all_sessions(db, user.id)


def disable(db: Session, current: User, password: str, code: str) -> None:
    if auth_service.mfa_required_by_policy(current):
        raise Forbidden("MFA is required for your role")
    user = _require_enabled_and_proof(db, current, password, code)
    clear_mfa(db, user)
    db.commit()
    audit.info("mfa_disabled user_id=%s", user.id)


def regenerate_recovery_codes(db: Session, current: User, password: str, code: str) -> list[str]:
    user = _require_enabled_and_proof(db, current, password, code)
    codes = _issue_recovery_codes(db, user)
    db.commit()
    audit.info("mfa_recovery_codes_regenerated user_id=%s", user.id)
    return codes


def recovery_codes_left(db: Session, user: User) -> int:
    rows = db.scalars(
        select(MfaRecoveryCode.id).where(
            MfaRecoveryCode.user_id == user.id, MfaRecoveryCode.used_at.is_(None)
        )
    )
    return len(list(rows))


def admin_reset(db: Session, actor: User, user_id: uuid.UUID) -> None:
    """Lost-device recovery by an administrator. Never allowed on oneself."""
    if user_id == actor.id:
        raise Forbidden("You cannot reset your own MFA")
    target = _lock(db, user_id)
    if not target.mfa_enabled and not target.mfa_secret_enc:
        raise Conflict("MFA is not enabled for this user")
    clear_mfa(db, target)
    db.commit()
    audit.info("mfa_reset user_id=%s actor_id=%s", target.id, actor.id)
