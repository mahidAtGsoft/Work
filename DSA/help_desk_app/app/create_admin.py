"""Create or promote an admin: python -m app.create_admin admin@example.com

The password is prompted (never a CLI argument, so it stays out of shell history).
"""
import asyncio
import getpass
import sys

import asyncpg

from app.core import security
from app.core.db import create_pool


async def main(email: str) -> None:
    password = getpass.getpass("Password (min 8 chars): ")
    if len(password) < 8:
        sys.exit("Password too short.")
    pool = await create_pool()
    try:
        async with pool.acquire() as conn:
            try:
                await conn.execute(
                    "INSERT INTO users (email, password_hash, role) VALUES ($1, $2, 'admin')",
                    email.strip().lower(),
                    security.hash_password(password),
                )
                print(f"Admin {email} created.")
            except asyncpg.UniqueViolationError:
                sys.exit("That email already exists.")
    finally:
        await pool.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.create_admin <email>")
    asyncio.run(main(sys.argv[1]))
