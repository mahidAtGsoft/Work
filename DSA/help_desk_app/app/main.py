from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.db import create_pool
from app.core.errors import (
    AgentNotFound,
    CustomerNotFound,
    EmailAlreadyRegistered,
    Forbidden,
    InvalidCredentials,
    InvalidToken,
    RateLimited,
    TicketNotFound,
)
from app.core.rate_limit import RateLimiter
from app.routers import admin, auth, tickets, users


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

    app.state.auth_limiter = RateLimiter(settings.auth_rate_limit, settings.auth_rate_window_seconds)

    if "*" in settings.cors_origins:
        raise RuntimeError("CORS_ORIGINS must list explicit origins, not '*'")
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
        )  # no allow_credentials: auth is a bearer header, not cookies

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

    def _json(status_code: int, detail: str):
        return lambda request, exc: JSONResponse({"detail": detail}, status_code=status_code)

    app.add_exception_handler(Forbidden, _json(403, "Forbidden"))
    app.add_exception_handler(TicketNotFound, _json(404, "Ticket not found"))
    app.add_exception_handler(CustomerNotFound, _json(404, "Customer not found"))
    app.add_exception_handler(AgentNotFound, _json(404, "Agent not found"))

    app.add_exception_handler(
        RateLimited,
        lambda request, exc: JSONResponse(
            {"detail": "Too many attempts, try again later"},
            status_code=429,
            headers={"Retry-After": str(exc.retry_after)},
        ),
    )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(tickets.router)
    app.include_router(admin.router)
    return app
