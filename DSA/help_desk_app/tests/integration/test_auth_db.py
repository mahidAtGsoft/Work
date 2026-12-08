"""Auth against real Postgres: constraints, stored hashes, rotation and row locking."""
import asyncio

import asyncpg
import pytest

from tests.integration.conftest import PASSWORD, bearer, login


async def _register(client, email="a@example.com"):
    return await client.post("/auth/signup", json={"email": email, "password": PASSWORD})


async def test_signup_stores_argon2_hash_and_member_role(client, db_pool):
    assert (await _register(client)).status_code == 201
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT password_hash, role FROM users WHERE email = 'a@example.com'")
    assert row["password_hash"].startswith("$argon2id$")
    assert row["role"] == "member"


async def test_duplicate_email_hits_unique_constraint_as_409(client):
    await _register(client)
    assert (await _register(client, "A@Example.com")).status_code == 409


async def test_refresh_token_is_stored_only_as_a_hash(client, db_pool):
    await _register(client)
    tokens = await login(client, "a@example.com")
    async with db_pool.acquire() as conn:
        stored = await conn.fetchval("SELECT token_hash FROM refresh_tokens")
    assert stored != tokens["refresh_token"] and len(stored) == 64


async def test_refresh_logout_flow(client):
    await _register(client)
    first = await login(client, "a@example.com")
    r = await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 200
    second = r.json()
    assert (await client.get("/users/me", headers=bearer(second))).status_code == 200
    assert (await client.post("/auth/logout", json={"refresh_token": second["refresh_token"]})).status_code == 204
    r = await client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert r.status_code == 401


async def test_reuse_revocation_is_committed_even_though_the_request_fails(client, db_pool):
    await _register(client)
    first = await login(client, "a@example.com")
    await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    replay = await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    async with db_pool.acquire() as conn:
        live = await conn.fetchval("SELECT COUNT(*) FROM refresh_tokens WHERE revoked_at IS NULL")
    assert live == 0


async def test_concurrent_refresh_with_same_token_only_one_wins(client):
    await _register(client)
    tokens = await login(client, "a@example.com")
    body = {"refresh_token": tokens["refresh_token"]}
    results = await asyncio.gather(*(client.post("/auth/refresh", json=body) for _ in range(4)))
    assert sorted(r.status_code for r in results) == [200, 401, 401, 401]


async def test_disabled_user_is_rejected_immediately(client, db_pool, member_a):
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE users SET is_active = FALSE")
    assert (await client.get("/users/me", headers=member_a)).status_code == 401


async def test_database_rejects_unknown_role(db_pool):
    async with db_pool.acquire() as conn:
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute("INSERT INTO users (email, password_hash, role) VALUES ('x@y.com', 'h', 'root')")
