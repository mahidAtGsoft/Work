import os
from dataclasses import dataclass

# Dev default only; real deployments set DATABASE_URL in the environment.
_DEFAULT_DSN = "postgresql://postgres:password@localhost:5433/helpdesk"


@dataclass(frozen=True)
class Settings:
    database_url: str = _DEFAULT_DSN
    pool_min_size: int = 1
    pool_max_size: int = 5


def get_settings() -> Settings:
    return Settings(database_url=os.environ.get("DATABASE_URL", _DEFAULT_DSN))
