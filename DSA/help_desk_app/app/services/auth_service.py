"""Signup, login, refresh-token rotation and access-token authentication."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import asyncpg

from app.core import security
from app.core.config import Settings
from app.core.errors import EmailAlreadyRegistered, InvalidCredentials, InvalidToken
from app.repositories import token_repo, user_repo


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str
    role: str


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str


def _normalize(email: str) -> str:
    return email.strip().lower()


class AuthService:
    def __init__(self, pool: asyncpg.Pool, settings: Settings, users=user_repo, tokens=token_repo):
        self._pool = pool
        self._settings = settings
        self._users = users
        self._tokens = tokens

    async def signup(self, email: str, password: str) -> asyncpg.Record:
        # role is never taken from the caller: self-service signup is always 'member'
        password_hash = security.hash_password(password)
        try:
            async with self._pool.acquire() as conn:
                return await self._users.create(conn, _normalize(email), password_hash, "member")
        except asyncpg.UniqueViolationError as exc:
            raise EmailAlreadyRegistered(email) from exc

    async def login(self, email: str, password: str) -> TokenPair:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user = await self._users.get_by_email(conn, _normalize(email))
                # always run one verify so unknown emails cost the same time as wrong passwords
                stored_hash = user["password_hash"] if user else security.DUMMY_HASH
                password_ok = security.verify_password(password, stored_hash)
                if not user or not password_ok or not user["is_active"]:
                    raise InvalidCredentials()
                return await self._issue_pair(conn, user["id"], user["role"])

    async def refresh(self, refresh_token: str) -> TokenPair:
        token_hash = security.hash_refresh_token(refresh_token)
        reused_for_user: int | None = None

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await self._tokens.get_for_update(conn, token_hash)
                if not row or row["expires_at"] <= datetime.now(timezone.utc):
                    raise InvalidToken("unknown or expired refresh token")

                if row["revoked_at"] is not None:
                    # a rotated-out token came back: assume theft and kill the whole family.
                    # Can't raise here, that would roll the revocation back.
                    await self._tokens.revoke_all_for_user(conn, row["user_id"])
                    reused_for_user = row["user_id"]
                else:
                    user = await self._users.get_by_id(conn, row["user_id"])
                    if not user or not user["is_active"]:
                        raise InvalidToken("user disabled")
                    await self._tokens.revoke(conn, row["id"])
                    return await self._issue_pair(conn, user["id"], user["role"])

        raise InvalidToken(f"refresh token reuse detected for user {reused_for_user}")

    async def logout(self, refresh_token: str) -> None:
        """Idempotent: an unknown or already-revoked token is not an error."""
        token_hash = security.hash_refresh_token(refresh_token)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await self._tokens.get_for_update(conn, token_hash)
                if row and row["revoked_at"] is None:
                    await self._tokens.revoke(conn, row["id"])

    async def authenticate(self, access_token: str) -> CurrentUser:
        claims = security.decode_access_token(access_token, self._settings)
        # re-read the user so a disabled account or changed role takes effect immediately
        async with self._pool.acquire() as conn:
            user = await self._users.get_by_id(conn, claims.user_id)
        if not user or not user["is_active"]:
            raise InvalidToken("user not found or disabled")
        return CurrentUser(id=user["id"], email=user["email"], role=user["role"])

    async def _issue_pair(self, conn: asyncpg.Connection, user_id: int, role: str) -> TokenPair:
        refresh_token = security.generate_refresh_token()
        expires_at = datetime.now(timezone.utc) + timedelta(days=self._settings.refresh_token_days)
        await self._tokens.insert(conn, user_id, security.hash_refresh_token(refresh_token), expires_at)
        return TokenPair(
            access_token=security.create_access_token(user_id, role, self._settings),
            refresh_token=refresh_token,
        )
