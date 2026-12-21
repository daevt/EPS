"""Auth request/response schemas (contracts/openapi.yaml `auth` tag). Unknown fields are
rejected (``extra="forbid"``), so registration cannot request privileges (U1-AC5)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOGIN_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(_Strict):
    login_identifier: str = Field(max_length=254, pattern=LOGIN_PATTERN)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("display_name")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("display_name must not be blank")
        return v


class EnrollmentStarted(BaseModel):
    enrollment_token: str
    otpauth_uri: str
    qr_svg: str
    expires_at: datetime


class EnrollmentVerifyRequest(_Strict):
    enrollment_token: str = Field(min_length=1, max_length=256)
    code: str = Field(pattern=r"^[0-9]{6}$")


class AccountActivated(BaseModel):
    status: Literal["ACTIVE"]
    login_identifier: str


class LoginRequest(_Strict):
    login_identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class LoginChallenge(BaseModel):
    challenge_token: str
    expires_at: datetime


class LoginMfaRequest(_Strict):
    challenge_token: str = Field(min_length=1, max_length=256)
    code: str = Field(pattern=r"^[0-9]{6}$")


class Me(BaseModel):
    id: uuid.UUID
    login_identifier: str
    display_name: str
    role: Literal["USER", "ADMIN"]
    permissions: list[str]
    payout_destination: str | None = Field(
        default=None, description="Simulated bank account (ordinary users only)"
    )
