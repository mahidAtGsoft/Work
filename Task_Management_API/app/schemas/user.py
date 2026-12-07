from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORMModel


class UserCreate(BaseModel):
    email: EmailStr = Field(max_length=255)
    name: str = Field(min_length=1, max_length=120)


class UserUpdate(BaseModel):
    """PATCH semantics: only fields present in the body are changed."""

    email: EmailStr | None = Field(default=None, max_length=255)
    name: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("email", "name")
    @classmethod
    def _not_null_when_set(cls, v: object) -> object:
        if v is None:
            raise ValueError("must not be null")
        return v


class UserRead(ORMModel):
    id: int
    email: EmailStr
    name: str
    created_at: datetime
    updated_at: datetime
