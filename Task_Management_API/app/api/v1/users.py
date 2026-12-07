from fastapi import APIRouter, Response, status

from app.api.deps import PaginationParams, UserSvc
from app.schemas.common import Page
from app.schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, svc: UserSvc) -> UserRead:
    return UserRead.model_validate(await svc.create(data))


@router.get("", response_model=Page[UserRead])
async def list_users(page: PaginationParams, svc: UserSvc) -> Page[UserRead]:
    items, total = await svc.list(limit=page.limit, offset=page.offset)
    return Page[UserRead](
        items=[UserRead.model_validate(i) for i in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{user_id}", response_model=UserRead)
async def get_user(user_id: int, svc: UserSvc) -> UserRead:
    return UserRead.model_validate(await svc.get(user_id))


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(user_id: int, data: UserUpdate, svc: UserSvc) -> UserRead:
    return UserRead.model_validate(await svc.update(user_id, data))


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, svc: UserSvc) -> Response:
    await svc.delete(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
