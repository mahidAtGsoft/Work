"""Integration-test fixtures: the real app against the real `task_db_test` PostgreSQL database.

Schema is created once per session from the ORM metadata and every table is
truncated before each test, so tests are independent of each other.
"""

from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  (registers all tables on Base.metadata)
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app


def _assert_safe_test_db() -> None:
    """Tests drop and truncate tables: refuse to run against anything but a *_test DB."""
    test_url = make_url(settings.test_database_url)
    dev_url = make_url(settings.database_url)
    if test_url.database == dev_url.database and test_url.host == dev_url.host:
        raise RuntimeError("TEST_DATABASE_URL must not point at the development database")
    if not (test_url.database or "").endswith("_test"):
        raise RuntimeError("TEST_DATABASE_URL database name must end with '_test'")


@pytest_asyncio.fixture(scope="session")
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    _assert_safe_test_db()
    eng = create_async_engine(settings.test_database_url, poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_db(engine: AsyncEngine) -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def db(session_factory: async_sessionmaker[AsyncSession]) -> AsyncGenerator[AsyncSession, None]:
    """A separate session for asserting on database state directly."""
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


# ---- small factories that go through the public API ------------------------
async def make_user(client: AsyncClient, name: str = "Ada", email: str | None = None) -> dict[str, Any]:
    email = email or f"{name.lower()}@example.com"
    r = await client.post("/api/v1/users", json={"email": email, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


async def make_project(client: AsyncClient, owner_id: int, name: str = "Proj") -> dict[str, Any]:
    r = await client.post("/api/v1/projects", json={"owner_id": owner_id, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


async def make_task(
    client: AsyncClient, project_id: int, actor_id: int | None = None, **fields: Any
) -> dict[str, Any]:
    headers = {"X-Actor-Id": str(actor_id)} if actor_id else {}
    body = {"project_id": project_id, "title": "Write tests", **fields}
    r = await client.post("/api/v1/tasks", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
