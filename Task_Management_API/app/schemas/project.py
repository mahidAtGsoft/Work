from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import ProjectRole
from app.schemas.common import ORMModel


class ProjectCreate(BaseModel):
    owner_id: int
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None


class ProjectUpdate(BaseModel):
    """PATCH semantics: only fields present in the body are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    is_archived: bool | None = None

    @field_validator("name", "is_archived")
    @classmethod
    def _not_null_when_set(cls, v: object) -> object:
        if v is None:
            raise ValueError("must not be null")
        return v


class ProjectRead(ORMModel):
    id: int
    owner_id: int
    name: str
    description: str | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class ProjectMemberCreate(BaseModel):
    user_id: int
    role: ProjectRole = ProjectRole.MEMBER


class ProjectMemberUpdate(BaseModel):
    role: ProjectRole


class ProjectMemberRead(ORMModel):
    project_id: int
    user_id: int
    role: ProjectRole
    joined_at: datetime
