"""Password hashing and token primitives. No database, no HTTP."""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import InvalidToken

_hasher = PasswordHasher()  # argon2id with library defaults; salt is generated per hash

# verified against when the email is unknown, so login takes the same time either way
DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    role: str


def create_access_token(user_id: int, role: str, settings: Settings) -> str:
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET is not set")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET is not set")
    try:
        # algorithms is pinned so a token can't pick its own (e.g. "none")
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "type"]},
        )
        if payload["type"] != "access":
            raise InvalidToken("wrong token type")
        return AccessClaims(user_id=int(payload["sub"]), role=payload["role"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidToken(str(exc)) from exc


def generate_refresh_token() -> str:
    """Opaque random token. Only its hash is stored, so a DB leak can't be replayed."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    # SHA-256 is fine here: the input is 384 bits of randomness, not a guessable password
    return hashlib.sha256(token.encode()).hexdigest()
