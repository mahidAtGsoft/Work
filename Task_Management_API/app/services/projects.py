from __future__ import annotations

from sqlalchemy import select

from app.core.exceptions import ConflictError, NotFoundError
from app.models.enums import ProjectRole
from app.models.project import Project, ProjectMember
from app.models.user import User
from app.schemas.project import (
    ProjectCreate,
    ProjectMemberCreate,
    ProjectMemberUpdate,
    ProjectUpdate,
)
from app.services.base import BaseService


class ProjectService(BaseService):
    # ---- projects -------------------------------------------------------
    async def create(self, data: ProjectCreate) -> Project:
        await self._get_or_404(User, data.owner_id, "User")
        project = Project(**data.model_dump())
        # The owner is always an admin member, so membership checks need no special case.
        project.members.append(ProjectMember(user_id=data.owner_id, role=ProjectRole.ADMIN))
        self.session.add(project)
        await self._commit_and_refresh(project)
        return project

    async def get(self, project_id: int) -> Project:
        return await self._get_or_404(Project, project_id, "Project")

    async def list(
        self,
        *,
        limit: int,
        offset: int,
        owner_id: int | None = None,
        member_id: int | None = None,
        is_archived: bool | None = None,
    ) -> tuple[list[Project], int]:
        stmt = select(Project).order_by(Project.id)
        if owner_id is not None:
            stmt = stmt.where(Project.owner_id == owner_id)
        if is_archived is not None:
            stmt = stmt.where(Project.is_archived == is_archived)
        if member_id is not None:
            stmt = stmt.where(
                Project.id.in_(
                    select(ProjectMember.project_id).where(ProjectMember.user_id == member_id)
                )
            )
        return await self._paginate(stmt, limit=limit, offset=offset)

    async def update(self, project_id: int, data: ProjectUpdate) -> Project:
        project = await self.get(project_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(project, field, value)
        await self._commit_and_refresh(project)
        return project

    async def delete(self, project_id: int) -> None:
        # Members and tasks are removed by ON DELETE CASCADE.
        project = await self.get(project_id)
        await self.session.delete(project)
        await self.session.commit()

    # ---- members --------------------------------------------------------
    async def _get_member(self, project_id: int, user_id: int) -> ProjectMember:
        await self.get(project_id)
        member = await self.session.get(ProjectMember, (project_id, user_id))
        if member is None:
            raise NotFoundError("Project member", f"{project_id}/{user_id}")
        return member

    async def add_member(self, project_id: int, data: ProjectMemberCreate) -> ProjectMember:
        await self.get(project_id)
        await self._get_or_404(User, data.user_id, "User")
        member = ProjectMember(project_id=project_id, user_id=data.user_id, role=data.role)
        self.session.add(member)
        await self._commit_and_refresh(member)  # already a member -> unique violation -> 409
        return member

    async def get_member(self, project_id: int, user_id: int) -> ProjectMember:
        return await self._get_member(project_id, user_id)

    async def list_members(
        self, project_id: int, *, limit: int, offset: int
    ) -> tuple[list[ProjectMember], int]:
        await self.get(project_id)
        stmt = (
            select(ProjectMember)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.joined_at, ProjectMember.user_id)
        )
        return await self._paginate(stmt, limit=limit, offset=offset)

    async def update_member(
        self, project_id: int, user_id: int, data: ProjectMemberUpdate
    ) -> ProjectMember:
        member = await self._get_member(project_id, user_id)
        project = await self.get(project_id)
        if user_id == project.owner_id and data.role != ProjectRole.ADMIN:
            raise ConflictError("The project owner must remain an admin")
        member.role = data.role
        await self._commit_and_refresh(member)
        return member

    async def remove_member(self, project_id: int, user_id: int) -> None:
        member = await self._get_member(project_id, user_id)
        project = await self.get(project_id)
        if user_id == project.owner_id:
            raise ConflictError("The project owner cannot be removed from the project")
        await self.session.delete(member)
        await self.session.commit()
