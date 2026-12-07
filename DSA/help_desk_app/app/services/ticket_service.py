"""Ticket business rules. Owns transactions and authorization; knows nothing about HTTP or the CLI."""
import asyncpg

from app.core.errors import AgentNotFound, CustomerNotFound, Forbidden, TicketNotFound
from app.repositories import event_repo, ticket_repo
from app.services.auth_service import CurrentUser

# The local CLI is an operator console, so it acts as an admin. Never reachable over HTTP.
CLI_ADMIN = CurrentUser(id=0, email="cli@localhost", role="admin")


def _is_admin(actor: CurrentUser) -> bool:
    return actor.role == "admin"


def _require_admin(actor: CurrentUser) -> None:
    if not _is_admin(actor):
        raise Forbidden("admin only")


def _check_ownership(actor: CurrentUser, ticket: asyncpg.Record | None, ticket_id: int) -> asyncpg.Record:
    """Admins see everything; members only their own.

    A ticket someone else owns is reported as 'not found' (not 'forbidden') so ticket IDs
    can't be probed to learn which exist.
    """
    if ticket is None or (not _is_admin(actor) and ticket["created_by"] != actor.id):
        raise TicketNotFound(ticket_id)
    return ticket


class TicketService:
    def __init__(self, pool: asyncpg.Pool, tickets=ticket_repo, events=event_repo):
        self._pool = pool
        self._tickets = tickets
        self._events = events

    # ---- queries -------------------------------------------------------------------------

    async def list_open(self, limit: int = 10) -> list[asyncpg.Record]:
        """Latest open tickets across all owners (operator view, used by the CLI)."""
        async with self._pool.acquire() as conn:
            return await self._tickets.list_open(conn, limit)

    async def list_tickets(self, actor: CurrentUser, limit: int = 20, offset: int = 0) -> list[asyncpg.Record]:
        owner_id = None if _is_admin(actor) else actor.id
        async with self._pool.acquire() as conn:
            return await self._tickets.list_tickets(conn, owner_id, limit, offset)

    async def get_ticket(self, actor: CurrentUser, ticket_id: int) -> asyncpg.Record:
        async with self._pool.acquire() as conn:
            return _check_ownership(actor, await self._tickets.get_by_id(conn, ticket_id), ticket_id)

    async def get_events(self, actor: CurrentUser, ticket_id: int) -> list[asyncpg.Record]:
        async with self._pool.acquire() as conn:
            _check_ownership(actor, await self._tickets.get_by_id(conn, ticket_id), ticket_id)
            return await self._events.list_for_ticket(conn, ticket_id)

    async def team_stats(self, actor: CurrentUser) -> list[asyncpg.Record]:
        _require_admin(actor)
        async with self._pool.acquire() as conn:
            return await self._tickets.team_stats(conn)

    # ---- commands ------------------------------------------------------------------------

    async def create_ticket(self, customer_id: int, issue: str, created_by: int | None = None) -> int:
        # ticket + 'add' audit event commit together or not at all
        try:
            async with self._pool.acquire() as conn:
                async with conn.transaction():
                    ticket_id = await self._tickets.insert(conn, customer_id, issue, created_by)
                    await self._events.add(conn, ticket_id, "add")
                    return ticket_id
        except asyncpg.ForeignKeyViolationError as exc:
            raise CustomerNotFound(customer_id) from exc

    async def serve_ticket(self, actor: CurrentUser, ticket_id: int, agent_id: int) -> None:
        _require_admin(actor)
        try:
            async with self._pool.acquire() as conn:
                async with conn.transaction():
                    updated = await self._tickets.mark_in_progress(conn, ticket_id, agent_id)
                    if not updated:
                        raise TicketNotFound(ticket_id)
                    await self._events.add(conn, ticket_id, "serve", agent_id=agent_id)
        except asyncpg.ForeignKeyViolationError as exc:
            raise AgentNotFound(agent_id) from exc

    async def resolve_ticket(self, actor: CurrentUser, ticket_id: int) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                _check_ownership(actor, await self._tickets.get_by_id(conn, ticket_id), ticket_id)
                row = await self._tickets.mark_resolved(conn, ticket_id)
                if not row:
                    raise TicketNotFound(ticket_id)
                await self._events.add(
                    conn, row["id"], "resolve", agent_id=row["agent_id"], created_at=row["resolved_at"]
                )
