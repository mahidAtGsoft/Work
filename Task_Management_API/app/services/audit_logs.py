from __future__ import annotations

from sqlalchemy import select

from app.models.audit_log import TaskAuditLog
from app.services.base import BaseService


class AuditLogService(BaseService):
    """Read-only access; rows are written by TaskService inside its transactions."""

    async def get(self, log_id: int) -> TaskAuditLog:
        return await self._get_or_404(TaskAuditLog, log_id, "Audit log")

    async def list(
        self,
        *,
        limit: int,
        offset: int,
        task_id: int | None = None,
        actor_id: int | None = None,
        action: str | None = None,
    ) -> tuple[list[TaskAuditLog], int]:
        stmt = select(TaskAuditLog).order_by(TaskAuditLog.id.desc())
        if task_id is not None:
            stmt = stmt.where(TaskAuditLog.task_id == task_id)
        if actor_id is not None:
            stmt = stmt.where(TaskAuditLog.actor_id == actor_id)
        if action is not None:
            stmt = stmt.where(TaskAuditLog.action == action)
        return await self._paginate(stmt, limit=limit, offset=offset)
