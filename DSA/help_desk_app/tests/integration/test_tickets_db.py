"""Ticket SQL, ownership filtering, audit trail and transaction atomicity on real Postgres."""
from pathlib import Path

import pytest

from app.repositories import event_repo
from app.services.ticket_service import TicketService

MIGRATION = Path(__file__).resolve().parents[2] / "db" / "migrations" / "001_users_and_ownership.sql"


async def _create(client, headers, issue="printer on fire", customer_id=1):
    r = await client.post("/tickets", json={"customer_id": customer_id, "issue": issue}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_full_lifecycle_writes_audit_trail(client, member_a, admin):
    tid = await _create(client, member_a)
    assert (await client.post(f"/tickets/{tid}/serve", json={"agent_id": 1}, headers=admin)).status_code == 204
    assert (await client.post(f"/tickets/{tid}/resolve", headers=member_a)).status_code == 204

    ticket = (await client.get(f"/tickets/{tid}", headers=member_a)).json()
    assert ticket["status"] == "resolved" and ticket["agent_id"] == 1 and ticket["resolved_at"]
    events = (await client.get(f"/tickets/{tid}/events", headers=member_a)).json()
    assert [e["event_type"] for e in events] == ["add", "serve", "resolve"]


async def test_ownership_filter_in_sql(client, member_a, member_b, admin):
    a = await _create(client, member_a)
    b = await _create(client, member_b)
    assert [t["id"] for t in (await client.get("/tickets", headers=member_a)).json()] == [a]
    assert [t["id"] for t in (await client.get("/tickets", headers=member_b)).json()] == [b]
    assert [t["id"] for t in (await client.get("/tickets", headers=admin)).json()] == [b, a]
    assert (await client.get(f"/tickets/{a}", headers=member_b)).status_code == 404
    assert (await client.post(f"/tickets/{a}/resolve", headers=member_b)).status_code == 404


async def test_pagination(client, member_a):
    ids = [await _create(client, member_a, f"issue {i}") for i in range(3)]
    page = (await client.get("/tickets?limit=2&offset=1", headers=member_a)).json()
    assert [t["id"] for t in page] == [ids[1], ids[0]]


async def test_unknown_customer_is_404_and_nothing_is_written(client, member_a, db_pool):
    r = await client.post("/tickets", json={"customer_id": 9999, "issue": "x"}, headers=member_a)
    assert r.status_code == 404
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT COUNT(*) FROM tickets") == 0


async def test_unknown_agent_is_404_and_ticket_stays_open(client, member_a, admin):
    tid = await _create(client, member_a)
    r = await client.post(f"/tickets/{tid}/serve", json={"agent_id": 9999}, headers=admin)
    assert r.status_code == 404
    assert (await client.get(f"/tickets/{tid}", headers=admin)).json()["status"] == "open"


class _FailingEvents:
    list_for_ticket = staticmethod(event_repo.list_for_ticket)

    async def add(self, *args, **kwargs):
        raise RuntimeError("audit write failed")


async def test_create_rolls_back_when_audit_event_fails(db_pool):
    service = TicketService(db_pool, events=_FailingEvents())
    with pytest.raises(RuntimeError):
        await service.create_ticket(1, "should not persist")
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT COUNT(*) FROM tickets") == 0


async def test_resolve_rolls_back_when_audit_event_fails(client, member_a, db_pool):
    from app.services.auth_service import CurrentUser

    tid = await _create(client, member_a)
    service = TicketService(db_pool, events=_FailingEvents())
    with pytest.raises(RuntimeError):
        await service.resolve_ticket(CurrentUser(id=0, email="ops", role="admin"), tid)
    assert (await client.get(f"/tickets/{tid}", headers=member_a)).json()["status"] == "open"


async def test_team_stats(client, member_a, admin):
    tid = await _create(client, member_a)
    await client.post(f"/tickets/{tid}/serve", json={"agent_id": 1}, headers=admin)
    await client.post(f"/tickets/{tid}/resolve", headers=admin)
    r = await client.get("/admin/team-stats", headers=admin)
    assert r.status_code == 200
    assert [(s["team"], s["resolved_count"]) for s in r.json()] == [("Tech", 1)]


async def test_admin_intake_saves_unowned_tickets_with_events(client, member_a, admin, db_pool):
    r = await client.post("/admin/intake/run", headers=admin)
    assert r.status_code == 200
    assert len(r.json()["saved_ticket_ids"]) == 8 and r.json()["channel_errors"] == []
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT COUNT(*) FROM tickets WHERE created_by IS NULL") == 8
        assert await conn.fetchval("SELECT COUNT(*) FROM ticket_events WHERE event_type = 'add'") == 8
    assert (await client.get("/tickets", headers=member_a)).json() == []


async def test_migration_is_safe_to_rerun(db_pool):
    sql = MIGRATION.read_text(encoding="utf-8")
    async with db_pool.acquire() as conn:
        await conn.execute(sql)
        await conn.execute(sql)
