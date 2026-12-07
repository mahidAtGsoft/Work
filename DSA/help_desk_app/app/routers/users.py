from fastapi import APIRouter, Depends

from app.core.deps import get_current_user
from app.schemas.auth import UserOut
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser = Depends(get_current_user)):
    return user
