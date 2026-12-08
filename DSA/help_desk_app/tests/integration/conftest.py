"""Integration fixtures: a throwaway `*_test` database built from db/schema.sql.

The dev database (and its 50k seeded tickets) is never touched.
"""
import asyncio
import os
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient

from app.core import security
from app.main import create_app

TEST_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres:password@localhost:5433/helpdesk_test")
SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
PASSWORD = "supersecret1"


def _db_name(dsn: str) -> str:
    return urlsplit(dsn).path.lstrip("/")


async def _rebuild_database() -> None:
    name = _db_name(TEST_DSN)
    # guard: this fixture DROPS the database, so refuse anything not clearly disposable
    if not name.endswith("_test") or not name.replace("_", "").isalnum():
        raise RuntimeError(f"refusing to drop non-test database {name!r}")

    admin = await asyncpg.connect(urlunsplit(urlsplit(TEST_DSN)._replace(path="/postgres")))
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()

    conn = await asyncpg.connect(TEST_DSN)
    try:
        await conn.execute(SCHEMA.read_text(encoding="utf-8"))
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def test_database() -> str:
    asyncio.run(_rebuild_database())
    return TEST_DSN


@pytest.fixture
async def db_pool(test_database):
    pool = await asyncpg.create_pool(test_database, min_size=1, max_size=5)
    async with pool.acquire() as conn:
        await conn.execute(
            """
            TRUNCATE ticket_events, ticket_tags, tickets, refresh_tokens, users,
                     agents, customers, tags, teams RESTART IDENTITY CASCADE;
            INSERT INTO teams (name) VALUES ('Tech');
            INSERT INTO agents (name, team_id) VALUES ('Agent 1', 1), ('Agent 2', 1);
            INSERT INTO customers (name, email, phone)
            SELECT 'Customer ' || g, 'customer' || g || '@example.com', '0300' || g
            FROM generate_series(1, 10) AS g;
            """
        )
    yield pool
    await pool.close()


@pytest.fixture
async def client(settings, db_pool, test_database):
    """The real app: real routers, services, repositories and SQL."""
    app = create_app(replace(settings, database_url=test_database), pool=db_pool)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def bearer(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _signup(client, email: str) -> dict:
    r = await client.post("/auth/signup", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    return bearer(await login(client, email))


@pytest.fixture
async def member_a(client):
    return await _signup(client, "alice@example.com")


@pytest.fixture
async def member_b(client):
    return await _signup(client, "bob@example.com")


@pytest.fixture
async def admin(client, db_pool):
    async with db_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES ($1, $2, 'admin')",
            "admin@example.com",
            security.hash_password(PASSWORD),
        )
    return bearer(await login(client, "admin@example.com"))
