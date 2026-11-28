from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, model_validator
from typing_extensions import Annotated

from app.models.user import Role
from app.schemas.auth import UserOut

Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UserCreate(_Strict):
    email: EmailStr
    password: Password
    role: Role = Role.REQUESTER


class UserUpdate(_Strict):
    role: Role | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> "UserUpdate":
        if self.role is None and self.is_active is None:
            raise ValueError("Provide role and/or is_active")
        return self


class PasswordChange(_Strict):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password


class PasswordReset(_Strict):
    new_password: Password


class UserList(BaseModel):
    items: list[UserOut]
    total: int
    limit: int
    offset: int
