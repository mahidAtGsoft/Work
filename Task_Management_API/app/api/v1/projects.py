from fastapi import APIRouter, Response, status

from app.api.deps import PaginationParams, ProjectSvc
from app.schemas.common import Page
from app.schemas.project import (
    ProjectCreate,
    ProjectMemberCreate,
    ProjectMemberRead,
    ProjectMemberUpdate,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate, svc: ProjectSvc) -> ProjectRead:
    return ProjectRead.model_validate(await svc.create(data))


@router.get("", response_model=Page[ProjectRead])
async def list_projects(
    page: PaginationParams,
    svc: ProjectSvc,
    owner_id: int | None = None,
    member_id: int | None = None,
    is_archived: bool | None = None,
) -> Page[ProjectRead]:
    items, total = await svc.list(
        limit=page.limit,
        offset=page.offset,
        owner_id=owner_id,
        member_id=member_id,
        is_archived=is_archived,
    )
    return Page[ProjectRead](
        items=[ProjectRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: int, svc: ProjectSvc) -> ProjectRead:
    return ProjectRead.model_validate(await svc.get(project_id))


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(project_id: int, data: ProjectUpdate, svc: ProjectSvc) -> ProjectRead:
    return ProjectRead.model_validate(await svc.update(project_id, data))


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: int, svc: ProjectSvc) -> Response:
    await svc.delete(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- members ------------------------------------------------------------
@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberRead,
    status_code=status.HTTP_201_CREATED,
    tags=["project members"],
)
async def add_member(
    project_id: int, data: ProjectMemberCreate, svc: ProjectSvc
) -> ProjectMemberRead:
    return ProjectMemberRead.model_validate(await svc.add_member(project_id, data))


@router.get(
    "/{project_id}/members", response_model=Page[ProjectMemberRead], tags=["project members"]
)
async def list_members(
    project_id: int, page: PaginationParams, svc: ProjectSvc
) -> Page[ProjectMemberRead]:
    items, total = await svc.list_members(project_id, limit=page.limit, offset=page.offset)
    return Page[ProjectMemberRead](
        items=[ProjectMemberRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/{project_id}/members/{user_id}",
    response_model=ProjectMemberRead,
    tags=["project members"],
)
async def get_member(project_id: int, user_id: int, svc: ProjectSvc) -> ProjectMemberRead:
    return ProjectMemberRead.model_validate(await svc.get_member(project_id, user_id))


@router.patch(
    "/{project_id}/members/{user_id}",
    response_model=ProjectMemberRead,
    tags=["project members"],
)
async def update_member(
    project_id: int, user_id: int, data: ProjectMemberUpdate, svc: ProjectSvc
) -> ProjectMemberRead:
    return ProjectMemberRead.model_validate(await svc.update_member(project_id, user_id, data))


@router.delete(
    "/{project_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["project members"],
)
async def remove_member(project_id: int, user_id: int, svc: ProjectSvc) -> Response:
    await svc.remove_member(project_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
