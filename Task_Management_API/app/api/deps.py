from typing import Annotated

from fastapi import Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.audit_logs import AuditLogService
from app.services.projects import ProjectService
from app.services.tasks import TaskService
from app.services.users import UserService

DbSession = Annotated[AsyncSession, Depends(get_db)]


class Pagination:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> None:
        self.limit = limit
        self.offset = offset


PaginationParams = Annotated[Pagination, Depends()]


def get_actor_id(
    x_actor_id: Annotated[
        int | None,
        Header(description="ID of the user performing the action (recorded in the audit log)."),
    ] = None,
) -> int | None:
    """No auth yet: the acting user is declared via the X-Actor-Id header."""
    return x_actor_id


ActorId = Annotated[int | None, Depends(get_actor_id)]


def get_user_service(session: DbSession) -> UserService:
    return UserService(session)


def get_project_service(session: DbSession) -> ProjectService:
    return ProjectService(session)


def get_task_service(session: DbSession, actor_id: ActorId) -> TaskService:
    return TaskService(session, actor_id)


def get_audit_log_service(session: DbSession) -> AuditLogService:
    return AuditLogService(session)


UserSvc = Annotated[UserService, Depends(get_user_service)]
ProjectSvc = Annotated[ProjectService, Depends(get_project_service)]
TaskSvc = Annotated[TaskService, Depends(get_task_service)]
AuditLogSvc = Annotated[AuditLogService, Depends(get_audit_log_service)]
