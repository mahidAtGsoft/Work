from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class _Strict(BaseModel):
    # unknown fields are a 422, so a caller can't smuggle in e.g. {"role": "admin"}
    model_config = ConfigDict(extra="forbid")


class SignupRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(_Strict):
    refresh_token: str = Field(min_length=1, max_length=512)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    """Response model: password_hash is not a field here, so it can never leak."""

    id: int
    email: EmailStr
    role: str
    created_at: datetime | None = None
