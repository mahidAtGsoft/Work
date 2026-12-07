"""FastAPI dependencies: the DI wiring between HTTP and services."""
import asyncpg
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.errors import Forbidden, InvalidToken
from app.services.auth_service import AuthService, CurrentUser
from app.services.intake_service import IntakeService
from app.services.ticket_service import TicketService

# auto_error=False so we return our own 401 (HTTPBearer's default is 403 on a missing header)
_bearer = HTTPBearer(auto_error=False)


def get_pool(request: Request) -> asyncpg.Pool:
    return request.app.state.pool


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_auth_service(
    pool: asyncpg.Pool = Depends(get_pool), settings: Settings = Depends(get_settings)
) -> AuthService:
    return AuthService(pool, settings)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: AuthService = Depends(get_auth_service),
) -> CurrentUser:
    if credentials is None:
        raise InvalidToken("missing bearer token")
    return await auth.authenticate(credentials.credentials)


def get_ticket_service(pool: asyncpg.Pool = Depends(get_pool)) -> TicketService:
    return TicketService(pool)


def get_intake_service(tickets: TicketService = Depends(get_ticket_service)) -> IntakeService:
    return IntakeService(tickets)


def require_role(*roles: str):
    """Dependency factory: 401 if not logged in (from get_current_user), 403 if the role isn't allowed."""

    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise Forbidden(f"requires one of: {', '.join(roles)}")
        return user

    return checker
