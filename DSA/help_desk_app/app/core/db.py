import asyncpg

from app.core.config import Settings, get_settings


async def create_pool(settings: Settings | None = None) -> asyncpg.Pool:
    settings = settings or get_settings()
    return await asyncpg.create_pool(
        settings.database_url,
        min_size=settings.pool_min_size,
        max_size=settings.pool_max_size,
    )
