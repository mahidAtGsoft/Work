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


class FakeTicketRepo:
    def __init__(self):
        self.rows: dict[int, dict] = {}

    async def insert(self, conn, customer_id, issue, created_by=None):
        tid = len(self.rows) + 1
        self.rows[tid] = {
            "id": tid, "customer_id": customer_id, "agent_id": None, "created_by": created_by,
            "issue": issue, "status": "open", "created_at": datetime.now(timezone.utc), "resolved_at": None,
        }
        return tid

    async def get_by_id(self, conn, ticket_id):
        return self.rows.get(ticket_id)

    async def list_tickets(self, conn, owner_id, limit=20, offset=0):
        rows = [r for r in sorted(self.rows.values(), key=lambda r: -r["id"]) if owner_id is None or r["created_by"] == owner_id]
        return rows[offset : offset + limit]

    async def list_open(self, conn, limit=10):
        return [r for r in self.rows.values() if r["status"] == "open"][:limit]

    async def mark_in_progress(self, conn, ticket_id, agent_id):
        row = self.rows.get(ticket_id)
        if not row or row["status"] != "open":
            return None
        row["status"], row["agent_id"] = "in_progress", agent_id
        return ticket_id

    async def mark_resolved(self, conn, ticket_id):
        row = self.rows.get(ticket_id)
        if not row or row["status"] == "resolved":
            return None
        row["status"], row["resolved_at"] = "resolved", datetime.now(timezone.utc)
        return {"id": ticket_id, "agent_id": row["agent_id"], "resolved_at": row["resolved_at"]}

    async def team_stats(self, conn):
        return []


class FakeEventRepo:
    def __init__(self):
        self.events: list[dict] = []

    async def add(self, conn, ticket_id, event_type, agent_id=None, created_at=None):
        self.events.append(
            {"ticket_id": ticket_id, "event_type": event_type, "agent": "System", "created_at": created_at or datetime.now(timezone.utc)}
        )

    async def list_for_ticket(self, conn, ticket_id):
        return [e for e in self.events if e["ticket_id"] == ticket_id]
