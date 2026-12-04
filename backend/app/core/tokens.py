import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"
ISSUER = "supportflow"
TOKEN_TYPE_ACCESS = "access"  # noqa: S105
TOKEN_TYPE_MFA = "mfa"  # noqa: S105
TOKEN_TYPE_MFA_ENROLL = "mfa_enroll"  # noqa: S105
MFA_TOKEN_LIFETIME = timedelta(minutes=5)
MFA_ENROLL_TOKEN_LIFETIME = timedelta(minutes=10)


class TokenError(Exception):
    """Raised for any invalid, expired or malformed token. Never carries details."""


def _encode(
    user_id: uuid.UUID, typ: str, lifetime: timedelta, extra: dict | None = None
) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "iat": now,
        "exp": now + lifetime,
        "jti": uuid.uuid4().hex,
        "typ": typ,
        **(extra or {}),
    }
    token = jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)
    return token, int(lifetime.total_seconds())


def create_access_token(user_id: uuid.UUID, token_version: int = 0) -> tuple[str, int]:
    """`tv` must equal users.token_version at verification time, so bumping the column
    invalidates every access token issued before (password change/reset, MFA reset, ...)."""
    lifetime = timedelta(minutes=get_settings().access_token_expire_minutes)
    return _encode(user_id, TOKEN_TYPE_ACCESS, lifetime, {"tv": token_version})


def create_mfa_token(user_id: uuid.UUID) -> tuple[str, int]:
    """Short-lived proof that the password step passed; useless as an access token."""
    return _encode(user_id, TOKEN_TYPE_MFA, MFA_TOKEN_LIFETIME)


def create_enrollment_token(user_id: uuid.UUID) -> tuple[str, int]:
    """Proof that the password step passed for an account that must enrol MFA before a session exists."""
    return _encode(user_id, TOKEN_TYPE_MFA_ENROLL, MFA_ENROLL_TOKEN_LIFETIME)


def decode_enrollment_token(token: str) -> uuid.UUID:
    return _decode(token, TOKEN_TYPE_MFA_ENROLL)


def decode_access_token(token: str) -> uuid.UUID:
    return _decode(token, TOKEN_TYPE_ACCESS)


def decode_access_claims(token: str) -> tuple[uuid.UUID, int]:
    """Return (user id, token version). Tokens issued before versioning count as version 0."""
    claims = _claims(token, TOKEN_TYPE_ACCESS)
    try:
        return uuid.UUID(claims["sub"]), int(claims.get("tv", 0))
    except (ValueError, KeyError, TypeError) as exc:
        raise TokenError from exc


def decode_mfa_token(token: str) -> uuid.UUID:
    return _decode(token, TOKEN_TYPE_MFA)


def _decode(token: str, expected_type: str) -> uuid.UUID:
    claims = _claims(token, expected_type)
    try:
        return uuid.UUID(claims["sub"])
    except (ValueError, KeyError) as exc:
        raise TokenError from exc


def _claims(token: str, expected_type: str) -> dict:
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key,
            algorithms=[ALGORITHM],  # pinned: rejects "none" and algorithm confusion
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "iss", "typ"]},
        )
        if claims.get("typ") != expected_type:
            raise TokenError
        return claims
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise TokenError from exc


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw: str) -> str:
    # Token has 384 bits of entropy, so a fast hash is sufficient (no brute force).
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()