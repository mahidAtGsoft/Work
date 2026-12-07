from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.db import create_pool
from app.core.errors import EmailAlreadyRegistered, InvalidCredentials, InvalidToken
from app.routers import auth, users


def create_app(settings: Settings | None = None, pool=None) -> FastAPI:
    """App factory. Tests pass their own settings/pool; production uses env + a real pool."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.jwt_secret:
            raise RuntimeError("JWT_SECRET must be set")
        app.state.settings = settings
        app.state.pool = pool or await create_pool(settings)
        try:
            yield
        finally:
            if pool is None:
                await app.state.pool.close()

    app = FastAPI(title="Help Desk API", lifespan=lifespan)

    def _401(request: Request, exc: Exception) -> JSONResponse:
        # detail is deliberately generic; the specific reason stays in the server-side exception
        return JSONResponse(
            {"detail": "Invalid or missing credentials"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    app.add_exception_handler(InvalidToken, _401)
    app.add_exception_handler(InvalidCredentials, _401)
    app.add_exception_handler(
        EmailAlreadyRegistered,
        lambda request, exc: JSONResponse({"detail": "Email already registered"}, status_code=409),
    )

    app.include_router(auth.router)
    app.include_router(users.router)
    return app
