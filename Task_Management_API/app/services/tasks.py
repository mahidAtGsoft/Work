from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleError, NotFoundError, VersionConflictError
from app.models.audit_log import TaskAuditLog
from app.models.enums import AuditAction, TaskPriority, TaskStatus
from app.models.project import Project, ProjectMember
from app.models.task import Task
from app.models.user import User
from app.schemas.task import TaskCreate, TaskUpdate
from app.services.base import BaseService

# Columns recorded in audit snapshots.
_AUDITED_FIELDS = (
    "project_id",
    "assignee_id",
    "title",
    "description",
    "status",
    "priority",
    "due_date",
    "version",
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (TaskStatus, TaskPriority)):
        return value.value
    return value


def _snapshot(task: Task, fields: tuple[str, ...] | list[str] = _AUDITED_FIELDS) -> dict[str, Any]:
    # `id` is always included: audit_logs.task_id is ON DELETE SET NULL, so once a task
    # is deleted this is the only remaining link between its history and the task.
    return {"id": task.id} | {f: _json_safe(getattr(task, f)) for f in fields}


class TaskService(BaseService):
    """Task use cases. Each one is a single transaction: the task change and its
    audit-log row are committed together or not at all."""

    def __init__(self, session: AsyncSession, actor_id: int | None = None) -> None:
        super().__init__(session)
        self.actor_id = actor_id

    # ---- helpers --------------------------------------------------------
    def _audit(
        self,
        action: AuditAction,
        *,
        task_id: int | None,
        old: dict[str, Any] | None,
        new: dict[str, Any] | None,
    ) -> None:
        self.session.add(
            TaskAuditLog(
                task_id=task_id,
                actor_id=self.actor_id,
                action=action.value,
                old_value=old,
                new_value=new,
            )
        )

    async def _check_actor(self) -> None:
        if self.actor_id is not None:
            await self._get_or_404(User, self.actor_id, "Actor user")

    async def _check_assignee(self, project_id: int, assignee_id: int) -> None:
        await self._get_or_404(User, assignee_id, "User")
        if await self.session.get(ProjectMember, (project_id, assignee_id)) is None:
            raise BusinessRuleError(
                "Assignee must be a member of the task's project",
                details={"project_id": project_id, "assignee_id": assignee_id},
            )

    # ---- use cases ------------------------------------------------------
    async def create(self, data: TaskCreate) -> Task:
        await self._check_actor()
        await self._get_or_404(Project, data.project_id, "Project")
        if data.assignee_id is not None:
            await self._check_assignee(data.project_id, data.assignee_id)

        task = Task(**data.model_dump())
        self.session.add(task)
        await self.session.flush()  # assigns task.id and server defaults (RETURNING)
        self._audit(AuditAction.TASK_CREATED, task_id=task.id, old=None, new=_snapshot(task))
        await self._commit_and_refresh(task)
        return task

    async def get(self, task_id: int) -> Task:
        return await self._get_or_404(Task, task_id, "Task")

    async def list(
        self,
        *,
        limit: int,
        offset: int,
        project_id: int | None = None,
        assignee_id: int | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
    ) -> tuple[list[Task], int]:
        stmt = select(Task).order_by(Task.created_at.desc(), Task.id.desc())
        if project_id is not None:
            stmt = stmt.where(Task.project_id == project_id)
        if assignee_id is not None:
            stmt = stmt.where(Task.assignee_id == assignee_id)
        if status is not None:
            stmt = stmt.where(Task.status == status.value)
        if priority is not None:
            stmt = stmt.where(Task.priority == priority.value)
        return await self._paginate(stmt, limit=limit, offset=offset)

    async def update(self, task_id: int, data: TaskUpdate) -> Task:
        """Optimistic locking: apply the patch only if the client's `version` is current.

        Two layers: a cheap early check for a clear error, then a guarded
        `UPDATE ... WHERE id = :id AND version = :version` so a concurrent writer
        that slips in between cannot be overwritten.
        """
        await self._check_actor()
        task = await self.get(task_id)
        if task.version != data.version:
            raise VersionConflictError(expected=data.version, current=task.version)

        patch = data.model_dump(exclude_unset=True, exclude={"version"})
        if patch.get("assignee_id") is not None:
            await self._check_assignee(task.project_id, patch["assignee_id"])
        patch = {k: v for k, v in patch.items() if getattr(task, k) != v}
        if not patch:  # nothing changed: no version bump, no audit noise
            return task

        changed = list(patch)
        old = _snapshot(task, changed) | {"version": task.version}

        stmt = (
            update(Task)
            .where(Task.id == task_id, Task.version == data.version)
            .values(**patch, version=Task.version + 1, updated_at=func.now())
            .returning(Task)
            .execution_options(populate_existing=True)
        )
        updated = (await self.session.execute(stmt)).scalar_one_or_none()
        if updated is None:  # lost the race against a concurrent writer
            await self.session.rollback()
            current = await self.session.scalar(select(Task.version).where(Task.id == task_id))
            if current is None:
                raise NotFoundError("Task", task_id)
            raise VersionConflictError(expected=data.version, current=current)

        new = _snapshot(updated, changed) | {"version": updated.version}
        self._audit(AuditAction.TASK_UPDATED, task_id=task_id, old=old, new=new)
        await self._commit_and_refresh(updated)
        return updated

    async def delete(self, task_id: int, *, version: int | None = None) -> None:
        """Delete a task; if `version` is given it must match (optimistic lock)."""
        await self._check_actor()
        task = await self.get(task_id)
        if version is not None and task.version != version:
            raise VersionConflictError(expected=version, current=task.version)

        # The audit FK is ON DELETE SET NULL, so the row would lose its task_id the moment
        # the task disappears. Keep the id inside old_value, where it survives.
        old = _snapshot(task)
        self._audit(AuditAction.TASK_DELETED, task_id=None, old=old, new=None)
        await self.session.delete(task)
        await self.session.commit()
