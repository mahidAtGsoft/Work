import pytest
import pytest_asyncio
import asyncpg

from app.core.config import get_settings

# Optional checks of the 50k-row DEV database (read-only). Run with: pytest -m seed
pytestmark = pytest.mark.seed

DB_DSN = get_settings().database_url


@pytest_asyncio.fixture
async def seed_pool():
    pool = await asyncpg.create_pool(DB_DSN, min_size=1, max_size=5)
    yield pool
    await pool.close()


async def test_schema_and_seed_counts(seed_pool):
    async with seed_pool.acquire() as conn:
        ticket_count = await conn.fetchval("SELECT COUNT(*) FROM tickets")
        team_count = await conn.fetchval("SELECT COUNT(*) FROM teams")
        agent_count = await conn.fetchval("SELECT COUNT(*) FROM agents")
        customer_count = await conn.fetchval("SELECT COUNT(*) FROM customers")

    assert ticket_count >= 50000
    assert team_count == 5
    assert agent_count == 25
    assert customer_count == 2500


async def test_analytical_queries(seed_pool):
    async with seed_pool.acquire() as conn:
        # agents with > 100 resolved tickets (should filter out the 5 low-volume agents)
        high_vol_agents = await conn.fetch(
            """
            SELECT a.id
            FROM agents a
            JOIN tickets t ON a.id = t.agent_id
            WHERE t.status = 'resolved'
            GROUP BY a.id
            HAVING COUNT(t.id) > 100
            """
        )
        assert len(high_vol_agents) == 20

        # customers with zero resolved tickets (last 100 customers were left unseeded)
        unresolved_customers = await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM customers c
            WHERE NOT EXISTS (
                SELECT 1
                FROM tickets t
                WHERE t.customer_id = c.id
                  AND t.status = 'resolved'
            )
            """
        )
        assert unresolved_customers >= 100

        # avg resolution time per team returns all 5 teams
        team_avgs = await conn.fetch(
            """
            SELECT tm.name, AVG(t.resolved_at - t.created_at) AS avg_time
            FROM teams tm
            JOIN agents a ON tm.id = a.team_id
            JOIN tickets t ON a.id = t.agent_id
            WHERE t.status = 'resolved' AND t.resolved_at IS NOT NULL
            GROUP BY tm.id, tm.name
            """
        )
        assert len(team_avgs) == 5
