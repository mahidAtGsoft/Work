"""HTTP-level auth behavior. The service runs on in-memory fakes, so no database is required."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_auth_service
from app.main import create_app
from app.services.auth_service import AuthService
from tests.fakes import FakePool, FakeTokens, FakeUsers

PW = "supersecret1"


@pytest.fixture
async def client(settings):
    app = create_app(settings, pool=FakePool())
    service = AuthService(FakePool(), settings, users=FakeUsers(), tokens=FakeTokens())
    app.dependency_overrides[get_auth_service] = lambda: service
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def _login(client, email="a@example.com"):
    await client.post("/auth/signup", json={"email": email, "password": PW})
    r = await client.post("/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200
    return r.json()


async def test_signup_returns_user_without_password_hash(client):
    r = await client.post("/auth/signup", json={"email": "a@example.com", "password": PW})
    assert r.status_code == 201
    assert set(r.json()) <= {"id", "email", "role", "created_at"}
    assert r.json()["role"] == "member"


async def test_signup_cannot_choose_role(client):
    r = await client.post("/auth/signup", json={"email": "a@example.com", "password": PW, "role": "admin"})
    assert r.status_code == 422


@pytest.mark.parametrize("body", [
    {"email": "not-an-email", "password": PW},
    {"email": "a@example.com", "password": "short"},
    {"email": "a@example.com"},
])
async def test_signup_validation(client, body):
    assert (await client.post("/auth/signup", json=body)).status_code == 422


async def test_duplicate_signup_is_409(client):
    await client.post("/auth/signup", json={"email": "a@example.com", "password": PW})
    r = await client.post("/auth/signup", json={"email": "a@example.com", "password": PW})
    assert r.status_code == 409


async def test_login_bad_credentials_is_401_with_identical_body(client):
    await client.post("/auth/signup", json={"email": "a@example.com", "password": PW})
    wrong = await client.post("/auth/login", json={"email": "a@example.com", "password": "wrongpass1"})
    ghost = await client.post("/auth/login", json={"email": "ghost@example.com", "password": "wrongpass1"})
    assert wrong.status_code == ghost.status_code == 401
    assert wrong.json() == ghost.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


async def test_me_without_token_is_401(client):
    assert (await client.get("/users/me")).status_code == 401


async def test_me_with_garbage_token_is_401(client):
    r = await client.get("/users/me", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


async def test_me_with_valid_token(client):
    tokens = await _login(client)
    r = await client.get("/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200
    assert r.json()["email"] == "a@example.com"


async def test_refresh_rotates_and_old_token_is_401(client):
    tokens = await _login(client)
    r = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["refresh_token"] != tokens["refresh_token"]
    replay = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert replay.status_code == 401


async def test_logout_then_refresh_is_401(client):
    tokens = await _login(client)
    assert (await client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})).status_code == 204
    assert (await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401
