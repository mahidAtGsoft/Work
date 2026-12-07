"""SQL for the ticket audit trail."""
from datetime import datetime

import asyncpg


async def add(
    conn: asyncpg.Connection,
    ticket_id: int,
    event_type: str,
    agent_id: int | None = None,
    created_at: datetime | None = None,
) -> None:
    # COALESCE keeps the column default (NOW()) when no explicit timestamp is given
    await conn.execute(
        """
        INSERT INTO ticket_events (ticket_id, agent_id, event_type, created_at)
        VALUES ($1, $2, $3, COALESCE($4, NOW()))
        """,
        ticket_id,
        agent_id,
        event_type,
        created_at,
    )


async def list_for_ticket(conn: asyncpg.Connection, ticket_id: int) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        SELECT e.event_type, COALESCE(a.name, 'System') AS agent, e.created_at
        FROM ticket_events e
        LEFT JOIN agents a ON a.id = e.agent_id
        WHERE e.ticket_id = $1
        ORDER BY e.created_at ASC
        """,
        ticket_id,
    )
