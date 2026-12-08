"""Paths the other tests bypass: the app building its own pool, and the create_admin script."""
import getpass
from dataclasses import replace

from httpx import ASGITransport, AsyncClient

from app import create_admin
from app.main import create_app
from tests.integration.conftest import login


async def test_app_creates_and_closes_its_own_pool(settings, db_pool, test_database):
    app = create_app(replace(settings, database_url=test_database))
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/auth/signup", json={"email": "a@example.com", "password": "supersecret1"})
            assert r.status_code == 201
        pool = app.state.pool
    assert pool.is_closing()


async def test_create_admin_script_makes_a_working_admin(client, test_database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "supersecret1")
    await create_admin.main("Boss@Example.com")

    tokens = await login(client, "boss@example.com")
    r = await client.get("/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.json()["role"] == "admin"
