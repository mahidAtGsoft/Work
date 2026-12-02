from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.models.enums import TaskPriority, TaskStatus
from app.schemas.common import ORMModel


class TaskCreate(BaseModel):
    project_id: int
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    assignee_id: int | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: TaskPriority = TaskPriority.MEDIUM
    due_date: AwareDatetime | None = None


class TaskUpdate(BaseModel):
    """PATCH body. `version` is mandatory: it is the version the client last saw."""

    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    assignee_id: int | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_date: AwareDatetime | None = None

    @field_validator("title", "status", "priority")
    @classmethod
    def _not_null_when_set(cls, v: object) -> object:
        if v is None:
            raise ValueError("must not be null")
        return v


class TaskRead(ORMModel):
    id: int
    project_id: int
    assignee_id: int | None
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    due_date: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
