"""In-memory stand-ins for the pool and the user/token repositories (no database needed)."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import asyncpg


class FakeConn:
    @asynccontextmanager
    async def transaction(self):
        yield


class FakePool:
    @asynccontextmanager
    async def acquire(self):
        yield FakeConn()


class FakeUsers:
    def __init__(self):
        self.rows: dict[int, dict] = {}

    async def create(self, conn, email, password_hash, role="member"):
        if any(u["email"] == email for u in self.rows.values()):
            raise asyncpg.UniqueViolationError()
        uid = len(self.rows) + 1
        self.rows[uid] = {"id": uid, "email": email, "password_hash": password_hash, "role": role, "is_active": True}
        return self.rows[uid]

    async def get_by_email(self, conn, email):
        return next((u for u in self.rows.values() if u["email"] == email), None)

    async def get_by_id(self, conn, user_id):
        return self.rows.get(user_id)


class FakeTokens:
    def __init__(self):
        self.rows: dict[str, dict] = {}

    async def insert(self, conn, user_id, token_hash, expires_at):
        self.rows[token_hash] = {"id": len(self.rows) + 1, "user_id": user_id, "expires_at": expires_at, "revoked_at": None}

    async def get_for_update(self, conn, token_hash):
        return self.rows.get(token_hash)

    async def revoke(self, conn, token_id):
        for r in self.rows.values():
            if r["id"] == token_id:
                r["revoked_at"] = datetime.now(timezone.utc)

    async def revoke_all_for_user(self, conn, user_id):
        for r in self.rows.values():
            if r["user_id"] == user_id and r["revoked_at"] is None:
                r["revoked_at"] = datetime.now(timezone.utc)
