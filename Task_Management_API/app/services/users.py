from __future__ import annotations

from sqlalchemy import select

from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate
from app.services.base import BaseService


class UserService(BaseService):
    async def create(self, data: UserCreate) -> User:
        user = User(email=str(data.email).lower(), name=data.name)
        self.session.add(user)
        await self._commit_and_refresh(user)  # duplicate email -> IntegrityError -> 409
        return user

    async def get(self, user_id: int) -> User:
        return await self._get_or_404(User, user_id, "User")

    async def list(self, *, limit: int, offset: int) -> tuple[list[User], int]:
        return await self._paginate(select(User).order_by(User.id), limit=limit, offset=offset)

    async def update(self, user_id: int, data: UserUpdate) -> User:
        user = await self.get(user_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(user, field, str(value).lower() if field == "email" else value)
        await self._commit_and_refresh(user)
        return user

    async def delete(self, user_id: int) -> None:
        # Owning a project is RESTRICTed at the DB level -> 409 via the IntegrityError handler.
        user = await self.get(user_id)
        await self.session.delete(user)
        await self.session.commit()
