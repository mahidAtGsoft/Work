"""401 / 403 / ownership behavior over HTTP. Services run on in-memory fakes (no database)."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.core import security
from app.core.deps import get_auth_service, get_intake_service, get_ticket_service
from app.main import create_app
from app.services.auth_service import AuthService
from app.services.intake_service import IntakeService
from app.services.ticket_service import TicketService
from tests.fakes import FakeEventRepo, FakePool, FakeTicketRepo, FakeTokens, FakeUsers

PW = "supersecret1"


class StubChannel:
    name = "stub"

    async def fetch(self, fail=False):
        return [{"customer_id": 1, "issue": "[stub] from intake"}]


@pytest.fixture
async def app_and_users(settings):
    users = FakeUsers()
    auth = AuthService(FakePool(), settings, users=users, tokens=FakeTokens())
    tickets = TicketService(FakePool(), tickets=FakeTicketRepo(), events=FakeEventRepo())
    intake = IntakeService(tickets, fetchers=[StubChannel()])

    app = create_app(settings, pool=FakePool())
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_ticket_service] = lambda: tickets
    app.dependency_overrides[get_intake_service] = lambda: intake
    async with app.router.lifespan_context(app):
        yield app, users


@pytest.fixture
async def client(app_and_users):
    app, _ = app_and_users
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _token(client, users, email, role="member"):
    if role == "admin":  # signup can't make admins, so insert directly
        await users.create(None, email, security.hash_password(PW), "admin")
    else:
        await client.post("/auth/signup", json={"email": email, "password": PW})
    r = await client.post("/auth/login", json={"email": email, "password": PW})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def alice(client, app_and_users):
    return await _token(client, app_and_users[1], "alice@example.com")


@pytest.fixture
async def bob(client, app_and_users):
    return await _token(client, app_and_users[1], "bob@example.com")


@pytest.fixture
async def admin(client, app_and_users):
    return await _token(client, app_and_users[1], "admin@example.com", role="admin")


async def _make_ticket(client, headers, issue="printer on fire"):
    r = await client.post("/tickets", json={"customer_id": 1, "issue": issue}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---- 401: no / bad credentials, on every protected route ----------------------------------

PROTECTED = [
    ("GET", "/users/me", None),
    ("GET", "/tickets", None),
    ("POST", "/tickets", {"customer_id": 1, "issue": "x"}),
    ("GET", "/tickets/1", None),
    ("GET", "/tickets/1/events", None),
    ("POST", "/tickets/1/resolve", None),
    ("POST", "/tickets/1/serve", {"agent_id": 1}),
    ("GET", "/admin/team-stats", None),
    ("POST", "/admin/intake/run", None),
]


@pytest.mark.parametrize("method,path,body", PROTECTED)
async def test_anonymous_gets_401(client, method, path, body):
    r = await client.request(method, path, json=body)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("method,path,body", PROTECTED)
async def test_garbage_token_gets_401(client, method, path, body):
    r = await client.request(method, path, json=body, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


# ---- 403: authenticated but wrong role -----------------------------------------------------

ADMIN_ONLY = [
    ("POST", "/tickets/1/serve", {"agent_id": 1}),
    ("GET", "/admin/team-stats", None),
    ("POST", "/admin/intake/run", None),
]


@pytest.mark.parametrize("method,path,body", ADMIN_ONLY)
async def test_member_gets_403_on_admin_routes(client, alice, method, path, body):
    assert (await client.request(method, path, json=body, headers=alice)).status_code == 403


async def test_admin_can_use_admin_routes(client, alice, admin):
    tid = await _make_ticket(client, alice)
    assert (await client.post(f"/tickets/{tid}/serve", json={"agent_id": 1}, headers=admin)).status_code == 204
    assert (await client.get("/admin/team-stats", headers=admin)).status_code == 200
    r = await client.post("/admin/intake/run", headers=admin)
    assert r.status_code == 200 and len(r.json()["saved_ticket_ids"]) == 1


async def test_serving_twice_is_404(client, alice, admin):
    tid = await _make_ticket(client, alice)
    await client.post(f"/tickets/{tid}/serve", json={"agent_id": 1}, headers=admin)
    assert (await client.post(f"/tickets/{tid}/serve", json={"agent_id": 2}, headers=admin)).status_code == 404


# ---- ownership: user A vs user B -------------------------------------------------------------

async def test_owner_can_read_and_list_own_tickets(client, alice):
    tid = await _make_ticket(client, alice)
    assert (await client.get(f"/tickets/{tid}", headers=alice)).json()["id"] == tid
    assert [t["id"] for t in (await client.get("/tickets", headers=alice)).json()] == [tid]
    assert len((await client.get(f"/tickets/{tid}/events", headers=alice)).json()) == 1


async def test_other_member_cannot_read_resolve_or_see_events(client, alice, bob):
    tid = await _make_ticket(client, alice)
    assert (await client.get(f"/tickets/{tid}", headers=bob)).status_code == 404
    assert (await client.get(f"/tickets/{tid}/events", headers=bob)).status_code == 404
    assert (await client.post(f"/tickets/{tid}/resolve", headers=bob)).status_code == 404
    # ...and the ticket is untouched
    assert (await client.get(f"/tickets/{tid}", headers=alice)).json()["status"] == "open"


async def test_foreign_and_nonexistent_ticket_look_the_same(client, alice, bob):
    tid = await _make_ticket(client, alice)
    foreign = await client.get(f"/tickets/{tid}", headers=bob)
    missing = await client.get("/tickets/99999", headers=bob)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


async def test_list_never_leaks_other_users_tickets(client, alice, bob):
    await _make_ticket(client, alice, "alice's")
    bobs = await _make_ticket(client, bob, "bob's")
    assert [t["id"] for t in (await client.get("/tickets", headers=bob)).json()] == [bobs]


async def test_admin_sees_every_ticket(client, alice, bob, admin):
    await _make_ticket(client, alice)
    await _make_ticket(client, bob)
    assert len((await client.get("/tickets", headers=admin)).json()) == 2


async def test_owner_resolves_own_ticket(client, alice):
    tid = await _make_ticket(client, alice)
    assert (await client.post(f"/tickets/{tid}/resolve", headers=alice)).status_code == 204
    assert (await client.get(f"/tickets/{tid}", headers=alice)).json()["status"] == "resolved"


# ---- mass assignment & validation --------------------------------------------------------------

@pytest.mark.parametrize("extra", [{"created_by": 999}, {"status": "resolved"}, {"agent_id": 5}])
async def test_create_rejects_server_controlled_fields(client, alice, extra):
    r = await client.post("/tickets", json={"customer_id": 1, "issue": "x", **extra}, headers=alice)
    assert r.status_code == 422


async def test_created_by_is_always_the_caller(client, alice):
    me = (await client.get("/users/me", headers=alice)).json()["id"]
    tid = await _make_ticket(client, alice)
    assert (await client.get(f"/tickets/{tid}", headers=alice)).json()["created_by"] == me


@pytest.mark.parametrize("body", [
    {"customer_id": 0, "issue": "x"},
    {"customer_id": 1, "issue": ""},
    {"customer_id": 1, "issue": "x" * 2001},
    {"customer_id": 2**40, "issue": "x"},
    {"customer_id": "abc", "issue": "x"},
])
async def test_create_validation(client, alice, body):
    assert (await client.post("/tickets", json=body, headers=alice)).status_code == 422


@pytest.mark.parametrize("path", ["/tickets/0", "/tickets/-1", f"/tickets/{2**40}", "/tickets/abc"])
async def test_bad_ticket_ids_are_422(client, alice, path):
    assert (await client.get(path, headers=alice)).status_code == 422


async def test_pagination_bounds(client, alice):
    assert (await client.get("/tickets?limit=0", headers=alice)).status_code == 422
    assert (await client.get("/tickets?limit=101", headers=alice)).status_code == 422
    assert (await client.get("/tickets?offset=-1", headers=alice)).status_code == 422
