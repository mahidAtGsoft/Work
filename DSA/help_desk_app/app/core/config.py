import os
from dataclasses import dataclass

# Dev default only; real deployments set DATABASE_URL in the environment.
_DEFAULT_DSN = "postgresql://postgres:password@localhost:5433/helpdesk"


@dataclass(frozen=True)
class Settings:
    database_url: str = _DEFAULT_DSN
    pool_min_size: int = 1
    pool_max_size: int = 5
    # No default on purpose: a guessable secret would let anyone forge tokens.
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    # browser origins allowed to call the API; empty means no cross-origin access
    cors_origins: tuple[str, ...] = ()
    # max login/signup attempts per client IP per window
    auth_rate_limit: int = 10
    auth_rate_window_seconds: int = 60


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", _DEFAULT_DSN),
        jwt_secret=os.environ.get("JWT_SECRET", ""),
        access_token_minutes=int(os.environ.get("ACCESS_TOKEN_MINUTES", "15")),
        refresh_token_days=int(os.environ.get("REFRESH_TOKEN_DAYS", "7")),
        cors_origins=tuple(o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()),
        auth_rate_limit=int(os.environ.get("AUTH_RATE_LIMIT", "10")),
        auth_rate_window_seconds=int(os.environ.get("AUTH_RATE_WINDOW_SECONDS", "60")),
    )
