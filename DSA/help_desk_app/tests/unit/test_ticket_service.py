"""TicketService authorization rules, on in-memory fakes."""
import pytest

from app.core.errors import Forbidden, TicketNotFound
from app.services.auth_service import CurrentUser
from app.services.ticket_service import CLI_ADMIN, TicketService
from tests.fakes import FakeEventRepo, FakePool, FakeTicketRepo

ALICE = CurrentUser(id=1, email="alice@example.com", role="member")
BOB = CurrentUser(id=2, email="bob@example.com", role="member")
ADMIN = CurrentUser(id=3, email="admin@example.com", role="admin")


@pytest.fixture
def events():
    return FakeEventRepo()


@pytest.fixture
def svc(events):
    return TicketService(FakePool(), tickets=FakeTicketRepo(), events=events)


async def test_create_records_owner_and_audit_event(svc, events):
    tid = await svc.create_ticket(10, "printer on fire", created_by=ALICE.id)
    assert (await svc.get_ticket(ALICE, tid))["created_by"] == ALICE.id
    assert [e["event_type"] for e in events.events] == ["add"]


async def test_member_cannot_read_anothers_ticket(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    with pytest.raises(TicketNotFound):
        await svc.get_ticket(BOB, tid)


async def test_missing_and_foreign_tickets_are_indistinguishable(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    with pytest.raises(TicketNotFound) as foreign:
        await svc.get_ticket(BOB, tid)
    with pytest.raises(TicketNotFound) as missing:
        await svc.get_ticket(BOB, 9999)
    assert type(foreign.value) is type(missing.value)


async def test_admin_can_read_any_ticket_including_unowned(svc):
    owned = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    unowned = await svc.create_ticket(10, "from intake")
    assert (await svc.get_ticket(ADMIN, owned))["id"] == owned
    assert (await svc.get_ticket(ADMIN, unowned))["id"] == unowned


async def test_member_cannot_read_unowned_intake_tickets(svc):
    unowned = await svc.create_ticket(10, "from intake")
    with pytest.raises(TicketNotFound):
        await svc.get_ticket(ALICE, unowned)


async def test_list_is_scoped_to_the_caller(svc):
    a = await svc.create_ticket(10, "a", created_by=ALICE.id)
    b = await svc.create_ticket(10, "b", created_by=BOB.id)
    assert [t["id"] for t in await svc.list_tickets(ALICE)] == [a]
    assert [t["id"] for t in await svc.list_tickets(BOB)] == [b]
    assert {t["id"] for t in await svc.list_tickets(ADMIN)} == {a, b}


async def test_member_cannot_read_events_of_anothers_ticket(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    with pytest.raises(TicketNotFound):
        await svc.get_events(BOB, tid)
    assert len(await svc.get_events(ALICE, tid)) == 1


async def test_member_cannot_resolve_anothers_ticket_and_it_stays_open(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    with pytest.raises(TicketNotFound):
        await svc.resolve_ticket(BOB, tid)
    assert (await svc.get_ticket(ALICE, tid))["status"] == "open"


async def test_owner_resolves_and_audit_event_is_written(svc, events):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    await svc.resolve_ticket(ALICE, tid)
    assert (await svc.get_ticket(ALICE, tid))["status"] == "resolved"
    assert [e["event_type"] for e in events.events] == ["add", "resolve"]


async def test_resolving_twice_is_not_found(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    await svc.resolve_ticket(ALICE, tid)
    with pytest.raises(TicketNotFound):
        await svc.resolve_ticket(ALICE, tid)


async def test_serve_is_admin_only(svc):
    tid = await svc.create_ticket(10, "mine", created_by=ALICE.id)
    with pytest.raises(Forbidden):
        await svc.serve_ticket(ALICE, tid, 1)  # even the ticket's owner
    await svc.serve_ticket(ADMIN, tid, 1)
    assert (await svc.get_ticket(ALICE, tid))["status"] == "in_progress"


async def test_team_stats_is_admin_only(svc):
    with pytest.raises(Forbidden):
        await svc.team_stats(ALICE)
    assert await svc.team_stats(ADMIN) == []


async def test_cli_admin_actor_can_operate(svc):
    tid = await svc.create_ticket(10, "x", created_by=ALICE.id)
    await svc.serve_ticket(CLI_ADMIN, tid, 1)
    await svc.resolve_ticket(CLI_ADMIN, tid)
