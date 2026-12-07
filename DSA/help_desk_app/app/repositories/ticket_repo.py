"""SQL for tickets. Every function takes a connection so the caller (service) owns the transaction."""
import asyncpg


async def list_open(conn: asyncpg.Connection, limit: int = 10) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        SELECT t.id, c.name AS customer, COALESCE(a.name, 'Unassigned') AS agent, t.issue
        FROM tickets t
        JOIN customers c ON c.id = t.customer_id
        LEFT JOIN agents a ON a.id = t.agent_id
        WHERE t.status = 'open'
        ORDER BY t.id DESC
        LIMIT $1
        """,
        limit,
    )


_TICKET_COLUMNS = "t.id, t.customer_id, t.agent_id, t.created_by, t.issue, t.status, t.created_at, t.resolved_at"


async def get_by_id(conn: asyncpg.Connection, ticket_id: int) -> asyncpg.Record | None:
    return await conn.fetchrow(f"SELECT {_TICKET_COLUMNS} FROM tickets t WHERE t.id = $1", ticket_id)


async def list_tickets(
    conn: asyncpg.Connection, owner_id: int | None, limit: int = 20, offset: int = 0
) -> list[asyncpg.Record]:
    """owner_id=None means every ticket (admin view); otherwise only that user's tickets."""
    return await conn.fetch(
        f"""
        SELECT {_TICKET_COLUMNS} FROM tickets t
        WHERE ($1::int IS NULL OR t.created_by = $1)
        ORDER BY t.id DESC
        LIMIT $2 OFFSET $3
        """,
        owner_id,
        limit,
        offset,
    )


async def insert(
    conn: asyncpg.Connection, customer_id: int, issue: str, created_by: int | None = None
) -> int:
    return await conn.fetchval(
        """
        INSERT INTO tickets (customer_id, issue, status, created_by)
        VALUES ($1, $2, 'open', $3)
        RETURNING id
        """,
        customer_id,
        issue,
        created_by,
    )


async def mark_in_progress(conn: asyncpg.Connection, ticket_id: int, agent_id: int) -> int | None:
    return await conn.fetchval(
        """
        UPDATE tickets
        SET status = 'in_progress', agent_id = $2
        WHERE id = $1 AND status = 'open'
        RETURNING id
        """,
        ticket_id,
        agent_id,
    )


async def mark_resolved(conn: asyncpg.Connection, ticket_id: int) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        UPDATE tickets
        SET status = 'resolved', resolved_at = NOW()
        WHERE id = $1 AND status <> 'resolved'
        RETURNING id, agent_id, resolved_at
        """,
        ticket_id,
    )


async def team_stats(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        SELECT
            tm.name AS team,
            COUNT(t.id) AS resolved_count,
            AVG(t.resolved_at - t.created_at) AS avg_time
        FROM teams tm
        JOIN agents a ON tm.id = a.team_id
        JOIN tickets t ON a.id = t.agent_id
        WHERE t.status = 'resolved' AND t.resolved_at IS NOT NULL
        GROUP BY tm.id, tm.name
        ORDER BY avg_time ASC
        """
    )
