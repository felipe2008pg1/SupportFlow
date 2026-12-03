from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

Password = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Code = Annotated[str, StringConstraints(min_length=6, max_length=32)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MfaSetupRequest(_Strict):
    password: Password


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    qr_rows: list[str]  # QR matrix, rows of '1'/'0' (see core/qr.py)


class MfaConfirmRequest(_Strict):
    code: Code


class MfaProofRequest(_Strict):
    password: Password
    code: Code


class RecoveryCodesResponse(BaseModel):
    recovery_codes: list[str] = Field(min_length=1)


class MfaStatus(BaseModel):
    enabled: bool
    required: bool
    recovery_codes_left: int
