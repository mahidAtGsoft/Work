from typing import Any, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.exceptions import NotFoundError

ModelT = TypeVar("ModelT", bound=Base)


class BaseService:
    """Shared plumbing. Services own the transaction: they commit once per use case."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _get_or_404(self, model: type[ModelT], pk: Any, label: str) -> ModelT:
        obj = await self.session.get(model, pk)
        if obj is None:
            raise NotFoundError(label, pk)
        return obj

    async def _paginate(
        self, stmt: Select[Any], *, limit: int, offset: int
    ) -> tuple[list[Any], int]:
        """Run `stmt` (already filtered and ordered) with LIMIT/OFFSET plus a total count."""
        total = await self.session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        rows = (await self.session.scalars(stmt.limit(limit).offset(offset))).all()
        return list(rows), total or 0

    async def _commit_and_refresh(self, *objs: Base) -> None:
        # expire_on_commit=False keeps attributes loaded, but server-side values
        # (updated_at via now()) are expired after UPDATE; refresh reloads them
        # inside the async context so serialisation never lazy-loads.
        await self.session.commit()
        for obj in objs:
            await self.session.refresh(obj)
