from datetime import datetime

import asyncpg


async def insert(
    conn: asyncpg.Connection, user_id: int, token_hash: str, expires_at: datetime
) -> None:
    await conn.execute(
        "INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES ($1, $2, $3)",
        user_id,
        token_hash,
        expires_at,
    )


async def get_for_update(conn: asyncpg.Connection, token_hash: str) -> asyncpg.Record | None:
    # row lock: two concurrent refreshes with the same token can't both succeed
    return await conn.fetchrow(
        """
        SELECT id, user_id, expires_at, revoked_at
        FROM refresh_tokens WHERE token_hash = $1 FOR UPDATE
        """,
        token_hash,
    )


async def revoke(conn: asyncpg.Connection, token_id: int) -> None:
    await conn.execute("UPDATE refresh_tokens SET revoked_at = NOW() WHERE id = $1", token_id)


async def revoke_all_for_user(conn: asyncpg.Connection, user_id: int) -> None:
    await conn.execute(
        "UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = $1 AND revoked_at IS NULL",
        user_id,
    )
