from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import AuditLogSvc, PaginationParams, TaskSvc
from app.models.enums import TaskPriority, TaskStatus
from app.schemas.audit_log import TaskAuditLogRead
from app.schemas.common import Page
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(data: TaskCreate, svc: TaskSvc) -> TaskRead:
    return TaskRead.model_validate(await svc.create(data))


@router.get("", response_model=Page[TaskRead])
async def list_tasks(
    page: PaginationParams,
    svc: TaskSvc,
    project_id: int | None = None,
    assignee_id: int | None = None,
    status: TaskStatus | None = None,
    priority: TaskPriority | None = None,
) -> Page[TaskRead]:
    items, total = await svc.list(
        limit=page.limit,
        offset=page.offset,
        project_id=project_id,
        assignee_id=assignee_id,
        status=status,
        priority=priority,
    )
    return Page[TaskRead](
        items=[TaskRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(task_id: int, svc: TaskSvc) -> TaskRead:
    return TaskRead.model_validate(await svc.get(task_id))


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(task_id: int, data: TaskUpdate, svc: TaskSvc) -> TaskRead:
    """Send the `version` you last read; a stale version yields 409 `version_conflict`."""
    return TaskRead.model_validate(await svc.update(task_id, data))


@router.delete("/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    svc: TaskSvc,
    version: Annotated[int | None, Query(ge=1, description="Optional optimistic lock")] = None,
) -> Response:
    await svc.delete(task_id, version=version)
    return Response(status_code=204)


@router.get(
    "/{task_id}/audit-logs", response_model=Page[TaskAuditLogRead], tags=["task audit logs"]
)
async def list_task_audit_logs(
    task_id: int, page: PaginationParams, tasks: TaskSvc, logs: AuditLogSvc
) -> Page[TaskAuditLogRead]:
    await tasks.get(task_id)  # 404 if the task does not exist (deleted tasks: use /audit-logs)
    items, total = await logs.list(limit=page.limit, offset=page.offset, task_id=task_id)
    return Page[TaskAuditLogRead](
        items=[TaskAuditLogRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )
