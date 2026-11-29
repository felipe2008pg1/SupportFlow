import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.user import Role


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int


class MfaChallenge(BaseModel):
    """Returned by /auth/login instead of tokens when the account has MFA enabled."""

    mfa_required: Literal[True] = True
    mfa_token: str
    expires_in: int


class MfaEnrollmentChallenge(BaseModel):
    """Returned by /auth/login for staff who must enrol MFA before getting a session."""

    mfa_enrollment_required: Literal[True] = True
    enrollment_token: str
    expires_in: int


class EnrollmentSetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enrollment_token: str = Field(min_length=1, max_length=2048)


class EnrollmentEnableRequest(EnrollmentSetupRequest):
    code: str = Field(min_length=6, max_length=32)


class EnrollmentResult(TokenResponse):
    recovery_codes: list[str]


class MfaLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mfa_token: str = Field(min_length=1, max_length=2048)
    code: str = Field(min_length=6, max_length=32)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    is_active: bool
    mfa_enabled: bool = False
    created_at: datetime
