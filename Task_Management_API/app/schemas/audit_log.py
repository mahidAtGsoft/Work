from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class TaskAuditLogRead(ORMModel):
    id: int
    task_id: int | None
    actor_id: int | None
    action: str
    old_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    created_at: datetime
