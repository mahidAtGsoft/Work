from fastapi import APIRouter, Depends, Response, status

from app.core.deps import get_auth_service
from app.core.rate_limit import limit_auth_attempts
from app.schemas.auth import LoginRequest, RefreshRequest, SignupRequest, TokenResponse, UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/signup",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_auth_attempts)],
)
async def signup(body: SignupRequest, auth: AuthService = Depends(get_auth_service)):
    return dict(await auth.signup(body.email, body.password))


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(limit_auth_attempts)])
async def login(body: LoginRequest, auth: AuthService = Depends(get_auth_service)):
    pair = await auth.login(body.email, body.password)
    return TokenResponse(access_token=pair.access_token, refresh_token=pair.refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)):
    pair = await auth.refresh(body.refresh_token)
    return TokenResponse(access_token=pair.access_token, refresh_token=pair.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, auth: AuthService = Depends(get_auth_service)):
    await auth.logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
