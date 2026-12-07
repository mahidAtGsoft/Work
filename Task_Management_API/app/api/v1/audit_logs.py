from fastapi import APIRouter

from app.api.deps import AuditLogSvc, PaginationParams
from app.schemas.audit_log import TaskAuditLogRead
from app.schemas.common import Page

router = APIRouter(prefix="/audit-logs", tags=["task audit logs"])


@router.get("", response_model=Page[TaskAuditLogRead])
async def list_audit_logs(
    page: PaginationParams,
    svc: AuditLogSvc,
    task_id: int | None = None,
    actor_id: int | None = None,
    action: str | None = None,
) -> Page[TaskAuditLogRead]:
    """Newest first. Entries for deleted tasks have `task_id = null`; their id is in `old_value.id`."""
    items, total = await svc.list(
        limit=page.limit, offset=page.offset, task_id=task_id, actor_id=actor_id, action=action
    )
    return Page[TaskAuditLogRead](
        items=[TaskAuditLogRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{log_id}", response_model=TaskAuditLogRead)
async def get_audit_log(log_id: int, svc: AuditLogSvc) -> TaskAuditLogRead:
    return TaskAuditLogRead.model_validate(await svc.get(log_id))
