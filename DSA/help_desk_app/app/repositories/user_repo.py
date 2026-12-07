import asyncpg


async def create(
    conn: asyncpg.Connection, email: str, password_hash: str, role: str = "member"
) -> asyncpg.Record:
    """Raises asyncpg.UniqueViolationError if the email is taken."""
    return await conn.fetchrow(
        """
        INSERT INTO users (email, password_hash, role)
        VALUES ($1, $2, $3)
        RETURNING id, email, role, is_active, created_at
        """,
        email,
        password_hash,
        role,
    )


async def get_by_email(conn: asyncpg.Connection, email: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        "SELECT id, email, password_hash, role, is_active FROM users WHERE email = $1", email
    )


async def get_by_id(conn: asyncpg.Connection, user_id: int) -> asyncpg.Record | None:
    return await conn.fetchrow(
        "SELECT id, email, role, is_active FROM users WHERE id = $1", user_id
    )
