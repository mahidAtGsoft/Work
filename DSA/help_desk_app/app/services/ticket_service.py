"""Ticket business rules. Owns transactions; knows nothing about HTTP or the CLI."""
import asyncpg

from app.core.errors import AgentNotFound, CustomerNotFound, TicketNotFound
from app.repositories import event_repo, ticket_repo


class TicketService:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def list_open(self, limit: int = 10) -> list[asyncpg.Record]:
        async with self._pool.acquire() as conn:
            return await ticket_repo.list_open(conn, limit)

    async def create_ticket(
        self, customer_id: int, issue: str, created_by: int | None = None
    ) -> int:
        # ticket + 'add' audit event commit together or not at all
        try:
            async with self._pool.acquire() as conn:
                async with conn.transaction():
                    ticket_id = await ticket_repo.insert(conn, customer_id, issue, created_by)
                    await event_repo.add(conn, ticket_id, "add")
                    return ticket_id
        except asyncpg.ForeignKeyViolationError as exc:
            raise CustomerNotFound(customer_id) from exc

    async def serve_ticket(self, ticket_id: int, agent_id: int) -> None:
        try:
            async with self._pool.acquire() as conn:
                async with conn.transaction():
                    updated = await ticket_repo.mark_in_progress(conn, ticket_id, agent_id)
                    if not updated:
                        raise TicketNotFound(ticket_id)
                    await event_repo.add(conn, ticket_id, "serve", agent_id=agent_id)
        except asyncpg.ForeignKeyViolationError as exc:
            raise AgentNotFound(agent_id) from exc

    async def resolve_ticket(self, ticket_id: int) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await ticket_repo.mark_resolved(conn, ticket_id)
                if not row:
                    raise TicketNotFound(ticket_id)
                await event_repo.add(
                    conn, row["id"], "resolve", agent_id=row["agent_id"], created_at=row["resolved_at"]
                )

    async def get_events(self, ticket_id: int) -> list[asyncpg.Record]:
        async with self._pool.acquire() as conn:
            return await event_repo.list_for_ticket(conn, ticket_id)

    async def team_stats(self) -> list[asyncpg.Record]:
        async with self._pool.acquire() as conn:
            return await ticket_repo.team_stats(conn)
